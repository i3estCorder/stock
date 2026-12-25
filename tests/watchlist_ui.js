const assert = require('node:assert/strict'), vm = require('node:vm'), fs = require('node:fs');
class Node {
  constructor() {
    this.children = []; this.attrs = {}; this.dataset = {}; this.events = {}; this.nodes = {};
  }
  querySelector(key) { return this.nodes[key] ??= new Node(); }
  setAttribute(key, value) { this.attrs[key] = value; }
  addEventListener(key, callback) { this.events[key] = callback; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  after(node) { this.next = node; }
  remove() { this.removed = true; }
  focus() { document.activeElement = this; }
  fire(key, props = {}) { return this.events[key]({ preventDefault() {}, ...props }); }
}
const document = new Node(), rows = [new Node(), new Node(), new Node()], head = new Node();
head.dataset.sort = 'per';
const changeHead = new Node(), targetHead = new Node();
changeHead.dataset.sort = 'change'; targetHead.dataset.sort = 'target_gap';
document.visibilityState = 'visible';
document.createElement = document.createElementNS = () => new Node();
document.getElementById = id => document.querySelector(id);
const initialEvent = {dataset:{eventSymbol:'SKHY'}, cells:[{textContent:'2026-12-17'}, {}, {textContent:'마이크론 FY27 1분기 실적 발표'}]};
document.querySelectorAll = key => key === '[data-event-symbol]' ? [initialEvent] :
  key === '[data-sort]' ? [head, changeHead, targetHead] : rows;
const stocks = rows.map((row, i) => {
  row.dataset.symbol = 'ABC'[i];
  return { symbol: row.dataset.symbol, currency: i === 1 ? 'KRW' : 'USD', price: 110 + i, change: .1 + i, previous_close: 100, target: 120,
    high52_gap: -.15, per: [null, 12, 20][i], memo: '', spark: i ? [12,10] : [10,11,12] };
});
let thesisCalls = 0;
let poll, tick, url, saved, removed, calls = 0, calendarCalls = 0;
const window = new Node();
const context = { document, window, URLSearchParams, location: { search: '', pathname: '/stocks' },
  history: { replaceState(a,b,value) { url = value; } },
  setInterval(fn, delay) { assert.equal(delay,15000); tick = fn; return 1; },
  clearInterval() { tick = null; },
  setTimeout(fn, delay) { assert.equal(delay, 4000); poll = fn; return 1; },
  clearTimeout() { poll = null; },
  async fetch(path, options) {
    let data = { stocks, session:'2026-12-11' };
    if (options.method === 'DELETE') removed = path;
    if (path.endsWith('/note')) saved = data = JSON.parse(options.body);
    if (path === '/api/watchlist/theses') data = {theses: ++thesisCalls === 1 ? [
      {symbol:'SKHY', basis_symbol:'000660', name:'회사', level:'alert', trigger_bad:[{label:'가격',value:'10원'}],
       check_bad:[{label:'현금',value:'2억'}], has_thesis:true, written:'2026-12-12', position:'long', conviction:'medium'},
      {symbol:'MU',basis_symbol:'MU',name:'마이크론',level:'stale',stale:true,latest:'2026-12-03'},
      {symbol:'ANT',basis_symbol:'ANT',name:'앤트로픽',level:'none',financials_unavailable:true}
    ] : []};
    if (path === '/api/watchlist/links') data = {links:[{symbol:'MU', name:'마이크론', other:'000660',
      other_name:'SK하이닉스', mentions:[{symbol:'MU',relation:'competitor',note:'긴 근거'},
        {symbol:'000660',relation:'partner',note:'두 번째 근거'}]}]};
    if (path === '/api/watchlist/catalysts') {
      calendarCalls++;
      data = {pending: calendarCalls === 1, catalysts: calendarCalls === 1 ? [] : [
        {symbol:'005930', symbols:['005930'], name:'삼성전자', when:'2027-01', event:'실적 발표', note:'확인', source:'출처'}
      ]};
    }
    if (path.startsWith('/api/quotes')) { calls++; data = { quotes: { A:{price:90} } }; }
    return {ok:true, json:async () => data};
  }
};
vm.runInNewContext(fs.readFileSync('web/static/relations.js','utf8'), context);
vm.runInNewContext(fs.readFileSync('web/static/stocks.js','utf8'), context);
const cell = key => rows[0].querySelector('[data-cell=' + key + ']');
const settle = () => new Promise(resolve => setImmediate(resolve));
(async () => {
  await settle();
  assert.equal(document.getElementById('theses-summary').textContent, '경고 1개 종목, 새 실적 반영 안 됨 1개 종목');
  const [alert, stale, unavailable] = document.getElementById('theses-table').children[0].children[1].children;
  assert.equal(alert.children[0].children[1].textContent, '원주 000660 기준');
  assert.equal(alert.children[1].children[0].className, 'thesis-badge bad');
  assert.deepEqual(alert.children[2].children.map(n=>n.textContent), ['가격: 10원','현금: 2억']);
  assert.equal(alert.children[3].textContent, '2026-12-12, 매수 관점, 확신도 보통');
  assert.equal(unavailable.children[2].children[0].textContent, '재무 자료가 없어 자동 점검을 하지 않습니다.');
  assert.match(stale.children[2].children[0].textContent,/2026-12-03/);
  const [first, second] = document.getElementById('watch-links').children[0].children[0].children[1].children;
  assert.equal(first.children[0].rowSpan, 2);
  assert.equal(first.children[2].children[0].href, '/stocks/000660');
  assert.deepEqual([first.children[1].textContent, first.children[3].textContent], ['MU 기준 경쟁사', '긴 근거']);
  assert.deepEqual(second.children.map(node => node.textContent), ['000660 기준 협력사', '두 번째 근거']);
  assert.equal(cell('change').textContent,'+10.0%');
  assert.match(cell('change').className,/positive/);
  assert.match(cell('high52_gap').className,/negative/);
  assert.equal(cell('per').textContent,'-');
  assert.match(rows[1].querySelector('[data-cell=per]').title, /네이버 증권의 최근 4개 분기/);
  assert.match(rows[1].querySelector('[data-cell=growth]').title, /연간 실적 기반 성장성 점수/);
  assert.equal(cell('memo').textContent, '');
  assert.equal(cell('memo').hidden, true);
  const line = i => rows[i].querySelector('[data-spark]').children[0].children[0].attrs;
  assert.equal(line(0).points,'1,26 48,14 95,2');
  assert.equal(line(0).stroke,'#f04452'); assert.equal(line(1).stroke,'#3182f6');
  const order = () => document.getElementById('watch-rows').children.slice(-3).map(row => row.dataset.symbol).join('');
  head.querySelector('button').fire('click'); assert.equal(order(),'CBA'); assert.equal(url,'?sort=per&order=desc');
  head.querySelector('button').fire('click'); assert.equal(order(),'BCA');
  const select = document.getElementById('watch-sort'), toggle = document.getElementById('watch-order');
  assert.equal(select.value, 'per'); assert.equal(toggle.textContent, '낮은 순');
  select.value = 'change'; select.fire('change');
  assert.equal(changeHead.attrs['aria-sort'], 'descending'); assert.equal(order(), 'CBA');
  toggle.fire('click'); assert.equal(url, '?sort=change&order=asc'); assert.equal(order(), 'ABC');
  select.value = 'target_gap'; select.fire('change'); assert.equal(order(), 'CBA');
  select.value = ''; select.fire('change'); assert.equal(order(), 'ABC'); assert.equal(url, '/stocks');
  assert.equal(cell('price').textContent, '$110.00');
  assert.equal(cell('target').children.at(-1).textContent, '-8.3%');
  const expand = rows[0].querySelector('[data-expand]');
  rows[0].dataset.symbol = 'SKHY';
  expand.fire('click');
  assert.equal(rows[0].detail.children[0].children.at(-2).textContent, '다음 일정 2026-12-17 마이크론 FY27 1분기 실적 발표');
  rows[0].dataset.symbol = 'A';
  head.querySelector('button').fire('click');
  assert.deepEqual(document.getElementById('watch-rows').children.slice(-2), [rows[0], rows[0].detail]);
  assert.equal(expand.attrs['aria-expanded'], 'true');
  expand.fire('click');
  select.value = ''; select.fire('change');
  const button = rows[0].querySelector('[data-edit]');
  function edit() { button.fire('click'); return rows[0].next.children[0].children[0]; }
  edit().fire('keydown',{key:'Escape'}); assert.equal(document.activeElement,button);
  edit().children[3].fire('click'); assert.ok(rows[0].next.removed);
  const form = edit(); form.children[0].value = '99'; form.children[1].value = '새 메모';
  await form.fire('submit'); assert.deepEqual(saved,{target:99,memo:'새 메모'});
  assert.equal(cell('memo').title,'새 메모');
  assert.equal(cell('memo').hidden, false);
  await tick(); assert.equal(cell('change').textContent,'-10.0%');
  document.visibilityState = 'hidden'; document.fire('visibilitychange'); assert.equal(tick,null);
  document.visibilityState = 'visible'; document.fire('visibilitychange'); await settle();
  assert.equal(calls,2); assert.ok(tick);
  const remove = edit().children[4];
  assert.equal(remove.textContent, '관심종목에서 제거');
  await remove.fire('click'); assert.equal(removed, '/api/watchlist/A'); assert.ok(rows[0].removed);
  await settle();
  const calendar = document.getElementById('catalyst-calendar');
  assert.equal(thesisCalls, 2);
  assert.equal(document.getElementById('watch-theses').hidden, true);
  assert.equal(calendarCalls, 1);
  assert.match(calendar.children[0].textContent, /확인된 일정이 없습니다/);
  assert.match(document.getElementById('catalyst-status').textContent, /확인하는 중/);
  // While dates are being collected only the calendar is read again.
  await poll();
  assert.equal(thesisCalls, 2); assert.equal(calendarCalls, 2); assert.equal(poll, null);
  assert.equal(document.getElementById('catalyst-status').textContent, '');
  window.fire('storage', {key:'watchlist-changed'});
  await settle();
  assert.equal(thesisCalls, 3);
  assert.equal(calendarCalls, 3);
  const table = calendar.children[0].children[0];
  const row = table.children[1].children[0];
  assert.equal(row.children[1].children[0].href, '/stocks/005930');
  assert.equal(row.children[2].textContent, '실적 발표');
  assert.equal(row.children[3].children[0].textContent, '출처');
})().catch(error => { console.error(error); process.exitCode = 1; });
