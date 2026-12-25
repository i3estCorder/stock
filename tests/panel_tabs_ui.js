const assert = require('node:assert/strict'), vm = require('node:vm'), fs = require('node:fs');
const row = {}, panels = {}, window = {};
let focused;
const tabs = ['overheat', 'moves', 'insiders'].map(id => {
  const off = new Set(id === 'overheat' ? [] : ['panel-off']);
  panels[id] = {off, contains: node => id === 'insiders' && node === row, classList:{toggle(name, on) { on ? off.add(name) : off.delete(name); }}};
  const attrs = {'aria-controls':id};
  return {attrs, getAttribute: key => attrs[key], setAttribute(key, value) { attrs[key] = value; }, focus() { focused = id; }};
});
vm.runInNewContext(fs.readFileSync(require.resolve('../web/static/panel_tabs.js'), 'utf8'),
  {window, document:{querySelectorAll: () => tabs, getElementById: id => panels[id]}});
const open = () => Object.keys(panels).filter(id => !panels[id].off.size);
const press = (index, key) => tabs[index].onkeydown({key, preventDefault() {}});
tabs[1].onclick();
assert.deepEqual(open(), ['moves']);
assert.deepEqual(tabs.map(tab => [tab.attrs['aria-selected'], tab.tabIndex]), [['false', -1], ['true', 0], ['false', -1]]);
press(2, 'ArrowRight');
assert.deepEqual([open(), focused], [['overheat'], 'overheat']);
press(0, 'ArrowLeft');
assert.deepEqual([open(), focused], [['insiders'], 'insiders']);
tabs[0].onclick();
window.openPanelOf(row);
assert.deepEqual(open(), ['insiders']);
window.openPanelOf({});
assert.deepEqual(open(), ['insiders']);
console.log('panel tabs ui ok');
