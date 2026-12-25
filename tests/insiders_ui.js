const assert = require('node:assert/strict');
const {money, planned, people, total, message, days} = require('../web/static/insiders.js');
assert.deepEqual([1000118.13, 797143, null].map(money), ['$1.00M', '$797.14K', '-']);
assert.deepEqual([true, false, null].map(planned), ['사전 계획(10b5-1)', '사전 계획 아님', '사전 계획 여부 미확인']);
assert.equal(total({people:0, value:null, unpriced:0}), '없음');
assert.equal(total({people:1, value:null, unpriced:1}), '1명, 금액 없음');
assert.equal(total({people:2, value:1500, unpriced:1}), '2명, $1.50K (가격 없는 1건 제외)');
// Nothing traded, nothing to read, nothing readable and partly readable are different answers.
assert.match(message({failed:true}), /가져오지 못했습니다/);
assert.match(message({read:0, total:0, trades:[]}), /대상 공시가 없습니다/);
assert.match(message({read:0, total:3, trades:[]}), /가져오지 못했습니다/);
assert.equal(message({read:3, total:3, trades:[]}), '최근 12개월에 공시된 장내 매수와 매도가 없습니다.');
assert.equal(message({read:2, total:3, trades:[]}), '공시 3건 중 2건만 읽었습니다. 읽은 공시에는 장내 매수와 매도가 없습니다.');
assert.match(message({pending:true, done:2, total:9}), /2 \/ 9건/);
const trade = (kind, date, ...names) => ({kind, date, value:1000, owners:names.map(name => ({name}))});
assert.equal(people([{name:'가'}, {name:'나'}]), '가 외 1명');
assert.deepEqual(days([trade('sell', '2026-12-02', '가'), trade('buy', '2026-12-02', '나', '다'), trade('sell', '2026-12-01', '라')]), [
  {date:'2026-12-02', buy:true, sell:true, text:'매수: 나 외 1명 $1.00K\n매도: 가 $1.00K'}, {date:'2026-12-01', buy:false, sell:true, text:'매도: 라 $1.00K'}]);
console.log('insiders ui ok');
