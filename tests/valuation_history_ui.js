const assert = require('node:assert/strict');
const view = require('../web/static/valuation_history.js');

const day = i => new Date(Date.UTC(2016, 0, 8 + 7 * i)).toISOString().slice(0, 10);
const points = Array.from({ length: 530 }, (_, i) => [day(i), i === 100 ? null : 20 + i % 10, 2, i === 100 ? 'negative' : null, null]);
const range = { start: '2016-02-01', weeks: 525, negative: 1, missing: 0, reason: null, median: 24.5, low: 20, high: 29, percentile: .934 };
const none = { reason: 'history' };
const metric = { current: 28.04, last: false, message: null, ranges: { 3: range, 5: range, 10: range } };

assert.equal(view.headline('per', 10, metric), '현재 PER 28.0배, 최근 10년 중앙값 24.5배, 백분위 93');
assert.equal(view.headline('per', 5, { ...metric, current: null }), '지금은 순이익이 0 이하라 PER이 없습니다. 최근 5년 중앙값 24.5배');
assert.match(view.headline('pbr', 5, { ...metric, last: true }), /^마지막 주 PBR/);
assert.deepEqual(view.usable({ ranges: { 3: range, 5: range, 10: none } }), [5, 3]);
const data = { date: '2026-03-04', cut: '2016-02-01', stale: true };
const notes = view.notes('per', 5, { ...metric, ranges: { 3: range, 5: { ...range, high: 900 }, 10: none } }, data);
for (const text of ['2026.03.04까지', '0 이하인 1주는 뺐습니다', '200배를 넘는', '2016.02.01 이전은', '이전 결과', '10년은 그 기간의 자료가 모자라 고를 수 없습니다']) assert.ok(notes.includes(text), text);
assert.ok(!view.notes('pbr', 5, { ...metric, ranges: { 3: range, 5: { ...range, high: 900 }, 10: range } }, data).includes('200배'));
const few = { reason: 'weeks', weeks: 52 };
assert.ok(view.notes('per', 10, { ...metric, ranges: { 3: few, 5: few, 10: range } }, data).includes('3년과 5년은 값이 있는 주가 156개보다 적어 고를 수 없습니다.'));
assert.equal(view.shortage({ ranges: { 3: few } }, { cut: null }), '최근 3년에 값이 있는 주가 52개라 표시하지 않습니다(156개 필요).');
// Only periods that reach back before a small spin-off mention it.
for (const [date, shown] of [['2021-11-05', true], ['2016-01-15', false]]) {
  const text = view.notes('per', 10, metric, { ...data, spin_off: { date, lowered: .0448 } });
  assert.equal(text.includes('이전 값은 작은 분사가 과거 가격에 반영되어 최대 4.5% 낮게'), shown);
}
assert.equal(view.shortage({ ranges: { 3: none } }, { cut: null }), '3년치 자료가 없습니다.');
assert.match(view.shortage({ ranges: { 3: none } }, data), /2016\.02\.01 이전은/);
assert.equal(view.describe('per', points[100]), '2017.12.08 PER 없음(순이익 0 이하)');
assert.equal(view.describe('per', points[0]), '2016.01.08 PER 20.0배');
assert.deepEqual(view.ticks(0, 40), [0, 10, 20, 30, 40]);
assert.deepEqual(view.ticks(.9, 2.1), [1, 1.5, 2]);

for (const width of [340, 1200]) {
  const drawn = view.layout('per', 10, metric, points, width, 240);
  assert.equal(drawn.line.split('M').length - 1, 2, 'the loss week breaks the line');
  assert.ok(!/NaN|Infinity/.test(drawn.line));
  assert.ok(drawn.labels.every((item, i) => !i || item.at - drawn.labels[i - 1].at >= 14 - 1e-9), 'labels do not overlap');
  assert.ok(drawn.labels.every(item => item.y >= drawn.plot.top - 1e-9 && item.y <= drawn.plot.bottom + 1e-9));
}
// Values over the cap stay at the upper edge; a flat series still draws.
const high = view.layout('per', 10, { ...metric, ranges: { 10: { ...range, high: 900 } } }, points, 400, 240);
assert.equal(high.y(900), high.plot.top);
const flat = view.layout('pbr', 10, { ...metric, current: 2, ranges: { 10: { ...range, median: 2, low: 2, high: 2 } } }, points, 400, 240);
assert.ok(!/NaN/.test(flat.line));
console.log('valuation history ui ok');
