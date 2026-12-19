"""Daily Fixed Income (Argentine ONs) pipeline loader for Supabase.

Steps:
1. Idempotently synchronize `catalog_seed.json` into `public.on_catalog` (on_conflict='ticker_d').
2. Fetch live corporate bond prices from Data912 (`arg_corp`) and reference MEP (`mep` -> AL30).
3. Compute BYMA T+1 bond valuation metrics via `on_math.calculate_bond_metrics`.
4. Sanitize non-finite numeric values and upsert daily snapshots into `public.on_snapshots`
   (on_conflict='date,ticker_d').

Usage (from backend/):
    python -m fixed_income.on_loader
    python -m fixed_income.on_loader --seed-only
    python -m fixed_income.on_loader --dry-run
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import json
import logging
import math
import os
from pathlib import Path
import sys
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
import urllib.error
import urllib.request

from dotenv import load_dotenv

from fixed_income.audit_catalog import print_audit_report
from fixed_income.on_math import calculate_bond_metrics, get_settlement_date, parse_date

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

DATA912_ARG_CORP_URL = "https://data912.com/live/arg_corp"
DATA912_MEP_URL = "https://data912.com/live/mep"
DEFAULT_SEED_PATH = Path(__file__).resolve().parent / "catalog_seed.json"

_BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(_BACKEND_DIR / ".env")
load_dotenv()


def sanitize_value(data: Any) -> Any:
    """Recursively replace NaN/Inf floats with None for clean JSON/PostgreSQL serialization."""
    if data is None:
        return None
    if isinstance(data, dict):
        return {str(k): sanitize_value(v) for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        return [sanitize_value(v) for v in data]
    if isinstance(data, bool):
        return data
    if isinstance(data, int):
        return data
    if isinstance(data, float):
        return None if (math.isnan(data) or math.isinf(data)) else data
    return data


def get_supabase_client():
    """Create a Supabase client using backend service-role credentials."""
    from supabase import create_client

    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_KEY")
    if not url or not key:
        raise ValueError("Missing SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY environment variables.")
    return create_client(url, key)


def load_catalog_seed(seed_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Load curated ON catalog rows from JSON."""
    path = seed_path or DEFAULT_SEED_PATH
    with open(path, "r", encoding="utf-8") as fh:
        rows = json.load(fh)
    if not isinstance(rows, list):
        raise ValueError(f"Expected a JSON list in {path}")
    return rows


def sync_catalog_seed(supabase: Any, seed_rows: Sequence[Dict[str, Any]]) -> int:
    """Idempotently upsert curated ON catalog into public.on_catalog."""
    if not seed_rows:
        return 0
    now_iso = datetime.now(timezone.utc).isoformat()
    payload = [
        sanitize_value({**row, "updated_at": now_iso})
        for row in seed_rows
    ]
    supabase.table("on_catalog").upsert(payload, on_conflict="ticker_d").execute()
    logger.info("Synchronized %d ON catalog entries into public.on_catalog.", len(payload))
    return len(payload)


def fetch_json_with_retry(
    url: str,
    timeout: float = 20.0,
    retries: int = 2,
    backoff_seconds: float = 1.5,
) -> Any:
    """Fetch a JSON endpoint via stdlib urllib with timeout and retry."""
    last_error: Optional[Exception] = None
    headers = {"User-Agent": "StockScreener-FixedIncome/1.0", "Accept": "application/json"}

    for attempt in range(1, max(1, retries) + 1):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8")
                return json.loads(body)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            last_error = exc
            logger.warning("Attempt %d/%d failed for %s: %s", attempt, retries, url, exc)
            if attempt < retries:
                time.sleep(backoff_seconds * attempt)

    raise RuntimeError(f"Failed to fetch {url} after {retries} attempts: {last_error}")


def extract_mep_reference(mep_rows: Sequence[Dict[str, Any]]) -> Optional[float]:
    """Extract reference MEP rate from Data912 /live/mep (prioritizing AL30, fallback GD30)."""
    by_ticker = {
        str(row.get("ticker", "")).upper(): row
        for row in mep_rows
        if isinstance(row, dict)
    }
    for preferred in ("AL30", "GD30"):
        row = by_ticker.get(preferred)
        if not row:
            continue
        for field in ("close", "mark"):
            val = row.get(field)
            if isinstance(val, (int, float)) and math.isfinite(val) and val > 0:
                return round(float(val), 2)
    return None


def fetch_market_data() -> Tuple[Dict[str, Dict[str, Any]], Optional[float]]:
    """Fetch Data912 arg_corp quotes (indexed by uppercase symbol) and AL30 MEP reference."""
    corp_raw = fetch_json_with_retry(DATA912_ARG_CORP_URL)
    quotes_by_symbol: Dict[str, Dict[str, Any]] = {}
    if isinstance(corp_raw, list):
        for row in corp_raw:
            if isinstance(row, dict) and row.get("symbol"):
                quotes_by_symbol[str(row["symbol"]).upper()] = row

    mep_ref: Optional[float] = None
    try:
        mep_raw = fetch_json_with_retry(DATA912_MEP_URL)
        if isinstance(mep_raw, list):
            mep_ref = extract_mep_reference(mep_raw)
    except Exception as exc:
        logger.warning("Could not fetch Data912 MEP reference (continuing without mep_ref): %s", exc)

    logger.info(
        "Fetched %d corporate bond quotes from Data912 (mep_ref=%s).",
        len(quotes_by_symbol),
        mep_ref,
    )
    return quotes_by_symbol, mep_ref


def _positive_float(value: Any) -> Optional[float]:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        fval = float(value)
        if math.isfinite(fval) and fval > 0:
            return fval
    return None


def _finite_float(value: Any) -> Optional[float]:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        fval = float(value)
        if math.isfinite(fval):
            return fval
    return None


def build_snapshot_row(
    catalog_row: Dict[str, Any],
    quotes_by_symbol: Dict[str, Dict[str, Any]],
    mep_ref: Optional[float],
    valuation_date: str,
) -> Dict[str, Any]:
    """Build a single sanitized `on_snapshots` row for an active ON."""
    ticker_d = str(catalog_row["ticker_d"]).upper()
    ticker_o = str(catalog_row.get("ticker_o") or "").upper()

    quote_d = quotes_by_symbol.get(ticker_d) or {}
    quote_o = quotes_by_symbol.get(ticker_o) if ticker_o else None
    quote_o = quote_o or {}

    price_usd = _positive_float(quote_d.get("c"))
    price_ars = _positive_float(quote_o.get("c"))

    implied_mep: Optional[float] = None
    if price_usd is not None and price_ars is not None:
        implied_mep = round(price_ars / price_usd, 2)

    volume = _finite_float(quote_d.get("v"))
    q_op_raw = _finite_float(quote_d.get("q_op"))
    q_op = int(q_op_raw) if q_op_raw is not None else None
    pct_change = _finite_float(quote_d.get("pct_change"))

    metrics = calculate_bond_metrics(
        price_usd=price_usd,
        cashflows=catalog_row.get("cashflows") or [],
        issue_date=catalog_row["issue_date"],
        valuation_date=valuation_date,
        coupon_rate=_finite_float(catalog_row.get("coupon_rate")),
        settlement_days=1,
    )

    row = {
        "date": valuation_date,
        "ticker_d": ticker_d,
        "price_usd": round(price_usd, 4) if price_usd is not None else None,
        "price_ars": round(price_ars, 2) if price_ars is not None else None,
        "implied_mep": implied_mep,
        "mep_ref": mep_ref,
        "tir": metrics["tir"],
        "parity": metrics["parity"],
        "accrued_interest": metrics["accrued_interest"],
        "residual_value": metrics["residual_value"],
        "technical_value": metrics["technical_value"],
        "modified_duration": metrics["modified_duration"],
        "volume": round(volume, 2) if volume is not None else None,
        "q_op": q_op,
        "pct_change": round(pct_change, 4) if pct_change is not None else None,
        "next_payment_date": metrics["next_payment_date"],
    }
    return sanitize_value(row)


def find_uncataloged_liquid_ons(
    quotes_by_symbol: Dict[str, Dict[str, Any]],
    catalog_tickers: Iterable[str],
    min_volume: float = 100_000.0,
    min_ops: int = 50,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    """Return top liquid USD ('D') corporate bonds from Data912 missing from catalog."""
    known = {str(tk).strip().upper() for tk in catalog_tickers if tk}
    candidates: List[Dict[str, Any]] = []

    for symbol, quote in quotes_by_symbol.items():
        sym = str(symbol).strip().upper()
        if not sym.endswith("D") or sym in known:
            continue
        price = _positive_float(quote.get("c"))
        if price is None:
            continue
        volume = _finite_float(quote.get("v")) or 0.0
        q_op_raw = _finite_float(quote.get("q_op"))
        q_op = int(q_op_raw) if q_op_raw is not None else 0
        if volume >= min_volume or q_op >= min_ops:
            candidates.append(
                {
                    "ticker_d": sym,
                    "price_usd": round(price, 2),
                    "volume": round(volume, 2),
                    "q_op": q_op,
                }
            )

    candidates.sort(key=lambda item: (item["volume"], item["q_op"]), reverse=True)
    return candidates[: max(0, int(limit))]


def run_pipeline(
    seed_only: bool = False,
    dry_run: bool = False,
    valuation_date: Optional[str] = None,
    seed_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Run the daily Fixed Income synchronization and market snapshot pipeline."""
    run_date = valuation_date or date.today().isoformat()
    seed_rows = load_catalog_seed(seed_path=seed_path)

    supabase = None if dry_run else get_supabase_client()

    if not dry_run:
        sync_catalog_seed(supabase, seed_rows)
        if seed_only:
            logger.info("--seed-only specified; skipping snapshot ingestion.")
            return []
        resp = supabase.table("on_catalog").select("*").eq("is_active", True).execute()
        active_catalog = resp.data or []
    else:
        if seed_only:
            logger.info("--dry-run --seed-only: validated %d seed rows.", len(seed_rows))
            return []
        active_catalog = [row for row in seed_rows if row.get("is_active", True)]

    quotes_by_symbol, mep_ref = fetch_market_data()

    snapshots: List[Dict[str, Any]] = []
    for catalog_row in active_catalog:
        try:
            snap = build_snapshot_row(catalog_row, quotes_by_symbol, mep_ref, run_date)
            snapshots.append(snap)
        except Exception as exc:
            logger.error("Error computing snapshot for %s: %s", catalog_row.get("ticker_d"), exc)

    if snapshots and not dry_run:
        supabase.table("on_snapshots").upsert(snapshots, on_conflict="date,ticker_d").execute()
        logger.info("Upserted %d ON snapshots for date %s.", len(snapshots), run_date)
    elif dry_run:
        logger.info("Dry-run computed %d ON snapshots for date %s.", len(snapshots), run_date)

    # Passive out-of-catalog liquidity detector (zero extra network calls)
    uncataloged = find_uncataloged_liquid_ons(
        quotes_by_symbol,
        catalog_tickers=[row.get("ticker_d", "") for row in active_catalog],
    )
    if uncataloged:
        summary = ", ".join(
            f"{item['ticker_d']} (px={item['price_usd']:.2f}, vol={item['volume']:,.0f}, ops={item['q_op']})"
            for item in uncataloged
        )
        logger.warning(
            "Detected %d liquid USD ON(s) outside on_catalog (top %d by volume): %s",
            len(uncataloged),
            len(uncataloged),
            summary,
        )

    return snapshots


def print_audit_table(
    catalog_rows: Sequence[Dict[str, Any]],
    snapshots: Sequence[Dict[str, Any]],
    valuation_date: str,
) -> Dict[str, Any]:
    """Print the formatted static + dynamic audit report for all catalog ONs."""
    return print_audit_report(catalog_rows, snapshots, valuation_date)


def main() -> None:
    parser = argparse.ArgumentParser(description="Daily Fixed Income (Argentine ONs) pipeline loader.")
    parser.add_argument("--seed-only", action="store_true", help="Only sync catalog_seed.json to on_catalog.")
    parser.add_argument("--dry-run", action="store_true", help="Fetch Data912 and compute snapshots without writing to Supabase.")
    parser.add_argument("--audit", action="store_true", help="Dry-run and print a formatted audit table of all ONs.")
    parser.add_argument("--strict", action="store_true", help="With --audit, exit with code 1 if static structural errors exist.")
    parser.add_argument("--date", dest="valuation_date", default=None, help="Override valuation date (YYYY-MM-DD).")
    args = parser.parse_args()

    effective_dry_run = args.dry_run or args.audit
    run_date = args.valuation_date or date.today().isoformat()
    snapshots = run_pipeline(
        seed_only=args.seed_only,
        dry_run=effective_dry_run,
        valuation_date=run_date,
    )
    if args.audit and snapshots:
        audit_result = print_audit_table(load_catalog_seed(), snapshots, run_date)
        if args.strict and audit_result["structural_error_count"] > 0:
            sys.exit(1)
    elif args.dry_run and snapshots:
        print(json.dumps(snapshots, indent=2))


if __name__ == "__main__":
    main()
