const assert = require('node:assert/strict'), fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const read = name => fs.readFileSync(path.join(__dirname, '../web/static', name), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));

class Node {
  constructor() { this.children = []; this.className = ''; this.content = ''; this.dataset = {}; this.style = {}; }
  set textContent(value) { this.content = value; this.children = []; }
  get textContent() { return this.content + this.children.map(child => child.textContent).join(' '); }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  addEventListener() {}
  closest() { return new Node(); }
  querySelectorAll() { return []; }
}
// Runs the page script against one API response and returns the calculation and the rendered nodes.
async function open(data) {
  const ids = {};
  const document = { title: '', createElement: () => new Node(), getElementById: id => ids[id] ??= new Node() };
  document.getElementById('stock-page').dataset = { symbol: 'TEST', name: '시험', korean: 'false' };
  const window = { openStockChart() {}, addEventListener() {}, showQuarters() {} };
  const context = { document, window, fetch: async () => ({ ok: true, json: async () => ({ years: [], scores: [], valuation: {}, ...data }) }) };
  vm.createContext(context);
  vm.runInContext(read('quarters.js') + '\n' + read('stock.js'), context);
  await new Promise(setImmediate);
  assert.equal(ids['fundamentals-status'].hidden, true, ids['fundamentals-status'].textContent);
  return { figures: plain(context.keyFigures(data)), shown: name => ids['fact-' + name].textContent, ids };
}

const ENDS = ['2024-12-28', '2025-03-29', '2025-06-28', '2025-09-27', '2025-12-27', '2026-03-28', '2026-06-27', '2026-09-26'];
const rows = (revenue, income) => ENDS.map((end, i) => ({ end, revenue: revenue[i], net_income: income[i], derived: false }));
const REVENUE = [10e9, 10e9, 10e9, 10e9, 11e9, 11e9, 11e9, 13e9], INCOME = [1e9, 1e9, 1e9, 1e9, 1e9, 1e9, 1e9, .6e9];
const us = extra => ({ currency: 'USD', quarters: rows(REVENUE, INCOME), net_income_ttm: { value: 3.6e9, end: ENDS[7] }, eps: 8.98, eps_growth_1y: .2037, ...extra });
const edit = (index, change) => rows(REVENUE, INCOME).map((row, i) => i === index ? { ...row, ...change } : row);

(async () => {
  let page = await open(us());
  assert.equal(page.shown('revenue'), '$46.0B전년 대비 +15.0%');
  assert.equal(page.shown('net_income'), '$3.6B전년 대비 -10.0%');
  assert.equal(page.shown('eps'), '$8.98전년 대비 +20.4% (회계연도 기준)');
  assert.equal(page.shown('revenue-end'), '(2026.09)');
  assert.match(page.ids['fact-revenue'].children[0].className, /up/);
  assert.match(page.ids['fact-net_income'].children[0].className, /down/);

  // A loss over the last twelve months never carries the growth of the fiscal year before it.
  for (const [eps, text] of [[-3.13, '-$3.13'], [0, '$0.00']]) {
    page = await open(us({ eps, eps_growth_1y: 16.842 }));
    assert.equal(page.shown('eps'), text);
  }

  // The newest quarter is a derived fourth quarter without EPS: sums still work and EPS stays the verified yearly value.
  page = await open(us({ quarters: edit(7, { derived: true, eps: null }) }));
  assert.equal(page.shown('revenue'), '$46.0B전년 대비 +15.0%');
  assert.match(page.shown('eps'), /^\$8\.98/);

  // A quarter row missing among the older four leaves the value only, among the recent four nothing.
  page = await open(us({ quarters: rows(REVENUE, INCOME).toSpliced(2, 1) }));
  assert.equal(page.shown('revenue'), '$46.0B');
  page = await open(us({ quarters: rows(REVENUE, INCOME).toSpliced(5, 1) }));
  assert.equal(page.shown('revenue'), '-');
  assert.equal(page.shown('net_income'), '-');
  // One empty value affects only its own item.
  page = await open(us({ quarters: edit(5, { revenue: null }) }));
  assert.equal(page.shown('revenue'), '-');
  assert.equal(page.shown('net_income'), '$3.6B전년 대비 -10.0%');
  page = await open(us({ quarters: edit(1, { revenue: null }) }));
  assert.equal(page.shown('revenue'), '$46.0B');

  // Losses a year earlier, and exactly zero, give no growth.
  for (const loss of [-5e9, -3e9]) {
    page = await open(us({ quarters: edit(0, { net_income: loss }) }));
    assert.equal(page.shown('net_income'), '$3.6B');
  }

  // More than 1% away from the profit behind PER: show that profit without growth.
  page = await open(us({ net_income_ttm: { value: 3.7e9, end: '2026-06-27' } }));
  assert.deepEqual(page.figures.net_income, { value: 3.7e9, growth: null, end: '2026-06-27' });
  page = await open(us({ net_income_ttm: { value: 3.61e9, end: ENDS[7] } }));
  assert.equal(page.figures.net_income.value, 3.6e9);

  // Year earlier values filed with the recent quarters disagree with the older rows: restated, so no growth.
  const grown = growth => rows(REVENUE, INCOME).map((row, i) => i < 4 ? row : { ...row, revenue_growth: growth[i - 4] });
  page = await open(us({ quarters: grown([.1, .1, .1, .3]) }));
  assert.equal(page.shown('revenue'), '$46.0B전년 대비 +15.0%');
  page = await open(us({ quarters: grown([.3, .3, .3, .5]) }));
  assert.equal(page.shown('revenue'), '$46.0B');

  // The check also works through a quarter that turned to a loss (growth below -100%).
  const swung = before => rows(REVENUE, [before, 1e9, 1e9, 1e9, -1e9, 1e9, 1e9, 1e9]).map((row, i) => i < 4 ? row : { ...row, net_income_growth: i === 4 ? -2 : 0 });
  page = await open(us({ quarters: swung(1e9), net_income_ttm: null }));
  assert.equal(page.shown('net_income'), '$2.0B전년 대비 -50.0%');
  page = await open(us({ quarters: swung(2e9), net_income_ttm: null }));
  assert.equal(page.shown('net_income'), '$2.0B');

  // No quarterly data, reported in another currency.
  page = await open({ currency: 'EUR', quarters: [], net_income_ttm: { value: 9.6094e9, end: '2025-12-31' }, eps: 24.71, eps_growth_1y: null });
  assert.equal(page.shown('revenue'), '-');
  assert.equal(page.shown('net_income'), 'EUR 9.6B');
  assert.equal(page.shown('net_income-end'), '(2025.12)');
  assert.equal(page.shown('eps'), 'EUR 24.71');
  // Old quarters from years before the yearly profit count as no quarterly data.
  page = await open(us({ net_income_ttm: { value: 5e9, end: '2028-12-31' } }));
  assert.equal(page.shown('revenue'), '-');
  assert.equal(page.shown('net_income'), '$5.0B');
  page = await open({ currency: 'USD', quarters: [], net_income_ttm: { value: -1.2e9, end: '2025-12-31' }, eps: null, eps_growth_1y: .5 });
  assert.equal(page.shown('net_income'), '-$1.2B');
  assert.equal(page.shown('eps'), '-');
  page = await open({ currency: 'USD' });
  assert.deepEqual(['revenue', 'net_income', 'eps'].map(page.shown), ['-', '-', '-']);

  // Domestic: five quarters give a value only, and forecasts are never added.
  const won = rows(REVENUE, INCOME).map(row => ({ ...row, revenue: row.revenue * 1e3, net_income: row.net_income * 100 }));
  const forecast = { end: '2026-12-31', revenue: 9e15, net_income: 9e15, estimated: true };
  const korean = { currency: 'KRW', net_income_ttm: { value: 3.6e11, end: ENDS[7] }, consensus: { quarters: [forecast], years: [] } };
  page = await open({ ...korean, quarters: won });
  assert.equal(page.shown('revenue'), '46.0조원전년 대비 +15.0%');
  assert.equal(page.shown('net_income'), '3,600억원전년 대비 -10.0%');
  assert.equal(page.shown('eps'), '-');
  page = await open({ ...korean, quarters: won, portal: { eps: 31809 } });
  assert.equal(page.shown('eps'), '31,809원');
  page = await open({ ...korean, quarters: [...won.slice(-5), forecast] });
  assert.equal(page.shown('revenue'), '46.0조원');
  // DART and Naver mixed: nothing within the recent four, no growth when only the older four differ.
  const sourced = naver => won.map((row, i) => ({ ...row, source: naver.includes(i) ? '네이버 증권' : 'DART' }));
  page = await open({ ...korean, quarters: sourced([7]), net_income_ttm: null });
  assert.equal(page.shown('revenue'), '-');
  assert.equal(page.shown('net_income'), '-');
  page = await open({ ...korean, quarters: sourced([0, 1]) });
  assert.equal(page.shown('revenue'), '46.0조원');
  page = await open({ ...korean, quarters: sourced([]) });
  assert.equal(page.shown('revenue'), '46.0조원전년 대비 +15.0%');
  console.log('key figures ui ok');
})().catch(error => { console.error(error); process.exit(1); });
