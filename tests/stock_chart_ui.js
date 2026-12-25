const assert = require('node:assert/strict');
const {extremeTop,extremeSpot,filingIndex,tradeIndex,joinsMark,histogramColor,extremeText,volumeLabel,dateLabel,cash}=require('../web/static/stock_chart.js');
assert.deepEqual([[2,1],[1,2],[-2,-1],[-1,-2]].map(([v,p])=>histogramColor(v,p)),
  ['#f04452','#f9a7ad','#3182f6','#9cc5fb']);
assert.equal(extremeText(128.33,127.53,Date.UTC(2026,11,12,1,35)/1000),'$128.33 (-0.6%, 12.12 01:35)');
assert.equal(extremeText(100,105,'2026-12-11'),'$100.00 (+5.0%, 2026-12-11)');

assert.deepEqual([0,9999,10000,99999000,99999999,100000000,200000000,11388680000].map(volumeLabel),
  ['0','9999','1.0만','9999.9만','1.0억','1.0억','2.0억','113.9억']);
assert.equal(dateLabel({year:2026,month:2,day:3},'1w'),'2026-02-03');
assert.equal(dateLabel('2026-12-01','1M'),'2026-12');
assert.equal(extremeText(.5678,.5678,'2026-01-02','1y'),'$0.5678 (0.0%, 2026)');
assert.equal(cash(1.1234,.99),'$1.1234');
assert.equal(cash(.99,1),'$0.99');

// Switch intervals during an unresolved fetch. The scheduler must finish that request
// before starting the new interval, and must never draw the obsolete response.
const vm=require('node:vm'),fs=require('node:fs');
const elements=new Map(),periods=['1d','1w','1M'].map(period=>({dataset:{period},setAttribute(){}}));
const get=id=>{
  if(!elements.has(id))elements.set(id,{textContent:'',style:{},classList:{toggle(){}},replaceChildren(){},contains(){return false;}});
  return elements.get(id);
};
let timer=0, pending=0, peak=0;
const timers=new Map(), requests=[];
const document={getElementById:get,querySelectorAll:s=>s==='[data-period]'?periods:[],addEventListener(){},hidden:false};
const chart=()=>({addSeries:()=>({createPriceLine(){}}),panes:()=>[],subscribeCrosshairMove(){},remove(){},
  timeScale:()=>({subscribeVisibleLogicalRangeChange(){}})});
const ctx={document,window:{}, innerWidth:1000, LightweightCharts:{createChart:chart,CrosshairMode:{Normal:0},LineStyle:{Dashed:2}},
  ResizeObserver:class{observe(){}},clearTimeout:id=>timers.delete(id),setTimeout:f=>{timers.set(++timer,f);return timer;},
  fetch:url=>{pending++;peak=Math.max(peak,pending);return new Promise(resolve=>requests.push({url,finish:()=>{
    pending--;resolve({ok:true,json:async()=>({points:[],more:false})});
  }}));}};
ctx.window.ChartIndicators=require('../web/static/chart_indicators.js');
ctx.window.ChartRegistry=require('../web/static/chart_registry.js');
vm.runInNewContext(fs.readFileSync(require.resolve('../web/static/stock_chart.js'),'utf8'),ctx);
const tick=()=>{const current=[...timers.values()];timers.clear();for(const f of current)f();};
(async()=>{
  ctx.window.openStockChart('A');periods[1].onclick();periods[2].onclick();tick();
  assert.equal(requests.length,1);requests[0].finish();await new Promise(r=>setImmediate(r));tick();
  assert.equal(peak,1);assert.equal(requests.length,2);assert.match(requests[1].url,/interval=1M/);
  assert.equal(get('fullscreen-chart').hidden,true);
  assert.equal(get('stock-price').textContent,'');assert.doesNotMatch(get('chart-message').textContent,/다시 시도/);
  requests[1].finish();await new Promise(r=>setImmediate(r));
  assert.equal(get('stock-price-time').textContent,'현재가를 가져오지 못했습니다');
})().catch(e=>{console.error(e);process.exitCode=1;});

const bars = [{time:'2026-12-11'}, {time:'2026-12-14'}];
assert.equal(filingIndex(bars, '2026-12-12'), 1);
assert.equal(filingIndex(bars, '2026-12-11'), 0);
assert.equal(filingIndex(bars, '2026-12-15'), -1);
assert.equal(filingIndex(bars, null), -1);
assert.deepEqual([[undefined,5],[null,5],[-3,5],[0,5],[0,14],[0,null]].map(([lead, x]) => joinsMark(lead, x)), [false,false,false,true,false,false]);
assert.deepEqual(['2026-12-10','2026-12-11','2026-12-13','2026-12-18'].map(date => tradeIndex(bars, date)), [-1,0,0,1]);

const lowTag = {left:20,right:200,top:270,bottom:288,height:18};
const filing = {left:15,right:55,top:274,bottom:296};
assert.equal(extremeTop(lowTag, [filing]), 250);
assert.equal(extremeTop(lowTag, [{...filing,left:200,right:240}]), 270);
assert.equal(extremeTop({...lowTag,top:20,bottom:38}, [filing]), 20);
assert.equal(extremeTop(lowTag, []), 270);
assert.equal(extremeTop({...lowTag,top:250,bottom:268}, [filing]), 250);
// A tag lifted above one marker must also clear the marker stacked on it.
assert.equal(extremeTop(lowTag, [{...filing,top:230,bottom:252}, filing]), 206);
// A tag moves at most one row of buttons away; otherwise another place beside the price, or none.
const tagBox = {top:270,width:100,height:18}, stack = [274,248,222].map(top => ({left:15,right:55,top,bottom:top+22}));
assert.deepEqual(extremeSpot(tagBox, [20], []), {left:20,top:270});
assert.deepEqual(extremeSpot(tagBox, [20], stack.slice(0,1)), {left:20,top:250});
assert.equal(extremeSpot(tagBox, [20], stack), null);
assert.deepEqual(extremeSpot(tagBox, [20,60], stack), {left:60,top:270});
