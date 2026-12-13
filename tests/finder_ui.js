const assert = require('node:assert/strict');
const {recent, shortcut} = require('../web/static/finder.js');
for (const tagName of ['INPUT','SELECT','TEXTAREA']) assert.equal(shortcut({key:'/',target:{tagName}}), false);
assert.equal(shortcut({key:'/',target:{isContentEditable:true}}), false);
assert.ok(shortcut({key:'/',target:{}}));
let history = [];
for (let i=0; i<10; i++) history = recent(history, {symbol:String(i)});
assert.equal(history.length,8);
assert.equal(recent(history,{symbol:'6'})[0].symbol,'6');
const nodes = {};
function node() {
  return {children:[], append(child){this.children.push(child);},replaceChildren(){this.children=[];},
    focus(){document.activeElement=this;}, click(){this.onclick();},setAttribute(){},removeAttribute(){},
    scrollIntoView(){}, showModal(){this.open=true;},close(){this.open=false;this.onclose();}};
}
const opener = node();
let listener, url;
const document = {activeElement:opener, querySelector:()=>null, createElement:node,
  getElementById:id=>id==='stock-page'?null:nodes[id]??=node(),addEventListener:(key,fn)=>listener=fn};
require('node:vm').runInNewContext(require('node:fs').readFileSync('web/static/finder.js','utf8'), {
  document,navigator:{platform:'Mac'}, AbortController, clearTimeout, setTimeout,location:{assign:path=>url=path},
  fetch:async()=>({ok:true,json:async()=>({stocks:[{symbol:'A'},{symbol:'B'}]})})
});
const press = (key,extra={})=>listener({key,target:document.activeElement,preventDefault(){},...extra});
(async()=>{
  for(const mod of ['metaKey','ctrlKey']) {
    press('k',{[mod]:true});
    await new Promise(resolve=>setImmediate(resolve));
    assert.ok(nodes['finder-modal'].open);
    press('ArrowDown');press('ArrowDown');press('Enter');assert.equal(url,'/stocks/B');
    press('ArrowUp');press('Enter');assert.equal(url,'/stocks/A');
    press('Escape');assert.equal(document.activeElement,opener);
  }
})();
