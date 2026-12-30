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


@pytest.fixture
def client():
    api.app.config['TESTING'] = True
    with api.app.test_client() as client:
        yield client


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
