export type ModuleType = 'equities' | 'fixed_income';

export interface OnCashflow {
    date: string; // ISO YYYY-MM-DD
    interest: number; // per 100 original VN
    amortization: number; // per 100 original VN
}

export interface OnCatalogItem {
    ticker_d: string;
    ticker_o: string | null;
    issuer: string;
    sector: string | null;
    law: 'NY' | 'ARG';
    issue_date: string;
    maturity_date: string;
    coupon_rate: number; // percentage (e.g., 8.25)
    coupon_frequency: string;
    min_denomination: number | null;
    cashflows: OnCashflow[];
    is_active: boolean;
    updated_at?: string;
}

export interface OnSnapshot {
    date: string;
    ticker_d: string;
    price_usd: number | null;
    price_ars: number | null;
    implied_mep: number | null;
    mep_ref: number | null;
    tir: number | null; // percentage
    parity: number | null; // percentage
    accrued_interest: number | null;
    residual_value: number | null;
    technical_value: number | null;
    modified_duration: number | null;
    volume: number | null;
    q_op: number | null;
    pct_change: number | null; // percentage
    next_payment_date: string | null;
}

export interface OnRadarRow {
    ticker_d: string;
    ticker_o: string | null;
    issuer: string;
    sector: string | null;
    law: 'NY' | 'ARG';
    issue_date: string | null;
    maturity_date: string;
    coupon_rate: number;
    coupon_frequency: string;
    amortization_type: 'BULLET' | 'AMORTIZING';
    cashflows: OnCashflow[];
    snapshot_date: string | null;
    price_usd: number | null;
    price_ars: number | null;
    implied_mep: number | null;
    mep_ref: number | null;
    tir: number | null;
    parity: number | null;
    accrued_interest: number | null;
    residual_value: number | null;
    technical_value: number | null;
    modified_duration: number | null;
    volume: number | null;
    q_op: number | null;
    pct_change: number | null;
    next_payment_date: string | null;
}

export interface OnPosition {
    id: number;
    ticker_d: string;
    nominals: number;
    avg_price_usd: number; // per 100 original VN
    purchase_date: string;
    purchase_tir: number | null; // percentage
    broker: string | null;
    status: 'OPEN' | 'CLOSED';
    exit_date: string | null;
    exit_price_usd: number | null;
    notes: string | null;
    created_at?: string;
    updated_at?: string;
}

export interface OnRadarFilterSummary {
    avgTir: number | null;
    filteredCount: number;
    totalCount: number;
    isFiltered: boolean;
}

export interface FixedIncomeHeaderStats {
    mepRef: number | null;
    avgTir: number | null;
    portfolioUsd: number | null;
    openPositionsCount: number;
    latestDate: string | null;
    isAuthenticated: boolean;
    isLoading: boolean;
    isFiltered?: boolean;
    filteredCount?: number;
    totalCount?: number;
}
