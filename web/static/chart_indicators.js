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
  const zip = (a, b, f) => a.map((value, i) => value === null || value === undefined || b[i] === null || b[i] === undefined ? null : f(value, b[i]));
  // Applies f to each full window of values; a window with a gap gives null.
  function windows(values, period, f) {
    return values.map((_, i) => {
      if (i < period-1) return null;
      const part = values.slice(i-period+1, i+1);
      return part.some(value => value === null) ? null : f(part);
    });
  }
  const highest = (values, period) => windows(values, period, part => Math.max(...part));
  const lowest = (values, period) => windows(values, period, part => Math.min(...part));
  const total = (values, period) => windows(values, period, part => part.reduce((sum, value) => sum+value, 0));
  const typical = points => points.map(p => (p.high+p.low+p.close)/3);
  const change = (values, back) => values.map((value, i) => i < back || value === null || values[i-back] === null ? null : value-values[i-back]);
  // Wilder's smoothing.
  const rma = (values, period) => ema(values, period, 1/period);
  const trueRange = points => points.map((p, i) => i ? Math.max(p.high-p.low, Math.abs(p.high-points[i-1].close), Math.abs(p.low-points[i-1].close)) : p.high-p.low);
  const atr = (points, period) => rma(trueRange(points), period);
  // Position of the close inside the bar's range, from -1 (low) to 1 (high).
  const location = p => p.high === p.low ? 0 : (2*p.close-p.high-p.low)/(p.high-p.low);

  function envelope(closes, period, percent) {
    const middle = sma(closes, period);
    return {middle, upper: middle.map(v => v === null ? null : v*(1+percent/100)), lower: middle.map(v => v === null ? null : v*(1-percent/100))};
  }
  function priceChannel(points, period) {
    const upper = highest(points.map(p => p.high), period), lower = lowest(points.map(p => p.low), period);
    return {upper, lower, middle: zip(upper, lower, (a, b) => (a+b)/2)};
  }
  // A fractal is confirmed only after `side` later candles, so the newest ones are never marked.
  function fractals(points, side) {
    const pick = (key, beats) => points.map((p, i) => i >= side && i < points.length-side &&
      points.slice(i-side, i+side+1).every((other, n) => n === side || beats(p[key], other[key])));
    return {top: pick('high', (a, b) => a > b), bottom: pick('low', (a, b) => a < b)};
  }
  function sar(points, start, step, maximum) {
    const result = points.map(() => null);
    if (points.length < 2) return result;
    let rising = points[1].close >= points[0].close;
    let value = rising ? points[0].low : points[0].high, extreme = rising ? points[1].high : points[1].low, speed = start;
    result[1] = value;
    for (let i = 2; i < points.length; i++) {
      const p = points[i];
      value += speed*(extreme-value);
      // The stop may not move inside the two previous candles.
      value = rising ? Math.min(value, points[i-1].low, points[i-2].low) : Math.max(value, points[i-1].high, points[i-2].high);
      if (rising ? p.low < value : p.high > value) {
        rising = !rising; value = extreme; extreme = rising ? p.high : p.low; speed = start;
      } else if (rising ? p.high > extreme : p.low < extreme) {
        extreme = rising ? p.high : p.low; speed = Math.min(maximum, speed+step);
      }
      result[i] = value;
    }
    return result;
  }
  // Volume weighted price that restarts whenever the key changes; a null key is not drawn.
  function vwap(points, keys) {
    let key, amount = 0, volume = 0;
    return points.map((p, i) => {
      if (keys[i] !== key) { key = keys[i]; amount = 0; volume = 0; }
      if (key === null) return null;
      amount += (p.high+p.low+p.close)/3*p.volume; volume += p.volume;
      return volume > 0 ? amount/volume : null;
    });
  }
  // Volume per price band, each candle spread evenly over its own range.
  function profile(points, rows) {
    if (!points.length) return [];
    const low = Math.min(...points.map(p => p.low)), high = Math.max(...points.map(p => p.high)), size = (high-low)/rows || 1;
    const bands = [...Array(rows)].map((_, i) => ({low: low+i*size, high: low+(i+1)*size, volume: 0}));
    for (const p of points) {
      if (p.high === p.low) { bands[Math.min(rows-1, Math.floor((p.low-low)/size))].volume += p.volume; continue; }
      for (const band of bands) {
        const overlap = Math.min(p.high, band.high)-Math.max(p.low, band.low);
        if (overlap > 0) band.volume += p.volume*overlap/(p.high-p.low);
      }
    }
    return bands;
  }
  function percentB(closes, period, width) {
    const {upper, lower} = bollinger(closes, period, width);
    return closes.map((close, i) => upper[i] === null || upper[i] === lower[i] ? null : (close-lower[i])/(upper[i]-lower[i]));
  }
  function bandwidth(closes, period, width) {
    const {upper, lower, middle} = bollinger(closes, period, width);
    return middle.map((mean, i) => mean ? (upper[i]-lower[i])/mean*100 : null);
  }
  function stochastic(points, period, smooth, signal) {
    const high = highest(points.map(p => p.high), period), low = lowest(points.map(p => p.low), period);
    const k = sma(points.map((p, i) => high[i] === null || high[i] === low[i] ? null : (p.close-low[i])/(high[i]-low[i])*100), smooth);
    return {k, d: sma(k, signal)};
  }
  function stochRsi(closes, rsiPeriod, period, smooth, signal) {
    const base = rsi(closes, rsiPeriod), high = highest(base, period), low = lowest(base, period);
    const k = sma(base.map((v, i) => high[i] === null || high[i] === low[i] ? null : (v-low[i])/(high[i]-low[i])*100), smooth);
    return {k, d: sma(k, signal)};
  }
  function williamsR(points, period) {
    const high = highest(points.map(p => p.high), period), low = lowest(points.map(p => p.low), period);
    return points.map((p, i) => high[i] === null || high[i] === low[i] ? null : (p.close-high[i])/(high[i]-low[i])*100);
  }
  const momentum = (closes, period) => change(closes, period);
  const roc = (closes, period) => closes.map((close, i) => i < period ? null : (close/closes[i-period]-1)*100);
  const disparity = (closes, period) => zip(closes, sma(closes, period), (close, mean) => close/mean*100);
  function massIndex(points, smooth, period) {
    const once = ema(points.map(p => p.high-p.low), smooth), twice = ema(once, smooth);
    return total(zip(once, twice, (a, b) => b === 0 ? 1 : a/b), period);
  }
  // Difference of two averages as a percentage of the longer one, for prices or volumes.
  const oscillator = (values, fast, slow) => zip(ema(values, fast), ema(values, slow), (a, b) => b === 0 ? 0 : (a-b)/b*100);
  function intradayIntensity(points, period) {
    return zip(total(points.map(p => location(p)*p.volume), period), total(points.map(p => p.volume), period),
      (intensity, volume) => volume === 0 ? null : intensity/volume*100);
  }
  function adLine(points) {
    let sum = 0;
    return points.map(p => sum += location(p)*p.volume);
  }
  function chaikin(points, fast, slow) {
    const line = adLine(points);
    return zip(ema(line, fast), ema(line, slow), (a, b) => a-b);
  }
  function trix(closes, period) {
    const smoothed = ema(ema(ema(closes.map(Math.log), period), period), period);
    return change(smoothed, 1).map(v => v === null ? null : v*10000);
  }
  function dmi(points, period, smooth) {
    const up = points.map((p, i) => i ? p.high-points[i-1].high : null), down = points.map((p, i) => i ? points[i-1].low-p.low : null);
    const range = rma(trueRange(points).map((v, i) => i ? v : null), period);
    const side = (mine, other) => zip(rma(zip(mine, other, (a, b) => a > b && a > 0 ? a : 0), period), range, (move, r) => r === 0 ? 0 : 100*move/r);
    const plus = side(up, down), minus = side(down, up);
    return {plus, minus, adx: rma(zip(plus, minus, (a, b) => 100*Math.abs(a-b)/(a+b || 1)), smooth)};
  }
  function cci(points, period) {
    const price = typical(points), mean = sma(price, period);
    return price.map((value, i) => {
      if (mean[i] === null) return null;
      const deviation = price.slice(i-period+1, i+1).reduce((sum, v) => sum+Math.abs(v-mean[i]), 0)/period;
      return deviation === 0 ? 0 : (value-mean[i])/(0.015*deviation);
    });
  }
  function mfi(points, period) {
    const price = typical(points);
    const flow = side => price.map((v, i) => i ? (side*(v-price[i-1]) > 0 ? v*points[i].volume : 0) : null);
    return zip(total(flow(1), period), total(flow(-1), period), (up, down) => down === 0 ? (up === 0 ? 50 : 100) : 100-100/(1+up/down));
  }
  function obv(points) {
    let sum = 0;
    return points.map((p, i) => sum += i ? Math.sign(p.close-points[i-1].close)*p.volume : 0);
  }
  // RSI built on the change over `back` candles instead of one.
  function rmi(closes, period, back) {
    const moves = change(closes, back);
    const side = sign => rma(moves.map(v => v === null ? null : Math.max(0, sign*v)), period);
    return zip(side(1), side(-1), (up, down) => down === 0 ? (up === 0 ? 50 : 100) : 100-100/(1+up/down));
  }
  const api = {sma, ema, rsi, macd, bollinger, ichimoku, supertrend, atr, envelope, priceChannel, fractals, sar, vwap, profile,
    percentB, bandwidth, stochastic, stochRsi, williamsR, momentum, roc, disparity, massIndex, oscillator, intradayIntensity,
    adLine, chaikin, trix, dmi, cci, mfi, obv, rmi};
  if (typeof module !== 'undefined') module.exports = api; else window.ChartIndicators = api;
})();
