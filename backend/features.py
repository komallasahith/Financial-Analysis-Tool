import pandas as pd
import numpy as np


def _own_series(series):
    """Return one asset's observations on its own trading days."""
    valid = series.dropna()
    if valid.index.has_duplicates:
        valid = valid[~valid.index.duplicated(keep='last')]
    return valid


# -------- RETURNS --------
def calculate_daily_returns(df):
    """Daily returns computed per asset on its own trading days."""
    result = pd.DataFrame(index=df.index)
    for col in df.columns:
        valid = _own_series(df[col])
        returns = valid / valid.shift(1) - 1
        result[f"{col}_returns"] = returns.reindex(df.index)
    return result


# -------- VOLATILITY --------
def calculate_rolling_volatility(df, window=30):
    """Rolling annualized standard deviation on each asset's own returns."""
    result = pd.DataFrame(index=df.index)
    for col in df.columns:
        valid = _own_series(df[col])
        returns = valid / valid.shift(1) - 1
        volatility = returns.rolling(window=window).std() * np.sqrt(252)
        result[f"{col}_volatility"] = volatility.reindex(df.index)
    return result


# -------- NORMALIZATION --------
def normalize_prices(df):
    result = pd.DataFrame(index=df.index)
    for col in df.columns:
        valid = _own_series(df[col])
        if len(valid) == 0:
            result[f"{col}_normalized"] = np.nan
            continue
        normalized = valid / valid.iloc[0] * 100
        result[f"{col}_normalized"] = normalized.reindex(df.index)
    return result


# -------- MAIN PIPELINE --------
def process_price_data(df):

    if df is None or df.empty:
        raise ValueError("No price data available — Yahoo Finance returned nothing")

    # Keep asynchronous asset calendars usable without inventing long runs of
    # stale prices. Forward-fill prices only; never forward-fill returns,
    # volatility, or normalized series.
    prices = df.ffill(limit=3)

    returns = calculate_daily_returns(df)
    volatility = calculate_rolling_volatility(df)
    normalized = normalize_prices(df)

    result = pd.concat([prices, returns, volatility, normalized], axis=1)
    result = result.dropna(how='all')

    return result


# -------- TEST --------
if __name__ == "__main__":
    from data_loader import download_historical_data

    df = download_historical_data(period="1y")

    processed_df = process_price_data(df)

    print("\nFeature Engineering Done")
    print("Shape:", processed_df.shape)

    print("\nColumns:")
    print(processed_df.columns.tolist())

    print("\nPreview:")
    print(processed_df.head())

    print("\nInfo:")
    print(processed_df.info())

    print("\nSample Check:")
    print(processed_df[['NIFTY_returns', 'NIFTY_volatility', 'NIFTY_normalized']].head())
