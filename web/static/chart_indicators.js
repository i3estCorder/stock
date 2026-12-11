// Chart indicator maths. Every function takes values oldest first, returns an array of the
// same length with null where history is missing, and never looks at later candles.
(() => {
  function sma(values, period) {
    let sum = 0, count = 0;
    return values.map((value, i) => {
      if (value == null) { sum = 0; count = 0; return null; }
      sum += value; count++;
      if (count > period) { sum -= values[i-period]; count = period; }
      return count === period ? sum/period : null;
    });
  }
  function ema(values, period, alpha = 2/(period+1)) {
    let previous = null;
    const seeds = sma(values, period);
    return values.map((value, i) => {
      if (value == null) return null;
      previous = previous === null ? seeds[i] : alpha*value + (1-alpha)*previous;
      return previous;
    });
  }
  function rsi(closes, period) {
    const moves = side => ema(closes.map((close, i) => i ? Math.max(0, side*(close-closes[i-1])) : null), period, 1/period);
    const gains = moves(1), losses = moves(-1);
    return gains.map((gain, i) => gain === null ? null : losses[i] === 0 ? (gain === 0 ? 50 : 100) : 100-100/(1+gain/losses[i]));
  }
  function macd(closes, fast, slow, smooth) {
    const quick = ema(closes, fast), late = ema(closes, slow);
    const line = quick.map((value, i) => value === null || late[i] === null ? null : value-late[i]);
    const signal = ema(line, smooth);
    return {macd: line, signal, histogram: line.map((value, i) => signal[i] === null ? null : value-signal[i])};
  }
  function bollinger(closes, period, width) {
    const middle = sma(closes, period);
    const spread = middle.map((mean, i) => mean === null ? null :
      width*Math.sqrt(closes.slice(i-period+1, i+1).reduce((sum, value) => sum+(value-mean)**2, 0)/period));
    return {middle, upper: middle.map((mean, i) => mean === null ? null : mean+spread[i]),
      lower: middle.map((mean, i) => mean === null ? null : mean-spread[i])};
  }
  function ichimoku(points, conversion, base, span) {
    const half = period => points.map((_, i) => {
      if (i < period-1) return null;
      const bars = points.slice(i-period+1, i+1);
      return (Math.max(...bars.map(p => p.high))+Math.min(...bars.map(p => p.low)))/2;
    });
    const turn = half(conversion), standard = half(base), shift = base-1;
    // The leading spans run past the newest candle, so they are longer than the input.
    const ahead = values => [...Array(Math.min(shift, points.length ? shift : 0)).fill(null), ...values];
    return {turn, standard,
      leading1: ahead(turn.map((value, i) => value === null || standard[i] === null ? null : (value+standard[i])/2)),
      leading2: ahead(half(span)),
      lagging: points.map((_, i) => points[i+shift]?.close ?? null)};
  }
  function supertrend(points, period, multiple) {
    const ranges = points.map((p, i) => i ? Math.max(p.high-p.low, Math.abs(p.high-points[i-1].close), Math.abs(p.low-points[i-1].close)) : p.high-p.low);
    const atr = ema(ranges, period, 1/period);
    let upper = null, lower = null, rising = false;
    const line = [], direction = [];
    points.forEach((p, i) => {
      if (atr[i] === null) { line.push(null); direction.push(null); return; }
      const middle = (p.high+p.low)/2, high = middle+multiple*atr[i], low = middle-multiple*atr[i], prior = points[i-1]?.close;
      const top = upper === null || high < upper || prior > upper ? high : upper;
      const bottom = lower === null || low > lower || prior < lower ? low : lower;
      if (upper !== null) rising = rising ? p.close >= bottom : p.close > top;
      upper = top; lower = bottom;
      line.push(rising ? lower : upper); direction.push(rising ? 1 : -1);
    });
    return {line, direction};
  }
  const api = {sma, ema, rsi, macd, bollinger, ichimoku, supertrend};
  if (typeof module !== 'undefined') module.exports = api; else window.ChartIndicators = api;
})();
