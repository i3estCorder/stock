const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
const rank = require('../web/static/sector_rank.js');
assert.equal(rank.position(1, 85), 100);
assert.equal(rank.position(85, 85), 0);
assert.equal(rank.position(43, 85), 50);
assert.equal(rank.position(1, 1), 100);
assert.equal(rank.rankText({ rank: 12, total: 75, top: 16 }), '12위 / 75개, 상위 16%');
assert.equal(rank.rankText({ rank: null, note: '적자라 순위에서 제외했습니다.' }), '적자라 순위에서 제외했습니다.');
assert.equal(rank.rankText({ rank: null }), '순위 없음');
assert.equal(rank.rankText({ key: 'dividend_yield', rank: 33, total: 40, top: 83 }), '33위 / 배당주 40개, 상위 83%');

class Node {
  constructor(tag) { this.tagName = (tag || 'div').toUpperCase(); this.children = []; this.style = {}; this.attributes = {}; this.className = ''; this.textContent = ''; this.dataset = {}; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  setAttribute(key, value) { this.attributes[key] = value; }
}
const fields = { per: { label: 'PER', unit: 'times' }, roe: { label: 'ROE', unit: 'percent' } };
const answer = {
  symbol: 'NVDA', sector: '정보기술', count: 85, session: '2026-12-11', message: null, fields,
  groups: [
    { label: '가치', metrics: [{ key: 'per', value: -3, rank: null, total: 75, top: null, median: 30.3, note: '적자라 순위에서 제외했습니다.' }] },
    { label: '수익성', metrics: [{ key: 'roe', value: .7633, rank: 10, total: 82, top: 13, median: .1834, note: null }] },
  ],
};
function page(respond) {
  const ids = {}, calls = [];
  const context = {
    document: { getElementById: id => ids[id] ??= new Node(), createElement: tag => new Node(tag) },
    URLSearchParams, encodeURIComponent, Number, Math,
    fetch: async url => { calls.push(url); return respond(url); },
  };
  ids['stock-page'] = new Node(); ids['stock-page'].dataset.symbol = 'NVDA';
  ids['peer-link'] = new Node(); ids['peer-link'].hidden = true;
  vm.runInNewContext(fs.readFileSync('web/static/fields.js', 'utf8') + '\n' + fs.readFileSync('web/static/sector_rank.js', 'utf8'), context);
  return { ids, calls };
}
const settle = () => new Promise(resolve => setTimeout(resolve, 0));
(async () => {
  const { ids, calls } = page(() => ({ ok: true, json: async () => answer }));
  await settle();
  assert.deepEqual(calls, ['/api/stocks/NVDA/sector']);
  assert.equal(ids['peer-status'].textContent, '정보기술 섹터 85개 종목 기준, 2026-12-11 종가. 막대는 오른쪽일수록 섹터 안에서 좋은 값입니다.');
  const [value, profit] = ids['peer-groups'].children;
  assert.equal(value.children[0].textContent, '가치');
  const loss = value.children[1].children[0];
  assert.deepEqual(loss.children.map(node => node.textContent), ['PER', '-3.0배', '', '적자라 순위에서 제외했습니다.', '섹터 중앙값 30.3배']);
  assert.match(loss.children[2].className, /empty/);
  assert.equal(loss.children[2].children.length, 0);
  assert.match(loss.children[3].className, /muted/);
  const roe = profit.children[1].children[0];
  assert.deepEqual(roe.children.map(node => node.textContent), ['ROE', '76.3%', '', '10위 / 82개, 상위 13%', '섹터 중앙값 18.3%']);
  assert.equal(roe.children[2].children[0].style.left, rank.position(10, 82) + '%');
  assert.equal(roe.children[2].attributes['aria-hidden'], 'true');
  assert.equal(ids['peer-link'].hidden, false);
  assert.equal(ids['peer-link'].href, '/screener?sector=%EC%A0%95%EB%B3%B4%EA%B8%B0%EC%88%A0');

  const outside = page(() => ({ ok: true, json: async () => ({ ...answer, groups: [], message: '스크리너 대상 종목이 아니어서 섹터 순위를 계산하지 않습니다.' }) }));
  await settle();
  assert.equal(outside.ids['peer-status'].textContent, '스크리너 대상 종목이 아니어서 섹터 순위를 계산하지 않습니다.');
  assert.equal(outside.ids['peer-link'].hidden, true);
  assert.equal(outside.ids['peer-groups'].children.length, 0);
  const failed = page(() => ({ ok: false, json: async () => ({ detail: '종목을 찾지 못했습니다.' }) }));
  await settle();
  assert.equal(failed.ids['peer-status'].textContent, '종목을 찾지 못했습니다.');
  const broken = page(() => { throw new Error('연결 실패'); });
  await settle();
  assert.equal(broken.ids['peer-status'].textContent, '연결 실패');
  console.log('sector rank ui ok');
})().catch(error => { console.error(error); process.exit(1); });
