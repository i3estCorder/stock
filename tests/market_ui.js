const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
const source = fs.readFileSync('web/static/market.js', 'utf8');

// Pure helpers.
const view = require('../web/static/market.js');
assert.equal(view.percent(.1234), '+12.3%');
assert.equal(view.percent(-.00001), '0.0%');
assert.equal(view.percent(null), '-');
assert.equal(view.share(.456), '46%');
assert.equal(view.money(2.5e12), '$2.50T');
assert.equal(view.money(3.21e9), '$3.2B');
assert.equal(view.color(null, '1m'), '#d5dbe3');
assert.equal(view.color(0, '1m'), 'rgb(233,237,243)');
assert.equal(view.color(.2, '1m'), 'rgb(214,40,57)');
assert.equal(view.color(-.5, '1m'), 'rgb(27,100,218)');
assert.equal(view.color(.05, '1w'), view.color(.5, '1y'));
assert.ok(view.strong(.1, '1m') && view.strong(-.1, '1m') && !view.strong(.01, '1m') && !view.strong(null, '1m'));
// The label color always takes the better of white and dark text; never below 4:1 across the range.
const dark = view.luminance(view.DARK);
for (let step = -100; step <= 100; step++) {
  const value = step / 1000, rgb = view.color(value, '1m').match(/\d+/g).map(Number), background = view.luminance(rgb);
  const used = view.strong(value, '1m') ? view.contrast(background, 1) : view.contrast(background, dark);
  assert.ok(used >= Math.max(view.contrast(background, 1), view.contrast(background, dark)) - 1e-9);
  assert.ok(used >= 4, `contrast ${used.toFixed(2)} at ${value}`);
}

const items = [6, 6, 4, 3, 2, 2, 1].map((size, i) => ({ id: i, size })).concat({ id: 'zero', size: 0 });
const boxes = view.treemap(items, 10, 20, 600, 400);
assert.equal(boxes.length, 7, 'zero sized items are dropped');
const area = boxes.reduce((a, box) => a + box.width * box.height, 0);
assert.ok(Math.abs(area - 600 * 400) < 1e-6);
for (const box of boxes) {
  assert.ok(Math.abs(box.width * box.height - box.item.size / 24 * 240000) < 1e-6, 'area follows size');
  assert.ok(box.x >= 10 - 1e-9 && box.y >= 20 - 1e-9 && box.x + box.width <= 610 + 1e-6 && box.y + box.height <= 420 + 1e-6);
}
for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
  const a = boxes[i], b = boxes[j];
  const overlap = Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x) > 1e-6 && Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y) > 1e-6;
  assert.ok(!overlap, 'tiles do not overlap');
}
assert.ok(Math.max(...boxes.map(box => Math.max(box.width / box.height, box.height / box.width))) < 4, 'squarified tiles stay near square');
assert.deepEqual(view.treemap([], 0, 0, 10, 10), []);
assert.deepEqual(view.treemap([{ size: 1 }], 0, 0, 0, 10), []);

// Page behavior with a mock DOM.
class Node {
  constructor(tag) { this.tagName = (tag || 'div').toUpperCase(); this.children = []; this.style = {}; this.events = {}; this.attributes = {}; this.className = ''; this.textContent = ''; this.clientWidth = 900; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  setAttribute(key, value) { this.attributes[key] = value; }
  addEventListener(key, action) { this.events[key] = action; }
  click() { this.events.click(); }
}
const text = node => node.textContent + node.children.map(text).join(' ');
const all = (node, test, out = []) => { if (test(node)) out.push(node); node.children.forEach(child => all(child, test, out)); return out; };
const stock = (symbol, sector, cap, r) => ({ symbol, name: symbol + ' 회사', sector, market_cap: cap, return_1m: r, return_1w: r / 4, return_1y: r * 3 });
const answer = {
  session: '2026-12-11', complete: true, without_cap: 1,
  market: { count: 4, returns: { '1w': .01, '1m': -.0651 }, rising: { '1w': .5, '1m': .25 }, above_sma200: .48, near_high: 13, near_low: 33 },
  sectors: [
    { sector: '정보기술', count: 2, returns: { '1w': .02, '1m': -.096 }, rising: { '1m': .5 }, above_sma200: .4, near_high: 1, near_low: 2 },
    { sector: '에너지', count: 1, returns: { '1w': -.01, '1m': .03 }, rising: { '1m': 1 }, above_sma200: 1, near_high: 0, near_low: 0 },
    { sector: '기타', count: 1, returns: { '1w': null, '1m': null }, rising: {}, above_sma200: null, near_high: 0, near_low: 0 },
  ],
  stocks: [stock('AAA', '정보기술', 3e12, -.12), stock('BBB', '정보기술', 1e11, .01), stock('CCC', '에너지', 5e11, .03), stock('DDD', '', null, .2), { ...stock('BBB.B', '정보기술', 9e10, .01), duplicate: true }],
};
function page(search, respond) {
  const ids = {}, calls = [], urls = [];
  const context = {
    document: { getElementById: id => ids[id] ??= new Node(), createElement: tag => new Node(tag) },
    location: { search, pathname: '/market' }, history: { replaceState: (a, b, url) => urls.push(url) },
    URLSearchParams, innerWidth: 1200, addEventListener() {}, setTimeout, clearTimeout, Number, Math,
    fetch: async url => { calls.push(url); return respond(url); },
  };
  ids['market-results'] = new Node(); ids['market-results'].hidden = true;
  vm.runInNewContext(source, context);
  return { ids, calls, urls };
}
const ok = body => ({ ok: true, json: async () => body });
const settle = () => new Promise(resolve => setTimeout(resolve, 0));

(async () => {
  let view1 = page('?period=bad&index=DOW', () => ok(answer));
  await settle();
  const { ids, calls, urls } = view1;
  assert.deepEqual(calls, ['/api/market'], 'invalid query falls back to all stocks');
  assert.equal(ids['market-results'].hidden, false);
  assert.match(ids['market-status'].textContent, /2026-12-11 종가 기준\. 종목 4개\./);
  const periodButtons = ids['market-periods'].children;
  assert.deepEqual(periodButtons.map(b => b.textContent), ['1주', '1개월', '3개월', '6개월', '1년']);
  assert.equal(periodButtons[1].attributes['aria-pressed'], 'true');
  assert.match(text(ids['market-summary']), /1개월 수익률 -6.5%/);
  assert.match(text(ids['market-summary']), /52주 저점 근접 33개/);
  // Sectors sorted by the period return, empty values last.
  const sectors = ids['market-sectors'].children;
  const rows = sectors.map(s => s.children[0]);
  rows[1].click();
  assert.equal(rows[1].attributes['aria-expanded'], 'true');
  assert.equal(sectors[1].children[1].hidden, false);
  assert.deepEqual(all(sectors[1].children[1], el => el.href?.startsWith('/stocks/')).map(el => el.href),
    ['/stocks/AAA','/stocks/BBB']);
  assert.deepEqual(view.leaders([1,3,4,7,6,2,5].map(n=>stock(String(n),'IT',n,0)), 'IT').map(s=>s.symbol),
    ['7','6','5','4','3']);
  assert.deepEqual(rows.map(row => row.children[0].children[0].textContent), ['에너지', '정보기술', '기타']);
  assert.equal(sectors[1].children[1].children[1].href, '/screener?sector=%EC%A0%95%EB%B3%B4%EA%B8%B0%EC%88%A0');
  assert.equal(rows[1].children[1].children[0].style.right, '50%');
  assert.equal(rows[1].children[1].children[0].style.width, '50%');
  assert.equal(rows[0].children[1].children[0].style.width, (0.03 / 0.096 * 50) + '%');
  assert.match(rows[1].children[3].textContent, /상승 50%, 200일선 위 40%, 고점 근접 1개, 저점 근접 2개/);
  assert.equal(rows[2].children[2].textContent, '-');
  // Heat map: stocks without a cap are left out and mentioned.
  const tiles = all(ids['market-heatmap'], node => node.tagName === 'A');
  assert.deepEqual(tiles.map(tile => tile.href).sort(), ['/stocks/AAA', '/stocks/BBB', '/stocks/CCC']);
  assert.ok(tiles.every(tile => tile.title.includes('1개월')));
  assert.match(ids['heatmap-excluded'].textContent, /1개 종목은 히트맵.*BBB\.B/);
  assert.equal(ids['heatmap-scale'].children.length, 5);
  const aaa = tiles.find(tile => tile.href === '/stocks/AAA');
  assert.equal(aaa.style.background, view.color(-.12, '1m'));
  assert.ok(aaa.className.includes('strong'));

  // Period change redraws without a new request and updates the URL.
  periodButtons[4].click();
  assert.equal(calls.length, 1);
  assert.equal(urls.at(-1), '?period=1y');
  assert.equal(ids['market-periods'].children[4].attributes['aria-pressed'], 'true');
  assert.equal(all(ids['market-heatmap'], node => node.href === '/stocks/AAA')[0].style.background, view.color(-.36, '1y'));
  // Index change asks the server again and keeps the period.
  ids['market-indices'].children[2].click();
  await settle();
  assert.equal(calls.at(-1), '/api/market?index=NASDAQ100');
  assert.equal(urls.at(-1), '?period=1y&index=NASDAQ100');
  assert.equal(ids['market-sectors'].children[0].children[1].children[1].href.includes('index=NASDAQ100'), true);
  ids['market-indices'].children[0].click(); ids['market-periods'].children[1].click();
  await settle();
  assert.equal(urls.at(-1), '/market', 'default state clears the query');

  // Query restores state.
  const restored = page('?period=1w&index=SP500', () => ok(answer));
  await settle();
  assert.deepEqual(restored.calls, ['/api/market?index=SP500']);
  assert.equal(restored.ids['market-periods'].children[0].attributes['aria-pressed'], 'true');
  assert.equal(restored.ids['market-indices'].children[1].attributes['aria-pressed'], 'true');

  // Empty snapshot and errors.
  const empty = page('', () => ok({ ...answer, stocks: [], sectors: [], market: { ...answer.market, count: 0 } }));
  await settle();
  assert.equal(empty.ids['market-results'].hidden, true);
  assert.match(empty.ids['market-status'].textContent, /스크리너 데이터가 아직 없습니다/);
  const failed = page('', () => ({ ok: false, json: async () => ({ detail: '지수는 SP500 또는 NASDAQ100만 고를 수 있습니다.' }) }));
  await settle();
  assert.equal(failed.ids['market-status'].textContent, '지수는 SP500 또는 NASDAQ100만 고를 수 있습니다.');
  const broken = page('', () => { throw new Error('연결 실패'); });
  await settle();
  assert.equal(broken.ids['market-status'].textContent, '연결 실패');
  const partial = page('', () => ok({ ...answer, complete: false }));
  await settle();
  assert.equal(partial.ids['market-status'].textContent, '2026-12-11 종가 기준, 수집 중이라 일부 값이 비어 있을 수 있습니다. 종목 4개.');
  const first = page('', () => ok({ ...answer, session: null, complete: false }));
  await settle();
  assert.equal(first.ids['market-status'].textContent, '수집 중이라 일부 값이 비어 있을 수 있습니다. 종목 4개.');
  console.log('market ui ok');
})().catch(error => { console.error(error); process.exit(1); });
