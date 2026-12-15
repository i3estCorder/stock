const assert = require('node:assert/strict');
import('../web/static/avatars.js').then(({ AVATARS }) => {
  assert.deepEqual(Object.keys(AVATARS), ['elon', 'karpathy', 'jobs', 'sherlock', 'tani', 'jony', 'mitnick',
    'buffett', 'graham', 'damodaran', 'lynch', 'dalio', 'munger', 'marks']);
  assert.deepEqual(Object.values(AVATARS).map((a) => a.name), ['일론', '카파시', '잡스', '셜록', '탄이', '조니', '미트닉',
    '버핏', '그레이엄', '다모다란', '린치', '달리오', '멍거', '막스']);
  for (const a of Object.values(AVATARS)) {
    assert.ok(a.props.length);
    for (const [front, back, top, art] of a.layers) {
      const rows = art.trim().split('\n');
      assert.ok(front <= back && top + rows.length <= 16 && rows.every((row) => row.length === 16), a.name);
    }
    assert.match(a.color, /^#[0-9a-f]{6}$/);
  }
  const colors = Object.values(AVATARS).map((a) => a.color), dev = new Set(colors.slice(0, 7)), securities = new Set(colors.slice(7));
  assert.ok(dev.size <= 3 && securities.size === 1 && !dev.has(colors[7]));
}).catch((error) => { console.error(error); process.exit(1); });
