const assert = require('node:assert/strict');
const I = require('../web/static/chart_indicators.js');
const {settings, futureTimes} = require('../web/static/stock_chart.js');
const near = (a, b) => assert.ok(Math.abs(a-b) < 1e-7, a+' != '+b);
const up = [...Array(125)].map((_, i) => 100+i);

assert.deepEqual(I.sma([1,2,3,null,4,6], 2), [null,1.5,2.5,null,null,5]);
assert.equal(I.sma(up, 120).at(-1), 164.5);
assert.deepEqual([10,11].map(i => I.ema(Array(40).fill(100), 12)[i]), [null,100]);
const wilder = I.rsi([44.34,44.09,44.15,43.61,44.33,44.83,45.10,45.42,45.84,46.08,45.89,46.03,45.61,46.28,46.28], 14);
assert.ok(wilder.slice(0,14).every(value => value === null)); near(wilder[14], 70.4641350211);
assert.equal(I.rsi(Array(40).fill(5), 14).at(-1), 50);
assert.equal(I.rsi(up, 14).at(-1), 100); assert.equal(I.rsi([...up].reverse(), 14).at(-1), 0);
const macd = I.macd(up, 12, 26, 9);
assert.equal(macd.signal[32], null); near(macd.macd[33], 7); near(macd.signal[33], 7); near(macd.histogram[33], 0);

const band = I.bollinger([2,4,4,4,5,5,7,9], 8, 2);
assert.equal(band.upper[6], null); near(band.middle[7], 5); near(band.upper[7], 9); near(band.lower[7], 1);

const bars = up.map(close => ({high:close+1, low:close-1, close}));
const cloud = I.ichimoku(bars, 9, 26, 52);
assert.equal(cloud.turn[7], null); assert.equal(cloud.turn[8], 104); assert.equal(cloud.standard[25], 112.5);
assert.equal(cloud.leading1.length, 150); assert.equal(cloud.leading1[49], null); assert.equal(cloud.leading1[50], (121+112.5)/2);
assert.equal(cloud.leading2[75], null); assert.equal(cloud.leading2[76], 125.5);
assert.equal(cloud.lagging[0], 125); assert.equal(cloud.lagging[100], null);
assert.deepEqual(I.ichimoku([], 9, 26, 52).leading1, []);

// Rising then falling: one flip up, one flip down, line below the price while rising.
const path = [...up.slice(0,60), ...up.slice(0,60).reverse()].map(close => ({high:close+1, low:close-1, close}));
const trend = I.supertrend(path, 10, 3);
assert.equal(trend.line[8], null); assert.equal(trend.line[9], 109+6);
assert.equal(trend.direction[40], 1); assert.ok(trend.line[40] < path[40].close);
assert.equal(trend.direction.at(-1), -1); assert.ok(trend.line.at(-1) > path.at(-1).close);
// No lookahead: values for a shorter history are identical.
const prefix = I.supertrend(path.slice(0,70), 10, 3);
assert.deepEqual(prefix.line, trend.line.slice(0,70));

assert.deepEqual(futureTimes('2026-12-11', '1d', 2), ['2026-12-14','2026-12-15']);
assert.deepEqual(futureTimes('2026-12-07', '1w', 1), ['2026-12-14']);
assert.deepEqual(futureTimes('2026-12-31', '1M', 2), ['2027-01-01','2027-02-01']);
assert.deepEqual(futureTimes('2026-01-02', '1y', 1), ['2027-01-02']);
assert.deepEqual(futureTimes(600, '5', 2), [900,1200]);

const initial = settings(null);
assert.deepEqual(initial.lines.map(line => line.period), [5,20,60,120]);
assert.equal(initial.ichimoku, false);
assert.deepEqual([initial.volume, initial.adjusted, initial.extremes, initial.logScale], [true,true,true,false]);
assert.equal(initial.params.stochastic.period, 14);
const tuned = settings({params:{cci:{period:33}, sar:{step:5}, atr:{period:2.5}, none:{a:1}}, emaLines:[{period:9}], obv:true});
assert.deepEqual([tuned.params.cci.period, tuned.params.sar.step, tuned.params.atr.period, tuned.emaLines[0].period, tuned.obv], [33,.02,14,9,true]);
const old = settings({interval:'5', minute:'5', type:'line', ma:false, rsi:'yes'});
assert.deepEqual([old.interval, old.type, old.ma, old.rsi, old.lines.length], ['5','line',false,true,4]);
const broken = settings({interval:'7', lines:[{on:false, period:0, color:'red'}, null, {period:33, color:'#ABCDEF'}]});
assert.equal(broken.interval, '1d');
assert.deepEqual(broken.lines[0], {on:false, period:5, color:'#1b9c67'});
assert.deepEqual([broken.lines[2].period, broken.lines[2].color], [33,'#ABCDEF']);

// Hand calculations for the remaining indicators.
const candle = (open, high, low, close, volume, time) => ({open, high, low, close, volume, time});
const five = [candle(1,3,1,2,10), candle(2,4,2,4,20), candle(4,6,3,3,30), candle(3,5,2,5,40), candle(5,7,4,6,50)];
assert.deepEqual(I.obv(five), [0,20,-10,30,80]);
assert.deepEqual(I.adLine(five), [0,20,-10,30,30+(12-11)/3*50]);
assert.deepEqual(I.momentum([1,2,4,8], 2), [null,null,3,6]);
assert.deepEqual(I.roc([10,11,22], 2), [null,null,120.00000000000001]);
assert.deepEqual(I.disparity([2,4], 2), [null,4/3*100]);
assert.equal(I.williamsR(five, 5)[4], (6-7)/6*100);
near(I.stochastic(five, 5, 1, 1).k[4], 5/6*100);
assert.equal(I.envelope([10,10], 2, 10).upper[1], 11);
assert.deepEqual(I.priceChannel(five, 5), {upper:[null,null,null,null,7], lower:[null,null,null,null,1], middle:[null,null,null,null,4]});
assert.deepEqual(I.fractals([1,2,5,2,1].map(h => ({high:h, low:-h})), 2), {top:[false,false,true,false,false], bottom:[false,false,true,false,false]});
assert.deepEqual(I.vwap(five, [null,'a','a','b','b']).slice(0,3), [null, 10/3, (10/3*20+4*30)/50]);
const shares = I.profile(five, 6);
near(shares.reduce((sum, b) => sum+b.volume, 0), 150); near(shares[0].volume, 5); near(shares[5].volume, 50/3);
assert.equal(I.percentB([2,4,4,4,5,5,7,9], 8, 2)[7], 1); near(I.bandwidth([2,4,4,4,5,5,7,9], 8, 2)[7], 160);
near(I.cci(five, 3)[2], (4-(2+10/3+4)/3)/(0.015*[2,10/3,4].reduce((s, v) => s+Math.abs(v-(2+10/3+4)/3)/3, 0)));
assert.equal(I.mfi(bars, 14).at(-1), 100); assert.equal(I.rmi(up, 14, 5).at(-1), 100);
assert.equal(I.atr(bars, 14).at(-1), 2);
const trend2 = I.dmi(bars, 14, 14); near(trend2.plus.at(-1), 50); assert.equal(trend2.minus.at(-1), 0); near(trend2.adx.at(-1), 100);
near(I.massIndex(bars, 9, 25).at(-1), 25); near(I.oscillator(Array(40).fill(7), 5, 10).at(-1), 0);
assert.equal(I.intradayIntensity(bars.map(b => ({...b, volume:5})), 21).at(-1), 0);
assert.equal(I.chaikin(bars.map(b => ({...b, volume:5})), 3, 10).at(-1), 0);
assert.ok(I.trix(up, 18).at(-1) > 0); assert.equal(I.stochRsi(Array(60).fill(1), 14, 14, 3, 3).k.at(-1), null);
const stop = I.sar(path, .02, .02, .2);
assert.ok(stop[40] < path[40].low); assert.ok(stop.at(-1) > path.at(-1).high);
assert.deepEqual(I.sar(path.slice(0,70), .02, .02, .2), stop.slice(0,70));

// Every listed indicator draws aligned finite values or gaps on a long and on an empty history.
const {INDICATORS, OPTIONS} = require('../web/static/chart_registry.js');
assert.equal(INDICATORS.filter(item => item.place === 'top').length, 12);
assert.equal(INDICATORS.filter(item => item.place === 'bottom').length, 25);
assert.equal(OPTIONS.length, 10);
assert.equal(new Set(INDICATORS.map(item => item.key)).size, INDICATORS.length);
const history = [...Array(300)].map((_, i) => candle(100+Math.sin(i)*3, 108+Math.sin(i/7)*9, 90+Math.sin(i/7)*9, 100+Math.sin(i/3)*6, 1000+i, 1796000000+i*300));
const context = {prefs:settings(null), more:false, minute:true, anchor:(history[10].time-32400)*1000, up:'u', down:'d', histogramColor:() => 'c'};
for (const item of INDICATORS) for (const data of [history, [], history.slice(0,3)]) {
  const result = item.draw(data, context.prefs.params[item.key], context);
  for (const series of result.series) {
    assert.ok(series.values.length >= data.length, item.key);
    assert.ok(series.values.every(v => v === null || v === undefined || Number.isFinite(v)), item.key);
  }
  if (data === history && !['profile','fractal'].includes(item.key)) assert.ok(result.series.every(s => s.values.some(Number.isFinite)), item.key);
}
assert.deepEqual(INDICATORS.filter(item => item.format === 'volume').map(item => item.key), ['volume','chaikin','ad','obv']);
const {volumeLabel} = require('../web/static/stock_chart.js');
assert.deepEqual([-5, -20000, -200000000].map(volumeLabel), ['-5','-2.0만','-2.0억']);
const {countdownText} = require('../web/static/stock_chart.js');
assert.equal(countdownText(32400+1000, '5', 935), '01:05');
assert.equal(countdownText(32400+1000, '5', 1000), ''); assert.equal(countdownText(32400+1000, '5', 100), '');
