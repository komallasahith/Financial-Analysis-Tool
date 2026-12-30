# MarketPulse

**Author:** Komalla Sahith  
**Repository:** https://github.com/komallasahith/Financial-Analysis-Tool  
**Live Demo:** https://financial-analysis-tool-two.vercel.app  
**Backend API:** https://financial-analysis-tool.onrender.com

MarketPulse is an educational market-research desk for comparing indices, commodities, crypto assets, US equities, and Indian equities. It loads adjusted Yahoo Finance prices, calculates transparent historical features, detects unusual moves, measures short-horizon cross-asset propagation, and runs illustrative shock scenarios.

**This is not investment advice.** Results are historical and illustrative. They are not predictions, recommendations, or validated live-trading signals.

## Run locally

Backend:

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
python backend\api.py
```

Frontend:

```powershell
cd frontend
npm install
$env:REACT_APP_API_BASE="http://127.0.0.1:5000/api"
npm start
```

The API uses port `5000`. Create React App uses `3000`; if that port is occupied, use `3001` and keep `ALLOWED_ORIGINS` configured for that port.

For local Create React App development, the frontend proxy sends relative `/api` requests to `http://127.0.0.1:5000`. For production, use `REACT_APP_API_BASE=/api` when a reverse proxy serves both applications from one host, or set the full backend URL before `npm run build` when frontend and backend are hosted separately. Create React App embeds `REACT_APP_*` values at build time.

Run the backend in production with Gunicorn on Linux:

```bash
gunicorn --workers 2 --threads 4 --timeout 120 --bind 0.0.0.0:$PORT backend.wsgi:app
```

Use `/api/health` as the platform liveness check. `/api/ready` is an operational readiness check and can return `503` when the cache directory is not writable.

## Main pages

- **Overview**: latest quotes, daily and weekly movement, annualized volatility, and exportable rows.
- **Asset detail**: price line, normalized performance area, monthly returns, OHLC candles, scatter, and historical statistics.
- **Cross-asset**: shock frequency, propagation matrix, comparison radar, and method notes.
- **Scenarios**: scale observed propagation relationships to a chosen shock.
- **Trade lab**: educational historical position calculation for selected US stocks.
- **How it works**: project documentation, formulas, algorithms, sources, and limitations.

## Data universe

The current tracked assets include NIFTY, S&P 500, Nasdaq, gold, silver, platinum, Brent crude, WTI crude, natural gas, Bitcoin, Ethereum, copper, Apple, Microsoft, Amazon, Tesla, Nvidia, Meta, Alphabet, Broadcom, AMD, Netflix, JPMorgan, Berkshire Hathaway, Reliance Industries, and HDFC Bank.

Yahoo Finance is the primary programmatic source. The app preserves `USD` for US instruments and `INR` for `.NS` instruments. NSE and Nasdaq pages are useful public reference sources ([NSE Reliance quote](https://www.nseindia.com/get-quotes/equity?symbol=RELIANCE), [Nasdaq Apple quote](https://www.nasdaq.com/market-activity/stocks/aapl)), but the application does not combine them with Yahoo prices or claim automated cross-source verification. Timestamp, adjustment, currency, and session differences can make displayed values differ.

## Calculations

- **Daily return**: `close[t] / close[t-1] - 1`.
- **Rolling volatility**: 30-observation sample standard deviation of returns multiplied by `sqrt(252)`.
- **Normalized price**: `close / first_close * 100`.
- **Positive-day probability**: positive observed returns divided by returns in the selected trailing window.
- **Fixed shock**: `abs(return) > threshold`.
- **Z-score shock**: `return / rolling_std`, using a 60-observation window, at least 20 observations, and a default level of 3.
- **Monthly return**: month-end close divided by the previous month-end close minus 1, calculated by one shared function for the asset page and `/api/monthly-returns`.
- **Insufficient history**: annualized volatility, 30-day trend, and investment insight return `null` when an asset has fewer than 30 daily returns; the UI shows "Not enough data".
- **Propagation**: mean target return over the target asset's next three trading days, excluding the shock row and incomplete windows. Positive and negative shocks have separate maps, and returns use each asset's own trading days without forward-filling.
- **Scenario**: uses the z-score detector by default, selects the map that matches the requested direction, and multiplies the observed impact by `abs(requested_shock) / median(abs(same-direction shocks in the source asset))`. If there are no shocks in that direction, the API returns a message.

Feature and data-quality details are documented in [METHODOLOGY.md](METHODOLOGY.md) and in the in-app How it works page at `http://localhost:3001/how-it-works`.

## API highlights

- `GET /api/health`
- `GET /api/ready`
- `GET /api/categories`
- `GET /api/summary`
- `GET /api/price-history?asset=Apple`
- `GET /api/data-quality`
- `GET /api/shocks?detection_mode=z_score`
- `GET /api/propagation`
- `POST /api/simulate`
- `GET /api/algorithms`

## Environment variables

- `ALLOWED_ORIGINS`: comma-separated browser origins.
- `FLASK_HOST`, `FLASK_PORT`, `FLASK_DEBUG`: Flask runtime settings.
- `CACHE_DIR`: cache directory, default `backend/cache`.
- `CACHE_TTL_SECONDS`: historical cache lifetime, default `86400` (24 hours).
- `LIVE_CACHE_TTL_SECONDS`: live mode cache lifetime, default `300` (5 minutes).
- `REACT_APP_API_BASE`: frontend API base URL.
- `RATELIMIT_STORAGE_URI`: rate-limit store, default `memory://`; use shared Redis in multi-worker production.

## Engineering notes

The backend fetches up to 10 years of history, including today. Live mode caches for about 5 minutes; historical mode caches for up to 24 hours. Empty or partial downloads are never cached, and the last good cache is used as a fallback. If Yahoo Finance is unreachable and no cache is valid, the loader falls back to the OHLC snapshots in `backend/data/snapshots/` and the UI shows a "data as of <date>" notice. The backend cache uses versioned hashed Parquet/JSON files rather than pickle. If PyArrow is unavailable, DataFrame cache writes are skipped and the request continues with fresh data. Market calendars are asynchronous; the loader forward-fills prices for at most three rows, never forward-fills returns or volatility, and drops only rows where all assets are missing. The API applies a global 120 requests-per-minute limit, with stricter limits on quote verification and simulation. The repository does not currently serve a predictive ML model or claim walk-forward ML validation, quote verification, or predictive performance.

## Validation

```powershell
python -m py_compile backend\api.py backend\features.py backend\shock_detector.py backend\propagation_model.py backend\simulator.py
python -m pytest backend\tests -q
cd frontend
npm run build
```
