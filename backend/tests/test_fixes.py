import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = BACKEND_DIR.parent
sys.path.insert(0, str(BACKEND_DIR))

import api  # noqa: E402
import features  # noqa: E402
import propagation_model  # noqa: E402
import simulator  # noqa: E402


@pytest.fixture
def client():
    api.app.config['TESTING'] = True
    with api.app.test_client() as client:
        yield client


@pytest.fixture(autouse=True)
def reset_fetch_cooldown(monkeypatch):
    import data_loader
    monkeypatch.setattr(data_loader, '_fetch_failed_until', 0.0)


def make_ohlc(closes, start='2024-01-01'):
    index = pd.bdate_range(start=start, periods=len(closes))
    close = pd.Series(closes, index=index, dtype=float)
    return pd.DataFrame({
        'Open': close,
        'High': close * 1.01,
        'Low': close * 0.99,
        'Close': close,
        'Volume': 1000,
    })


# Phase 1 ------------------------------------------------------------------

def test_wsgi_imports_from_repo_root():
    result = subprocess.run(
        [sys.executable, '-c', 'from backend.wsgi import app; print(app.name)'],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().endswith('api')


def test_asset_detail_uses_one_volatility_name_and_returns_suggestion(monkeypatch, client):
    closes = [100 + i * 0.5 for i in range(90)]
    df = make_ohlc(closes)
    monkeypatch.setattr(api, 'fetch_ticker_df', lambda *args, **kwargs: df)

    res = client.get('/api/asset-detail?asset=Gold&period=1y')
    assert res.status_code == 200
    prob = res.get_json()['probability']
    assert 'annualized_volatility_pct' in prob
    assert 'annualized_vol_pct' not in prob
    assert prob['annualized_volatility_pct'] is not None
    assert isinstance(prob['suggestion'], dict)
    assert prob['suggestion']['risk_level'] in ('Low', 'Medium', 'High')


# Phase 2 ------------------------------------------------------------------

def test_features_use_each_assets_own_trading_days_and_do_not_ffill_returns():
    idx = pd.date_range('2024-01-01', periods=60, freq='D')
    crypto = pd.Series(np.arange(100, 160, dtype=float), index=idx)
    stock_days = pd.bdate_range('2024-01-01', periods=42)
    stock = pd.Series(np.arange(100, 205, 2.5), index=stock_days).reindex(idx)
    prices = pd.DataFrame({'Bitcoin': crypto, 'Gold': stock})

    out = features.process_price_data(prices)

    sat = pd.Timestamp('2024-01-06')
    mon = pd.Timestamp('2024-01-08')
    fri = pd.Timestamp('2024-01-05')
    assert pd.isna(out.loc[sat, 'Gold_returns'])
    assert pd.isna(out.loc[sat, 'Gold_volatility'])
    assert out.loc[mon, 'Gold_returns'] == pytest.approx(stock.loc[mon] / stock.loc[fri] - 1)

    own_returns = stock.dropna() / stock.dropna().shift(1) - 1
    own_vol = own_returns.rolling(30).std() * np.sqrt(252)
    check_date = pd.Timestamp('2024-02-23')
    assert out.loc[check_date, 'Gold_volatility'] == pytest.approx(own_vol.loc[check_date])


def test_propagation_uses_targets_next_three_trading_days():
    idx = pd.to_datetime(['2024-01-05', '2024-01-06', '2024-01-07', '2024-01-08', '2024-01-09', '2024-01-10'])
    df = pd.DataFrame({
        'Bitcoin_returns': [np.nan, 0.10, 0.0, 0.0, 0.0, 0.0],
        'Gold_returns': [np.nan, np.nan, np.nan, 0.01, 0.02, 0.03],
    }, index=idx)
    shocks = pd.DataFrame([{'Date': pd.Timestamp('2024-01-06'), 'Asset': 'Bitcoin', 'Return': 0.10, 'Shock_Type': 'Positive'}])

    result = propagation_model.analyze_shock_propagation(df, shocks, window=3)

    assert len(result) == 1
    assert result.iloc[0]['Target_Asset'] == 'Gold'
    assert result.iloc[0]['Avg_Impact'] == pytest.approx(0.02)


def test_fetch_core_closes_restricts_to_four_core_assets(monkeypatch):
    import data_loader
    idx = pd.bdate_range('2024-01-01', periods=5)
    master = pd.DataFrame({
        'NIFTY': [1, 2, 3, 4, 5],
        'Gold': [1, 2, 3, 4, 5],
        'Silver': [1, 2, 3, 4, 5],
        'BrentOil': [1, 2, 3, 4, 5],
        'Apple': [1, 2, 3, 4, 5],
    }, index=idx)
    monkeypatch.setattr(data_loader, 'get_price_data', lambda **kwargs: master)

    closes = api.fetch_core_closes(period='1y', mode='historical')

    assert list(closes.columns) == ['NIFTY', 'Gold', 'Silver', 'BrentOil']


def build_simulator_closes(with_shocks=True, positive=6, negative=6):
    events = []
    if with_shocks:
        for i in range(max(positive, negative)):
            if i < positive:
                events.append('pos')
            if i < negative:
                events.append('neg')
    n = 50 + 80 * len(events) + 60
    idx = pd.bdate_range('2024-01-01', periods=n)
    base = np.tile([0.001, -0.001], n // 2 + 1)[:n]
    r_nifty = base.copy()
    r_gold = np.tile([0.0005, -0.0005], n // 2 + 1)[:n]
    r_silver = np.tile([0.0003, -0.0003], n // 2 + 1)[:n]
    r_brent = np.tile([0.0004, -0.0004], n // 2 + 1)[:n]
    for k, kind in enumerate(events):
        i = 50 + 80 * k
        if kind == 'pos':
            r_nifty[i] = 0.03
            r_gold[i + 1:i + 4] = 0.01
        else:
            r_nifty[i] = -0.05
            r_gold[i + 1:i + 4] = -0.02
    closes = pd.DataFrame({
        'NIFTY': 100 * np.cumprod(1 + r_nifty),
        'Gold': 100 * np.cumprod(1 + r_gold),
        'Silver': 100 * np.cumprod(1 + r_silver),
        'BrentOil': 100 * np.cumprod(1 + r_brent),
    }, index=idx)
    return closes


def test_simulator_defaults_to_z_score_and_uses_directional_maps(monkeypatch, client):
    closes = build_simulator_closes(with_shocks=True)
    monkeypatch.setattr(api, 'fetch_core_closes', lambda **kwargs: closes)

    pos = client.post('/api/simulate', json={'asset': 'NIFTY', 'shock_pct': 3})
    assert pos.status_code == 200
    pos_data = pos.get_json()
    assert pos_data['detection_mode'] == 'z_score'
    gold_pos = next(i for i in pos_data['impacts'] if i['target'] == 'Gold')
    assert gold_pos['impact_pct'] == pytest.approx(1.0, abs=0.1)

    neg = client.post('/api/simulate', json={'asset': 'NIFTY', 'shock_pct': -5})
    assert neg.status_code == 200
    neg_data = neg.get_json()
    assert neg_data['direction'] == 'Negative'
    gold_neg = next(i for i in neg_data['impacts'] if i['target'] == 'Gold')
    assert gold_neg['impact_pct'] == pytest.approx(-2.0, abs=0.1)


def test_simulator_reports_message_when_no_shocks(monkeypatch, client):
    closes = build_simulator_closes(with_shocks=False)
    monkeypatch.setattr(api, 'fetch_core_closes', lambda **kwargs: closes)

    res = client.post('/api/simulate', json={'asset': 'NIFTY', 'shock_pct': 5})
    assert res.status_code == 200
    data = res.get_json()
    assert data['impacts'] == []
    assert data['message'] and 'Not enough history' in data['message']


def test_directional_relationship_maps_are_separate():
    summary = pd.DataFrame([
        {'Source_Asset': 'A', 'Target_Asset': 'B', 'Avg_Impact': 0.01, 'Direction': 'Positive'},
        {'Source_Asset': 'A', 'Target_Asset': 'B', 'Avg_Impact': -0.02, 'Direction': 'Negative'},
    ])
    maps = simulator.build_directional_relationship_maps(summary)
    assert maps['Positive']['A']['B'] == 0.01
    assert maps['Negative']['A']['B'] == -0.02


def test_monthly_returns_shared_month_end_calculation(monkeypatch, client):
    idx = pd.bdate_range('2023-12-15', '2024-04-15')
    closes = pd.Series(100 + np.arange(len(idx)) * 0.3 + np.sin(np.arange(len(idx))) * 2, index=idx)
    df = pd.DataFrame({'Open': closes, 'High': closes, 'Low': closes, 'Close': closes, 'Volume': 1})
    monkeypatch.setattr(api, 'fetch_ticker_df', lambda *args, **kwargs: df)

    detail = client.get('/api/asset-detail?asset=Gold&period=2y').get_json()['monthly_returns']
    monthly = client.get('/api/monthly-returns?asset=Gold&period=2y').get_json()

    expected = closes.resample('ME').last().dropna().pct_change().dropna() * 100
    assert detail['months'] == monthly['months'] == [str(d)[:7] for d in expected.index]
    assert detail['returns'] == monthly['returns']
    assert detail['returns'] == [round(float(v), 2) for v in expected.values]


def test_under_30_returns_returns_null_volatility_and_trend(monkeypatch, client):
    closes = [100 + i for i in range(10)]
    df = make_ohlc(closes)
    monkeypatch.setattr(api, 'fetch_ticker_df', lambda *args, **kwargs: df)

    detail = client.get('/api/asset-detail?asset=Gold&period=1mo').get_json()['probability']
    assert detail['annualized_volatility_pct'] is None
    assert detail['trend_30d_pct'] is None
    assert detail['suggestion'] is None

    prob = client.get('/api/probability?asset=Gold&period=1mo').get_json()
    assert prob['annualized_volatility_pct'] is None
    assert prob['trend_30d_pct'] is None
    assert prob['suggestion'] is None


def test_summary_fetches_earlier_history_so_all_assets_appear(monkeypatch, client):
    import data_loader
    calls = []
    master = _master_for_symbols(list(api.TICKERS.values()))

    def fake_get_price_data(start_date=None, end_date=None, mode='historical', tickers=None):
        calls.append((start_date, end_date, mode))
        return master

    monkeypatch.setattr(data_loader, 'get_price_data', fake_get_price_data)

    res = client.get('/api/summary?period=1d&start=2024-03-10&end=2024-03-11')
    assert res.status_code == 200
    assert len(res.get_json()['assets']) == 26
    assert len(calls) == 1
    assert calls[0][0] <= '2024-01-10'


# Phase 3 ------------------------------------------------------------------

def make_master(symbols, periods=5, start='2024-01-01'):
    idx = pd.bdate_range(start, periods=periods)
    columns = pd.MultiIndex.from_product(
        [['Open', 'High', 'Low', 'Close', 'Volume'], symbols],
        names=['Price', 'Ticker'],
    )
    data = {}
    for field in ['Open', 'High', 'Low', 'Close', 'Volume']:
        for symbol in symbols:
            data[(field, symbol)] = np.arange(100, 100 + periods, dtype=float)
    return pd.DataFrame(data, index=idx, columns=columns)


def test_live_mode_uses_short_cache(monkeypatch):
    import data_loader
    master = make_master(['GC=F'])
    seen = []

    def fake_load(key, max_age_seconds=86400):
        seen.append((key, max_age_seconds))
        return master

    monkeypatch.setattr(data_loader, 'load_from_cache', fake_load)
    tickers = {'Gold': 'GC=F'}

    data_loader.get_price_data(mode='live', tickers=tickers)
    data_loader.get_price_data(mode='historical', tickers=tickers)

    assert seen[0][1] == data_loader.LIVE_TTL_SECONDS
    assert 0 < seen[0][1] <= 600
    assert seen[1][1] == data_loader.HISTORICAL_TTL_SECONDS


def test_partial_or_empty_download_is_not_cached_and_stale_cache_is_used(monkeypatch):
    import data_loader
    good = make_master(['GC=F'])
    tickers = {'Gold': 'GC=F'}
    saves = []
    partial = make_master(['OTHER'])

    monkeypatch.setattr(data_loader, 'save_to_cache', lambda key, data: saves.append((key, data)))
    monkeypatch.setattr(data_loader, 'load_from_cache', lambda key, max_age_seconds=86400: None if max_age_seconds is not None else good)
    monkeypatch.setattr(data_loader, 'fetch_with_retry', lambda *args, **kwargs: partial)

    result = data_loader.get_price_data(mode='historical', tickers=tickers)

    assert saves == []
    assert result is not None and not result.empty
    info = data_loader.get_last_data_info()
    assert info['source'] == 'stale'
    assert info['from_fallback'] is True


def test_empty_download_is_not_cached(monkeypatch):
    import data_loader
    tickers = {'Gold': 'GC=F'}
    saves = []
    monkeypatch.setattr(data_loader, 'save_to_cache', lambda key, data: saves.append((key, data)))
    monkeypatch.setattr(data_loader, 'load_from_cache', lambda key, max_age_seconds=86400: None)
    monkeypatch.setattr(data_loader, 'fetch_with_retry', lambda *args, **kwargs: pd.DataFrame())
    monkeypatch.setattr(data_loader, '_load_snapshot_master', lambda tickers=None: None)

    with pytest.raises(ValueError):
        data_loader.get_price_data(mode='historical', tickers=tickers)
    assert saves == []


def test_snapshot_fallback_supplies_ohlc_and_data_as_of(monkeypatch, client):
    import data_loader
    monkeypatch.setattr(data_loader, 'DEFAULT_TICKERS', {'Gold': 'GC=F'})
    monkeypatch.setattr(data_loader, 'load_from_cache', lambda *args, **kwargs: None)
    monkeypatch.setattr(data_loader, 'fetch_with_retry', lambda *args, **kwargs: pd.DataFrame())

    res = client.get('/api/asset-detail?asset=Gold')
    assert res.status_code == 200
    data = res.get_json()
    assert data['from_snapshot'] is True
    assert data['data_as_of']
    assert data['ohlc']['candles'], 'snapshot fallback must provide OHLC candles'


def test_master_history_fetches_ten_years_and_includes_today(monkeypatch):
    import data_loader
    from datetime import date, timedelta

    start, end = data_loader._master_bounds(date(2026, 12, 30))
    assert start == '2016-12-30'
    assert end == '2026-12-31'

    captured = {}

    def fake_retry(fn, *args, **kwargs):
        captured.update(kwargs)
        return make_master(['GC=F'])

    monkeypatch.setattr(data_loader, 'fetch_with_retry', fake_retry)
    data_loader._fetch_master({'Gold': 'GC=F'})

    today = date.today()
    ten_years_ago = today.replace(year=today.year - 10)
    assert captured['start'] == ten_years_ago.isoformat()
    assert captured['end'] == (today + timedelta(days=1)).isoformat()


# Phase 4 ------------------------------------------------------------------

def test_radar_defaults_to_four_core_assets(monkeypatch, client):
    monkeypatch.setattr(api, 'fetch_ticker_df', lambda *args, **kwargs: make_ohlc([100 + i * 0.2 for i in range(90)]))

    res = client.get('/api/radar')
    assert res.status_code == 200
    assets = [a['asset'] for a in res.get_json()['assets']]
    assert assets == ['NIFTY', 'Gold', 'Silver', 'BrentOil']


# Phase 5 ------------------------------------------------------------------

@pytest.mark.parametrize('query', [
    'threshold=abc',
    'threshold=',
    'threshold=nan',
    'threshold=inf',
    'threshold=-inf',
])
def test_shocks_and_propagation_reject_invalid_threshold(client, query):
    res_shocks = client.get(f'/api/shocks?{query}')
    assert res_shocks.status_code == 400
    res_prop = client.get(f'/api/propagation?{query}')
    assert res_prop.status_code == 400


@pytest.mark.parametrize('body', [
    {'asset': 'Gold', 'shock_pct': 'abc'},
    {'asset': 'Gold', 'shock_pct': 'nan'},
    {'asset': 'Gold', 'shock_pct': 'inf'},
    {'asset': 'Gold', 'shock_pct': '-inf'},
    {'asset': 'Gold', 'shock_pct': 5, 'threshold': 'abc'},
    {'asset': 'Gold', 'shock_pct': 5, 'threshold': 'nan'},
    {'asset': 'Gold', 'shock_pct': 5, 'threshold': 'inf'},
])
def test_simulate_rejects_invalid_numbers(client, body):
    res = client.post('/api/simulate', json=body)
    assert res.status_code == 400
    assert 'error' in res.get_json()


# Phase 6 ------------------------------------------------------------------

def _master_for_symbols(symbols, periods=80, start='2024-01-01'):
    idx = pd.bdate_range(start=start, periods=periods)
    fields = ['Open', 'High', 'Low', 'Close', 'Volume']
    data = {}
    for si, sym in enumerate(symbols):
        base = 100 + si
        series = pd.Series(np.linspace(base, base + 20, periods), index=idx)
        for field in fields:
            data[(field, sym)] = series
    return pd.DataFrame(
        data, index=idx,
        columns=pd.MultiIndex.from_product([fields, list(symbols)]),
    )


def test_summary_with_yahoo_down_loads_once_and_skips_retry_for_five_minutes(monkeypatch, client):
    import data_loader
    import retry
    tickers = list(data_loader.DEFAULT_TICKERS.values())
    master = _master_for_symbols(tickers)
    clock = {'now': 1000.0}
    monkeypatch.setattr(data_loader.time, 'monotonic', lambda: clock['now'])
    monkeypatch.setattr(retry.time, 'sleep', lambda _seconds: None)
    download_calls = []

    def empty_download(*args, **kwargs):
        download_calls.append(1)
        return pd.DataFrame()

    monkeypatch.setattr(data_loader.yf, 'download', empty_download)
    monkeypatch.setattr(data_loader, 'load_from_cache', lambda *args, **kwargs: None)
    monkeypatch.setattr(data_loader, '_load_snapshot_master', lambda tickers=None: master)

    first = client.get('/api/summary')
    assert first.status_code == 200
    assert first.get_json()['from_snapshot'] is True
    assert len(download_calls) == 3
    assert data_loader.FETCH_COOLDOWN_SECONDS == 300

    clock['now'] += 299
    second = client.get('/api/summary')
    assert second.status_code == 200
    assert len(download_calls) == 3

    clock['now'] += 2
    third = client.get('/api/summary')
    assert third.status_code == 200
    assert len(download_calls) == 6


def test_simulate_reports_shock_count_and_uses_five_years(monkeypatch, client):
    from datetime import date
    closes = build_simulator_closes(with_shocks=True)
    captured = {}

    def fake_fetch(**kwargs):
        captured.update(kwargs)
        return closes

    monkeypatch.setattr(api, 'fetch_core_closes', fake_fetch)
    res = client.post('/api/simulate', json={'asset': 'NIFTY', 'shock_pct': 3, 'start': '2025-01-01'})
    assert res.status_code == 200
    data = res.get_json()
    assert data['shock_count'] == 6
    assert data['impacts']
    assert all(i['shock_events'] >= 5 for i in data['impacts'])
    assert all(i['impact_pct'] is not None for i in data['impacts'])
    today = date.today()
    try:
        min_start = today.replace(year=today.year - 5).isoformat()
    except ValueError:
        min_start = today.replace(year=today.year - 5, day=28).isoformat()
    assert data['data_start'] == min_start
    assert captured['start'] == min_start


def test_simulate_shows_not_enough_history_below_five_shock_events(monkeypatch, client):
    closes = build_simulator_closes(positive=2, negative=1)
    monkeypatch.setattr(api, 'fetch_core_closes', lambda **kwargs: closes)
    res = client.post('/api/simulate', json={'asset': 'NIFTY', 'shock_pct': 3})
    assert res.status_code == 200
    data = res.get_json()
    assert data['shock_count'] == 2
    assert data['impacts'] == []
    assert 'Not enough history' in data['message']


def test_partial_download_keeps_successful_symbols_and_fills_missing_from_cache(monkeypatch):
    import data_loader
    tickers = {'Gold': 'GC=F', 'Silver': 'SI=F'}
    saves = []
    stale = make_master(['GC=F', 'SI=F'], periods=10, start='2020-01-01')
    stale[('Close', 'SI=F')] = stale[('Close', 'SI=F')] + 50
    partial = make_master(['GC=F'], periods=5, start='2026-01-01')

    monkeypatch.setattr(
        data_loader, 'load_from_cache',
        lambda key, max_age_seconds=86400: None if max_age_seconds is not None else stale,
    )
    monkeypatch.setattr(data_loader, 'save_to_cache', lambda key, data: saves.append((key, data)))
    monkeypatch.setattr(data_loader.yf, 'download', lambda *args, **kwargs: partial)

    result = data_loader.get_price_data(mode='historical', tickers=tickers)
    info = data_loader.get_last_data_info()

    assert saves == []
    assert info['source'] == 'partial'
    assert info['from_fallback'] is True
    assert info['as_of'] == str(stale.index.max())[:10]
    fresh_gold = result[('Close', 'GC=F')].loc[partial.index].dropna()
    assert fresh_gold.tolist() == partial[('Close', 'GC=F')].tolist()
    filled_silver = result[('Close', 'SI=F')].dropna()
    assert filled_silver.last_valid_index() == stale.index.max()
    assert (filled_silver == stale[('Close', 'SI=F')]).all()


def _core_master_from_closes(closes):
    import data_loader
    symbols = {name: data_loader.DEFAULT_TICKERS[name] for name in closes.columns}
    fields = ['Open', 'High', 'Low', 'Close']
    data = {}
    for field in fields:
        for name in closes.columns:
            data[(field, symbols[name])] = closes[name]
    columns = pd.MultiIndex.from_product([fields, list(symbols.values())])
    return pd.DataFrame(data, index=closes.index, columns=columns)


@pytest.mark.parametrize('source', ['snapshot', 'stale', 'yahoo'])
def test_shocks_and_propagation_not_cached_for_snapshot_or_fallback(monkeypatch, client, source):
    import data_loader
    closes = build_simulator_closes(with_shocks=True)
    master = _core_master_from_closes(closes)

    def fake_get_price_data(**kwargs):
        data_loader._set_data_info(master, source, fallback=(source == 'stale'))
        return master

    monkeypatch.setattr(data_loader, 'get_price_data', fake_get_price_data)
    monkeypatch.setattr(api, '_load_cache', lambda *args, **kwargs: None)
    saves = []
    monkeypatch.setattr(api, '_save_cache', lambda key, data: saves.append(key))
    query = 'period=10y&threshold=0.02&detection_mode=fixed_pct'

    res_shocks = client.get(f'/api/shocks?{query}')
    assert res_shocks.status_code == 200
    res_prop = client.get(f'/api/propagation?{query}')
    assert res_prop.status_code == 200

    if source == 'yahoo':
        assert len(saves) == 2
    else:
        assert saves == []
        assert res_shocks.get_json()['from_fallback'] is True
        assert res_prop.get_json()['from_fallback'] is True


@pytest.mark.parametrize('raw', ['[]', '[1,2]', '"text"', '5', 'true', 'null', '{bad'])
def test_simulate_rejects_non_object_json_body(client, raw):
    res = client.post('/api/simulate', data=raw, content_type='application/json')
    assert res.status_code == 400
    assert 'JSON object' in res.get_json()['error']
