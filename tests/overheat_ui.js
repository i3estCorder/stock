const assert = require('node:assert/strict'), vm = require('node:vm'), fs = require('node:fs');
const {DAYS, ITEMS, state, outcome, spaced, past, summary, analyze, shown, trend} = require('../web/static/overheat.js');
const I = require('../web/static/chart_indicators.js');

// Limits belong to the stretched side.
for (const [k, low, high] of [[0, 30, 70], [1, 20, 80], [2, -100, 100], [3, 0, 1]])
  assert.deepEqual([low, low+.01, high-.01, high, null].map(value => state(ITEMS[k], value)), ['low', 'normal', 'normal', 'high', null]);
// Exactly at a limit apart from a calculation error, and truly just inside it.
assert.deepEqual([20.0000000000002, 79.9999999999998, 20.00001, 79.99999].map(value => state(ITEMS[1], value)), ['low', 'high', 'normal', 'normal']);
assert.equal(shown({...ITEMS[1], value:20.0000000000002, state:'low'}), '20.00');
assert.deepEqual([[0, 69.996], [0, 70], [0, 53.049], [3, .9996], [3, -.0004], [1, null]].map(([k, value]) => shown({...ITEMS[k], value, state:state(ITEMS[k], value)})),
  ['69.996', '70.00', '53.05', '0.9996', '-0.000', '없음']);
assert.equal(summary(['low', 'low', 'low', 'normal']), '침체 3/4');
assert.equal(summary(['low', 'low', null, 'normal']), '침체 2/3');
assert.equal(summary(['low', 'high', 'high', 'normal']), '침체 1/4, 과열 2/4');
assert.equal(summary(['normal', null, 'normal', 'normal']), '보통');
assert.equal(summary([null, null, null, null]), '없음');
assert.deepEqual([.05, -.05, 0, null].map(trend), ['200일선: 위 (+5.0%)', '200일선: 아래 (-5.0%)', '200일선: 같음 (0.0%)', '200일선: 없음 (일봉 200개 미만)']);

// Day 20 is within 20 trading days of day 0, day 21 is not. Skipped days do not extend the wait.
assert.deepEqual(spaced([0, 1, 20, 21, 41, 42]), [0, 21, 42]);

const flat = Array(100).fill(100);
assert.deepEqual(outcome(flat, [0, 1, 2, 79, 80, 99], 20), {count:4});
assert.deepEqual([4, 5, 9, 10].map(n => outcome(flat, [...Array(n).keys()], 20)).map(r => [r.count, r.median, r.few]),
  [[4, undefined, undefined], [5, 0, true], [9, 0, true], [10, 0, false]]);
const closes = [100, 100, 100, 100, 100, 100, 110, 90, 120, 100, 130, 104];
assert.deepEqual(outcome(closes, [0, 1, 2, 3, 4, 5], 6), {count:6, median:(1.04-1 + 1.1-1)/2, rose:4/6, few:true});

// Both sides at once are compared separately; more indicators on the same side also count.
const N = 'normal', L = 'low', H = 'high';
const states = Array.from({length:200}, () => [N, N, N, N]);
states[0] = [L, null, N, N];
states[30] = [L, L, N, N];
states[40] = [L, N, N, N];
states[60] = [H, N, N, N];
states[199] = [L, H, N, N];
const table = past(Array(200).fill(100), states);
assert.deepEqual(table.map(t => [t.ahead, t.rows.map(r => [r.label, r.count])]), [
  [20, [['침체 1개 이상이던 날', 1], ['과열 1개 이상이던 날', 1], ['평소 (모든 날)', 179]]],
  [60, [['침체 1개 이상이던 날', 1], ['과열 1개 이상이던 날', 1], ['평소 (모든 날)', 139]]]]);
states[199] = [L, L, L, L];
assert.equal(past(Array(200).fill(100), states)[0].rows[0].label, '침체 4개이던 날');
states[199] = [L, null, L, L];
assert.deepEqual(past(Array(200).fill(100), states), []);
states[199] = [N, N, N, N];
assert.deepEqual(past(Array(200).fill(100), states), []);

// A repeatable random walk.
let seed = 7;
const random = () => (seed = seed*16807 % 2147483647)/2147483647;
let price = 100;
const bars = Array.from({length:1400}, (_, i) => {
  price *= 1+(random()-.5)*.04;
  return {time:new Date(Date.UTC(2020, 0, 1+i)).toISOString().slice(0, 10), high:price*1.01, low:price*.99, close:price};
});
const last = bars.at(-2).time, wild = {...bars.at(-1), high:9999, low:1, close:9999};
const result = analyze(bars, last), plain = value => JSON.stringify(value);
assert.equal(result.to, last);
assert.equal(result.days, DAYS);
// Older bars, and an unfinished bar with any price, change nothing.
assert.equal(plain(analyze([...bars.slice(-1000, -1), wild], last)), plain(result));
// The state of a day never depends on what came later.
for (const end of [300, 700, 1100]) {
  const cut = bars.slice(0, end), then = analyze(cut, cut.at(-1).time), full = analyze(bars.slice(0, end+200), cut.at(-1).time);
  assert.equal(plain(then), plain(full));
  const close = cut.slice(-DAYS).map(p => p.close);
  assert.equal(then.items[0].value, I.rsi(close, 14).at(-1));
}
assert.equal(analyze([], last), null);
const young = analyze(bars.slice(0, 16), last);
assert.deepEqual(young.items.map(item => item.value === null), [false, false, true, true]);
assert.deepEqual([young.missing, young.gap, young.past], [true, null, []]);
assert.equal(analyze(bars.slice(0, 1), last).summary, '없음');

// The page.
class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.dataset = {}; }
  append(...nodes) { this.children.push(...nodes); }
  get text() { return [this.textContent, ...this.children.map(child => child.text)].filter(Boolean).join(' '); }
}
async function open(answer) {
  const elements = {}, get = id => elements[id] ??= new Node('div'), requests = [];
  get('stock-page').dataset.symbol = 'ABC';
  get('overheat-now').hidden = true;
  vm.runInNewContext(fs.readFileSync(require.resolve('../web/static/overheat.js'), 'utf8'), {window:{ChartIndicators:I},
    document:{createElement: tag => new Node(tag), getElementById:get},
    async fetch(url) { requests.push(url); return {ok:!!answer, json:async () => answer}; }});
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(requests, ['/api/stocks/ABC/candles?interval=1d']);
  return get;
}
(async () => {
  let get = await open(null);
  assert.match(get('overheat-status').textContent, /가져오지 못했습니다/);
  assert.equal(get('overheat-now').hidden, true);
  // A long fall ends with every indicator low.
  const falling = bars.slice(0, 300).map((p, i) => i < 280 ? p : {...p, high:p.high*.97**(i-279), low:p.low*.97**(i-279), close:p.close*.97**(i-279)});
  get = await open({points:falling, completed:falling.at(-1).time, more:true});
  assert.match(get('overheat-summary').textContent, /^침체 [1-4]\/4$/);
  assert.match(get('overheat-status').text, /일부만/);
  assert.equal(get('overheat-items').children.length, 4);
  assert.match(get('overheat-past').text, /20거래일 뒤 .*평소 \(모든 날\).*60거래일 뒤/);
  assert.equal(get('overheat-past').hidden, false);
  get = await open({points:bars.slice(0, 16), completed:last, more:false});
  assert.match(get('overheat-items').text, /없음/);
  assert.match(get('overheat-past-note').textContent, /계산할 수 없는/);
  assert.equal(get('overheat-past').hidden, true);
  console.log('overheat ui ok');
})().catch(error => { console.error(error); process.exitCode = 1; });
