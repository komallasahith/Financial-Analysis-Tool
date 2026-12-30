# MarketPulse Methodology

## Scope

MarketPulse is an educational and research application. It is not investment advice, a portfolio manager, or a live trading system. Historical relationships can break, prices can be delayed, and the outputs have not been validated for live trading.

## Data

The application uses Yahoo Finance through `yfinance` as its primary price-data source. The current universe includes indices, commodities, crypto assets, US equities, and Indian equities listed with `.NS` symbols. The dashboard preserves the quote currency for Indian National Stock Exchange instruments (`INR`) and US instruments (`USD`).

NSE and Nasdaq public quote pages were checked as reference sources during documentation. They are not silently combined with Yahoo data and the application does not claim a quote is cross-source verified. Exchange pages can differ because of timestamp, adjustment, currency, and trading-session conventions.

The loader fetches up to 10 years of history and includes today. Live mode uses a 5-minute cache (`LIVE_CACHE_TTL_SECONDS`, default 300). Historical mode uses a 24-hour cache (`CACHE_TTL_SECONDS`, default 86400). Empty or partial downloads are rejected and never cached; the last good cache is used as a fallback. If Yahoo Finance is unreachable and no cache is valid, the loader falls back to the OHLC snapshots in `backend/data/snapshots/`, and the API reports `data_as_of` and `from_snapshot` so the UI can show a "data as of" notice.

Prices are adjusted by Yahoo Finance before feature calculations. Equity and crypto calendars are asynchronous, so prices are forward-filled for at most three rows and rows are removed only when every asset is missing. Returns, volatility, and normalized series are never forward-filled. The data-quality endpoint exposes effective dates, row count, and missing percentages.

## Feature calculations

For close price $P_t$:

- Daily return: $r_t = P_t / P_{t-1} - 1$.
- Rolling volatility: sample standard deviation of the last 30 daily returns, annualized as $\sigma_{annual} = \operatorname{std}(r)\sqrt{252}$.
- Normalized price: $N_t = 100P_t/P_0$.
- Positive-day probability: positive returns divided by observed returns in the selected trailing window.
- Trend: sum of the latest 30 daily returns.
- Monthly return: month-end close divided by the previous month-end close minus 1. The asset page and `/api/monthly-returns` share one function.
- Insufficient history: an asset with fewer than 30 daily returns reports `null` for annualized volatility, trend, and investment insight instead of an estimated value. The UI shows "Not enough data".

## Shock detection

`fixed_pct` flags an asset when $|r_t|$ exceeds the user threshold. `z_score` divides the daily return by its rolling 60-observation standard deviation, requiring at least 20 observations, and flags values whose absolute z-score exceeds 3 by default. Fixed percentage detection remains available for comparison and compatibility.

## Propagation

Returns and rolling volatility are calculated per asset on its own trading days. Return, volatility, and normalized series are not forward-filled, so weekend crypto rows do not create fake 0% returns for assets that did not trade.

For each shock on date $T$, the same-day row is excluded. The model examines the target asset's next three trading days and calculates the mean target return. A shock near the end of the dataset is excluded unless the target has a complete three-day trading window. Missing target columns or all-missing target windows are skipped. Positive and negative shocks are summarized separately, so up and down shocks are never averaged together. The current propagation map uses NIFTY, Gold, Silver, and BrentOil as its core assets.

## Scenarios

The simulator uses the same z-score shock detection as the cross-asset view by default. A requested positive shock uses the positive-shock propagation map, and a requested negative shock uses the negative-shock propagation map. The observed impact is multiplied by the requested shock magnitude divided by the median absolute shock size of the source asset in that same direction. A direction with no detected shocks returns a clear message instead of an empty result. This is a transparent sensitivity exercise, not a predictive model.

## Validation and limitations

The current project does not yet provide walk-forward backtesting, supervised ML propagation, regime detection, or independent quote verification. Those features must be added with out-of-sample metrics before being described as predictive. Yahoo Finance availability, exchange holidays, adjusted-price conventions, currency differences, and short samples all affect results.
