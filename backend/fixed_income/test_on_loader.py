import unittest
from datetime import date
from unittest.mock import MagicMock, patch

from fixed_income.audit_catalog import (
    audit_snapshot_dynamic,
    run_catalog_audit,
    validate_catalog_static,
)
from fixed_income.on_loader import (
    build_snapshot_row,
    extract_mep_reference,
    find_uncataloged_liquid_ons,
    load_catalog_seed,
    run_pipeline,
    sanitize_value,
    sync_catalog_seed,
)


class TestCatalogSeedAndLoader(unittest.TestCase):
    def test_catalog_seed_integrity(self):
        seed = load_catalog_seed()
        self.assertGreaterEqual(len(seed), 15)
        self.assertLessEqual(len(seed), 100)

        seen_tickers = set()
        for row in seed:
            ticker_d = row["ticker_d"]
            self.assertNotIn(ticker_d, seen_tickers, f"Duplicate ticker_d: {ticker_d}")
            seen_tickers.add(ticker_d)

            self.assertTrue(ticker_d.endswith("D"))
            self.assertTrue(row["ticker_o"].endswith("O"))
            self.assertIn(row["law"], ("NY", "ARG"))
            self.assertGreater(row["coupon_rate"], 0)
            self.assertLess(row["coupon_rate"], 30)  # percentage units

            issue_dt = date.fromisoformat(row["issue_date"])
            mat_dt = date.fromisoformat(row["maturity_date"])
            self.assertLess(issue_dt, mat_dt)

            cfs = row["cashflows"]
            self.assertGreater(len(cfs), 0)
            prev_dt = issue_dt
            total_amort = 0.0
            for cf in cfs:
                cf_dt = date.fromisoformat(cf["date"])
                self.assertGreater(cf_dt, prev_dt, f"Unsorted cashflows in {ticker_d}")
                prev_dt = cf_dt
                self.assertGreaterEqual(cf["interest"], 0.0)
                self.assertGreaterEqual(cf["amortization"], 0.0)
                total_amort += cf["amortization"]

            self.assertAlmostEqual(total_amort, 100.0, places=2, msg=f"Bad amort sum in {ticker_d}")
            self.assertEqual(prev_dt, mat_dt, f"Last CF != maturity_date in {ticker_d}")

            # Verify coupon interest never exceeds running VR * annual_rate / periods_per_year (+10% tolerance)
            periods = 4 if row.get("coupon_frequency") == "QUARTERLY" else 2
            running_vr = 100.0
            for cf in cfs:
                max_expected_interest = running_vr * (row["coupon_rate"] / 100.0) / periods * 1.10
                self.assertLessEqual(
                    cf["interest"],
                    max_expected_interest + 0.01,
                    f"Interest {cf['interest']} exceeds VR-scaled max {max_expected_interest:.3f} on {ticker_d} {cf['date']}",
                )
                running_vr = max(0.0, running_vr - cf["amortization"])

    def test_extract_mep_reference_prioritizes_al30(self):
        mep_rows = [
            {"ticker": "GD30", "close": 1650.0, "mark": 1651.0},
            {"ticker": "AL30", "close": 1658.5745, "mark": 1659.155},
        ]
        self.assertEqual(extract_mep_reference(mep_rows), 1658.57)

        fallback_rows = [{"ticker": "GD30", "close": 0.0, "mark": 1655.25}]
        self.assertEqual(extract_mep_reference(fallback_rows), 1655.25)

    def test_build_snapshot_row_valid_d_and_o(self):
        catalog_row = {
            "ticker_d": "YM34D",
            "ticker_o": "YM34O",
            "issue_date": "2025-01-17",
            "coupon_rate": 8.25,
            "cashflows": [
                {"date": "2026-07-17", "interest": 4.125, "amortization": 0.0},
                {"date": "2027-01-17", "interest": 4.125, "amortization": 100.0},
            ],
        }
        quotes = {
            "YM34D": {"symbol": "YM34D", "c": 102.0, "v": 150000.0, "q_op": 120.0, "pct_change": -0.25},
            "YM34O": {"symbol": "YM34O", "c": 168300.0, "v": 80000.0, "q_op": 90.0, "pct_change": -0.10},
        }
        snap = build_snapshot_row(catalog_row, quotes, mep_ref=1655.0, valuation_date="2026-04-15")
        self.assertEqual(snap["date"], "2026-04-15")
        self.assertEqual(snap["ticker_d"], "YM34D")
        self.assertEqual(snap["price_usd"], 102.0)
        self.assertEqual(snap["price_ars"], 168300.0)
        self.assertEqual(snap["implied_mep"], 1650.0)
        self.assertEqual(snap["mep_ref"], 1655.0)
        self.assertEqual(snap["volume"], 150000.0)
        self.assertEqual(snap["q_op"], 120)
        self.assertEqual(snap["pct_change"], -0.25)
        self.assertIsNotNone(snap["tir"])
        self.assertIsNotNone(snap["parity"])
        self.assertIsNotNone(snap["modified_duration"])
        self.assertEqual(snap["next_payment_date"], "2026-07-17")

    def test_build_snapshot_row_missing_or_zero_price(self):
        catalog_row = {
            "ticker_d": "YM34D",
            "ticker_o": "YM34O",
            "issue_date": "2025-01-17",
            "coupon_rate": 8.25,
            "cashflows": [
                {"date": "2026-07-17", "interest": 4.125, "amortization": 0.0},
                {"date": "2027-01-17", "interest": 4.125, "amortization": 100.0},
            ],
        }
        quotes = {
            "YM34D": {"symbol": "YM34D", "c": 0.0, "v": 0.0, "q_op": 0.0, "pct_change": 0.0},
        }
        snap = build_snapshot_row(catalog_row, quotes, mep_ref=1655.0, valuation_date="2026-04-15")
        self.assertIsNone(snap["price_usd"])
        self.assertIsNone(snap["price_ars"])
        self.assertIsNone(snap["implied_mep"])
        self.assertIsNone(snap["tir"])
        self.assertIsNone(snap["parity"])
        self.assertIsNone(snap["modified_duration"])
        self.assertEqual(snap["residual_value"], 100.0)
        self.assertEqual(snap["next_payment_date"], "2026-07-17")

    def test_sanitize_value_strips_nan_and_inf(self):
        payload = {"a": float("nan"), "b": float("inf"), "c": -float("inf"), "d": [1.5, float("nan")]}
        cleaned = sanitize_value(payload)
        self.assertEqual(cleaned, {"a": None, "b": None, "c": None, "d": [1.5, None]})

    def test_sync_and_run_pipeline_upserts_idempotently(self):
        mock_sb = MagicMock()
        mock_catalog_tbl = MagicMock()
        mock_snapshots_tbl = MagicMock()

        def table_router(name):
            return mock_catalog_tbl if name == "on_catalog" else mock_snapshots_tbl

        mock_sb.table.side_effect = table_router
        seed_sample = [
            {
                "ticker_d": "YM34D",
                "ticker_o": "YM34O",
                "issuer": "YPF S.A.",
                "sector": "Oil & Gas",
                "law": "NY",
                "issue_date": "2025-01-17",
                "maturity_date": "2027-01-17",
                "coupon_rate": 8.25,
                "coupon_frequency": "SEMIANNUAL",
                "is_active": True,
                "cashflows": [
                    {"date": "2026-07-17", "interest": 4.125, "amortization": 0.0},
                    {"date": "2027-01-17", "interest": 4.125, "amortization": 100.0},
                ],
            }
        ]
        mock_catalog_tbl.select.return_value.eq.return_value.execute.return_value.data = seed_sample

        with patch("fixed_income.on_loader.get_supabase_client", return_value=mock_sb), \
             patch("fixed_income.on_loader.load_catalog_seed", return_value=seed_sample), \
             patch(
                 "fixed_income.on_loader.fetch_market_data",
                 return_value=(
                     {"YM34D": {"symbol": "YM34D", "c": 101.0, "v": 5000.0, "q_op": 10.0, "pct_change": 0.1}},
                     1655.0,
                 ),
             ):
            snapshots = run_pipeline(valuation_date="2026-04-15")

        self.assertEqual(len(snapshots), 1)
        mock_catalog_tbl.upsert.assert_called_once()
        _, cat_kwargs = mock_catalog_tbl.upsert.call_args
        self.assertEqual(cat_kwargs["on_conflict"], "ticker_d")

        mock_snapshots_tbl.upsert.assert_called_once()
        _, snap_kwargs = mock_snapshots_tbl.upsert.call_args
        self.assertEqual(snap_kwargs["on_conflict"], "date,ticker_d")

        # Verify sync_catalog_seed directly
        count = sync_catalog_seed(mock_sb, seed_sample)
        self.assertEqual(count, 1)

    def test_validate_catalog_static_catches_structural_errors(self):
        bad_rows = [
            {
                "ticker_d": "BAD1D",
                "ticker_o": "BAD1O",
                "issuer": "Test",
                "law": "INVALID",
                "issue_date": "2025-01-01",
                "maturity_date": "2027-01-01",
                "coupon_rate": 8.0,
                "coupon_frequency": "SEMIANNUAL",
                "is_active": True,
                "cashflows": [
                    {"date": "2026-07-01", "interest": 9.5, "amortization": 0.0},  # coupon too high
                    {"date": "2026-06-01", "interest": 4.0, "amortization": 100.0},  # unsorted + != maturity
                ],
            },
            {
                "ticker_d": "BAD1D",  # duplicate ticker_d
                "ticker_o": "BAD1O",  # duplicate ticker_o
                "issuer": "Test Dup",
                "law": "NY",
                "issue_date": "2024-01-01",
                "maturity_date": "2025-01-01",
                "coupon_rate": 7.0,
                "coupon_frequency": "SEMIANNUAL",
                "is_active": True,
                "cashflows": [
                    {"date": "2025-01-01", "interest": 3.5, "amortization": 100.0},  # matured => VR <= 0
                ],
            },
        ]
        errs = validate_catalog_static(bad_rows, valuation_date="2026-12-18")
        self.assertIn("BAD1D", errs)
        joined = " | ".join(errs["BAD1D"])
        self.assertIn("law inválida", joined)
        self.assertIn("no crecientes", joined)
        self.assertIn("maturity_date", joined)
        self.assertIn("duplicado", joined)
        self.assertIn("VR <= 0", joined)
        self.assertIn("cupón", joined)

    def test_audit_snapshot_dynamic_flags_outliers(self):
        self.assertEqual(
            audit_snapshot_dynamic({"price_usd": 101.0, "residual_value": 100.0, "parity": 100.5, "tir": 7.5}),
            [],
        )
        flags_low_parity = audit_snapshot_dynamic(
            {"price_usd": 60.0, "residual_value": 100.0, "parity": 60.0, "tir": 25.0}
        )
        self.assertIn("[!PARIDAD]", flags_low_parity)
        self.assertIn("[!TIR]", flags_low_parity)

        flags_missing = audit_snapshot_dynamic(
            {"price_usd": None, "residual_value": 0.0, "parity": None, "tir": None}
        )
        self.assertIn("[!SIN_COTIZACION]", flags_missing)
        self.assertIn("[!VR<=0]", flags_missing)

        report = run_catalog_audit(
            catalog_rows=[],
            snapshots=[{"ticker_d": "TESTD", "price_usd": None, "residual_value": 100.0, "parity": None, "tir": None}],
            valuation_date="2026-12-18",
        )
        self.assertEqual(report["no_price_count"], 1)
        self.assertEqual(report["flagged_count"], 1)

    def test_find_uncataloged_liquid_ons_filters_and_sorts(self):
        quotes = {
            "YM34D": {"symbol": "YM34D", "c": 106.0, "v": 800000.0, "q_op": 500},  # already in catalog
            "YM43D": {"symbol": "YM43D", "c": 98.8, "v": 1300000.0, "q_op": 700},  # liquid by vol+ops
            "YM43O": {"symbol": "YM43O", "c": 160000.0, "v": 900000.0, "q_op": 400},  # not D
            "RETAILD": {"symbol": "RETAILD", "c": 101.0, "v": 40000.0, "q_op": 80},  # liquid by q_op
            "ILLIQD": {"symbol": "ILLIQD", "c": 99.0, "v": 5000.0, "q_op": 5},  # below threshold
            "ZEROPXD": {"symbol": "ZEROPXD", "c": 0.0, "v": 500000.0, "q_op": 100},  # no valid price
        }
        found = find_uncataloged_liquid_ons(quotes, catalog_tickers=["YM34D"], min_volume=100_000, min_ops=50, limit=10)
        self.assertEqual([item["ticker_d"] for item in found], ["YM43D", "RETAILD"])
        self.assertEqual(found[0]["volume"], 1300000.0)
        self.assertEqual(found[1]["q_op"], 80)


if __name__ == "__main__":
    unittest.main()
