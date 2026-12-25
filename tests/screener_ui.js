// A small DOM fixture exercises screen state without servers, packages or network requests.
const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
const definitions = JSON.parse(fs.readFileSync(0, 'utf8'));
class Node {
  constructor(tag = 'div') { this.tagName = tag.toUpperCase(); this.children = []; this.dataset = {}; this.attributes = {}; this.listeners = {}; this.value = ''; this.hidden = false; this.text = ''; }
  set textContent(text) { this.text = String(text); this.children = []; }
  get textContent() { return this.text + this.children.map(node => node.textContent).join(''); }
  get valueAsNumber() { return this.value === '' ? NaN : Number(this.value); }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.text = ''; this.children = nodes; }
  setAttribute(key, value) { this.attributes[key] = String(value); }
  getAttribute(key) { return this.attributes[key]; }
  removeAttribute(key) { delete this.attributes[key]; }
  addEventListener(key, listener) { (this.listeners[key] ??= []).push(listener); }
  dispatch(key, extras = {}) { for (const listener of this.listeners[key] || []) listener({ target: this, preventDefault() {}, ...extras }); }
  focus() { document.activeElement = this; }
  querySelectorAll(selector) { return this.children.flatMap(node => [node, ...node.querySelectorAll(selector)]).filter(node => selector === '[data-column]' && node.dataset.column); }
}
const ids = {}, inputs = [], fields = [], tabs = [], selects = {};
for (const id of ['screener-edge','screener-scroll','screener-table','compare-bar','compare-go','compare-clear','compare-count','screener-form', 'screener-body', 'screener-status', 'screener-progress', 'refresh-button', 'screener-headers', 'screener-active', 'screener-presets', 'screener-count', 'screener-excluded', 'screener-results', 'screener-definitions', 'saved-list', 'save-condition', 'save-form', 'save-name', 'save-cancel', 'saved-message', 'saved-changes']) ids[id] = new Node();
ids['save-form'].hidden = true;
ids['screener-definitions'].textContent = JSON.stringify(definitions);
for (const key of ['index', 'sector', 'industry']) selects[key] = new Node('select');
for (const group of definitions.groups) {
  const tab = new Node('button'); tab.dataset.group = group.key; tab.setAttribute('aria-controls', 'panel-' + group.key); tabs.push(tab); ids['panel-' + group.key] = new Node();
  for (const key of group.fields) {
    const field = new Node(), error = new Node('p'); field.dataset.field = key; field.querySelector = () => error; fields.push(field);
    for (const bound of ['min', 'max']) { const input = new Node('input'); input.name = key + '_' + bound; input.dataset = { key, bound }; inputs.push(input); }
  }
}
ids['screener-form'].querySelectorAll = selector => selector === 'input' ? inputs : fields;
ids['screener-form'].querySelector = selector => selects[selector.match(/name=(\w+)/)[1]];
const scrollBox = ids['screener-scroll'], edge = ids['screener-edge'], edgeStyle = {}, edgeClasses = {}, watched = [];
Object.assign(scrollBox, { offsetWidth: 780, clientWidth: 766, scrollWidth: 1324, scrollLeft: 0, offsetHeight: 400, clientHeight: 386, getBoundingClientRect: () => ({ top: 89.4 }) });
edge.style = { setProperty(key, value) { edgeStyle[key] = value; } }; edge.classList = { toggle(name, on) { edgeClasses[name] = on; } };
const document = { activeElement: null, getElementById: id => ids[id], querySelectorAll: () => tabs, createElement: tag => new Node(tag) };
const location = { pathname: '/screener', search: '?sector=' + encodeURIComponent('정보기술') + '&industry=Software&group=value&per_max=15&sort=roe&order=asc&rsi_min=invalid&unknown=5' };
const timers = [], globalListeners = {};
let phase = 0;
const baseStock = { symbol: 'A', name: '<unsafe>', indices: ['SP500'], sector: '정보기술', industry: 'Software', technical_date: '2026-12-11' };
for (const key of Object.keys(definitions.fields)) baseStock[key] = 1;
Object.assign(baseStock, { per: 10, roe: .2, fcf_yield: .1, operating_margin: .2, market_cap: 2e10 });
const otherStock = { ...baseStock, symbol: 'B', name: 'B', per: null, financials_note: '연간 보고서가 없습니다.' };
const state = () => ({ running: phase < 2, stage: phase === 0 ? 'financials' : 'prices', updated: phase ? '2026-12-12T01:00:00Z' : null, done: phase, total: 2 });
const endpoint = '/api/screener/conditions', writes = [];
let accepted = true, items = [], failGet = true, changeData = null;
const fetch = async (url, options) => {
  if (url.startsWith(endpoint + '/changes')) return { ok: true, json: async () => changeData || ({ session: '2026-12-11', previous_session: null, message: '비교할 이전 거래일 기록이 아직 없습니다.', conditions: [] }) };
  if (url.startsWith(endpoint)) {
    if (!options.method && failGet) return { ok: false, json: async () => ({ detail: '읽기 실패' }) };
    if (options.method === 'PUT') {
      const item = JSON.parse(options.body); writes.push([url, options]);
      items = [...items.filter(old => old.name !== item.name), item];
    }
    if (options.method === 'DELETE') {
      writes.push([url, options]); items = items.filter(item => item.name !== new URLSearchParams(url.split('?')[1]).get('name'));
    }
    return { ok: true, json: async () => ({ conditions: items }) };
  }
  return ({ ok: true, json: async () => url.endsWith('/status') ? state() : ({ updated: state().updated, stocks: phase ? [baseStock, otherStock] : [], requested_session: '2026-12-11', without_financials: ['B'], failed: [], price_failed: [], status: state() }) });
};
const context = { scrollY: 100, ResizeObserver: class { constructor(callback) { this.callback = callback; } observe(node) { watched.push(node); this.callback(); } }, document, location, URLSearchParams, fetch, console, confirm: () => accepted,
  history: { replaceState(a, b, url) { location.search = url.startsWith('?') ? url : ''; } },
  setTimeout(callback) { timers.push(callback); return timers.length; }, clearTimeout() {},
  addEventListener(key, callback) { globalListeners[key] = callback; } };
let storedSymbols = '["Z","Y","X","W"]';
context.sessionStorage = { getItem: () => storedSymbols, setItem(key, value) { storedSymbols = value; } };
vm.runInNewContext(fs.readFileSync('web/static/fields.js', 'utf8'), context);
vm.runInNewContext(fs.readFileSync('web/static/screener.js', 'utf8'), context);
const settle = () => new Promise(resolve => setImmediate(resolve));
const query = () => new URLSearchParams(location.search);
function edit(name, value) {
  const input = inputs.find(input => input.name === name); input.value = value; input.focus(); ids['screener-form'].dispatch('input', { target: input }); return input;
}
function tab(key) { return tabs.find(tab => tab.dataset.group === key); }
function preset(index) { ids['screener-presets'].children[index].dispatch('click'); }
(async () => {
  await settle();
  // The table's place on the page is measured, whatever stands above it and however far the page is scrolled.
  assert.deepEqual(edgeStyle, { '--top': '190px', '--bar-x': '13px', '--bar-y': '13px' });
  assert.ok(watched.includes(ids['screener-active']) && watched.includes(ids['compare-bar']));
  assert.equal(edgeClasses.more, true);
  scrollBox.scrollLeft = 558; scrollBox.dispatch('scroll'); assert.equal(edgeClasses.more, false);
  assert.equal(ids['saved-message'].textContent, '읽기 실패');
  const input = edit('per_max', '12');
  assert.equal(query().get('sector'), '정보기술'); assert.equal(query().get('industry'), 'Software');
  assert.equal(query().has('rsi_min'), false); assert.equal(query().has('unknown'), false);
  assert.ok(inputs.filter(node => node.name === 'per_max').every(node => String(node.value) === '12'));
  phase = 1; await timers.shift()(); await settle();
  assert.equal(selects.sector.value, '정보기술'); assert.equal(selects.industry.value, 'Software'); assert.equal(selects.industry.disabled, false);
  assert.equal(document.activeElement, input); assert.equal(String(input.value), '12'); assert.equal(tab('value').getAttribute('aria-selected'), 'true');
  assert.match(ids['screener-count'].textContent, /ROE 낮은 순/); assert.match(ids['screener-status'].textContent, /재무 조건은 이미/);
  assert.match(ids['screener-status'].textContent, /2026-12-11/);
  preset(2); assert.equal(query().get('fcf_yield_min'), '5'); assert.equal(query().get('sector'), '정보기술'); assert.equal(query().has('per_max'), false);
  assert.equal(ids['screener-presets'].children[2].getAttribute('aria-pressed'), 'true'); preset(2); assert.equal(query().has('fcf_yield_min'), false);
  preset(1); assert.equal(tab('basic').getAttribute('aria-selected'), 'true');
  edit('roe_min', '30'); edit('roe_max', '10');
  assert.ok(inputs.filter(node => node.dataset.key === 'roe').every(node => node.getAttribute('aria-invalid') === 'true'));
  assert.equal(ids['screener-presets'].children[1].getAttribute('aria-pressed'), 'false');
  // Clear all conditions, then sort a missing value in both directions.
  ids['screener-active'].children.at(-1).dispatch('click'); assert.equal(selects.industry.disabled, true); assert.equal(query().has('sector'), false);
  tab('value').dispatch('click');
  const perHead = ids['screener-headers'].children.find(node => node.dataset.column === 'per');
  perHead.children[0].dispatch('click'); assert.equal(perHead.getAttribute('aria-sort'), 'ascending');
  assert.equal(ids['screener-body'].children.at(-1).children[0].textContent, '1BB');
  perHead.children[0].dispatch('click'); assert.equal(perHead.getAttribute('aria-sort'), 'descending');
  assert.equal(ids['screener-body'].children.at(-1).children[0].textContent, '1BB');
  assert.equal(ids['screener-body'].children[0].children[0].textContent, '1<unsafe>A');
  tab('value').dispatch('keydown', { key: 'End' }); assert.equal(document.activeElement, tab('technical')); assert.equal(tab('technical').tabIndex, 0);
  assert.ok(tabs.filter(node => node !== tab('technical')).every(node => node.tabIndex === -1));
  tab('technical').dispatch('keydown', { key: 'Home' }); assert.equal(document.activeElement, tab('basic'));
  // Invalid min/max excludes that field from filtering, while keeping its error visible.
  edit('roe_min', '30'); edit('roe_max', '10'); assert.match(ids['screener-count'].textContent, /2개 중 2개/);
  phase = 2; await timers.shift()(); await settle(); assert.equal(query().get('roe_min'), '30');
  const clear = () => { if (ids['screener-active'].children.length) ids['screener-active'].children.at(-1).dispatch('click'); };
  const cell = key => {
    const index = ids['screener-headers'].children.findIndex(node => node.dataset.column === key);
    return ids['screener-body'].children.find(row => row.children[0].textContent.endsWith('A')).children[index].textContent;
  };
  clear(); edit('market_cap_min', '10');
  assert.equal(ids['screener-active'].children[0].textContent, '시가총액 100억 달러 이상 지우기');
  edit('market_cap_min', '2.5'); assert.match(ids['screener-active'].children[0].textContent, /시가총액 25억 달러 이상/);
  clear(); edit('average_volume_min', '100'); assert.match(ids['screener-active'].children[0].textContent, /100만 주 이상/);
  // Chip order follows first appearance in groups, even with sorted JSON keys.
  clear(); edit('roe_min', '1'); edit('price_min', '1'); edit('market_cap_min', '1'); edit('per_max', '20');
  assert.deepEqual(ids['screener-active'].children.slice(0, 4).map(node => node.textContent.split(' ')[0]), ['주가', '시가총액', 'PER', 'ROE']);
  clear(); Object.assign(baseStock, { price: 189.1, market_cap: 4.2e12, per: 12, return_1m: -.00001, growth: 60 });
  tab('basic').dispatch('click'); assert.equal(cell('price'), '$189.10'); assert.equal(cell('market_cap'), '$4.20T');
  assert.equal(cell('per'), '12.0배'); assert.equal(cell('return_1m'), '0.0%'); assert.equal(cell('growth'), '60점');
  baseStock.return_1m = .00001; tab('basic').dispatch('click'); assert.equal(cell('return_1m'), '0.0%');
  baseStock.return_1m = .012; baseStock.market_cap = 97.7e9; tab('basic').dispatch('click');
  assert.equal(cell('return_1m'), '+1.2%'); assert.equal(cell('market_cap'), '$97.7B');
  baseStock.return_1m = -.012; tab('basic').dispatch('click'); assert.equal(cell('return_1m'), '-1.2%');
  Object.assign(baseStock, { pbr: 2.1, psr: 3, fcf_yield: .05 }); tab('value').dispatch('click');
  assert.equal(cell('pbr'), '2.10배'); assert.equal(cell('psr'), '3.00배'); assert.equal(cell('fcf_yield'), '5.0%');
  Object.assign(baseStock, { debt_ratio: 1.2, current_ratio: 2 }); tab('stability').dispatch('click');
  assert.equal(cell('debt_ratio'), '1.20배'); assert.equal(cell('current_ratio'), '2.00배');
  baseStock.relative_volume = 1.1; tab('technical').dispatch('click'); assert.equal(cell('relative_volume'), '1.10배');
  edit('price_min', '1000000'); assert.equal(ids['screener-count'].textContent, '조건에 맞는 종목이 없습니다. 조건을 완화해 보세요.');
  clear(); baseStock.rsi = otherStock.rsi = null; edit('rsi_max', '30');
  assert.equal(ids['screener-count'].textContent, '조건에 맞는 종목이 없습니다. 조건을 완화해 보세요.');
  phase = 1; ids['refresh-button'].dispatch('click'); await settle(); await settle();
  assert.match(ids['screener-count'].textContent, /기술 지표를 아직 수집/);
  baseStock.rsi = otherStock.rsi = 80; tab('technical').dispatch('click');
  assert.equal(ids['screener-count'].textContent, '조건에 맞는 종목이 없습니다. 조건을 완화해 보세요.');
  clear();
  assert.equal(ids['screener-presets'].children[3].textContent, '꾸준한 배당주');
  preset(3); assert.equal(tab('dividend').getAttribute('aria-selected'), 'true');
  assert.equal(query().get('dividend_yield_min'), '2.5'); assert.equal(query().get('payout_ratio_max'), '70');
  assert.equal(query().get('dividend_growth_min'), '3'); assert.equal(ids['screener-presets'].children[3].getAttribute('aria-pressed'), 'true');
  preset(3); assert.equal(query().has('dividend_yield_min'), false);
  preset(4); assert.equal(tab('technical').getAttribute('aria-selected'), 'true');
  preset(5); assert.equal(tab('technical').getAttribute('aria-selected'), 'true');
  clear(); Object.assign(baseStock, { dividend_yield: .025, dps: 2.1, payout_ratio: .4, eps: 5.3 });
  tab('dividend').dispatch('click'); assert.equal(cell('dividend_yield'), '2.50%'); assert.equal(cell('dps'), '$2.10');
  const payoutHead = ids['screener-headers'].children.find(node => node.dataset.column === 'payout_ratio');
  payoutHead.children[0].dispatch('click'); assert.equal(payoutHead.getAttribute('aria-sort'), 'ascending');
  tab('growth').dispatch('click'); assert.equal(cell('eps'), '$5.30');
  clear();
  const save = ids['save-condition'], form = ids['save-form'], name = ids['save-name'], list = ids['saved-list'];
  save.dispatch('click'); assert.equal(form.hidden, true); assert.match(ids['saved-message'].textContent, /조건을 먼저 입력/);
  edit('roe_min', '30'); edit('roe_max', '10'); save.dispatch('click');
  assert.equal(form.hidden, true); assert.match(ids['saved-message'].textContent, /먼저 고쳐/);
  clear(); preset(0);
  selects.index.value = 'NASDAQ100'; selects.index.dispatch('change');
  selects.sector.value = '정보기술'; selects.sector.dispatch('change');
  selects.industry.value = 'Software'; selects.industry.dispatch('change');
  const title = '기술 & 배당', stored = location.search.slice(1), savedGroup = query().get('group') || 'basic';
  save.dispatch('click'); assert.equal(document.activeElement, name); name.value = ' ' + title + ' ';
  form.dispatch('submit'); await settle();
  assert.deepEqual(JSON.parse(writes[0][1].body), { name: title, query: stored });
  const pressed = () => list.children[0].children[0].getAttribute('aria-pressed');
  assert.equal(pressed(), 'true'); assert.equal(form.hidden, true);
  for (const key of ['price_min', 'pbr_max']) {
    edit(key, '3'); save.dispatch('click'); name.value = key; form.dispatch('submit'); await settle();
    assert.equal(JSON.parse(writes.at(-1)[1].body).query, location.search.slice(1));
  }
  clear(); tab('technical').dispatch('click'); list.children[0].children[0].dispatch('click');
  assert.equal(location.search, '?' + stored); assert.equal(pressed(), 'true');
  assert.equal(tab(savedGroup).getAttribute('aria-selected'), 'true');
  assert.equal(selects.industry.value, 'Software'); assert.equal(selects.index.value, 'NASDAQ100');
  assert.equal(String(inputs.find(node => node.name === 'per_max').value), '15');
  save.dispatch('click'); assert.equal(name.value, title); name.dispatch('keydown', { key: 'Escape' });
  assert.equal(document.activeElement, save);
  list.children[0].children[0].dispatch('click'); assert.equal(query().has('sector'), false); assert.equal(query().has('per_max'), false);
  edit('price_min', '2'); save.dispatch('click'); name.value = title; accepted = false;
  const count = writes.length; form.dispatch('submit'); await settle();
  assert.equal(form.hidden, false); assert.equal(writes.length, count); ids['save-cancel'].dispatch('click');
  list.children[0].children[1].dispatch('click'); await settle(); assert.equal(writes.length, count);
  accepted = true; list.children[0].children[1].dispatch('click'); await settle();
  assert.equal(writes.at(-1)[0], endpoint + '?name=' + encodeURIComponent(title)); assert.equal(writes.at(-1)[1].method, 'DELETE');
  clear(); tab('value').dispatch('click');
  const bare = () => ids['screener-body'].children.find(row => row.children[0].textContent.endsWith('BB'));
  assert.equal(bare().children[0].title, otherStock.financials_note);
  const perColumn = ids['screener-headers'].children.findIndex(head => head.dataset.column === 'per');
  assert.equal(bare().children[perColumn].textContent, '-');
  assert.match(ids['screener-excluded'].textContent, /재무 자료가 없어 재무 조건에는 맞지 않는 종목: B/);
  edit('rsi_max', '90'); assert.ok(bare()); edit('per_min', '1'); assert.equal(bare(), undefined);
  clear();
  const box = index => ids['screener-body'].children[index].children[0].children[0];
  box(0).checked = true; box(0).dispatch('change');
  assert.equal(JSON.parse(storedSymbols).length, 5); assert.equal(box(1).disabled, true);
  assert.match(ids['compare-count'].textContent, /선택 5개/);
  tab('technical').dispatch('click'); assert.equal(box(0).checked, true);
  ids['compare-go'].dispatch('click'); assert.match(location.href, /^\/compare\?symbols=Z,Y,X,W,/);
  ids['compare-clear'].dispatch('click'); assert.equal(storedSymbols, '[]'); assert.equal(ids['compare-bar'].hidden, true);
  // Reload with a saved query containing a retired field.
  items = [{ name: title, query: stored + '&retired_min=2' }]; location.search = '?' + stored; failGet = false;
  ids['screener-presets'].replaceChildren();
  vm.runInNewContext(fs.readFileSync('web/static/screener.js', 'utf8'), context); await settle();
  assert.equal(list.children[0].children[0].textContent, title); assert.equal(pressed(), 'true');
  // Without a previous day the panel explains why nothing is compared yet.
  assert.equal(ids['saved-changes'].hidden, false); assert.match(ids['saved-changes'].textContent, /이전 거래일 기록이 아직 없습니다/);
  // Entries and exits between two archived days.
  changeData = { session: '2026-12-12', previous_session: '2026-12-11', conditions: [{ name: title, query: items[0].query, count: 3,
    entered: [{ symbol: 'NEW', name: '신규', first_seen: false, passed: [{ key: 'per', bound: 'max', limit: 15, value: 16.5, missing: false }] }],
    exited: [{ symbol: 'OUT', name: '이탈', kind: 'condition', reason: null, failed: [{ key: 'per', bound: 'max', limit: 15, value: 18, missing: false }] },
             { symbol: 'GONE', name: '누락', kind: 'missing', reason: '오늘 수집 결과에 없습니다.', failed: [] }],
    streaks: { A: { days: 4, since: '2026-12-08', capped: false } } }] };
  ids['screener-presets'].replaceChildren();
  vm.runInNewContext(fs.readFileSync('web/static/screener.js', 'utf8'), context); await settle();
  const button = list.children[0].children[0];
  assert.match(button.textContent, /\+1 -2$/); assert.equal(button.children.at(-1).getAttribute('aria-label'), ', 신규 편입 1개, 이탈 2개');
  const panel = ids['saved-changes'].textContent;
  assert.match(panel, /2026-12-11 대비 2026-12-12: 조건에 맞는 종목 3개, 신규 편입 1개, 조건 이탈 1개, 계속 유지 2개/);
  assert.match(panel, /전날 미충족: PER 16\.5배 \(최대 15\.0배\)/); assert.match(panel, /PER 18\.0배 \(최대 15\.0배\)/);
  assert.match(panel, /자료 문제로 빠짐 1개.*오늘 수집 결과에 없습니다/);
  // Leaving the saved condition hides the panel.
  button.dispatch('click'); assert.equal(ids['saved-changes'].hidden, true);
  // A fresh, unfiltered snapshot uses competition ranks, independent of the displayed order.
  location.search = '';
  ids['screener-presets'].replaceChildren();
  const ranked = [['C', 50, 3], ['D', null, 4], ['B', 100, 2], ['A', 100, 1]].map(([symbol, market_cap, price]) =>
    ({ ...baseStock, symbol, name: symbol, market_cap, price }));
  const originalFetch = context.fetch;
  context.fetch = async (url, options) => {
    const response = await originalFetch(url, options);
    if (url !== '/api/screener') return response;
    const snapshot = await response.json();
    return { ok: true, json: async () => ({ ...snapshot, stocks: ranked }) };
  };
  vm.runInNewContext(fs.readFileSync('web/static/screener.js', 'utf8'), context); await settle();
  const ranks = () => Array.from(ids['screener-body'].children, row => row.children[0].textContent);
  assert.deepEqual(ranks(), ['1AA', '1BB', '3CC', 'DD']);
  assert.equal(ids['screener-body'].children[2].children[0].children[1].children[0].title, '시가총액 3위');
  assert.equal(ids['screener-body'].children[2].children[0].children[1].title, 'C');
  ids['screener-headers'].children.find(head => head.dataset.column === 'price').children[0].dispatch('click');
  assert.deepEqual(ranks(), ['DD', '3CC', '1BB', '1AA']);
  edit('price_min', '3');
  assert.deepEqual(ranks(), ['DD', '3CC']);
  console.log('Screen state checks passed');
})().catch(error => { console.error(error); process.exitCode = 1; });
