import pandas as pd


CORE_ASSETS = ['NIFTY', 'Gold', 'Silver', 'BrentOil']


def analyze_shock_propagation(df, shocks, window=3):
    """
    Analyze how shocks propagate to other assets.

    Parameters:
    ----------
    df : processed dataframe
    shocks : detected shocks
    window : number of target trading days after shock

    Returns:
    -------
    propagation DataFrame
    """
    if df is None or df.empty:
        raise ValueError("No price data available — Yahoo Finance returned nothing")

    assets = [asset for asset in CORE_ASSETS if f"{asset}_returns" in df.columns]
    if not assets:
        assets = [c[:-len('_returns')] for c in df.columns if c.endswith('_returns')]

    results = []

    for _, shock in shocks.iterrows():

        shock_date = shock['Date']
        source_asset = shock['Asset']
        shock_return = shock.get('Return', 0)
        direction = shock.get('Shock_Type') or ('Positive' if shock_return > 0 else 'Negative')

        for target in assets:

            if target == source_asset:
                continue

            col = f"{target}_returns"
            if col not in df.columns:
                continue

            # Use the target's own trading days and take its next `window`
            # observations after the shock date.
            target_returns = df[col].dropna()
            future = target_returns[target_returns.index > shock_date].iloc[:window]

            if len(future) < window:
                continue

            impact = future.mean()

            results.append({
                'Shock_Date': shock_date,
                'Source_Asset': source_asset,
                'Target_Asset': target,
                'Avg_Impact': impact,
                'Direction': direction,
                'Shock_Return': abs(shock_return),
            })

    return pd.DataFrame(results)


def summarize_propagation(propagation_df, include_direction=False):
    """
    Average relationship between assets.

    With include_direction=True, positive and negative shocks are summarized
    in separate rows so they never get averaged together.
    """
    required = ['Source_Asset', 'Target_Asset', 'Avg_Impact']
    if propagation_df.empty:
        columns = required + (['Direction'] if include_direction else [])
        return pd.DataFrame(columns=columns)

    if include_direction and 'Direction' in propagation_df.columns:
        summary = propagation_df.groupby(
            ['Source_Asset', 'Target_Asset', 'Direction']
        )['Avg_Impact'].mean().reset_index()
        return summary

    summary = propagation_df.groupby(
        ['Source_Asset', 'Target_Asset']
    )['Avg_Impact'].mean().reset_index()

    return summary


# ---------------- TEST ----------------
if __name__ == "__main__":
    from data_loader import download_historical_data
    from features import process_price_data
    from shock_detector import detect_shocks

    # Step 1
    df = download_historical_data(period="1y")

    # Step 2
    processed_df = process_price_data(df)

    # Step 3 (CLEAN SHOCKS)
    shocks = detect_shocks(processed_df, threshold=0.06)

    print("\nShocks used:", len(shocks))

    # Step 4: core logic
    propagation = analyze_shock_propagation(processed_df, shocks)

    print("\nPropagation sample:")
    print(propagation.head())

    # Step 5: summary
    summary = summarize_propagation(propagation)

    print("\nCross-Asset Relationships:")
    print(summary)
