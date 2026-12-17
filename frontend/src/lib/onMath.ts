import type { OnCashflow } from '../components/FixedIncome/types';

const MS_PER_DAY = 24 * 60 * 60 * 1000;
const MIN_DAYS_FOR_YIELD = 3;
const XIRR_LOWER_BOUND = -0.95;
const XIRR_UPPER_BOUND = 5.0;
const XIRR_MAX_UPPER_BOUND = 50.0;

/** Parse an ISO YYYY-MM-DD date string into a UTC midnight Date. */
export function parseIsoDateUTC(isoDate: string): Date | null {
    const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(isoDate.trim());
    if (!match) return null;
    const year = Number(match[1]);
    const month = Number(match[2]) - 1;
    const day = Number(match[3]);
    const dt = new Date(Date.UTC(year, month, day));
    return Number.isNaN(dt.getTime()) ? null : dt;
}

/** Advance a UTC Date by `settlementDays` Monday-Friday business days (BYMA T+1). */
export function getSettlementDateUTC(valuationDate: string, settlementDays = 1): Date | null {
    const start = parseIsoDateUTC(valuationDate);
    if (!start) return null;

    const current = new Date(start.getTime());
    let remaining = Math.max(0, Math.floor(settlementDays));
    while (remaining > 0) {
        current.setUTCDate(current.getUTCDate() + 1);
        const dow = current.getUTCDay(); // 0=Sun, 6=Sat
        if (dow !== 0 && dow !== 6) {
            remaining -= 1;
        }
    }
    return current;
}

function npvAndDerivative(
    rate: number,
    price: number,
    datedFlows: Array<{ tYears: number; amount: number }>
): { npv: number; deriv: number } {
    const base = 1 + rate;
    if (base <= 1e-12) {
        return { npv: Number.POSITIVE_INFINITY, deriv: Number.NEGATIVE_INFINITY };
    }
    let npv = -price;
    let deriv = 0;
    for (const flow of datedFlows) {
        const discount = Math.pow(base, -flow.tYears);
        npv += flow.amount * discount;
        deriv -= (flow.tYears * flow.amount * discount) / base;
    }
    return { npv, deriv };
}

/**
 * Calculate annualized XIRR (in percentage units, e.g. 8.25 = 8.25%) for a purchase
 * at `avgPriceUsd` (per 100 original VN, dirty price) on `purchaseDate` using BYMA T+1.
 */
export function calculatePurchaseTir(
    avgPriceUsd: number,
    purchaseDate: string,
    cashflows: OnCashflow[],
    couponRatePct?: number | null,
    settlementDays = 1
): number | null {
    if (!Number.isFinite(avgPriceUsd) || avgPriceUsd <= 0 || !Array.isArray(cashflows)) {
        return null;
    }

    const t0 = getSettlementDateUTC(purchaseDate, settlementDays);
    if (!t0) return null;

    const datedFlows: Array<{ tYears: number; amount: number }> = [];
    let maxDays = 0;

    for (const cf of cashflows) {
        const cfDate = parseIsoDateUTC(cf.date);
        if (!cfDate) continue;
        const days = Math.round((cfDate.getTime() - t0.getTime()) / MS_PER_DAY);
        const amount = Number(cf.interest || 0) + Number(cf.amortization || 0);
        if (days <= 0 || !Number.isFinite(amount) || amount <= 0) continue;
        datedFlows.push({ tYears: days / 365, amount });
        if (days > maxDays) maxDays = days;
    }

    if (datedFlows.length === 0 || maxDays < MIN_DAYS_FOR_YIELD) {
        return null;
    }

    // Closed-form exact solution for single remaining cashflow
    if (datedFlows.length === 1) {
        const { tYears, amount } = datedFlows[0];
        const ratio = amount / avgPriceUsd;
        if (ratio <= 0) return null;
        const r = Math.pow(ratio, 1 / tYears) - 1;
        return Number.isFinite(r) ? Number((r * 100).toFixed(4)) : null;
    }

    const tol = 1e-9;
    const maxIter = 100;
    const guessDecimal =
        couponRatePct != null && Number.isFinite(couponRatePct) && couponRatePct > -50 && couponRatePct < 200
            ? couponRatePct / 100
            : 0.08;

    // 1. Newton-Raphson
    let rate = guessDecimal > XIRR_LOWER_BOUND && guessDecimal < XIRR_UPPER_BOUND ? guessDecimal : 0.08;
    for (let i = 0; i < maxIter; i++) {
        const { npv, deriv } = npvAndDerivative(rate, avgPriceUsd, datedFlows);
        if (!Number.isFinite(npv) || !Number.isFinite(deriv)) break;
        if (Math.abs(npv) < tol) {
            return Number((rate * 100).toFixed(4));
        }
        if (Math.abs(deriv) < 1e-14) break;
        const nextRate = rate - npv / deriv;
        if (!Number.isFinite(nextRate) || nextRate <= XIRR_LOWER_BOUND || nextRate > XIRR_MAX_UPPER_BOUND) {
            break;
        }
        if (Math.abs(nextRate - rate) < tol) {
            const check = npvAndDerivative(nextRate, avgPriceUsd, datedFlows).npv;
            if (Math.abs(check) < 1e-6) {
                return Number((nextRate * 100).toFixed(4));
            }
        }
        rate = nextRate;
    }

    // 2. Bisection fallback
    let low = XIRR_LOWER_BOUND;
    let high = XIRR_UPPER_BOUND;
    let fLow = npvAndDerivative(low, avgPriceUsd, datedFlows).npv;
    let fHigh = npvAndDerivative(high, avgPriceUsd, datedFlows).npv;

    while (fLow * fHigh > 0 && high < XIRR_MAX_UPPER_BOUND) {
        high = Math.min(high * 2, XIRR_MAX_UPPER_BOUND);
        fHigh = npvAndDerivative(high, avgPriceUsd, datedFlows).npv;
    }

    if (!Number.isFinite(fLow) || !Number.isFinite(fHigh) || fLow * fHigh > 0) {
        return null;
    }

    for (let i = 0; i < maxIter * 2; i++) {
        const mid = 0.5 * (low + high);
        const fMid = npvAndDerivative(mid, avgPriceUsd, datedFlows).npv;
        if (!Number.isFinite(fMid)) return null;
        if (Math.abs(fMid) < tol || high - low < tol) {
            return Number((mid * 100).toFixed(4));
        }
        if (fLow * fMid <= 0) {
            high = mid;
            fHigh = fMid;
        } else {
            low = mid;
            fLow = fMid;
        }
    }

    const finalRate = 0.5 * (low + high);
    return Number.isFinite(finalRate) ? Number((finalRate * 100).toFixed(4)) : null;
}
