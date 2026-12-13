const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
const view = require('../web/static/quarters.js');
assert.equal(view.label('2026-09-27'), '2026.09');
assert.equal(view.amount(12143000000), '12.14');
assert.equal(view.amount(-2.5e8), '-0.25');
assert.equal(view.amount(null), '-');
assert.equal(view.eps(-1.234, 'USD'), '-$1.23');
assert.equal(view.eps(2, 'EUR'), 'EUR 2.00');
assert.deepEqual(view.growth(.1234), { text: '전년 대비 +12.3%', sign: 'up' });
assert.deepEqual(view.growth(-.00001), { text: '전년 대비 0.0%', sign: '' });
assert.equal(view.growth(null), null);

class Node {
  constructor(tag) { this.tagName = tag; this.children = []; this.className = ''; this.textContent = ''; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
}
const ids = {};
const context = { document: { getElementById: id => ids[id] ??= new Node('div'), createElement: tag => new Node(tag) }, Number, Math };
context.window = context;
vm.runInNewContext(fs.readFileSync('web/static/quarters.js', 'utf8'), context);
ids['quarters-section'] = new Node('section'); ids['quarters-section'].hidden = true;
const quarter = (end, revenue, extra = {}) => ({ end, derived: false, revenue, operating_income: revenue / 2, net_income: revenue / 4, eps: 1.5,
  revenue_growth: .1, operating_income_growth: -.05, net_income_growth: null, eps_growth: 0, ...extra });
context.showQuarters({ currency: 'USD', quarters: [quarter('2026-06-30', 1e10), quarter('2026-09-30', 2e10, { derived: true, eps: null, eps_growth: null })] });
assert.equal(ids['quarters-section'].hidden, false);
assert.equal(ids['quarters-unit'].textContent, '10억 달러');
const rows = ids['quarters-body'].children;
assert.equal(rows.length, 2);
const [newest, older] = rows;
assert.equal(newest.children[0].textContent, '2026.09', 'newest quarter first');
assert.equal(newest.children[0].scope, 'row');
assert.equal(newest.children[0].children[0].textContent, '연간에서 계산');
assert.equal(older.children[0].children.length, 0);
assert.equal(newest.children[1].textContent, '20.00');
assert.equal(newest.children[1].children[0].textContent, '전년 대비 +10.0%');
assert.match(newest.children[1].children[0].className, /up/);
assert.match(newest.children[2].children[0].className, /down/);
assert.equal(newest.children[3].children.length, 0, 'no growth, no line');
assert.equal(newest.children[4].textContent, '-');
assert.equal(older.children[4].textContent, '$1.50');
context.showQuarters({ currency: 'EUR', quarters: [quarter('2026-06-30', 1e10)] });
assert.equal(ids['quarters-unit'].textContent, '10억 EUR');
assert.equal(ids['quarters-body'].children[0].children[4].textContent, 'EUR 1.50');
context.showQuarters({ quarters: [] });
assert.equal(ids['quarters-section'].hidden, true);
context.showQuarters({});
assert.equal(ids['quarters-section'].hidden, true);
const koreanTable = { tHead: new Node('thead') };
ids['quarters-body'].closest = () => koreanTable;
context.showQuarters({ currency: 'KRW', quarters: [
  quarter('2026-06-30', 1e12, {source:'네이버 증권'}),
  quarter('2026-09-30', 2e12, {source:'DART'})
], consensus: {quarters: [quarter('2026-12-31', 3e12, {estimated:true})]} });
assert.match(ids['quarters-description'].textContent, /실적 2개 분기/);
assert.match(ids['quarters-description'].textContent, /DART 공시를 우선.*네이버 증권/);
assert.match(ids['quarters-description'].textContent, /전망치이며 확정 실적이 아닙니다/);
assert.equal(koreanTable.tHead.children[0].children.at(-1).textContent, '2026.12 (예상)');
assert.equal(ids['quarters-body'].children[0].children.at(-1).children.length, 0);
assert.match(view.domesticDescription(5, false), /실적 5개 분기.*네이버 증권/);
assert.doesNotMatch(view.domesticDescription(5, false), /DART|SEC|달러/);
console.log('quarters ui ok');
