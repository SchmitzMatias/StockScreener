# fixed-income-math Specification

## Purpose

Computes daily and historical fixed-income valuation metrics (residual value, accrued interest, technical value, parity, yield to maturity / XIRR, modified duration, and next payment date) for Argentine Corporate Bonds (ONs) quoted under BYMA's dirty-price-per-100-original-VN convention.

## Requirements

### Requirement: BYMA T+1 Settlement Date Resolution
The system SHALL compute bond valuation metrics using a T+1 settlement date (the next Monday–Friday business day after the valuation date) as the reference cashflow cutoff date.

#### Scenario: Weekday valuation date (Monday to Thursday)
- **WHEN** a bond is valued on a Monday through Thursday
- **THEN** the settlement date is the immediately following calendar day

#### Scenario: Friday valuation date
- **WHEN** a bond is valued on a Friday
- **THEN** the settlement date advances to the following Monday

#### Scenario: Cashflow cutoff on settlement date (ex-coupon behavior)
- **WHEN** a scheduled cashflow date is less than or equal to the T+1 settlement date
- **THEN** that cashflow is excluded from future cashflows, residual value, and yield calculations

### Requirement: Residual Value, Accrued Interest, Technical Value, and Parity
The system SHALL calculate Residual Value (VR), Accrued Interest (AI), Technical Value (VT), and Parity (%) per 100 original VN from the bond's scheduled cashflows, issue date, and USD dirty price.

#### Scenario: Bullet bond before first coupon
- **WHEN** a bullet bond (`VR = 100`) is valued between its `issue_date` and its first scheduled coupon date
- **THEN** accrued interest is computed proportionally as `next_interest * (settlement_date - issue_date) / (next_coupon_date - issue_date)`, `technical_value = 100 + accrued_interest`, and `parity = (price_usd / technical_value) * 100`

#### Scenario: Partially amortized bond
- **WHEN** a bond has already paid one or more prior amortization installments so that remaining scheduled amortizations sum to `50` per 100 original VN
- **THEN** `residual_value` equals `50`, `technical_value` equals `50 + accrued_interest`, and `parity` reflects the ratio of the dirty USD price to that reduced `technical_value` expressed as a percentage

#### Scenario: Valuation on a coupon payment date
- **WHEN** the settlement date equals a scheduled coupon payment date
- **THEN** accrued interest is `0.0` and `technical_value` equals `residual_value`

### Requirement: Yield to Maturity (XIRR) and Modified Duration
The system SHALL calculate Yield to Maturity (`tir`) as an annualized percentage (e.g., `8.5` for 8.5% annual yield) and `modified_duration` in years from the USD dirty price and future cashflows using exact calendar day counts (`days / 365`).

#### Scenario: Standard positive-yield bond
- **WHEN** a bond trades below the sum of its remaining future cashflows with a valid positive `price_usd`
- **THEN** the system solves for the annualized XIRR `r` such that the discounted sum of future cashflows equals `price_usd`, returns `tir = r * 100`, and computes `modified_duration = macaulay_duration / (1 + r)`

#### Scenario: Negative-yield bond
- **WHEN** a bond's dirty `price_usd` exceeds the sum of all remaining future cashflows
- **THEN** the solver still converges to a negative annualized yield (`tir < 0`) rather than clamping to zero or failing

#### Scenario: Historical purchase TIR calculation
- **WHEN** an operator position provides a historical `purchase_date` and `avg_price_usd`
- **THEN** the system computes `purchase_tir` (in percentage) using the exact same cashflow schedule evaluated as of that purchase settlement date

### Requirement: Edge-Case Resilience and Next Payment Identification
The system SHALL safely handle missing prices, matured bonds, and near-maturity bonds without raising unhandled exceptions or emitting non-finite numbers.

#### Scenario: Missing or non-positive market price
- **WHEN** `price_usd` is `null` or `<= 0`
- **THEN** `tir`, `parity`, and `modified_duration` are returned as `null`, while schedule-derived fields (`residual_value`, `accrued_interest`, `technical_value`, `next_payment_date`) are still computed when future cashflows exist

#### Scenario: Matured bond with no future cashflows
- **WHEN** all scheduled cashflow dates are on or before the settlement date
- **THEN** `residual_value` is `0.0`, `next_payment_date` is `null`, and `tir`, `parity`, and `modified_duration` are `null`

#### Scenario: Bond within 3 calendar days of final maturity
- **WHEN** the final remaining cashflow is fewer than 3 calendar days after the settlement date
- **THEN** `tir` and `modified_duration` are returned as `null` to prevent extreme annualized distortion while `parity` and `next_payment_date` remain populated
