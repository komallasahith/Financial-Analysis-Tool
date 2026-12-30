import ast
import json
import logging
import os
import time
from datetime import date, datetime, timedelta

import pandas as pd
import yfinance as yf

from yf_session import get_session
from retry import fetch_with_retry

logger = logging.getLogger(__name__)

CACHE_DIR = os.getenv('CACHE_DIR', os.path.join(os.path.dirname(__file__), 'cache'))
SNAPSHOTS_DIR = os.path.join(os.path.dirname(__file__), 'data', 'snapshots')
os.makedirs(CACHE_DIR, exist_ok=True)
os.makedirs(SNAPSHOTS_DIR, exist_ok=True)

DEFAULT_TICKERS = {
    'NIFTY':       '^NSEI',
    'SP500':       '^GSPC',
    'Nasdaq':      '^IXIC',
    'Gold':        'GC=F',
    'Silver':      'SI=F',
    'Platinum':    'PL=F',
    'BrentOil':    'BZ=F',
    'WTICrude':    'CL=F',
    'NaturalGas':  'NG=F',
    'Bitcoin':     'BTC-USD',
    'Ethereum':    'ETH-USD',
    'Copper':      'HG=F',
    'Apple':       'AAPL',
    'Microsoft':   'MSFT',
    'Amazon':      'AMZN',
    'Tesla':       'TSLA',
    'Nvidia':      'NVDA',
    'Meta':        'META',
    'Alphabet':    'GOOGL',
    'Broadcom':    'AVGO',
    'AMD':         'AMD',
    'Netflix':     'NFLX',
    'JPMorgan':    'JPM',
    'Berkshire':   'BRK-B',
    'Reliance':    'RELIANCE.NS',
    'HDFCBank':    'HDFCBANK.NS',
}

HISTORICAL_TTL_SECONDS = int(os.getenv('CACHE_TTL_SECONDS', '86400'))
LIVE_TTL_SECONDS = int(os.getenv('LIVE_CACHE_TTL_SECONDS', '300'))
FETCH_COOLDOWN_SECONDS = int(os.getenv('PRICE_FETCH_COOLDOWN_SECONDS', '300'))
MASTER_CACHE_KEY = "prices_master_10y"

_DATA_INFO = {'source': None, 'as_of': None, 'from_snapshot': False, 'from_fallback': False}
_fetch_failed_until = 0.0


def get_last_data_info():
    """Return metadata for the most recent price-data load in this process."""
    return dict(_DATA_INFO)


def _oldest_last_date(df):
    try:
        if df is None or len(df.index) == 0:
            return None
        if isinstance(df.columns, pd.MultiIndex) and 'Close' in set(df.columns.get_level_values(0)):
            closes = df['Close']
            last_dates = []
            for col in closes.columns:
                series = closes[col].dropna()
                if not series.empty:
                    last_dates.append(series.index.max())
            if last_dates:
                return str(min(last_dates))[:10]
        return str(df.index.max())[:10]
    except Exception:
        return None


def _set_data_info(df, source, fallback=False):
    as_of = _oldest_last_date(df)
    _DATA_INFO.update({
        'source': source,
        'as_of': as_of,
        'from_snapshot': source == 'snapshot',
        'from_fallback': bool(fallback or source in ('snapshot', 'stale', 'partial')),
    })


def load_from_cache(key: str, max_age_seconds: int = HISTORICAL_TTL_SECONDS):
    candidates = [
        os.path.join(CACHE_DIR, f"{key}.parquet"),
        os.path.join(CACHE_DIR, f"{key}.json")
    ]
    for path in candidates:
        if not os.path.exists(path):
            continue
        if max_age_seconds is not None:
            age = (datetime.now() - datetime.fromtimestamp(os.path.getmtime(path))).total_seconds()
            if age > max_age_seconds:
                continue
        try:
            if path.endswith('.parquet'):
                return pd.read_parquet(path)
            with open(path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            continue
    return None


def get_cache_path(key: str, extension: str = 'parquet'):
    return os.path.join(CACHE_DIR, f"{key}.{extension}")


def save_to_cache(key: str, data):
    try:
        if isinstance(data, pd.DataFrame):
            path = get_cache_path(key, 'parquet')
            temp_path = path + '.tmp'
            data.to_parquet(temp_path, index=True)
            os.replace(temp_path, path)
        else:
            path = get_cache_path(key, 'json')
            temp_path = path + '.tmp'
            with open(temp_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, default=str)
            os.replace(temp_path, path)
        logger.info("Cache saved: %s", key)
    except Exception as e:
        logger.warning(f"Error saving to cache for {key}: {e}")


def load_with_stale_fallback(key: str, fetch_fn, ttl_seconds: int = HISTORICAL_TTL_SECONDS, validator=None):
    def _usable(value):
        if value is None:
            return False
        if hasattr(value, "empty") and value.empty:
            return False
        if validator is not None and not validator(value):
            return False
        return True

    # Try fresh cache first
    cached = load_from_cache(key, max_age_seconds=ttl_seconds)
    if _usable(cached):
        return cached

    # Try fetch
    try:
        fresh = fetch_fn()
        if _usable(fresh):
            save_to_cache(key, fresh)
            return fresh
        raise ValueError("Fetch returned empty or partial data")
    except Exception as e:
        logger.warning(f"Fetch failed for {key}: {e}")
        # Fall back to stale cache if it exists, ignoring TTL
        stale = load_from_cache(key, max_age_seconds=None)
        if _usable(stale):
            logger.info(f"Serving stale cache for {key}")
            return stale
        raise


# ── Snapshot fallback helpers ────────────────────────────────────────────────

def _normalize_snapshot_columns(df):
    if df is None:
        return None
    if isinstance(df.columns, pd.MultiIndex):
        df = df.copy()
        df.columns = [str(col[0]) for col in df.columns]
        return df
    new_columns = []
    for col in df.columns:
        if isinstance(col, tuple):
            new_columns.append(str(col[0]))
        elif isinstance(col, str) and col.startswith("('"):
            try:
                parsed = ast.literal_eval(col)
                new_columns.append(str(parsed[0]) if isinstance(parsed, tuple) else col)
            except Exception:
                new_columns.append(col)
        else:
            new_columns.append(col)
    df = df.copy()
    df.columns = new_columns
    return df


def _read_snapshot_file(path):
    try:
        df = pd.read_parquet(path)
    except Exception as e:
        logger.warning(f"Error loading snapshot from {path}: {e}")
        return None
    if df is None or df.empty:
        return None
    df = _normalize_snapshot_columns(df)
    if not isinstance(df.index, pd.DatetimeIndex):
        if 'Date' in df.columns:
            df = df.set_index('Date')
        df.index = pd.to_datetime(df.index)
    if getattr(df.index, 'tz', None) is not None:
        df.index = df.index.tz_localize(None)
    df = df[~df.index.duplicated(keep='last')].sort_index()
    return df


def _snapshot_candidates(name_or_symbol: str):
    keys = [name_or_symbol]
    if isinstance(name_or_symbol, str):
        keys.append(name_or_symbol.lower())
    candidates = []
    for key in keys:
        safe = key.lower().replace('^', '').replace('=', '_').replace('-', '_')
        candidates.extend([
            os.path.join(SNAPSHOTS_DIR, f"{key}.parquet"),
            os.path.join(SNAPSHOTS_DIR, f"{key.lower()}.parquet"),
            os.path.join(SNAPSHOTS_DIR, f"{safe}.parquet"),
        ])
    seen = set()
    unique = []
    for path in candidates:
        if path not in seen:
            seen.add(path)
            unique.append(path)
    return unique


def _load_core_snapshot():
    path = os.path.join(SNAPSHOTS_DIR, "core_closes_snapshot.parquet")
    if not os.path.exists(path):
        return None
    return _read_snapshot_file(path)


def _load_snapshot_ohlc(name: str, symbol: str = None):
    keys = [name]
    if symbol:
        keys.extend([symbol, symbol.lower()])
    for key in keys:
        for path in _snapshot_candidates(key):
            if os.path.exists(path):
                df = _read_snapshot_file(path)
                if df is not None and not df.empty:
                    keep = [c for c in ['Open', 'High', 'Low', 'Close', 'Volume'] if c in df.columns]
                    if 'Close' in keep:
                        return df[keep]
    return None


def _load_snapshot_master(tickers=None):
    """Build an OHLC master frame from per-asset snapshot files."""
    if tickers is None:
        tickers = DEFAULT_TICKERS

    pieces = {}
    core = None
    fields = ['Open', 'High', 'Low', 'Close', 'Volume']

    for name, symbol in tickers.items():
        ohlc = _load_snapshot_ohlc(name, symbol)
        if ohlc is not None:
            for field in fields:
                if field in ohlc.columns:
                    pieces[(field, symbol)] = ohlc[field]
            continue
        # Last resort for a missing per-asset file: wide close snapshot.
        if core is None:
            core = _load_core_snapshot()
        if core is not None and name in core.columns:
            pieces[('Close', symbol)] = core[name]

    if not pieces:
        return None

    df = pd.DataFrame(pieces)
    if not isinstance(df.columns, pd.MultiIndex):
        df.columns = pd.MultiIndex.from_tuples(list(df.columns))
    df = df.sort_index()
    _report_timezone_naive(df)
    return df


def _report_timezone_naive(df):
    if isinstance(df.index, pd.DatetimeIndex) and getattr(df.index, 'tz', None) is not None:
        df.index = df.index.tz_localize(None)
    return df


def _load_snapshot(name_or_symbol: str = "core_closes"):
    """Load a snapshot file by asset name or ticker symbol."""
    if name_or_symbol in ("core_closes", "core_closes_snapshot"):
        return _load_core_snapshot()
    symbol = DEFAULT_TICKERS.get(name_or_symbol, name_or_symbol)
    return _load_snapshot_ohlc(name_or_symbol, symbol)


def _normalize_dataframe(df, tickers):
    if isinstance(df.columns, pd.MultiIndex):
        price_level = None
        for level in (0, 1):
            if 'Close' in set(df.columns.get_level_values(level)):
                price_level = level
                break
        if price_level == 0:
            df = df['Close'].copy()
        elif price_level == 1:
            df = df.xs('Close', level=1, axis=1).copy()
        else:
            return pd.DataFrame()
    if isinstance(df.columns, pd.Index):
        df.columns = list(df.columns)
    symbol_to_name = {symbol: name for name, symbol in tickers.items()}
    df = df.rename(columns=symbol_to_name)
    df.index.name = 'Date'
    return df


# ── Master data fetch / cache ────────────────────────────────────────────────

def _master_bounds(today=None):
    today_date = today or date.today()
    try:
        start_date = today_date.replace(year=today_date.year - 10)
    except ValueError:
        start_date = today_date.replace(year=today_date.year - 10, day=28)
    # Yahoo's end date is exclusive; add one day so today is included.
    end_exclusive = today_date + timedelta(days=1)
    return start_date.isoformat(), end_exclusive.isoformat()


def _ensure_price_first(df):
    if df is None or not isinstance(df.columns, pd.MultiIndex):
        return df
    level0 = set(df.columns.get_level_values(0))
    level1 = set(df.columns.get_level_values(1))
    if 'Close' not in level0 and 'Close' in level1:
        df = df.copy()
        df.columns = df.columns.swaplevel(0, 1)
    return df


def _is_valid_master(df, tickers):
    if df is None or df.empty:
        return False
    if not isinstance(df.columns, pd.MultiIndex):
        return False
    try:
        level0 = set(df.columns.get_level_values(0))
        level1 = set(df.columns.get_level_values(1))
    except Exception:
        return False
    if 'Close' not in level0:
        return False
    close_cols = set(df['Close'].columns)
    for symbol in tickers.values():
        if symbol not in level1 or symbol not in close_cols:
            return False
        if df['Close'][symbol].dropna().empty:
            return False
    return True


def _valid_close_symbols(df, tickers):
    if df is None or df.empty or not isinstance(df.columns, pd.MultiIndex):
        return set()
    df = _ensure_price_first(df)
    try:
        if 'Close' not in set(df.columns.get_level_values(0)):
            return set()
        close = df['Close']
    except Exception:
        return set()
    valid = set()
    for symbol in tickers.values():
        if symbol in close.columns and not close[symbol].dropna().empty:
            valid.add(symbol)
    return valid


def _fetch_master(tickers):
    symbols = list(tickers.values())
    start, end = _master_bounds()
    logger.info(f"Master cache miss — downloading {len(symbols)} tickers ({start} to {end})")
    try:
        session = get_session()
        df = fetch_with_retry(
            yf.download,
            symbols,
            start=start,
            end=end,
            progress=False,
            auto_adjust=True,
            session=session,
        )
    except Exception as e:
        logger.warning(f"Yahoo master download failed: {e}")
        return None
    df = _ensure_price_first(df)
    valid = _valid_close_symbols(df, tickers)
    if not valid:
        logger.warning("Yahoo master download was empty; not caching it")
        return None
    if len(valid) < len(set(tickers.values())):
        logger.warning(
            "Yahoo master download was partial (%d/%d symbols); will fill missing symbols from cache",
            len(valid), len(set(tickers.values())),
        )
    return df


def _merge_masters(primary, secondary, tickers):
    """Fill only missing symbols in primary from secondary; keep primary values."""
    if primary is None or primary.empty:
        return secondary
    if secondary is None or secondary.empty:
        return primary
    primary = _ensure_price_first(primary)
    secondary = _ensure_price_first(secondary)
    valid = _valid_close_symbols(primary, tickers)
    missing = [sym for sym in tickers.values() if sym not in valid]
    if not missing:
        return primary
    index = primary.index.union(secondary.index).sort_values()
    drop_cols = []
    if isinstance(primary.columns, pd.MultiIndex):
        drop_cols = [c for c in primary.columns if len(c) > 1 and c[1] in missing]
    keep_cols = [c for c in primary.columns if c not in drop_cols]
    parts = [primary[keep_cols].reindex(index=index)]
    fields = ['Open', 'High', 'Low', 'Close', 'Volume']
    for sym in missing:
        cols = [(field, sym) for field in fields if (field, sym) in secondary.columns]
        if cols:
            parts.append(secondary[cols].reindex(index=index))
    if len(parts) == 1:
        return primary
    merged = pd.concat(parts, axis=1).sort_index()
    _report_timezone_naive(merged)
    return merged


def get_price_data(start_date=None, end_date=None, mode="historical", tickers=None):
    """
    Fetch a wide dataset once and cache it, then slice per request.
    Live mode uses a short cache; partial/empty downloads are never cached.
    """
    global _fetch_failed_until
    if tickers is None:
        tickers = DEFAULT_TICKERS

    ttl = LIVE_TTL_SECONDS if mode == 'live' else HISTORICAL_TTL_SECONDS
    master = load_from_cache(MASTER_CACHE_KEY, max_age_seconds=ttl)
    if _is_valid_master(master, tickers):
        _set_data_info(master, 'cache')
    else:
        downloaded = None
        stale = None
        snapshot = None
        if time.monotonic() >= _fetch_failed_until:
            downloaded = _fetch_master(tickers)
            if downloaded is None:
                _fetch_failed_until = time.monotonic() + FETCH_COOLDOWN_SECONDS
                logger.warning(
                    "Yahoo master download failed; not retrying for %s seconds",
                    FETCH_COOLDOWN_SECONDS,
                )
            else:
                _fetch_failed_until = 0.0
        else:
            logger.info("Skipping Yahoo download during failure cooldown")

        if downloaded is not None and _is_valid_master(downloaded, tickers):
            save_to_cache(MASTER_CACHE_KEY, downloaded)
            master = downloaded
            _set_data_info(master, 'yahoo')
        else:
            stale = load_from_cache(MASTER_CACHE_KEY, max_age_seconds=None)
            if not _is_valid_master(stale, tickers):
                stale = None

            master = None
            if downloaded is not None:
                merged = _merge_masters(downloaded, stale, tickers)
                if _valid_close_symbols(merged, tickers) != set(tickers.values()):
                    snapshot = _load_snapshot_master(tickers)
                    merged = _merge_masters(merged, snapshot, tickers)
                if _valid_close_symbols(merged, tickers):
                    logger.info("Serving partial download filled from cached data")
                    master = merged
                    _set_data_info(master, 'partial', fallback=True)

            if master is None:
                if stale is not None:
                    logger.info("Serving last good master cache after failed download")
                    master = stale
                    _set_data_info(master, 'stale', fallback=True)
                else:
                    if snapshot is None:
                        snapshot = _load_snapshot_master(tickers)
                    if snapshot is None or snapshot.empty:
                        raise ValueError("No price data available — Yahoo Finance returned nothing")
                    logger.info("Serving offline snapshot fallback")
                    master = snapshot
                    _set_data_info(master, 'snapshot', fallback=True)

    master = _report_timezone_naive(master)

    # Slice to the requested range (inclusive end date).
    if start_date:
        master = master.loc[pd.Timestamp(start_date):]
    if end_date:
        master = master.loc[:pd.Timestamp(end_date)]
    return master


def download_historical_data(start_date=None, end_date=None, period="1y", tickers=None):
    if tickers is None:
        tickers = DEFAULT_TICKERS

    if end_date is None:
        end_date = (date.today() + timedelta(days=1)).isoformat()
    if start_date is None:
        start_date, _ = _master_bounds()

    symbols = list(tickers.values())
    print(f"Downloading {len(symbols)} tickers from Yahoo Finance...")

    try:
        session = get_session()
        df = fetch_with_retry(
            yf.download,
            symbols,
            start=start_date,
            end=end_date,
            progress=False,
            auto_adjust=True,
            session=session,
        )
        df = _ensure_price_first(df)

        if df is None or df.empty:
            print('Download returned empty data set')
            snapshot_df = _load_snapshot_master(tickers)
            if snapshot_df is not None and not snapshot_df.empty:
                print("Returning fallback snapshot data")
                return _normalize_dataframe(snapshot_df, tickers)
            return pd.DataFrame()

        df = _normalize_dataframe(df, tickers)
        # Keep each asset on its own trading calendar; only drop rows where
        # every asset is missing.
        df = df.dropna(how='all')

        print(f"Data downloaded successfully: {df.shape[0]} rows x {df.shape[1]} assets")
        return df
    except Exception as exc:
        print(f"Error downloading historical data: {exc}")
        snapshot_df = _load_snapshot_master(tickers)
        if snapshot_df is not None and not snapshot_df.empty:
            print("Returning fallback snapshot data after error")
            return _normalize_dataframe(snapshot_df, tickers)
        return pd.DataFrame()


if __name__ == "__main__":
    df = download_historical_data(period="1y")

    print("\nFinal Data Info:")
    print(df.info())
    print(df.shape)
    print(df.head())
