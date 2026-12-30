
import os
import json
import logging
import hashlib
from datetime import datetime, date, timedelta

import pandas as pd
import yfinance as yf

from yf_session import get_session
from retry import fetch_with_retry


logger = logging.getLogger(__name__)

# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

CACHE_DIR = os.getenv(
    "CACHE_DIR",
    os.path.join(os.path.dirname(__file__), "cache")
)

SNAPSHOTS_DIR = os.path.join(
    os.path.dirname(__file__),
    "data",
    "snapshots"
)

CACHE_TTL_SECONDS = int(
    os.getenv("CACHE_TTL_SECONDS", "86400")
)

MASTER_CACHE_KEY = "prices_master_5y"

os.makedirs(CACHE_DIR, exist_ok=True)
os.makedirs(SNAPSHOTS_DIR, exist_ok=True)


# --------------------------------------------------
# DEFAULT ASSETS
# --------------------------------------------------

DEFAULT_TICKERS = {
    "NIFTY": "^NSEI",
    "SP500": "^GSPC",
    "Nasdaq": "^IXIC",
    "Gold": "GC=F",
    "Silver": "SI=F",
    "Platinum": "PL=F",
    "BrentOil": "BZ=F",
    "WTICrude": "CL=F",
    "NaturalGas": "NG=F",
    "Bitcoin": "BTC-USD",
    "Ethereum": "ETH-USD",
    "Copper": "HG=F",
    "Apple": "AAPL",
    "Microsoft": "MSFT",
    "Amazon": "AMZN",
    "Tesla": "TSLA",
    "Nvidia": "NVDA",
    "Meta": "META",
    "Alphabet": "GOOGL",
    "Broadcom": "AVGO",
    "AMD": "AMD",
    "Netflix": "NFLX",
    "JPMorgan": "JPM",
    "Berkshire": "BRK-B",
    "Reliance": "RELIANCE.NS",
    "HDFCBank": "HDFCBANK.NS",
}


# --------------------------------------------------
# CACHE FUNCTIONS
# --------------------------------------------------

def get_cache_path(key, extension="parquet"):
    return os.path.join(
        CACHE_DIR,
        f"{key}.{extension}"
    )


def load_from_cache(key, max_age_seconds=86400):

    candidates = [
        get_cache_path(key, "parquet"),
        get_cache_path(key, "json")
    ]

    for path in candidates:

        if not os.path.exists(path):
            continue

        try:
            if max_age_seconds is not None:

                modified_time = os.path.getmtime(path)

                age = (
                    datetime.now().timestamp()
                    - modified_time
                )

                if age > max_age_seconds:
                    continue

            if path.endswith(".parquet"):
                return pd.read_parquet(path)

            with open(path, "r", encoding="utf-8") as file:
                return json.load(file)

        except Exception as exc:
            logger.warning(
                "Unable to read cache %s: %s",
                path,
                exc
            )

    return None


def save_to_cache(key, data):

    try:

        if isinstance(data, pd.DataFrame):

            path = get_cache_path(key, "parquet")
            temp_path = path + ".tmp"

            data.to_parquet(
                temp_path,
                index=True
            )

            os.replace(temp_path, path)

        else:

            path = get_cache_path(key, "json")
            temp_path = path + ".tmp"

            with open(
                temp_path,
                "w",
                encoding="utf-8"
            ) as file:

                json.dump(
                    data,
                    file,
                    default=str
                )

            os.replace(temp_path, path)

        logger.info("Cache saved: %s", key)

    except Exception as exc:

        logger.warning(
            "Cache save failed for %s: %s",
            key,
            exc
        )


def load_with_stale_fallback(
    key,
    fetch_fn,
    ttl_seconds=CACHE_TTL_SECONDS
):

    # First: fresh cache
    cached = load_from_cache(
        key,
        max_age_seconds=ttl_seconds
    )

    if cached is not None:

        if not (
            hasattr(cached, "empty")
            and cached.empty
        ):
            logger.info("Fresh cache hit: %s", key)
            return cached

    # Second: attempt fresh download
    try:

        logger.info("Cache miss: %s", key)

        fresh = fetch_fn()

        if fresh is not None:

            if not (
                hasattr(fresh, "empty")
                and fresh.empty
            ):

                save_to_cache(key, fresh)

                return fresh

        raise ValueError("Downloaded data is empty")

    except Exception as exc:

        logger.warning(
            "Download failed for %s: %s",
            key,
            exc
        )

    # Third: use expired cache
    stale = load_from_cache(
        key,
        max_age_seconds=None
    )

    if stale is not None:

        if not (
            hasattr(stale, "empty")
            and stale.empty
        ):

            logger.warning(
                "Serving stale cached data: %s",
                key
            )

            return stale

    raise RuntimeError(
        f"No usable cached or downloaded data for {key}"
    )


# --------------------------------------------------
# SNAPSHOT FALLBACK
# --------------------------------------------------

def _load_snapshot(name_or_symbol="core_closes"):

    safe_name = (
        name_or_symbol
        .lower()
        .replace("^", "")
        .replace("=", "_")
        .replace("-", "_")
    )

    candidates = [
        os.path.join(
            SNAPSHOTS_DIR,
            f"{safe_name}.parquet"
        ),

        os.path.join(
            SNAPSHOTS_DIR,
            f"{name_or_symbol}.parquet"
        ),

        os.path.join(
            SNAPSHOTS_DIR,
            "core_closes_snapshot.parquet"
        )
    ]

    for path in candidates:

        if not os.path.exists(path):
            continue

        try:

            df = pd.read_parquet(path)

            if not df.empty:

                logger.info(
                    "Using snapshot: %s",
                    path
                )

                return df

        except Exception as exc:

            logger.warning(
                "Snapshot read failed %s: %s",
                path,
                exc
            )

    return None


# --------------------------------------------------
# DATA NORMALIZATION
# --------------------------------------------------

def _normalize_dataframe(df, tickers):

    if df is None or df.empty:
        return pd.DataFrame()

    df = df.copy()

    # Handle Yahoo Finance MultiIndex columns.
    if isinstance(df.columns, pd.MultiIndex):

        levels = [
            list(df.columns.get_level_values(i))
            for i in range(df.columns.nlevels)
        ]

        close_level = None

        for level_number, values in enumerate(levels):

            if "Close" in values:

                close_level = level_number
                break

        if close_level is not None:

            df = df.xs(
                "Close",
                axis=1,
                level=close_level
            )

        else:

            raise ValueError(
                "Yahoo Finance response has no Close column"
            )

    else:

        # Handle a single-ticker response.
        if "Close" in df.columns:
            df = df[["Close"]]

            if len(tickers) == 1:
                df.columns = [list(tickers.values())[0]]

    symbol_to_name = {
        symbol: name
        for name, symbol in tickers.items()
    }

    df = df.rename(
        columns=symbol_to_name
    )

    df.index = pd.to_datetime(df.index)

    # Remove timezone for consistent date slicing.
    if df.index.tz is not None:
        df.index = df.index.tz_localize(None)

    df.index.name = "Date"

    df = df.sort_index()

    return df


# --------------------------------------------------
# MASTER HISTORICAL DATASET
# --------------------------------------------------

def get_price_data(
    start_date=None,
    end_date=None,
    mode="historical",
    tickers=None
):

    """
    Maintain one master historical dataset.

    Download only when the cache is missing or expired.
    Reuse the dataset for different date ranges.
    """

    if tickers is None:
        tickers = DEFAULT_TICKERS

    symbols = list(tickers.values())

    # Generate a unique cache key for each ticker collection.
    ticker_hash = hashlib.md5(
        ",".join(sorted(symbols)).encode("utf-8")
    ).hexdigest()[:12]

    cache_key = (
        f"{MASTER_CACHE_KEY}_{ticker_hash}"
    )

    master_start = "2021-01-01"

    # Yahoo Finance end dates are exclusive.
    master_end = (
        date.today() + timedelta(days=1)
    ).isoformat()

    def fetch_master():

        logger.info(
            "Downloading master data for %s tickers",
            len(symbols)
        )

        df = fetch_with_retry(
            yf.download,
            symbols,
            start=master_start,
            end=master_end,
            progress=False,
            auto_adjust=True,
            session=get_session(),
            threads=False
        )

        if df is None or df.empty:

            raise ValueError(
                "Yahoo Finance returned empty master data"
            )

        return df

    try:

        master = load_with_stale_fallback(
            key=cache_key,
            fetch_fn=fetch_master,
            ttl_seconds=CACHE_TTL_SECONDS
        )

        if master is None or master.empty:
            raise ValueError("Master dataset is empty")

        master = _normalize_dataframe(
            master,
            tickers
        )

        if start_date:

            master = master.loc[
                pd.Timestamp(start_date):
            ]

        if end_date:

            master = master.loc[
                :pd.Timestamp(end_date)
            ]

        return master

    except Exception as exc:

        logger.exception(
            "Master data retrieval failed: %s",
            exc
        )

        snapshot = _load_snapshot(
            "core_closes_snapshot"
        )

        if snapshot is not None:

            return snapshot

        return pd.DataFrame()


# --------------------------------------------------
# PERIOD CALCULATION
# --------------------------------------------------

def _calculate_start_date(end_date, period):

    end = pd.Timestamp(end_date)

    period_map = {
        "1mo": pd.DateOffset(months=1),
        "3mo": pd.DateOffset(months=3),
        "6mo": pd.DateOffset(months=6),
        "1y": pd.DateOffset(years=1),
        "2y": pd.DateOffset(years=2),
        "5y": pd.DateOffset(years=5)
    }

    if period == "ytd":

        return pd.Timestamp(
            year=end.year,
            month=1,
            day=1
        ).strftime("%Y-%m-%d")

    if period == "max":

        return "2021-01-01"

    delta = period_map.get(
        period,
        pd.DateOffset(years=1)
    )

    return (
        end - delta
    ).strftime("%Y-%m-%d")


# --------------------------------------------------
# HISTORICAL DATA API
# --------------------------------------------------

def download_historical_data(
    start_date=None,
    end_date=None,
    period="1y",
    tickers=None
):

    """
    Retrieve historical data from the master cache.

    Avoid independent Yahoo Finance downloads.
    """

    if end_date is None:

        end_date = date.today().isoformat()

    if start_date is None:

        start_date = _calculate_start_date(
            end_date,
            period
        )

    try:

        df = get_price_data(
            start_date=start_date,
            end_date=end_date,
            mode="historical",
            tickers=tickers
        )

        if df is None or df.empty:

            logger.warning(
                "Historical dataset is empty"
            )

            snapshot = _load_snapshot(
                "core_closes_snapshot"
            )

            if snapshot is not None:
                return snapshot

            return pd.DataFrame()

        # Preserve available trading dates.
        df = df.ffill(limit=3)

        df = df.dropna(
            how="all"
        )

        logger.info(
            "Historical data ready: %s rows x %s assets",
            df.shape[0],
            df.shape[1]
        )

        return df

    except Exception as exc:

        logger.exception(
            "Historical download failed: %s",
            exc
        )

        snapshot = _load_snapshot(
            "core_closes_snapshot"
        )

        if snapshot is not None:
            return snapshot

        return pd.DataFrame()


# --------------------------------------------------
# TESTING
# --------------------------------------------------

if __name__ == "__main__":

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s"
    )

    df = download_historical_data(
        period="1y"
    )

    print("\nFinal Data Information:")

    if df.empty:

        print("No historical data available")

    else:

        print(df.info())
        print("\nShape:", df.shape)
        print("\nFirst rows:")
        print(df.head())
        print("\nLast rows:")
        print(df.tail())
