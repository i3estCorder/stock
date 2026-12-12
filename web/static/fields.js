const stockFields = (() => {
  const factors = { usd_billion: 1e9, percent: .01, volume: 10000 };
  const units = { usd: '달러', usd_billion: '10억 달러', times: '배', percent: '%', points: '점', rsi: '', volume: '만 주' };
  const missing = value => value === null || value === undefined || !Number.isFinite(value);
  const fixed = (value, digits) => {
    const rounded = Number(value.toFixed(digits));
    return (rounded === 0 ? 0 : rounded).toLocaleString('ko-KR', { minimumFractionDigits: digits, maximumFractionDigits: digits });
  };
  function format(fields, key, value) {
    if (missing(value)) return '-';
    const unit = fields[key].unit, signed = key.startsWith('return_') || key.endsWith('_gap');
    if (unit === 'usd') return '$' + fixed(value, 2);
    if (unit === 'usd_billion') return value >= 1e12 ? '$' + fixed(value / 1e12, 2) + 'T' : '$' + fixed(value / 1e9, 1) + 'B';
    const digits = unit === 'points' ? 0 : ['pbr', 'psr', 'debt_ratio', 'current_ratio', 'relative_volume', 'dividend_yield'].includes(key) ? 2 : 1;
    const entered = value / (factors[unit] || 1), rounded = Number(entered.toFixed(digits));
    const prefix = signed && rounded > 0 ? '+' : '';
    return prefix + fixed(entered, digits) + units[unit];
  }
  const lower = new Set(['per', 'pbr', 'psr', 'debt_ratio', 'volatility']);
  const higher = new Set(['market_cap', 'roe', 'roa', 'current_ratio', 'growth', 'profitability', 'stability']);
  function best(key, values) {
    const valid = values.filter(value => Number.isFinite(value) && (!lower.has(key) || value > 0 || (key === 'debt_ratio' && value === 0)));
    if (valid.length < 2) return null;
    if (lower.has(key)) return Math.min(...valid);
    if (higher.has(key) || /^return_|_growth|_margin$|_yield$/.test(key)) return Math.max(...valid);
    return null;
  }
  return { factors, units, missing, format, best };
})();
