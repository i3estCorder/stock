const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
const view = require('../web/static/fair_value.js');
assert.equal(view.money(1234.5), '$1,234.50');
assert.equal(view.money(null), '-');
assert.equal(view.gap(110, 100), '현재가 대비 +10.0%');
assert.equal(view.gap(90, 100), '현재가 대비 -10.0%');
assert.equal(view.gap(null, 100), '');
assert.equal(view.multiple('per', 12.345), '12.35배');
assert.equal(view.multiple('fcf_yield', .031), '3.1%');
const dcf = { discount: .09, terminal: .025, years: 10 };
assert.match(view.dcfText({ ...dcf, growth: .118 }), /연 11.8%씩 늘어야.*순부채를 반영하지 않아/);
assert.match(view.dcfText({ ...dcf, growth: null, note: '금융사는 계산하지 않습니다.' }), /^역DCF: 금융사는 계산하지 않습니다. \(할인율 9.0%, 10년 뒤 영구 성장률 2.5%/);
assert.equal(view.dcfText(null), '');

class Node { constructor(tag) { this.tagName = tag; this.children = []; this.className = ''; this.textContent = ''; this.dataset = {}; }
  append(...n) { this.children.push(...n); } replaceChildren(...n) { this.children = n; } }
function page(respond) {
  const ids = {};
  const context = { document: { getElementById: id => ids[id] ??= new Node('div'), createElement: tag => new Node(tag) },
    encodeURIComponent, Number, Math, fetch: async () => respond() };
  ids['stock-page'] = new Node('div'); ids['stock-page'].dataset.symbol = 'NVDA';
  ids['value-body'] = new Node('div'); ids['value-body'].hidden = true;
  vm.runInNewContext(fs.readFileSync('web/static/fair_value.js', 'utf8'), context);
  return ids;
}
const settle = () => new Promise(resolve => setTimeout(resolve, 0));
const answer = { sector: '정보기술', session: '2026-12-11', price: 100, message: null, low: 60, high: 200, middle: 120,
  methods: [{ key: 'per', label: 'PER', own: 10, median: 30, price: 200, note: null },
            { key: 'pbr', label: 'PBR', own: 50, median: 5, price: 10, note: '섹터 중앙값과 5배 넘게 달라 요약 범위에서 뺐습니다.' },
            { key: 'fcf_yield', label: '잉여현금흐름 수익률', own: null, median: .03, price: null, note: '값이 없어 계산하지 않습니다.' }],
  dcf: { ...dcf, growth: .118, note: null } };
(async () => {
  let ids = page(() => ({ ok: true, json: async () => answer })); await settle();
  assert.equal(ids['value-status'].textContent, '정보기술 섹터 기준, 2026-12-11 종가 $100.00.');
  assert.equal(ids['value-body'].hidden, false);
  const cards = ids['value-summary'].children;
  assert.deepEqual(cards[0].children.map(n => n.textContent), ['섹터 배수 기준 중앙값', '$120.00', '현재가 대비 +20.0%']);
  const [per, pbr, fcf] = ids['value-rows'].children;
  assert.deepEqual(pbr.children[3].children.map(n => n.textContent), ['현재가 대비 -90.0%', '섹터 중앙값과 5배 넘게 달라 요약 범위에서 뺐습니다.']);
  assert.deepEqual(per.children.map(n => n.textContent), ['PER', '10.00배', '30.00배', '$200.00']);
  assert.equal(per.children[3].children[0].textContent, '현재가 대비 +100.0%');
  assert.equal(fcf.children[1].textContent, '-');
  assert.equal(fcf.children[3].children[0].textContent, '값이 없어 계산하지 않습니다.');
  assert.match(ids['value-dcf'].textContent, /연 11.8%/);
  ids = page(() => ({ ok: true, json: async () => ({ ...answer, low: null, high: null, middle: null }) })); await settle();
  assert.equal(ids['value-summary'].children[0].children[2].textContent, '계산할 수 있는 기준이 없습니다.');
  ids = page(() => ({ ok: true, json: async () => ({ message: '스크리너 대상 종목이 아니어서 섹터 순위를 계산하지 않습니다.' }) })); await settle();
  assert.equal(ids['value-body'].hidden, true);
  assert.match(ids['value-status'].textContent, /스크리너 대상/);
  ids = page(() => ({ ok: false, json: async () => ({ detail: '종목을 찾지 못했습니다.' }) })); await settle();
  assert.equal(ids['value-status'].textContent, '종목을 찾지 못했습니다.');
  console.log('fair value ui ok');
})().catch(error => { console.error(error); process.exit(1); });
