const assert = require('node:assert/strict'), vm = require('node:vm'), fs = require('node:fs');
const {percent, badge, safe} = require('../web/static/moves.js');
assert.deepEqual([.0812, -.0301].map(percent), ['+8.1%', '-3.0%']);
assert.equal(badge({category:'market', confidence:'low'}), '업종 또는 시장, 확신도 낮음');
assert.equal(badge({category:'unknown', confidence:'low'}), '원인 미확인');
assert.deepEqual(['https://a.com', 'javascript:alert(1)', ' https://a.com'].map(safe), [true, false, false]);

class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.attrs = {}; this.dataset = {}; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  setAttribute(key, value) { this.attrs[key] = value; }
  all(tag) { return this.children.flatMap(child => [...(child.tag === tag ? [child] : []), ...child.all(tag)]); }
}
const elements = {}, get = id => elements[id] ??= new Node('div');
get('stock-page').dataset.symbol = 'ABC';
let poll, marks, drawn = 0;
const requests = [];
const source = (title, timing, url = 'https://news.example.com/a') => ({title, publisher:'매체', published:timing === 'unknown' ? '' : '2026-11-04', url, host:'news.example.com', timing});
const reason = {summary:'<b>요약</b>', category:'earnings', confidence:'high', written:'2026-12-25',
  sources:[source('기사', ''), source('나중 기사', 'late'), source('모름', 'unknown'), source('나쁜 링크', '', 'javascript:alert(1)')]};
const row = changes => ({date:'2026-11-04', change:.08, state:'idle', error:null, reason:null, ...changes});
let answer = {ok:true, data:{session:'2026-12-24', error:null, moves:[row()]}};
const context = {window:{setMoveData: data => { marks = data; drawn++; }}, clearTimeout() { poll = null; }, setTimeout(fn) { poll = fn; return 1; },
  document:{hidden:false, addEventListener() {}, createElement: tag => new Node(tag), getElementById:get},
  async fetch(url, {method}) { requests.push(method + ' ' + url); return {ok:answer.ok, json:async () => answer.data}; }};
vm.runInNewContext(fs.readFileSync(require.resolve('../web/static/moves.js'), 'utf8'), context);
const settle = () => new Promise(resolve => setImmediate(resolve));
const body = get('moves-body'), button = () => body.all('button')[0], texts = tag => body.all(tag).map(item => item.textContent);
(async () => {
  await settle();
  assert.deepEqual(requests, ['GET /api/stocks/ABC/moves']);
  assert.equal(button().textContent, '이유 찾기');
  assert.equal(body.children[0].className, 'move-plain');
  assert.equal(poll, null);
  // Another AI job is running.
  answer = {ok:false, data:{detail:'투자 논리(XYZ)를 작성하고 있습니다.'}};
  await button().onclick(); await settle();
  assert.equal(requests.at(-1), 'POST /api/stocks/ABC/moves/2026-11-04');
  assert.deepEqual(texts('p'), ['투자 논리(XYZ)를 작성하고 있습니다.']);
  answer = {ok:true, data:{session:'2026-12-24', error:null, moves:[row({state:'running'})]}};
  await button().onclick(); await settle();
  assert.deepEqual([button().textContent, button().disabled], ['찾는 중', true]);
  const before = drawn;
  await poll(); await settle();
  assert.equal(drawn, before);
  assert.ok(poll);
  answer = {ok:true, data:{session:'2026-12-24', error:null, moves:[row({reason, state:'failed', error:'실패'})]}};
  await poll(); await settle();
  assert.equal(poll, null);
  assert.equal(requests.at(-1), 'GET /api/stocks/ABC/moves');
  assert.deepEqual(texts('p'), ['<b>요약</b>', '실패']);
  assert.equal(button().textContent, '다시 찾기');
  assert.equal(body.children[0].className, undefined);
  const links = body.all('a');
  assert.deepEqual(links.map(link => [link.textContent, link.rel]), ['기사', '나중 기사', '모름'].map(title => [title, 'noopener noreferrer']));
  assert.deepEqual(body.all('li').map(item => item.children[1].textContent.trim()), ['매체, news.example.com, 2026-11-04',
    '매체, news.example.com, 2026-11-04, 사후 기사', '매체, news.example.com, 날짜 미확인', '매체, news.example.com, 2026-11-04']);
  assert.equal(marks[0].text, '<b>요약</b>');
  console.log('moves ui ok');
})().catch(error => { console.error(error); process.exitCode = 1; });
