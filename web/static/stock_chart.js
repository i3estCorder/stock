(() => {
  const status = document.getElementById('stock-chart-status');
  const body = document.getElementById('stock-chart-body');
  const canvases = Object.fromEntries(['price', 'volume', 'rsi', 'macd'].map(key => [key, document.getElementById('detail-' + key)]));
  let data = null, range = 'all', hover = -1, controller = null, generation = 0;
  const up = '#d34b44', down = '#2862b2';
  const format = (value, digits = 4) => value === null || value === undefined ? '-' : value.toLocaleString('ko-KR', { maximumFractionDigits: digits });
  const visible = () => data ? data.points.slice(range === 'all' ? 0 : -Number(range)) : [];

  async function open(symbol) {
    generation += 1;
    const version = generation;
    controller?.abort(); controller = new AbortController();
    data = null; hover = -1; range = 'all'; body.hidden = true; status.hidden = false;
    status.textContent = '가격·거래량·지표 데이터를 준비하고 있습니다.';
    document.getElementById('stock-chart-period').textContent = '';
    try {
      const response = await fetch(`/api/stocks/${encodeURIComponent(symbol)}/chart`, { cache: 'no-store', signal: controller.signal });
      const value = await response.json();
      if (!response.ok) throw new Error(value.detail || '차트 데이터를 가져오지 못했습니다.');
      if (version !== generation) return;
      data = value; status.hidden = true; body.hidden = false;
      document.getElementById('stock-chart-period').textContent = `일봉 ${value.points.length}개, ${value.points[0].date} ~ ${value.points.at(-1).date}`;
      setRange('all');
      window.dispatchEvent(new CustomEvent('stock-chart-loaded', { detail: value }));
    } catch (error) {
      if (error.name !== 'AbortError' && version === generation) status.textContent = error.message;
    }
  }

  function setRange(next) {
    range = next; hover = -1;
    for (const button of document.querySelectorAll('[data-detail-range]')) button.setAttribute('aria-pressed', String(button.dataset.detailRange === range));
    paint();
  }

  function metrics(points) {
    if (!points.length) return;
    const point = points[hover < 0 ? points.length - 1 : hover];
    document.getElementById('detail-date').textContent = `${point.date}, ${points.length}개 봉 표시`;
    document.getElementById('stock-chart-period').textContent = `일봉 ${data.points.length}개, ${data.points[0].date} ~ ${data.points.at(-1).date}, 선택 ${point.date}`;
    document.getElementById('detail-volume-value').textContent = format(point.volume, 0);
    document.getElementById('detail-rsi-value').textContent = format(point.rsi, 2);
    document.getElementById('detail-macd-value').textContent = `MACD ${format(point.macd)} / 시그널 ${format(point.signal)} / 히스토그램 ${format(point.histogram)}`;
    const fields = [['시가', point.open, 4], ['고가', point.high, 4], ['저가', point.low, 4], ['종가', point.close, 4], ['거래량', point.volume, 0], ['RSI', point.rsi, 2], ['MACD', point.macd, 4], ['시그널', point.signal, 4], ['히스토그램', point.histogram, 4]];
    const list = document.getElementById('detail-values'); list.replaceChildren();
    for (const [name, value, digits] of fields) {
      const wrap = document.createElement('div'), dt = document.createElement('dt'), dd = document.createElement('dd');
      dt.textContent = name; dd.textContent = format(value, digits); wrap.append(dt, dd); list.append(wrap);
    }
  }

  function drawPanel(key, points) {
    const canvas = canvases[key], rect = canvas.getBoundingClientRect();
    if (rect.width < 1 || rect.height < 1) return;
    const dpr = window.devicePixelRatio || 1, ctx = canvas.getContext('2d');
    canvas.width = rect.width * dpr; canvas.height = rect.height * dpr; ctx.scale(dpr, dpr);
    const left = 12, right = rect.width - 76, top = 10, bottom = rect.height - (key === 'macd' ? 28 : 14);
    const count = points.length, step = (right - left) / count, x = index => left + (index + .5) * step;
    let low, high;
    if (key === 'price') { low = Math.min(...points.map(p => p.low)); high = Math.max(...points.map(p => p.high)); }
    if (key === 'volume') { low = 0; high = Math.max(1, ...points.map(p => p.volume)); }
    if (key === 'rsi') { low = 0; high = 100; }
    if (key === 'macd') {
      const numbers = points.flatMap(p => [p.macd, p.signal, p.histogram]).filter(v => v !== null);
      low = Math.min(0, ...numbers); high = Math.max(0, ...numbers);
    }
    if (low === high) { const padding = Math.max(Math.abs(low) * .01, .01); low -= padding; high += padding; }
    if (key === 'price' || key === 'macd') { const padding = (high - low) * .08; low -= padding; high += padding; }
    const y = value => bottom - (value - low) / (high - low) * (bottom - top);
    ctx.font = '10px sans-serif'; ctx.lineWidth = 1;
    const ticks = key === 'rsi' ? [0, 30, 50, 70, 100] : [low, (low + high) / 2, high];
    for (const value of ticks) {
      ctx.strokeStyle = '#e7ecf3'; ctx.beginPath(); ctx.moveTo(left, y(value)); ctx.lineTo(right, y(value)); ctx.stroke();
      ctx.fillStyle = '#718097'; ctx.textAlign = 'left';
      ctx.fillText(key === 'volume' ? compact(value) : format(value, key === 'rsi' ? 0 : 2), right + 8, y(value) + 3);
    }
    const barWidth = Math.max(.8, Math.min(12, step * .68));
    if (key === 'price') points.forEach((p, i) => {
      const color = p.close >= p.open ? up : down;
      ctx.strokeStyle = color; ctx.fillStyle = color;
      ctx.beginPath(); ctx.moveTo(x(i), y(p.high)); ctx.lineTo(x(i), y(p.low)); ctx.stroke();
      ctx.fillRect(x(i) - barWidth / 2, Math.min(y(p.open), y(p.close)), barWidth, Math.max(1, Math.abs(y(p.close) - y(p.open))));
    });
    if (key === 'volume') points.forEach((p, i) => {
      ctx.fillStyle = p.close >= p.open ? '#d34b44bb' : '#2862b2bb';
      ctx.fillRect(x(i) - barWidth / 2, y(p.volume), barWidth, Math.max(0, bottom - y(p.volume)));
    });
    if (key === 'rsi') line('rsi', '#087f72');
    if (key === 'macd') {
      ctx.strokeStyle = '#aeb9c9'; ctx.beginPath(); ctx.moveTo(left, y(0)); ctx.lineTo(right, y(0)); ctx.stroke();
      points.forEach((p, i) => { if (p.histogram === null) return; ctx.fillStyle = p.histogram >= 0 ? '#d34b4488' : '#2862b288'; ctx.fillRect(x(i) - barWidth / 2, Math.min(y(0), y(p.histogram)), barWidth, Math.max(1, Math.abs(y(p.histogram) - y(0)))); });
      line('macd', '#b96128'); line('signal', '#5e6e93');
    }
    function line(field, color) {
      let connected = false; ctx.beginPath(); ctx.strokeStyle = color; ctx.lineWidth = 1.7;
      points.forEach((p, i) => { if (p[field] === null) { connected = false; return; } if (connected) ctx.lineTo(x(i), y(p[field])); else { ctx.moveTo(x(i), y(p[field])); connected = true; } }); ctx.stroke();
    }
    if (hover >= 0) {
      ctx.strokeStyle = '#8f9db2'; ctx.lineWidth = 1; ctx.setLineDash([3, 3]); ctx.beginPath(); ctx.moveTo(x(hover), top); ctx.lineTo(x(hover), bottom); ctx.stroke(); ctx.setLineDash([]);
    }
    if (key === 'macd') {
      const divisions = rect.width < 600 ? 2 : 4;
      ctx.fillStyle = '#718097'; ctx.font = '10px sans-serif';
      for (let i = 0; i <= divisions; i++) { const index = Math.round(i / divisions * (count - 1)); ctx.textAlign = i === 0 ? 'left' : i === divisions ? 'right' : 'center'; ctx.fillText(points[index].date.slice(2), x(index), rect.height - 8); }
    }
  }

  function compact(value) {
    if (Math.abs(value) >= 1e9) return (value / 1e9).toFixed(1) + 'B';
    if (Math.abs(value) >= 1e6) return (value / 1e6).toFixed(1) + 'M';
    if (Math.abs(value) >= 1e3) return (value / 1e3).toFixed(1) + 'K';
    return format(value, 0);
  }
  function paint() { const points = visible(); if (!points.length) return; metrics(points); for (const key of Object.keys(canvases)) drawPanel(key, points); }
  for (const canvas of Object.values(canvases)) {
    canvas.tabIndex = 0;
    canvas.addEventListener('pointermove', event => { const rect = canvas.getBoundingClientRect(), points = visible(); if (!points.length) return; hover = Math.max(0, Math.min(points.length - 1, Math.floor((event.clientX - rect.left - 12) / (rect.width - 88) * points.length))); paint(); });
    canvas.addEventListener('pointerleave', () => { hover = -1; paint(); });
    canvas.addEventListener('keydown', event => { if (!['ArrowLeft', 'ArrowRight'].includes(event.key)) return; event.preventDefault(); const points = visible(); hover = Math.max(0, Math.min(points.length - 1, (hover < 0 ? points.length - 1 : hover) + (event.key === 'ArrowRight' ? 1 : -1))); paint(); });
  }
  new ResizeObserver(paint).observe(body);
  window.openStockChart = open;
  for (const button of document.querySelectorAll('[data-detail-range]')) button.addEventListener('click', () => setRange(button.dataset.detailRange));
})();
