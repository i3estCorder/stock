const assert = require('node:assert/strict');
import('../web/static/avatars.js').then(({ AVATARS }) => {
  assert.deepEqual(Object.keys(AVATARS), ['elon', 'karpathy', 'jobs', 'sherlock', 'tani', 'jony', 'mitnick']);
  assert.deepEqual(Object.values(AVATARS).map((a) => a.name), ['일론', '카파시', '잡스', '셜록', '탄이', '조니', '미트닉']);
  for (const a of Object.values(AVATARS)) {
    assert.equal(a.props.length, 2);
    assert.match(a.color, /^#[0-9a-f]{6}$/);
  }
  assert.ok(new Set(Object.values(AVATARS).map((a) => a.color)).size <= 3);
}).catch((error) => { console.error(error); process.exit(1); });
