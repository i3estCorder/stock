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

async function testConflict() {
  const vm = require('node:vm');
  const fs = require('node:fs');
  const path = require('node:path');
  const elements = {};
  function element() {
    return {
      children: [], attrs: {},
      append(child) { this.children.push(child); },
      replaceChildren() { this.children = []; },
      setAttribute(key, value) { this.attrs[key] = value; },
      addEventListener(type, callback) { this[type] = callback; }
    };
  }
  const message = '다른 종목(MU)을 작성하고 있습니다. 끝난 뒤 다시 눌러 주세요.';
  const requests = [];
  const document = {
    hidden: false, addEventListener() {}, createElement: element,
    getElementById(id) { return elements[id] ??= {...element(), dataset: {symbol: 'AAPL'}}; }
  };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../web/static/thesis.js'), 'utf8'), {
    document, clearTimeout() {},
    setTimeout() { assert.fail('409 응답 뒤에는 상태를 다시 조회하지 않아야 합니다.'); },
    async fetch(url, {method}) {
      requests.push(method);
      if (method === 'POST') return {ok: false, status: 409, json: async () => ({detail: message})};
      return {ok: true, json: async () => url.endsWith('/checkup') ? {items: []} : {state: 'idle'}};
    }
  });
  await new Promise(resolve => setImmediate(resolve));
  const button = elements['thesis-write'];
  await button.click();
  assert.equal(button.disabled, false);
  assert.equal(button.textContent, '다시 쓰기');
  const [alert] = elements['thesis-result'].children;
  assert.equal(alert.attrs.role, 'alert');
  assert.equal(alert.textContent, message);
  assert.deepEqual(requests, ['GET', 'GET', 'POST']);
}

testConflict().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
