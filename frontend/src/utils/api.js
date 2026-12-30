// Central API config
// Use same-origin API routes by default; hosted builds can override this at build time.
const BASE = (process.env.REACT_APP_API_BASE || '/api').replace(/\/$/, '');

export const toLocalDate = (date = new Date()) => {
  const offset = date.getTimezoneOffset();
  return new Date(date.getTime() - offset * 60000).toISOString().slice(0, 10);
};

const handleResponse = async (res) => {
  if (res.status === 503) {
    const body = await res.json().catch(() => ({}));
    const message = body.message || body.error || "Data temporarily unavailable. Please retry in a moment.";
    const err = new Error(message);
    err.status = 503;
    err.hint = body.hint || "Yahoo Finance is temporarily unreachable from the server.";
    throw err;
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const message = body.error || body.message || `Server error: ${res.status}`;
    const err = new Error(message);
    err.status = res.status;
    throw err;
  }
  return res.json();
};

const get = async (path, options = {}) => {
  const res = await fetch(`${BASE}${path}`, { signal: options.signal });
  return handleResponse(res);
};

const post = async (path, body, options = {}) => {
  const res = await fetch(`${BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal: options.signal,
  });
  return handleResponse(res);
};

const buildQuery = (params) =>
  Object.entries(params)
    .filter(([_, value]) => value !== undefined && value !== null && value !== '')
    .map(([key, value]) => `${key}=${encodeURIComponent(value)}`)
    .join('&');

const getWithParams = (path, params, options) => get(`${path}?${buildQuery(params)}`, options);

export const api = {
  assetDetail:    (asset, period = '1y', mode = 'historical', start, end, signal) => getWithParams('/asset-detail', { asset, period, mode, start, end }, { signal }),
  categories:     (signal) => get('/categories', { signal }),
  summary:        (period = '1y', mode = 'historical', start, end, signal) => getWithParams('/summary', { period, mode, start, end }, { signal }),
  priceHistory:   (asset, period = '1y', mode = 'historical', start, end, signal) => getWithParams('/price-history', { asset, period, mode, start, end }, { signal }),
  ohlc:           (asset, period = '1y', mode = 'historical', start, end, signal) => getWithParams('/ohlc', { asset, period, mode, start, end }, { signal }),
  monthlyReturns: (asset, period = '2y', mode = 'historical', start, end, signal) => getWithParams('/monthly-returns', { asset, period, mode, start, end }, { signal }),
  scatter:        (asset, period = '1y', mode = 'historical', start, end, signal) => getWithParams('/scatter', { asset, period, mode, start, end }, { signal }),
  radar:          (assets, period = '1y', mode = 'historical', start, end, signal) => getWithParams('/radar', { assets, period, mode, start, end }, { signal }),
  probability:    (asset, period = '1y', mode = 'historical', window = 60, start, end, signal) => getWithParams('/probability', { asset, period, mode, window, start, end }, { signal }),
  shocks:         (period = '1y', threshold = 0.06, mode = 'historical', start, end, detection_mode = 'fixed_pct', signal) => getWithParams('/shocks', { period, threshold, mode, start, end, detection_mode }, { signal }),
  propagation:    (period = '1y', threshold = 0.06, mode = 'historical', start, end, detection_mode = 'fixed_pct', signal) => getWithParams('/propagation', { period, threshold, mode, start, end, detection_mode }, { signal }),
  simulate:       (asset, shock_pct, mode = 'historical', start, end, threshold = 0.06, detection_mode = 'z_score', signal) => post('/simulate', { asset, shock_pct, mode, start, end, threshold, detection_mode }, { signal }),
  verify:         (asset, signal) => getWithParams('/verify', { asset }, { signal }),
  algorithms:     (signal) => get('/algorithms', { signal }),
  dataQuality:    (period = '1y', mode = 'historical', start, end, signal) => getWithParams('/data-quality', { period, mode, start, end }, { signal }),
  healthDeep:     () => get('/health/deep'),
};

export const PERIODS = ['1d', '5d', '1mo', '3mo', '6mo', '1y', '2y', '5y', '10y'];

export const ASSET_COLORS = {
  NIFTY:      '#3b82f6',
  SP500:      '#6366f1',
  Nasdaq:     '#8b5cf6',
  Gold:       '#f5c518',
  Silver:     '#94a3b8',
  Platinum:   '#e2e8f0',
  BrentOil:   '#f97316',
  WTICrude:   '#fb923c',
  NaturalGas: '#fbbf24',
  Bitcoin:    '#f59e0b',
  Ethereum:   '#a855f7',
  Copper:     '#f87171',
  Alphabet:   '#4285f4',
  Broadcom:   '#d97706',
  AMD:        '#dc2626',
  Netflix:    '#b91c1c',
  JPMorgan:   '#1d4ed8',
  Berkshire:  '#475569',
  Reliance:   '#0f766e',
  HDFCBank:   '#1e40af',
};

export const formatPrice = (p, decimals = 2) => {
  if (p == null) return '—';
  if (p >= 1000) return p.toLocaleString('en-US', { maximumFractionDigits: 2 });
  return Number(p).toFixed(decimals);
};

export const formatPct = (v) => {
  if (v == null) return '—';
  const sign = v >= 0 ? '+' : '';
  return `${sign}${Number(v).toFixed(2)}%`;
};

export const exportToCSV = (filename, headers, rows) => {
  const csvContent = [
    headers.join(','),
    ...rows.map(row => row.map(cell => {
      if (cell == null) return '';
      if (typeof cell === 'string') return `"${cell.replace(/"/g, '""')}"`;
      return String(cell);
    }).join(','))
  ].join('\n');
  
  const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
  const link = document.createElement('a');
  const url = URL.createObjectURL(blob);
  link.setAttribute('href', url);
  link.setAttribute('download', filename);
  link.style.visibility = 'hidden';
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
};
