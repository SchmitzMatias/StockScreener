import unittest
from datetime import date

from fixed_income.on_math import (
    calculate_bond_metrics,
    calculate_purchase_tir,
    get_settlement_date,
)


class TestOnMath(unittest.TestCase):
    def setUp(self):
        # Synthetic 2-year 8% semiannual bullet ON (4.0 per 100 VN every ~6 months)
        self.bullet_issue = "2025-01-15"
        self.bullet_cfs = [
            {"date": "2025-07-15", "interest": 4.0, "amortization": 0.0},
            {"date": "2026-01-15", "interest": 4.0, "amortization": 0.0},
            {"date": "2026-07-15", "interest": 4.0, "amortization": 0.0},
            {"date": "2027-01-15", "interest": 4.0, "amortization": 100.0},
        ]

        # Synthetic partially amortized ON (50% paid on 2026-01-15, 50% at maturity)
        self.amort_issue = "2025-01-15"
        self.amort_cfs = [
            {"date": "2025-07-15", "interest": 4.0, "amortization": 0.0},
            {"date": "2026-01-15", "interest": 4.0, "amortization": 50.0},
            {"date": "2026-07-15", "interest": 2.0, "amortization": 0.0},
            {"date": "2027-01-15", "interest": 2.0, "amortization": 50.0},
        ]

    def test_t1_settlement_weekday(self):
        # Wednesday 2026-04-15 -> Thursday 2026-04-16
        self.assertEqual(get_settlement_date("2026-04-15"), date(2026, 4, 16))
        # Monday 2026-04-13 -> Tuesday 2026-04-14
        self.assertEqual(get_settlement_date("2026-04-13"), date(2026, 4, 14))

    def test_t1_settlement_friday_advances_to_monday(self):
        # Friday 2026-04-17 -> Monday 2026-04-20
        self.assertEqual(get_settlement_date("2026-04-17"), date(2026, 4, 20))

    def test_ex_coupon_cutoff_on_settlement_date(self):
        # Valued on Tuesday 2026-07-14 -> settles on Wednesday 2026-07-15 (coupon date)
        # Coupon of 2026-07-15 is excluded, accrued interest is 0.0
        res = calculate_bond_metrics(
            price_usd=100.0,
            cashflows=self.bullet_cfs,
            issue_date=self.bullet_issue,
            valuation_date="2026-07-14",
            coupon_rate=8.0,
        )
        self.assertEqual(res["settlement_date"], "2026-07-15")
        self.assertEqual(res["accrued_interest"], 0.0)
        self.assertEqual(res["residual_value"], 100.0)
        self.assertEqual(res["technical_value"], 100.0)
        self.assertEqual(res["parity"], 100.0)
        self.assertEqual(res["next_payment_date"], "2027-01-15")
        # 104 / 100 over 184/365 years -> ~8.09% annual XIRR
        self.assertIsNotNone(res["tir"])
        self.assertAlmostEqual(res["tir"], 8.09, delta=0.1)

    def test_bullet_before_first_coupon_accrued_and_parity(self):
        # Valued on 2025-04-15 (Tue) -> settles 2025-04-16 (Wed)
        # issue=2025-01-15, next=2025-07-15 (181 days), elapsed=91 days
        res = calculate_bond_metrics(
            price_usd=102.0,
            cashflows=self.bullet_cfs,
            issue_date=self.bullet_issue,
            valuation_date="2025-04-15",
            coupon_rate=8.0,
        )
        expected_ai = 4.0 * (91 / 181)
        self.assertAlmostEqual(res["accrued_interest"], expected_ai, places=3)
        self.assertAlmostEqual(res["technical_value"], 100.0 + expected_ai, places=3)
        self.assertAlmostEqual(res["parity"], (102.0 / (100.0 + expected_ai)) * 100.0, places=2)
        self.assertGreater(res["tir"], 7.5)
        self.assertLess(res["tir"], 8.5)
        self.assertGreater(res["modified_duration"], 1.3)
        self.assertLess(res["modified_duration"], 1.8)

    def test_partially_amortized_bond(self):
        # Valued on 2026-04-15 -> settles 2026-04-16 (after 50% amortization on 2026-01-15)
        res = calculate_bond_metrics(
            price_usd=51.0,
            cashflows=self.amort_cfs,
            issue_date=self.amort_issue,
            valuation_date="2026-04-15",
            coupon_rate=8.0,
        )
        self.assertEqual(res["residual_value"], 50.0)
        # prev=2026-01-15, next=2026-07-15 (181 days), elapsed=91 days, next interest=2.0
        expected_ai = 2.0 * (91 / 181)
        self.assertAlmostEqual(res["accrued_interest"], expected_ai, places=3)
        self.assertAlmostEqual(res["technical_value"], 50.0 + expected_ai, places=3)
        self.assertAlmostEqual(res["parity"], (51.0 / (50.0 + expected_ai)) * 100.0, places=2)
        self.assertIsNotNone(res["tir"])
        self.assertGreater(res["tir"], 6.0)
        self.assertLess(res["tir"], 10.0)

    def test_negative_yield_bond_converges(self):
        # Remaining CFs after 2026-04-16: 4.0 + 104.0 = 108.0; price 112.0 > 108.0 -> TIR < 0
        res = calculate_bond_metrics(
            price_usd=112.0,
            cashflows=self.bullet_cfs,
            issue_date=self.bullet_issue,
            valuation_date="2026-04-15",
            coupon_rate=8.0,
        )
        self.assertIsNotNone(res["tir"])
        self.assertLess(res["tir"], 0.0)
        self.assertIsNotNone(res["modified_duration"])

    def test_historical_purchase_tir(self):
        tir = calculate_purchase_tir(
            avg_price_usd=98.5,
            purchase_date="2025-07-14",  # settles 2025-07-15 (coupon date)
            cashflows=self.bullet_cfs,
            issue_date=self.bullet_issue,
            coupon_rate=8.0,
        )
        self.assertIsNotNone(tir)
        self.assertGreater(tir, 8.5)
        self.assertLess(tir, 10.0)

    def test_missing_or_zero_price_preserves_schedule_fields(self):
        for bad_price in (None, 0.0, -5.0, float("nan")):
            res = calculate_bond_metrics(
                price_usd=bad_price,
                cashflows=self.bullet_cfs,
                issue_date=self.bullet_issue,
                valuation_date="2026-04-15",
            )
            self.assertEqual(res["residual_value"], 100.0)
            self.assertGreater(res["accrued_interest"], 0.0)
            self.assertGreater(res["technical_value"], 100.0)
            self.assertEqual(res["next_payment_date"], "2026-07-15")
            self.assertIsNone(res["parity"])
            self.assertIsNone(res["tir"])
            self.assertIsNone(res["modified_duration"])

    def test_matured_bond_returns_zero_vr_and_null_metrics(self):
        res = calculate_bond_metrics(
            price_usd=100.0,
            cashflows=self.bullet_cfs,
            issue_date=self.bullet_issue,
            valuation_date="2027-01-15",  # settles 2027-01-18 > 2027-01-15
        )
        self.assertEqual(res["residual_value"], 0.0)
        self.assertEqual(res["accrued_interest"], 0.0)
        self.assertEqual(res["technical_value"], 0.0)
        self.assertIsNone(res["next_payment_date"])
        self.assertIsNone(res["parity"])
        self.assertIsNone(res["tir"])
        self.assertIsNone(res["modified_duration"])

    def test_near_maturity_under_3_days_suppresses_tir_and_duration(self):
        # Maturity 2027-01-15 (Fri). Valued 2027-01-12 (Tue) -> settles 2027-01-13 (2 days left)
        res = calculate_bond_metrics(
            price_usd=103.9,
            cashflows=self.bullet_cfs,
            issue_date=self.bullet_issue,
            valuation_date="2027-01-12",
        )
        self.assertEqual(res["next_payment_date"], "2027-01-15")
        self.assertIsNotNone(res["parity"])
        self.assertIsNone(res["tir"])
        self.assertIsNone(res["modified_duration"])


if __name__ == "__main__":
    unittest.main()
