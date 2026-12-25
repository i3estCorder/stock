const valuationHistory = (() => {
  const NAMES = { per: 'PER', pbr: 'PBR' }, BASES = { per: '순이익', pbr: '자본' }, CAP = { per: 200 };
  const COLUMN = { per: [1, 3], pbr: [2, 4] };
  const times = value => value.toLocaleString('ko-KR', { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + '배';
  const dots = date => date.replaceAll('-', '.');
  const usable = metric => [10, 5, 3].filter(years => metric.ranges?.[years] && !metric.ranges[years].reason);
  function headline(name, years, metric) {
    const range = metric.ranges[years], median = `최근 ${years}년 중앙값 ${times(range.median)}`;
    if (metric.current === null) return `지금은 ${BASES[name]}이 0 이하라 ${NAMES[name]}이 없습니다. ${median}`;
    return `${metric.last ? '마지막 주' : '현재'} ${NAMES[name]} ${times(metric.current)}, ${median}, 백분위 ${Math.round(range.percentile * 100)}`;
  }
  function notes(name, years, metric, data) {
    const range = metric.ranges[years], list = [`${dots(data.date)}까지 매주 마지막 거래일 기준입니다.`];
    if (metric.current !== null) list.push(`백분위는 값이 있는 ${range.weeks}주 가운데 지금 값 이하인 주의 비율(%)입니다.`);
    if (range.negative) list.push(`${BASES[name]}이 0 이하인 ${range.negative}주는 뺐습니다.`);
    if (range.missing) list.push(`공시 자료가 없는 ${range.missing}주는 뺐습니다.`);
    if (CAP[name] && range.high > CAP[name]) list.push(`${CAP[name]}배를 넘는 구간은 그래프 위쪽을 잘랐습니다.`);
    if (data.cut) list.push(cutNote(data));
    // Weeks before a small spin-off carry the lowered price of Toss.
    if (data.spin_off && range.start < data.spin_off.date) list.push(`${dots(data.spin_off.date)} 이전 값은 작은 분사가 과거 가격에 반영되어 최대 ${(data.spin_off.lowered * 100).toFixed(1)}% 낮게 나옵니다.`);
    const closed = (reason, why) => {
      const blocked = [3, 5, 10].filter(value => metric.ranges[value].reason === reason).map(value => value + '년');
      if (blocked.length) list.push(`${blocked.join('과 ')}은 ${why} 고를 수 없습니다.`);
    };
    closed('weeks', '값이 있는 주가 156개보다 적어');
    closed('history', '그 기간의 자료가 모자라');
    if (data.stale) list.push('새 자료를 가져오지 못해 이전 결과를 보여 줍니다.');
    return list.join(' ');
  }
  function describe(name, point) {
    const [value, why] = COLUMN[name];
    return `${dots(point[0])} ${NAMES[name]} ` + (point[value] !== null ? times(point[value]) :
      point[why] === 'negative' ? `없음(${BASES[name]} 0 이하)` : '없음(공시 자료 없음)');
  }
  // Round steps for the grid, about four lines.
  function ticks(low, high) {
    const raw = (high - low) / 4 || 1, power = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 5, 10].map(size => size * power).find(size => size >= raw), list = [];
    for (let i = Math.ceil(low / step - 1e-9); i * step <= high * (1 + 1e-9); i++) list.push(Number((i * step).toPrecision(12)));
    return list;
  }
  function layout(name, years, metric, points, width, height) {
    const range = metric.ranges[years], column = COLUMN[name][0], cap = CAP[name] ?? Infinity;
    const shown = points.filter(point => point[0] > range.start);
    const levels = [['최고', range.high], ['중앙값', range.median], ['최저', range.low]];
    if (metric.current !== null) levels.push([metric.last ? '마지막' : '현재', metric.current]);
    const values = levels.map(([, value]) => Math.min(cap, value));
    const top = Math.max(...values), bottom = Math.min(...values), pad = (top - bottom || top) * .06;
    const low = Math.max(0, bottom - pad), high = Math.min(cap, top + pad), plot = { left: 34, right: width - 88, top: 10, bottom: height - 24 };
    const from = Date.parse(shown[0][0]), to = Date.parse(shown.at(-1)[0]);
    const x = date => plot.left + (plot.right - plot.left) * (Date.parse(date) - from) / (to - from);
    const y = value => plot.bottom - (plot.bottom - plot.top) * (Math.min(cap, value) - low) / (high - low);
    let line = '', open = false;
    for (const point of shown) {
      const value = point[column];
      // A lone week between two gaps still shows as a dot.
      if (value !== null) line += `${open ? 'L' : 'M'}${x(point[0]).toFixed(1)} ${y(value).toFixed(1)}${open ? '' : 'h0'}`;
      open = value !== null;
    }
    const labels = levels.map(([label, value]) => ({ label, value, y: y(value), at: y(value) })).sort((a, b) => a.y - b.y);
    // Keep the names 14px apart: push down, then back up from the lower edge.
    for (let i = 1; i < labels.length; i++) labels[i].at = Math.max(labels[i].at, labels[i - 1].at + 14);
    labels.at(-1).at = Math.min(labels.at(-1).at, plot.bottom);
    for (let i = labels.length - 1; i; i--) labels[i - 1].at = Math.min(labels[i - 1].at, labels[i].at - 14);
    const first = Number(shown[0][0].slice(0, 4)), last = Number(shown.at(-1)[0].slice(0, 4));
    const every = years === 10 && width < 520 ? 2 : 1;
    const dates = Array.from({ length: last - first }, (_, i) => first + 1 + i).filter(year => (last - year) % every === 0);
    return { shown, line, labels, plot, x, y, column, ticks: ticks(low, high), years: dates.map(year => ({ year, x: x(`${year}-01-01`) })) };
  }
  const cutNote = data => data.cut ? `${dots(data.cut)} 이전은 합병이나 분사 등으로 주가와 주식 수의 기준이 달라 뺐습니다.` : '';
  // Why no period can be chosen; the shortest one says enough.
  const shortage = (metric, data) => [metric.ranges[3].reason === 'weeks' ?
    `최근 3년에 값이 있는 주가 ${metric.ranges[3].weeks}개라 표시하지 않습니다(156개 필요).` : '3년치 자료가 없습니다.', cutNote(data)].filter(Boolean).join(' ');
  return { headline, notes, shortage, describe, ticks, layout, usable, times, NAMES };
})();

if (typeof document !== 'undefined' && document.getElementById('history-body')) (() => {
  const $ = id => document.getElementById(id), view = valuationHistory;
  const symbol = $('stock-page').dataset.symbol;
  let data, name = 'per', wanted = 10, years, drawing, index, tries = 0;
  const svg = (tag, attributes, text) => {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const plot = $('history-plot');
  function point(next) {
    index = Math.max(0, Math.min(drawing.shown.length - 1, next));
    const item = drawing.shown[index], text = view.describe(name, item), value = item[drawing.column], x = drawing.x(item[0]);
    $('history-readout').textContent = text;
    plot.setAttribute('aria-valuenow', index);
    plot.setAttribute('aria-valuetext', text);
    const cursor = plot.querySelector('.history-cursor'), dot = plot.querySelector('.history-dot');
    cursor.setAttribute('x1', x); cursor.setAttribute('x2', x);
    dot.setAttribute('visibility', value === null ? 'hidden' : 'inherit');
    if (value !== null) { dot.setAttribute('cx', x); dot.setAttribute('cy', drawing.y(value)); }
  }
  function draw(width = Math.round(plot.clientWidth)) {
    const metric = data?.metrics?.[name];
    if (!width || !years || !metric) return;
    const height = width < 520 ? 210 : 250;
    drawing = view.layout(name, years, metric, data.points, width, height);
    const { left, right, top, bottom } = drawing.plot, root = svg('svg', { viewBox: `0 0 ${width} ${height}`, 'aria-hidden': 'true' });
    for (const tick of drawing.ticks) root.append(svg('line', { class: 'history-grid', x1: left, x2: right, y1: drawing.y(tick), y2: drawing.y(tick) }),
      svg('text', { x: left - 6, y: drawing.y(tick) + 4, 'text-anchor': 'end' }, tick));
    for (const { year, x } of drawing.years) root.append(svg('text', { x, y: height - 6, 'text-anchor': 'middle' }, year));
    for (const item of drawing.labels) {
      const current = ['현재', '마지막'].includes(item.label);
      if (!current) root.append(svg('line', { class: item.label === '중앙값' ? 'history-median' : 'history-edge', x1: left, x2: right, y1: item.y, y2: item.y }));
      root.append(svg('text', { class: current ? 'history-now' : 'history-label', x: right + 10, y: item.at + 4 }, `${item.label} ${view.times(item.value)}`));
    }
    root.append(svg('path', { class: 'history-line', d: drawing.line }));
    const now = drawing.labels.find(item => ['현재', '마지막'].includes(item.label));
    if (now) root.append(svg('circle', { class: 'history-current', cx: right, cy: now.y, r: 4.5 }));
    const pointer = svg('g', { class: 'history-pointer' });
    pointer.append(svg('line', { class: 'history-cursor', y1: top, y2: bottom }), svg('circle', { class: 'history-dot', r: 4 }));
    root.append(pointer);
    plot.replaceChildren(root);
    plot.setAttribute('aria-valuemax', drawing.shown.length - 1);
    plot.setAttribute('aria-label', `${view.NAMES[name]} 주별 추이, 좌우 방향키로 이동`);
    point(drawing.shown.length - 1);
  }
  function render() {
    const metric = data.metrics[name], options = metric.message ? [] : view.usable(metric);
    years = options.includes(wanted) ? wanted : options[0];
    for (const button of $('history-names').children) button.setAttribute('aria-pressed', String(button.dataset.name === name));
    for (const button of $('history-years').children) {
      const value = Number(button.dataset.years);
      button.disabled = !options.includes(value);
      button.setAttribute('aria-pressed', String(value === years));
    }
    $('history-chart').hidden = !years;
    $('history-headline').textContent = years ? view.headline(name, years, metric) :
      metric.message || view.shortage(metric, data);
    $('history-notes').textContent = years ? view.notes(name, years, metric, data) : '';
    draw();
  }
  $('history-names').addEventListener('click', event => { if (event.target.dataset.name) { name = event.target.dataset.name; render(); } });
  $('history-years').addEventListener('click', event => { if (event.target.dataset.years) { wanted = Number(event.target.dataset.years); render(); } });
  plot.addEventListener('keydown', event => {
    const next = { ArrowLeft: index - 1, ArrowRight: index + 1, PageUp: index - 13, PageDown: index + 13, Home: 0, End: Infinity }[event.key];
    if (next === undefined || !drawing) return;
    event.preventDefault(); point(next);
  });
  plot.addEventListener('pointermove', event => {
    if (!drawing) return;
    const x = event.clientX - plot.getBoundingClientRect().left, all = drawing.shown.map(item => Math.abs(drawing.x(item[0]) - x));
    point(all.indexOf(Math.min(...all)));
  });
  plot.addEventListener('pointerleave', () => { if (drawing) point(drawing.shown.length - 1); });
  // The printed column is 186mm wide whatever the window was, so text keeps its size.
  window.addEventListener('beforeprint', () => draw(703));
  window.addEventListener('afterprint', () => draw());
  let drawnWidth = 0;
  if (window.ResizeObserver) new ResizeObserver(() => { if (plot.clientWidth !== drawnWidth) { drawnWidth = plot.clientWidth; draw(); } }).observe(plot);
  async function load() {
    try {
      const response = await fetch(`/api/stocks/${encodeURIComponent(symbol)}/valuation-history`, { cache: 'no-store' }), result = await response.json();
      if (!response.ok) throw new Error(result.detail);
      if (result.pending && ++tries < 60) setTimeout(load, 5000);
      $('history-status').textContent = result.message || '';
      $('history-status').hidden = !result.message;
      if (!result.metrics) return;
      data = result;
      $('history-body').hidden = false;
      render();
    } catch (error) {
      if (!data) $('history-status').textContent = error.message || '과거 배수를 가져오지 못했습니다.';
    }
  }
  load();
})();

if (typeof module !== 'undefined') module.exports = valuationHistory;
