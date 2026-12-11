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
const old = settings({interval:'5', minute:'5', type:'line', ma:false, rsi:'yes'});
assert.deepEqual([old.interval, old.type, old.ma, old.rsi, old.lines.length], ['5','line',false,true,4]);
const broken = settings({interval:'7', lines:[{on:false, period:0, color:'red'}, null, {period:33, color:'#ABCDEF'}]});
assert.equal(broken.interval, '1d');
assert.deepEqual(broken.lines[0], {on:false, period:5, color:'#1b9c67'});
assert.deepEqual([broken.lines[2].period, broken.lines[2].color], [33,'#ABCDEF']);
