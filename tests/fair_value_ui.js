const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
const view = require('../web/static/fair_value.js');
assert.equal(view.money(1234.5), '$1,234.50');
assert.equal(view.money(null), '-');
assert.equal(view.money(-.21), '-$0.21');
assert.equal(view.gap(110, 100), '현재가 대비 +10.0%');
assert.equal(view.gap(90, 100), '현재가 대비 -10.0%');
assert.equal(view.gap(null, 100), '');
assert.equal(view.multiple('per', 12.345), '12.35배');
assert.equal(view.multiple('fcf_yield', .031), '3.1%');
const dcf = { discount: .09, terminal: .025, years: 10 };
assert.match(view.dcfText({ ...dcf, growth: .118 }), /연 11.8%씩 늘어야.*순부채를 반영하지 않아/);
assert.match(view.dcfText({ ...dcf, growth: null, note: '금융사는 계산하지 않습니다.' }), /^역DCF: 금융사는 계산하지 않습니다. \(할인율 9.0%, 10년 뒤 영구 성장률 2.5%/);
assert.equal(view.dcfText(null), '');

class Node { constructor(tag) { this.tagName = tag; this.children = []; this.className = ''; this.textContent = ''; this.dataset = {}; this.style={setProperty(){}}; }
  setAttribute() {}
  append(...n) { this.children.push(...n); } replaceChildren(...n) { this.children = n; } }
function page(respond, timers = []) {
  const ids = {};
  const context = { setTimeout: run => timers.push(run), quarterView:require('../web/static/quarters.js'), window:{addEventListener(name){ if (name === 'beforeprint') ids.listeners = (ids.listeners || 0) + 1; }}, document: { getElementById: id => ids[id] ??= new Node('div'), createElement: tag => new Node(tag) },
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
  assert.equal(ids['value-controls'].children[0].children.length, 3);
  for (const factor of [.5, 1.5]) {
    const adjusted = view.scenario(answer, factor);
    assert.equal(adjusted.high, answer.high * factor);
    assert.equal(adjusted.methods[0].price, 300 * factor);
    assert.equal(view.impliedPrice('fcf_yield', .06, .03 / factor, 100), 200 * factor);
  }
  const live = page(() => ({ok:true, json:async()=>({...answer,dcf:{...answer.dcf,cash:5,market_cap:100}})}));
  await settle();
  const panel = live['value-controls'].children[0];
  const dcfRow = live['range-rows'].children.find(row => row.children[0].textContent.startsWith('DCF'));
  const growthText = () => dcfRow.children[2].children[2].textContent;
  const initial = growthText();
  assert.equal(initial, '주가가 뜻하는 성장률 ' + view.percent(view.impliedGrowth(5,100,.09,.025,10)));
  for (const edge of ['min','max']) {
    for (const row of panel.children.slice(1,5)) {
      const slider = row.children[1];
      slider.value = slider[edge];
      slider.oninput();
    }
    assert.notEqual(growthText(), initial);
    const sentences = live['value-results'].children;
    assert.equal(sentences.length, 1);
    for (const sentence of sentences) assert.doesNotMatch(sentence.textContent, /NaN|Infinity/);
  }
  panel.children[5].onclick();
  assert.equal(panel.children[1].children[2].textContent,'100%');
  const rows = ids['range-rows'].children;
  assert.deepEqual(rows.map(row => row.children[0].textContent), ['섹터 PBR', '섹터 PER']);
  assert.match(ids['range-missing'].textContent, /잉여현금흐름/);
  const first = live['range-rows'].children.find(row => row.children[0].textContent === '섹터 PER');
  const factor = panel.children[1].children[1];
  factor.value = 50;
  factor.oninput();
  assert.equal(first.children[2].children[0].textContent, '$150.00');
  assert.equal(live['range-rows'].children[1], first);
  const scale = view.rangeScale([1, 90, 100, 110, 900], 100);
  assert.equal(scale.at(1), scale.at(100/3));
  assert.equal(scale.at(900), scale.at(300));
  assert.equal(scale.current, scale.at(100));
  assert.equal(view.rangeScale([10], 10).current, 50);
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
  const residual = {equity:500, market_cap:1000, shares:10, roe:.734, payout:.2, cost:.09, years:10, price:100};
  const regression = {price:120, predicted:1200, market_cap:1000, n:42, variables:['log_equity','log_income','loss_log_income','leverage'], r2:.817, top:.25};
  ids = page(() => ({ok:true,json:async()=>({...answer,dcf:null,residual,regression})}));
  await settle();
  const bank = ids['value-controls'].children[0].children;
  assert.equal(bank[2].children[1].max, 74);
  assert.equal(bank[4].children[2].textContent, '10년');
  assert.match(ids['value-regression'].textContent, /42개.*제외 예측 설명력 R² 0.82.*25.0%/);
  assert.match(view.regressionText({...regression, h_ii:.4}), /회계 수치가 특이한 종목이라 회귀 값이 불안정합니다/);
  assert.doesNotMatch(view.regressionText({...regression, h_ii:15/42}), /불안정/);
  assert.equal(ids['value-rows'].children.at(-1).children[3].textContent, '$120.00');
  for (const edge of ['min','max']) {
    for (const row of bank.slice(2,5)) {
      const input = row.children[1];
      input.value = input[edge];
      input.oninput();
    }
    assert.equal(ids['value-results'].children.length, 2);
    assert.match(ids['value-results'].children[1].textContent, /자본비용/);
    assert.match(ids['value-results'].children[0].textContent, /잔여이익 가정의 주당 가치/);
  }
  const kr = page(() => ({ok:true,json:async()=>({...answer,currency:'KRW',regression:{
    ...regression,market_cap:1049410000000000,predicted:973490000000000}})}));
  await settle();
  const caps = kr['value-rows'].children.at(-1).children;
  assert.deepEqual(caps.slice(1,3).map(cell => cell.textContent), ['1,049.4조원','973.5조원']);
  // 수집 중에는 화면을 다시 만들지 않고, 끝나면 한 번 갱신하며 바꾼 가정을 유지한다.
  const timers = [];
  let reply = {...answer, pending:true};
  const polled = page(() => ({ok:true, json:async () => reply}), timers);
  await settle();
  const before = polled['value-controls'].children[0], input = before.children[1].children[1];
  input.value = 50;
  input.oninput();
  timers.shift()(); await settle();
  assert.equal(polled['value-controls'].children[0], before);
  reply = {...answer, pending:false};
  timers.shift()(); await settle();
  const after = polled['value-controls'].children[0];
  assert.notEqual(after, before);
  assert.equal(after.children[1].children[2].textContent, '50%');
  assert.equal(timers.length, 0);
  assert.equal(polled.listeners, 1);
  after.children.at(-1).onclick();
  assert.equal(after.children[1].children[2].textContent, '100%');
  console.log('fair value ui ok');
})().catch(error => { console.error(error); process.exit(1); });
