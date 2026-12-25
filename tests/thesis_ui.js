const assert = require('node:assert/strict');
const {view, positions, convictions} = require('../web/static/thesis.js');
const saved = {position: 'long', conviction: 'medium', written: '2026-12-12', basis: '2026-09-03'};
assert.match(view({}).message, /아직 작성한/);
assert.equal(view({thesis: saved}).meta, '매수 관점, 확신도 보통, 2026-12-12 작성, 2026-09-03 분기 기준');
assert.equal(view({state: 'running'}).button, '작성하는 중');
assert.equal(view({state: 'running'}).running, true);
assert.equal(view({state: 'failed', error: '오류', thesis: saved}).button, '다시 쓰기');
assert.equal(view({state: 'failed', error: '오류', thesis: saved}).error, '오류');
assert.match(view({thesis: saved, stale: true, latest: '2026-12-03'}).stale, /2026-12-03/);
assert.deepEqual(Object.values(positions), ['매수 관점', '매도 관점', '관망']);
assert.deepEqual(Object.values(convictions), ['확신도 높음', '확신도 보통', '확신도 낮음']);

async function testConflict(peers, first, label = '01-28 (예상)') {
  const vm = require('node:vm');
  const fs = require('node:fs');
  const path = require('node:path');
  const elements = {};
  let focused;
  function element() {
    return {
      children: [], attrs: {},
      append(child) { this.children.push(child); },
      replaceChildren() { this.children = []; },
      setAttribute(key, value) { this.attrs[key] = value; }, removeAttribute(key) { delete this[key]; },
      focus() { focused = this; }, scrollIntoView() {},
      addEventListener(type, callback) { this[type] = callback; }
    };
  }
  const message = '다른 종목(MU)을 작성하고 있습니다. 끝난 뒤 다시 눌러 주세요.';
  const requests = [];
  const document = {
    hidden: false, addEventListener() {}, createElement: element,
    getElementById(id) { return elements[id] ??= {...element(), dataset: {symbol: 'AAPL'}}; }
  };
  const context = {window: {},
    document, clearTimeout() {},
    setTimeout() { assert.fail('409 응답 뒤에는 상태를 다시 조회하지 않아야 합니다.'); },
    async fetch(url, {method}) {
      if (url.endsWith('/events')) return {ok: true, json: async () => (first === null ? {failed: true, earnings: null, events: []} : {failed: false,
        earnings: {when: '2027-01-28 (예상) 뉴욕 장 마감 후', source: 'Stock Analysis, 2026-12-25 확인'},
        events: [first || {when: '날짜 미정', event: '미정', ai: true},
          {day: '2027-01-28', when: '2027-01-28 (예상) 뉴욕 장 마감 후', event: '실적 발표', estimated: true, source: '출처', ai: false}]})};
      requests.push(method);
      if (method === 'POST') return {ok: false, status: 409, json: async () => ({detail: message})};
      return {ok: true, json: async () => url.endsWith('/checkup') ? {items: [{status:'bad'}, {status:'watch'}]} : url.endsWith('/history') ? {history: []} :
        {state: 'idle', watched:['000660'], thesis:{...saved, peers_used:peers, pillars:[],risks:[],exits:[],catalysts:[],
          related:[{symbol:'000660', name:'SK하이닉스', relation:'supplier', note:'관계 근거'}]},
         mentioned_by:[{symbol:'MU', name:'마이크론', relation:'target', note:'역방향 근거'}]}};
    }
  };
  for (const file of ['relations', 'thesis'])
    vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../web/static/' + file + '.js'), 'utf8'), context);
  await new Promise(resolve => setImmediate(resolve));
  const groups = elements['thesis-result'].children;
  const peerLine = groups.find(el => el.textContent === '참고한 다른 투자 논리: ');
  if (peers?.length) {
    assert.deepEqual(peerLine.children.filter(el => el.href).map(el => [el.textContent, el.href]),
      peers.map(code => [code, '/stocks/' + code]));
  } else assert.equal(peerLine, undefined);
  const more = groups.find(el => el.className === 'thesis-more');
  assert.ok(!more.open);
  assert.deepEqual(elements['check-summary'].children.map(el => el.textContent), ['투자 논리','경고 1','주의 1','양호 0']);
  const items = title => more.children[more.children.findIndex(el => el.textContent === title) + 1].children[0].children;
  const related = items('관련 회사'), reverse = items('다른 투자 논리에서 언급');
  assert.deepEqual(related.map(n => n.textContent.trim()), ['공급사','SK하이닉스','관심종목','관계 근거']);
  assert.equal(related[1].href, '/stocks/000660');
  assert.equal(reverse[0].href, '/stocks/MU');
  assert.equal(reverse[1].textContent, ' 투자 논리에서 이 종목을 인수 대상으로 언급');
  const button = elements['thesis-write'];
  await button.click();
  assert.equal(button.disabled, false);
  assert.equal(button.textContent, '다시 쓰기');
  const [alert] = elements['thesis-result'].children;
  assert.equal(alert.attrs.role, 'alert');
  assert.equal(alert.textContent, message);
  assert.deepEqual(requests, ['GET', 'GET', 'GET', 'POST']);
  // Drawing the thesis or its error again leaves the earnings date alone.
  assert.equal(elements['fact-event'].textContent, label);
  if (first === null) {
    assert.equal(elements['next-event'].hidden, true);
    assert.equal(elements['event-note'].textContent, '오늘은 실적 발표일을 새로 확인하지 못했습니다.');
    return;
  }
  assert.equal(elements['next-event'].textContent, `다음 일정 ${label} ${first?.event || '실적 발표'}`);
  assert.equal(elements['next-event'].hidden, false);
  assert.equal(elements['event-note'].textContent, (first?.event === '인도량' ? '다음 일정은 인도량입니다. ' : '') + '다음 실적 발표 2027-01-28 (예상) 뉴욕 장 마감 후 (출처 Stock Analysis, 2026-12-25 확인).');
  if (first) return;
  elements['fact-event'].onclick({preventDefault() {}});
  assert.equal(focused, elements['event-note']);
}

Promise.all([testConflict(['MU', 'MRVL']), testConflict([]), testConflict(),
  testConflict([], {when: '2027년 1월 초 (추정)', day: null, event: '잠정실적', estimated: true, ai: true}, '2027년 1월 초 (추정)'),
  testConflict([], {when: '2027-01-02 (추정)', day: '2027-01-02', event: '인도량', estimated: true, ai: true}, '01-02 (추정)'),
  testConflict([], null, '확인 못 함')]).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
