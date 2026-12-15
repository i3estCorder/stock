const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const handlers = {}, nodes = {};
const document = {
  title: '기존 제목',
  getElementById(id) {
    return nodes[id] ??= {dataset: {symbol: 'GOOGL', name: '알파벳'}, addEventListener(type, listener) { this[type] = listener; }};
  }
};
const disclosures = [{open:true}, {open:false}];
document.getElementById('stock-page').querySelectorAll = selector => selector.includes('method-info') ? disclosures : [];
let printed = 0;
const window = {
  openStockChart() {},
  print() { printed++; },
  addEventListener(type, listener) { handlers[type] = listener; }
};
const date = new Date(2026, 0, 2, 23, 59);
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../web/static/stock.js'), 'utf8'), {
  document, window, Date: class { constructor() { return date; } },
  fetch: () => new Promise(() => {})
});
nodes['export-pdf'].click();
assert.equal(printed, 1);
assert.equal(document.title, '기존 제목');
handlers.beforeprint();
handlers.beforeprint();
assert.equal(document.title, 'GOOGL 알파벳 2026-01-02');
assert.ok(disclosures.every(d => d.open));
handlers.afterprint();
assert.deepEqual(disclosures.map(d => d.open), [true,false]);
assert.equal(document.title, '기존 제목');
