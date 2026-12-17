"""Pure-Python bond valuation engine for Argentine Corporate Bonds (ONs).

Conventions:
- Prices and cashflows are expressed per 100 original VN (BYMA dirty-price convention).
- Default settlement is T+1 (next Monday-Friday business day).
- Yields (`tir`, `purchase_tir`) and `parity` are returned in percentage units
  (e.g., 8.5 represents 8.5%).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union


DateLike = Union[str, date]

MIN_DAYS_FOR_YIELD = 3
XIRR_LOWER_BOUND = -0.95
XIRR_UPPER_BOUND = 5.0
XIRR_MAX_UPPER_BOUND = 50.0


@dataclass(frozen=True)
class Cashflow:
    """Single scheduled payment per 100 original VN."""

    pay_date: date
    interest: float
    amortization: float

    @property
    def total(self) -> float:
        return self.interest + self.amortization


def parse_date(value: DateLike) -> date:
    """Parse an ISO YYYY-MM-DD string or pass through a date object."""
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def get_settlement_date(
    valuation_date: Optional[DateLike] = None,
    settlement_days: int = 1,
) -> date:
    """Advance valuation_date by `settlement_days` Mon-Fri business days (BYMA T+1)."""
    current = date.today() if valuation_date is None else parse_date(valuation_date)
    remaining = max(0, int(settlement_days))
    while remaining > 0:
        current += timedelta(days=1)
        if current.weekday() < 5:  # 0=Mon .. 4=Fri
            remaining -= 1
    return current


def _parse_cashflows(raw_cashflows: Sequence[Dict[str, Any]]) -> List[Cashflow]:
    parsed: List[Cashflow] = []
    for item in raw_cashflows:
        pay_date = parse_date(item["date"])
        interest = float(item.get("interest", 0.0) or 0.0)
        amortization = float(item.get("amortization", 0.0) or 0.0)
        parsed.append(Cashflow(pay_date=pay_date, interest=interest, amortization=amortization))
    parsed.sort(key=lambda cf: cf.pay_date)
    return parsed


def _npv_and_derivative(
    rate: float,
    price: float,
    dated_flows: Sequence[Tuple[float, float]],
) -> Tuple[float, float]:
    """Compute f(r) = -price + sum(cf / (1+r)^t) and df/dr."""
    base = 1.0 + rate
    if base <= 1e-12:
        return float("inf"), float("-inf")
    npv = -price
    deriv = 0.0
    for t_years, amount in dated_flows:
        discount = base ** (-t_years)
        npv += amount * discount
        deriv -= t_years * amount * discount / base
    return npv, deriv


def calculate_xirr(
    price: float,
    settlement_date: date,
    future_cashflows: Sequence[Tuple[date, float]],
    initial_guess: float = 0.08,
    tol: float = 1e-9,
    max_iter: int = 100,
) -> Optional[float]:
    """Solve annualized XIRR (decimal) using Newton-Raphson with bisection fallback.

    Returns None if price <= 0, no positive future cashflows exist, final maturity
    is fewer than MIN_DAYS_FOR_YIELD days away, or no finite root exists.
    """
    if price is None or not math.isfinite(price) or price <= 0:
        return None

    dated_flows: List[Tuple[float, float]] = []
    max_days = 0
    for pay_date, amount in future_cashflows:
        days = (pay_date - settlement_date).days
        if days <= 0 or amount <= 0:
            continue
        dated_flows.append((days / 365.0, float(amount)))
        if days > max_days:
            max_days = days

    if not dated_flows or max_days < MIN_DAYS_FOR_YIELD:
        return None

    # Closed-form exact solution for single remaining cashflow
    if len(dated_flows) == 1:
        t_years, amount = dated_flows[0]
        ratio = amount / price
        if ratio <= 0:
            return None
        rate = (ratio ** (1.0 / t_years)) - 1.0
        return rate if math.isfinite(rate) else None

    # 1. Newton-Raphson
    rate = initial_guess if (XIRR_LOWER_BOUND < initial_guess < XIRR_UPPER_BOUND) else 0.08
    for _ in range(max_iter):
        f_val, f_deriv = _npv_and_derivative(rate, price, dated_flows)
        if not math.isfinite(f_val) or not math.isfinite(f_deriv):
            break
        if abs(f_val) < tol:
            return rate
        if abs(f_deriv) < 1e-14:
            break
        next_rate = rate - (f_val / f_deriv)
        if not math.isfinite(next_rate) or next_rate <= XIRR_LOWER_BOUND or next_rate > XIRR_MAX_UPPER_BOUND:
            break
        if abs(next_rate - rate) < tol:
            f_check, _ = _npv_and_derivative(next_rate, price, dated_flows)
            if abs(f_check) < 1e-6:
                return next_rate
        rate = next_rate

    # 2. Bisection fallback on [XIRR_LOWER_BOUND, upper]
    low = XIRR_LOWER_BOUND
    high = XIRR_UPPER_BOUND
    f_low, _ = _npv_and_derivative(low, price, dated_flows)
    f_high, _ = _npv_and_derivative(high, price, dated_flows)

    while f_low * f_high > 0 and high < XIRR_MAX_UPPER_BOUND:
        high = min(high * 2.0, XIRR_MAX_UPPER_BOUND)
        f_high, _ = _npv_and_derivative(high, price, dated_flows)

    if not (math.isfinite(f_low) and math.isfinite(f_high)) or f_low * f_high > 0:
        return None

    for _ in range(max_iter * 2):
        mid = 0.5 * (low + high)
        f_mid, _ = _npv_and_derivative(mid, price, dated_flows)
        if not math.isfinite(f_mid):
            return None
        if abs(f_mid) < tol or (high - low) < tol:
            return mid
        if f_low * f_mid <= 0:
            high = mid
            f_high = f_mid
        else:
            low = mid
            f_low = f_mid

    return 0.5 * (low + high)


def calculate_bond_metrics(
    price_usd: Optional[float],
    cashflows: Sequence[Dict[str, Any]],
    issue_date: DateLike,
    valuation_date: Optional[DateLike] = None,
    coupon_rate: Optional[float] = None,
    settlement_days: int = 1,
) -> Dict[str, Any]:
    """Compute BYMA fixed-income metrics for an Argentine ON.

    Returns a dict with:
      - settlement_date (str, ISO YYYY-MM-DD)
      - residual_value (float)
      - accrued_interest (float)
      - technical_value (float)
      - parity (Optional[float], percentage)
      - tir (Optional[float], annualized percentage)
      - modified_duration (Optional[float], years)
      - next_payment_date (Optional[str], ISO YYYY-MM-DD)
    """
    t0 = get_settlement_date(valuation_date, settlement_days=settlement_days)
    parsed_issue = parse_date(issue_date)
    parsed_cfs = _parse_cashflows(cashflows)

    future = [cf for cf in parsed_cfs if cf.pay_date > t0]
    if not future:
        return {
            "settlement_date": t0.isoformat(),
            "residual_value": 0.0,
            "accrued_interest": 0.0,
            "technical_value": 0.0,
            "parity": None,
            "tir": None,
            "modified_duration": None,
            "next_payment_date": None,
        }

    residual_value = sum(cf.amortization for cf in future)
    next_payment_date = future[0].pay_date.isoformat()

    # Proportional accrued interest against next scheduled interest coupon
    next_coupon = next((cf for cf in future if cf.interest > 0), None)
    if next_coupon is None:
        accrued_interest = 0.0
    else:
        past_dates = [cf.pay_date for cf in parsed_cfs if cf.pay_date <= t0]
        prev_date = max(past_dates) if past_dates else parsed_issue
        if t0 <= prev_date:
            accrued_interest = 0.0
        else:
            period_days = (next_coupon.pay_date - prev_date).days
            elapsed_days = (t0 - prev_date).days
            accrued_interest = (
                next_coupon.interest * (elapsed_days / period_days)
                if period_days > 0
                else 0.0
            )

    technical_value = residual_value + accrued_interest

    parity: Optional[float] = None
    tir: Optional[float] = None
    modified_duration: Optional[float] = None

    has_valid_price = (
        price_usd is not None
        and isinstance(price_usd, (int, float))
        and math.isfinite(price_usd)
        and price_usd > 0
    )

    if has_valid_price:
        price_val = float(price_usd)
        if technical_value > 0:
            parity = round((price_val / technical_value) * 100.0, 4)

        guess = (
            float(coupon_rate) / 100.0
            if (coupon_rate is not None and math.isfinite(coupon_rate) and -50.0 < coupon_rate < 200.0)
            else 0.08
        )
        r = calculate_xirr(
            price=price_val,
            settlement_date=t0,
            future_cashflows=[(cf.pay_date, cf.total) for cf in future],
            initial_guess=guess,
        )
        if r is not None and math.isfinite(r) and (1.0 + r) > 1e-6:
            tir = round(r * 100.0, 4)
            weighted_pv = 0.0
            for cf in future:
                t_years = (cf.pay_date - t0).days / 365.0
                weighted_pv += t_years * cf.total / ((1.0 + r) ** t_years)
            macaulay = weighted_pv / price_val
            mod_dur = macaulay / (1.0 + r)
            if math.isfinite(mod_dur):
                modified_duration = round(mod_dur, 4)

    return {
        "settlement_date": t0.isoformat(),
        "residual_value": round(residual_value, 4),
        "accrued_interest": round(accrued_interest, 4),
        "technical_value": round(technical_value, 4),
        "parity": parity,
        "tir": tir,
        "modified_duration": modified_duration,
        "next_payment_date": next_payment_date,
    }


def calculate_purchase_tir(
    avg_price_usd: float,
    purchase_date: DateLike,
    cashflows: Sequence[Dict[str, Any]],
    issue_date: DateLike,
    coupon_rate: Optional[float] = None,
    settlement_days: int = 1,
) -> Optional[float]:
    """Compute historical purchase TIR (%) for an operator position."""
    metrics = calculate_bond_metrics(
        price_usd=avg_price_usd,
        cashflows=cashflows,
        issue_date=issue_date,
        valuation_date=purchase_date,
        coupon_rate=coupon_rate,
        settlement_days=settlement_days,
    )
    return metrics["tir"]
