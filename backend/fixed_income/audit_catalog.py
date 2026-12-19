"""Static and dynamic catalog auditor for Argentine Corporate Bonds (ONs).

Validates `catalog_seed.json` structure/schedules offline and optionally crosses
each active instrument against live Data912 quotes via `on_math.calculate_bond_metrics`.

Usage (from backend/):
    python -m fixed_income.audit_catalog
    python -m fixed_income.audit_catalog --strict
    python -m fixed_income.audit_catalog --offline --strict
"""

from __future__ import annotations

import argparse
from datetime import date
import math
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

from fixed_income.on_math import get_settlement_date, parse_date

DEFAULT_PARITY_BOUNDS: Tuple[float, float] = (70.0, 125.0)
DEFAULT_TIR_BOUNDS: Tuple[float, float] = (1.0, 20.0)

_FREQUENCY_PERIODS = {
    "MONTHLY": 12,
    "QUARTERLY": 4,
    "SEMIANNUAL": 2,
    "ANNUAL": 1,
}


def validate_catalog_static(
    catalog_rows: Sequence[Dict[str, Any]],
    valuation_date: Optional[str] = None,
) -> Dict[str, List[str]]:
    """Run offline structural and mathematical consistency checks on catalog rows.

    Returns a mapping `{ticker_d: [error_messages]}` containing only rows with errors.
    """
    run_date = valuation_date or date.today().isoformat()
    t0 = get_settlement_date(run_date, settlement_days=1)

    errors_by_ticker: Dict[str, List[str]] = {}
    seen_d: set[str] = set()
    seen_o: set[str] = set()

    def add_err(tk: str, msg: str) -> None:
        errors_by_ticker.setdefault(tk, []).append(msg)

    for idx, row in enumerate(catalog_rows):
        ticker_d = str(row.get("ticker_d") or f"ROW_{idx}").strip().upper()
        ticker_o = str(row.get("ticker_o") or "").strip().upper()

        if not ticker_d or not ticker_d.endswith("D"):
            add_err(ticker_d, f"ticker_d inválido (debe terminar en 'D'): {ticker_d!r}")
        if ticker_d in seen_d:
            add_err(ticker_d, f"ticker_d duplicado: {ticker_d}")
        seen_d.add(ticker_d)

        if ticker_o:
            if not ticker_o.endswith("O"):
                add_err(ticker_d, f"ticker_o inválido (debe terminar en 'O'): {ticker_o!r}")
            if ticker_o in seen_o:
                add_err(ticker_d, f"ticker_o duplicado: {ticker_o}")
            seen_o.add(ticker_o)

        law = str(row.get("law") or "").upper()
        if law not in ("NY", "ARG"):
            add_err(ticker_d, f"law inválida (esperado NY o ARG): {law!r}")

        coupon_raw = row.get("coupon_rate")
        coupon_rate: Optional[float] = None
        if isinstance(coupon_raw, (int, float)) and not isinstance(coupon_raw, bool) and math.isfinite(coupon_raw):
            coupon_rate = float(coupon_raw)
        if coupon_rate is None or coupon_rate <= 0 or coupon_rate >= 30:
            add_err(ticker_d, f"coupon_rate fuera de rango (0, 30): {coupon_raw!r}")

        issue_dt: Optional[date] = None
        mat_dt: Optional[date] = None
        try:
            issue_dt = parse_date(row["issue_date"])
        except Exception:
            add_err(ticker_d, f"issue_date inválida: {row.get('issue_date')!r}")
        try:
            mat_dt = parse_date(row["maturity_date"])
        except Exception:
            add_err(ticker_d, f"maturity_date inválida: {row.get('maturity_date')!r}")

        if issue_dt and mat_dt and not (issue_dt < mat_dt):
            add_err(ticker_d, f"issue_date ({issue_dt}) debe ser anterior a maturity_date ({mat_dt})")

        cfs = row.get("cashflows")
        if not isinstance(cfs, list) or len(cfs) == 0:
            add_err(ticker_d, "cashflows vacío o inválido")
            continue

        freq = str(row.get("coupon_frequency") or "SEMIANNUAL").upper()
        periods = _FREQUENCY_PERIODS.get(freq, 2)

        prev_dt: Optional[date] = issue_dt
        total_amort = 0.0
        future_vr = 0.0
        parsed_cfs: List[Tuple[date, float, float]] = []

        for cf_idx, cf in enumerate(cfs):
            try:
                cf_dt = parse_date(cf["date"])
            except Exception:
                add_err(ticker_d, f"cashflow[{cf_idx}] fecha inválida: {cf.get('date')!r}")
                continue

            if prev_dt is not None and cf_dt <= prev_dt:
                add_err(ticker_d, f"fechas de cashflows no crecientes en {cf_dt} (previa {prev_dt})")
            prev_dt = cf_dt

            interest = float(cf.get("interest", 0.0) or 0.0)
            amort = float(cf.get("amortization", 0.0) or 0.0)
            if interest < 0 or amort < 0:
                add_err(ticker_d, f"flujo negativo en {cf_dt}: int={interest}, amort={amort}")

            total_amort += amort
            if cf_dt > t0:
                future_vr += amort
            parsed_cfs.append((cf_dt, interest, amort))

        if parsed_cfs and mat_dt and parsed_cfs[-1][0] != mat_dt:
            add_err(
                ticker_d,
                f"último cashflow ({parsed_cfs[-1][0]}) != maturity_date ({mat_dt})",
            )

        if total_amort > 100.05:
            add_err(ticker_d, f"sum(amortization)={total_amort:.2f} excede 100.05")

        if row.get("is_active", True) and future_vr <= 0.0:
            add_err(ticker_d, f"VR <= 0 al settlement {t0} (ON vencida o sin amortización futura)")

        # Regular coupon sanity check against running residual value
        if coupon_rate is not None and parsed_cfs:
            # Start running VR from total_amort (handles schedules that start mid-life)
            running_vr = total_amort if total_amort > 0 else 100.0
            n_cfs = len(parsed_cfs)
            for idx_cf, (cf_dt, interest, amort) in enumerate(parsed_cfs):
                expected = running_vr * (coupon_rate / 100.0) / periods
                # Allow upper tolerance (+25% for irregular long first/last coupon, +12% for regular)
                is_edge = idx_cf == 0 or idx_cf == n_cfs - 1
                max_mult = 1.60 if is_edge else 1.15
                if interest > expected * max_mult + 0.02:
                    add_err(
                        ticker_d,
                        f"cupón irregular/excesivo en {cf_dt}: int={interest:.4f} vs esperado~{expected:.4f} (VR={running_vr:.2f})",
                    )
                if not is_edge and interest > 0 and expected > 0.05 and interest < expected * 0.70 - 0.02:
                    add_err(
                        ticker_d,
                        f"cupón anormalmente bajo en {cf_dt}: int={interest:.4f} vs esperado~{expected:.4f} (VR={running_vr:.2f})",
                    )
                running_vr = max(0.0, running_vr - amort)

    return errors_by_ticker


def audit_snapshot_dynamic(
    snapshot: Dict[str, Any],
    parity_bounds: Tuple[float, float] = DEFAULT_PARITY_BOUNDS,
    tir_bounds: Tuple[float, float] = DEFAULT_TIR_BOUNDS,
) -> List[str]:
    """Evaluate dynamic market sanity flags for a computed snapshot row."""
    flags: List[str] = []
    price_usd = snapshot.get("price_usd")
    residual_value = snapshot.get("residual_value")
    parity = snapshot.get("parity")
    tir = snapshot.get("tir")

    if price_usd is None:
        flags.append("[!SIN_COTIZACION]")
    if residual_value is None or float(residual_value) <= 0:
        flags.append("[!VR<=0]")
    if parity is not None and not (parity_bounds[0] <= float(parity) <= parity_bounds[1]):
        flags.append("[!PARIDAD]")
    if tir is not None and not (tir_bounds[0] <= float(tir) <= tir_bounds[1]):
        flags.append("[!TIR]")

    return flags


def run_catalog_audit(
    catalog_rows: Sequence[Dict[str, Any]],
    snapshots: Sequence[Dict[str, Any]],
    valuation_date: str,
    parity_bounds: Tuple[float, float] = DEFAULT_PARITY_BOUNDS,
    tir_bounds: Tuple[float, float] = DEFAULT_TIR_BOUNDS,
) -> Dict[str, Any]:
    """Combine static catalog validation with dynamic market sanity checks."""
    static_errors = validate_catalog_static(catalog_rows, valuation_date=valuation_date)
    dynamic_flags: Dict[str, List[str]] = {}

    ok_count = 0
    flagged_count = 0
    no_price_count = 0

    for snap in snapshots:
        tk = str(snap["ticker_d"]).upper()
        flags = audit_snapshot_dynamic(snap, parity_bounds=parity_bounds, tir_bounds=tir_bounds)
        if flags:
            dynamic_flags[tk] = flags
        if snap.get("price_usd") is None:
            no_price_count += 1
        if tk in static_errors or flags:
            flagged_count += 1
        else:
            ok_count += 1

    return {
        "static_errors": static_errors,
        "dynamic_flags": dynamic_flags,
        "ok_count": ok_count,
        "flagged_count": flagged_count,
        "no_price_count": no_price_count,
        "structural_error_count": len(static_errors),
    }


def print_audit_report(
    catalog_rows: Sequence[Dict[str, Any]],
    snapshots: Sequence[Dict[str, Any]],
    valuation_date: str,
    audit_result: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Print formatted audit table with static errors and dynamic market sanity flags."""
    result = audit_result or run_catalog_audit(catalog_rows, snapshots, valuation_date)
    static_errors = result["static_errors"]
    dynamic_flags = result["dynamic_flags"]

    t0 = get_settlement_date(valuation_date, settlement_days=1)
    by_ticker = {str(r["ticker_d"]).upper(): r for r in catalog_rows}

    print(f"\n=== AUDIT RENTA FIJA | Val={valuation_date} | Settlement(T+1)={t0} | Total={len(catalog_rows)} ===")
    if snapshots:
        print(
            f"{'TICKER':<7} {'EMISOR':<20} {'CUPON':>6} {'VTO':<10} {'PX_USD':>7} "
            f"{'VR':>6} {'AI':>5} {'PAR%':>7} {'TIR%':>7}  PROX_FLUJO"
        )
        print("-" * 120)
        for snap in snapshots:
            tk = str(snap["ticker_d"]).upper()
            cat = by_ticker.get(tk, {})
            cfs = cat.get("cashflows") or []
            future = [cf for cf in cfs if parse_date(cf["date"]) > t0]
            nxt = (
                f"{future[0]['date']}: int={future[0]['interest']:.3f} + amort={future[0]['amortization']:.2f}"
                if future
                else "VENCIDA"
            )
            px = f"{snap['price_usd']:.2f}" if snap.get("price_usd") is not None else "-"
            par = f"{snap['parity']:.2f}" if snap.get("parity") is not None else "-"
            tir = f"{snap['tir']:.2f}" if snap.get("tir") is not None else "-"
            tags = list(dynamic_flags.get(tk, []))
            if tk in static_errors:
                tags.insert(0, "[!ESTRUCTURA]")
            flag_str = f"  {' '.join(tags)}" if tags else ""
            print(
                f"{tk:<7} {str(cat.get('issuer', ''))[:19]:<20} {float(cat.get('coupon_rate', 0)):>6.3f} "
                f"{str(cat.get('maturity_date', '')):<10} {px:>7} {float(snap.get('residual_value') or 0):>6.2f} "
                f"{float(snap.get('accrued_interest') or 0):>5.2f} {par:>7} {tir:>7}  {nxt}{flag_str}"
            )

    if static_errors:
        print("\n--- ERRORES ESTRUCTURALES (STATIC) ---")
        for tk, errs in static_errors.items():
            for err in errs:
                print(f"  [{tk}] {err}")

    print(
        f"\nRESUMEN AUDIT: OK={result['ok_count']} | Con alertas={result['flagged_count']} "
        f"| Sin precio={result['no_price_count']} | Errores estructurales={result['structural_error_count']}"
    )
    return result


def main() -> None:
    from fixed_income.on_loader import (
        build_snapshot_row,
        fetch_market_data,
        load_catalog_seed,
    )

    parser = argparse.ArgumentParser(description="Static and dynamic auditor for Fixed Income ON catalog.")
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 if static structural errors are found.")
    parser.add_argument("--offline", action="store_true", help="Run static catalog validation only (skip Data912 fetch).")
    parser.add_argument("--date", dest="valuation_date", default=None, help="Override valuation date (YYYY-MM-DD).")
    parser.add_argument("--seed", dest="seed_path", default=None, help="Optional path to catalog_seed.json.")
    args = parser.parse_args()

    run_date = args.valuation_date or date.today().isoformat()
    seed_rows = load_catalog_seed(Path(args.seed_path) if args.seed_path else None)

    if args.offline:
        static_errors = validate_catalog_static(seed_rows, valuation_date=run_date)
        result = {
            "static_errors": static_errors,
            "dynamic_flags": {},
            "ok_count": len(seed_rows) - len(static_errors),
            "flagged_count": len(static_errors),
            "no_price_count": 0,
            "structural_error_count": len(static_errors),
        }
        print_audit_report(seed_rows, [], run_date, audit_result=result)
    else:
        quotes_by_symbol, mep_ref = fetch_market_data()
        active_rows = [r for r in seed_rows if r.get("is_active", True)]
        snapshots = [build_snapshot_row(r, quotes_by_symbol, mep_ref, run_date) for r in active_rows]
        result = print_audit_report(active_rows, snapshots, run_date)

    if args.strict and result["structural_error_count"] > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
