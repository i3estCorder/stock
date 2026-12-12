const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
class Node {
  constructor() { this.children = []; this.style = {}; this.dataset = {}; this.events = {}; }
  append(...items) { this.children.push(...items); }
  prepend(item) { this.children.unshift(item); }
  replaceChildren(...items) { this.children = items; }
  setAttribute(key, value) { this[key] = value; }
  addEventListener(key, action) { this.events[key] = action; }
  click() { this.events.click(); }
  insertRow() { const row = new Node(); this.append(row); return row; }
  createTHead() { return this.insertRow(); }
  createTBody() { return this.insertRow(); }
}
const ids = {}, get = id => ids[id] ??= new Node();
const lines = [];
let url;
const context = {
  document: { getElementById: id => get(id.slice(8)), createElement: () => new Node() },
  location: { search: '?symbols=a,b' }, history: { replaceState(a,b,value) { url = value; } },
  clearTimeout, URLSearchParams,
  LightweightCharts: { createChart: () => ({
    addSeries: () => ({ setData(points) { lines.push(points); } }),
    timeScale: () => ({ fitContent() {} }), remove() { lines.length = 0; }
  }) },
  fetch: async path => ({ ok:true, json: async () => ({
    groups:[{label:'기본', fields:['per']},{label:'가치', fields:['per']}],
    fields:{per:{unit:'times', label:'PER'}}, suggestions:[{symbol:'C',name:'기업C'}],
    stocks:path.split('=')[1].split(',').map(symbol => ({
      symbol, name:'기업'+symbol, sector:'정보기술', values:{per:symbol === 'A' ? 10 : 20}, ranks:symbol === 'A' ? {per:{rank:3,total:40}} : {},
      currency:symbol === 'A' ? 'USD' : 'EUR', years:[{end:'2025-12-31', revenue:1e9, net_income:-1.5e9}],
      closes:Array.from({length:symbol === 'A' ? 253 : 70}, (_,i) => [String(i+1000), i+1])
    }))
  }) })
};
const run = file => vm.runInNewContext(fs.readFileSync('web/static/'+file+'.js','utf8'),context);
run('fields');
const fields = vm.runInNewContext('stockFields', context);
assert.equal(fields.best('per',[-2,8,10]),8);
assert.equal(fields.best('roe',[null,0,.2]),.2);
assert.equal(fields.best('growth',[null,50]),null);
assert.equal(fields.best('rsi',[10,90]),null);
assert.equal(fields.best('debt_ratio',[0,.5,-1]),0);
assert.equal(fields.format({return_1m:{unit:'percent'}},'return_1m',.125),'+12.5%');
run('compare');
const settle = () => new Promise(resolve => setImmediate(resolve));
(async () => {
  await settle();
  assert.equal(url,'/compare?symbols=A,B');
  assert.equal(get('chips').children.length,2);
  assert.equal(lines.length,2); assert.equal(lines[0].length,22);
  assert.equal(lines[0][0].value,0); assert.equal(lines[0].at(-1).value,(70/49-1)*100);
  const table = get('fields').children[0];
  assert.equal(table.children.length,2);
  assert.match(table.children[1].children[1].children[1].className,/best/);
  const place = table.children[1].children[1].children[1].children[1];
  assert.equal(place.textContent, '섹터 3/40위');
  assert.equal(place.title, '정보기술 섹터에서 값이 있는 종목 40개 중 3위');
  assert.equal(table.children[1].children[1].children[2].children.length, 0, 'no rank, no note');
  assert.match(get('date').textContent, /섹터 n\/m위/);
  assert.equal(get('years').children.length,4);
  const income = get('years').children[3].children[0].children[1].children[0];
  assert.equal(income.children[0].scope, 'row');
  assert.equal(income.children[1].textContent, '-$1.50B');
  assert.equal(income.children[2].textContent, '-EUR 1.50B');
  const css = fs.readFileSync('web/static/style.css', 'utf8');
  assert.match(css, /\.table-scroll\s*\{[^}]*position:\s*relative/);
  assert.match(css, /\.sr-only\s*\{[^}]*clip-path:\s*inset\(50%\)/);
  for (const [index, length] of [[1,64],[2,127],[3,253]]) {
    get('periods').children[index].click(); assert.equal(lines[0].length,length);
  }
  assert.equal(get('short').textContent,'B: 기간 자료 부족');
  get('peers').children[1].click(); await settle(); assert.equal(url,'/compare?symbols=A,B,C');
  get('chips').children[1].click(); await settle(); assert.equal(url,'/compare?symbols=A,C');
})().catch(error => { console.error(error); process.exitCode = 1; });
