// AI Office 직원 아바타: 작은 정육면체를 쌓은 픽셀 3D(복셀) 캐릭터를 three.js로 그린다.
//
// 한 캐릭터는 16x16x16 격자에 들어간다. 앞에서 본 그림을 앞(z=0)에서 뒤(z=15)로 겹친 층으로 적는다.
// 층 하나는 [앞 z, 뒤 z, 첫 줄의 y(맨 위가 0), 그림]이고, 나중에 적은 층이 앞서 적은 블록을 덮어쓴다.
const BLUE = '#244cbb', TEAL = '#0f8a7a', AMBER = '#c27a12', GREEN = '#3d8b27';
const COLORS = { b: '#c6d2ea', s: '#8c9dc0', k: '#172640', w: '#ffffff', g: '#7d8ba3' };   // a는 직원별 포인트 색

// 모두가 함께 쓰는 몸: 머리, 눈 두 개, 몸통, 팔, 발.
const BODY = [
  [4, 11, 3, `
....bbbbbbbb....
....bbbbbbbb....
....bbbbbbbb....
....bbbbbbbb....
....bbbbbbbb....
....bbbbbbbb....`],
  [4, 4, 5, `
.....k....k.....
.....k....k.....`],
  [6, 9, 9, `
.....ssssss.....
....ssssssss....
....ssssssss....
.....ssssss.....
.....ssssss.....
.....ss..ss.....
.....ss..ss.....`],
  [4, 7, 10, `
..sss......sss..`],
  [5, 5, 15, `
.....ss..ss.....`],
];

export const AVATARS = {
  elon: { name: '일론', props: ['선장 모자', '로켓 배지'], color: BLUE, layers: [
    [4, 11, 0, `
....aaaaaaaa....`],
    [3, 12, 1, `
...aaaaaaaaaa...`],
    [3, 3, 1, `
...aaaawwaaaa...`],
    [4, 11, 2, `
....wwwwwwww....`],
    [2, 3, 3, `
....kkkkkkkk....`],
    [5, 5, 9, `
.......a........
......aaa.......
......awa.......
.....aaaaa......
.......w........`],
  ] },
  karpathy: { name: '카파시', props: ['안경', '칠판 막대'], color: BLUE, layers: [
    [3, 3, 4, `
...aaaa..aaaa...
...a..aaaa..a...
...a..a..a..a...
...aaaa..aaaa...`],
    [4, 8, 5, `
...a........a...`],
    [3, 3, 9, `
.........ggggggg
.........gkkkwwg
.........gkwwkkg
.........gwkkkkg
.........ggggggg`],
    [3, 3, 4, `
w...............
g...............
.g..............
.g..............
..g.............
..g.............
...g............`],
  ] },
  jobs: { name: '잡스', props: ['둘둘 만 문서', '펜'], color: AMBER, layers: [
    [3, 5, 5, `
............www.
............www.
............www.
............aaa.
............www.
............www.
............www.
............www.`],
    [4, 4, 5, `
.............k..`],
    [3, 4, 4, `
.kk.............
.aa.............
.aa.............
.aa.............
.aa.............
.aa.............
.aa.............
.ww.............
.k..............`],
  ] },
  sherlock: { name: '셜록', props: ['사냥 모자', '돋보기'], color: AMBER, layers: [
    [7, 8, 0, `
......kkkk......`],
    [5, 10, 1, `
.....aaaaaa.....`],
    [4, 11, 2, `
....aaaaaaaa....`],
    [6, 9, 2, `
...aaaaaaaaaa...
...a........a...
...a........a...`],
    [2, 3, 3, `
.....aaaaaa.....`],
    [12, 13, 3, `
.....aaaaaa.....`],
    [3, 3, 4, `
............kkk.
...........kwwwk
...........kwwwk
...........kwwwk
............kkk.
.............a..
.............a..
.............a..
.............a..`],
  ] },
  tani: { name: '탄이', props: ['체크리스트 판', '큰 체크 표시'], color: TEAL, layers: [
    [3, 3, 6, `
............kk..
..........wwwwww
..........wawggw
..........wwwwww
..........wawggw
..........wwwwww
..........wawggw
..........wwwwww`],
    [3, 4, 3, `
.....a..........
....aa..........
...aa...........
a.aa............
aaa.............
.a..............`],
  ] },
  jony: { name: '조니', props: ['자', '컴퍼스'], color: TEAL, layers: [
    [3, 3, 2, `
.aaa............
.aww............
.aaa............
.aaw............
.aaa............
.aww............
.aaa............
.aaw............
.aaa............
.aww............
.aaa............
.aaw............
.aaa............`],
    [3, 3, 4, `
.............a..
.............a..
............kkk.
............k.k.
............k.k.
............k.k.
...........k...k
...........k...k
...........k...a`],
  ] },
  mitnick: { name: '미트닉', props: ['후드', '열쇠'], color: BLUE, layers: [
    [6, 11, 0, `
.....aaaaaa.....`],
    [3, 12, 1, `
....aaaaaaaa....`],
    [3, 12, 2, `
...aaaaaaaaaa...
...a........a...
...a........a...
...a........a...
...a........a...
...a........a...
...a........a...
....a......a....`],
    [12, 12, 3, `
...aaaaaaaaaa...
...aaaaaaaaaa...
...aaaaaaaaaa...
...aaaaaaaaaa...
...aaaaaaaaaa...
...aaaaaaaaaa...
....aaaaaaaa....`],
    [2, 2, 6, `
...........kkkk.
...........k..k.
...........k..k.
...........kkkk.
............k...
............k...
............kkk.
............k...
............kkk.`],
  ] },
  // 증권팀: 작게 보여도 알아보도록 소품을 개발팀보다 크게 만든다.
  buffett: { name: '버핏', props: ['안경', '돈주머니'], color: GREEN, layers: [
    [3, 3, 4, `
...aaaa..aaaa...
...a..aaaa..a...
...a..a..a..a...
...aaaa..aaaa...`],
    [4, 8, 5, `
...a........a...`],
    [3, 5, 8, `
...........kkk..
...........kkk..
..........aaaaa.
.........aawwwaa
.........aawawaa
.........aawwwaa
..........aaaaa.`],
  ] },
  graham: { name: '그레이엄', props: ['돋보기', '장부'], color: GREEN, layers: [
    [3, 3, 7, `
.kkkk...........
kwwwwk..........
kwwwwk..........
kwwwwk..........
kwwwwk..........
.kkkk...........
..aa............
..aa............
..aa............`],
    [3, 4, 8, `
.........aaaaaaa
.........awwkwwa
.........aggkgga
.........awwkwwa
.........aggkgga
.........awwkwwa
.........aaaaaaa`],
  ] },
  damodaran: { name: '다모다란', props: ['계산기', '막대그래프'], color: GREEN, layers: [
    [3, 4, 7, `
kkkkkkk.........
kwwwwwk.........
kwwwwwk.........
kkkkkkk.........
kakakak.........
kkkkkkk.........
kakakak.........
kkkkkkk.........`],
    [3, 4, 5, `
..............aa
..............aa
..............aa
...........aa.aa
...........aa.aa
...........aa.aa
........aa.aa.aa
........aa.aa.aa
........aa.aa.aa
........kkkkkkkk`],
  ] },
  lynch: { name: '린치', props: ['쇼핑백'], color: GREEN, layers: [
    [3, 3, 6, `
..........kkkk..
..........k..k..`],
    [3, 5, 8, `
........aaaaaaaa
........aaaaaaaa
........aawaawaa
........aawaawaa
........aaawwaaa
........aaaaaaaa
........aaaaaaaa`],
  ] },
  dalio: { name: '달리오', props: ['톱니바퀴'], color: GREEN, layers: [
    [3, 4, 7, `
........a..a..a.
.........aaaaa..
........aaaaaaa.
........aawwwaa.
.......aaawwwaaa
........aawwwaa.
........aaaaaaa.
.........aaaaa..
........a..a..a.`],
  ] },
  munger: { name: '멍거', props: ['뒤집힌 삼각 표지판', 'X 표시'], color: GREEN, layers: [
    [3, 3, 7, `
.......aaaaaaaaa
.......awwwwwwwa
.......awwkwkwwa
........awwkwwa.
........awkwkwa.
.........awwwa..
..........awa...
...........a....`],
  ] },
  marks: { name: '막스', props: ['방패', '경고 삼각형'], color: GREEN, layers: [
    [3, 4, 7, `
aaaaaaa.........
aaaaaaa.........
aaaaaaa.........
awwwwwa.........
aaaaaaa.........
aaaaaaa.........
.aaaaa..........
..aaa...........
...a............`],
    [3, 3, 7, `
...........kk...
..........kwwk..
..........kaak..
.........kwaawk.
.........kwaawk.
........kwwwwwwk
........kwwaawwk
........kkkkkkkk`],
  ] },
};

const SIZE = 36;            // 낮은 해상도로 그린 뒤 CSS로 72px까지 확대해 픽셀이 보이게 한다
const SPEED = 0.7;          // 초당 라디안, 천천히 돈다
const REST = -0.24;         // 멈춰 있을 때의 각도, 얼굴과 옆면이 함께 보인다

// 층을 겹쳐 { 'x,y,z': 색 글자 }로 만든다.
function blocks(key) {
  const grid = new Map();
  for (const [front, back, top, art] of [...BODY, ...AVATARS[key].layers]) {
    art.trim().split('\n').forEach((row, dy) => [...row].forEach((char, x) => {
      if (char !== '.') for (let z = front; z <= back; z++) grid.set(`${x},${top + dy},${z}`, char);
    }));
  }
  return grid;
}

function build(THREE, key) {
  const grid = blocks(key);
  const model = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshLambertMaterial(), grid.size);
  const place = new THREE.Matrix4(), color = new THREE.Color();
  let i = 0;
  for (const [spot, char] of grid) {
    const [x, y, z] = spot.split(',').map(Number);
    model.setMatrixAt(i, place.makeTranslation(x - 7.5, 7.5 - y, 7.5 - z));
    model.setColorAt(i++, color.set(COLORS[char] || AVATARS[key].color));
  }
  return model;
}

async function start() {
  const slots = [...document.querySelectorAll('[data-avatar]')].filter((slot) => AVATARS[slot.dataset.avatar]);
  if (!slots.length) return;
  const THREE = await import('/static/vendor/three.module.min.js');
  const renderer = new THREE.WebGLRenderer({ antialias: false, alpha: true });   // WebGL이 없으면 여기서 던진다
  renderer.setSize(SIZE, SIZE, false);
  const camera = new THREE.OrthographicCamera(-9.5, 9.5, 9.5, -9.5, 1, 80);
  camera.position.set(0, 12, 38);
  camera.lookAt(0, 0, 0);
  const light = new THREE.DirectionalLight('#ffffff', 1.9);
  light.position.set(-2, 5, 4);
  const still = matchMedia('(prefers-reduced-motion: reduce)');

  const views = new Map();
  const draw = (view) => {
    view.model.rotation.y = view.angle;
    renderer.render(view.scene, camera);
    view.ctx.clearRect(0, 0, SIZE, SIZE);
    view.ctx.drawImage(renderer.domElement, 0, 0);
  };
  let frame = 0;            // 하나만 두어 한 번에 한 명만 움직인다
  const show = (slot) => {
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = SIZE;
    const view = { scene: new THREE.Scene(), model: build(THREE, slot.dataset.avatar), ctx: canvas.getContext('2d'), angle: REST, visible: true };
    view.scene.add(new THREE.AmbientLight('#ffffff', 1.9), light.clone(), view.model);
    draw(view);
    slot.replaceChildren(canvas);
    slot.classList.add('is-3d');
    views.set(slot, view);
    const card = slot.closest('li');
    card.addEventListener('pointerenter', (event) => {
      if (event.pointerType === 'touch' || still.matches) return;
      let last = 0;
      const tick = (now) => {
        view.angle += (now - (last || now)) / 1000 * SPEED;
        last = now;
        if (view.visible) draw(view);
        frame = requestAnimationFrame(tick);
      };
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(tick);
    });
    card.addEventListener('pointerleave', () => {
      cancelAnimationFrame(frame);
      if (view.angle === REST) return;
      view.angle = REST;
      draw(view);
    });
  };

  // 화면에 처음 들어올 때 한 번 그리고, 화면 밖에 있는 동안은 돌려도 그리지 않는다.
  const watcher = new IntersectionObserver((entries) => {
    for (const { target, isIntersecting } of entries) {
      if (views.has(target)) views.get(target).visible = isIntersecting;
      else if (isIntersecting) show(target);
    }
  });
  slots.forEach((slot) => watcher.observe(slot));
}

if (typeof document !== 'undefined') start().catch((error) => console.warn('avatar', error));
