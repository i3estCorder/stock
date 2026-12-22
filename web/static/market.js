const marketView = (() => {
  // Full scale of the color per period: a move this large or more gets the strongest color.
  const SCALE = { '1w': .05, '1m': .1, '3m': .2, '6m': .3, '1y': .5 };
  // Ends are a little darker than the page red and blue so white labels stay readable on the strongest tiles.
  const UP = [214, 40, 57], DOWN = [27, 100, 218], FLAT = [233, 237, 243], EMPTY = '#d5dbe3', DARK = [17, 24, 39];
  const finite = value => typeof value === 'number' && Number.isFinite(value);
  const percent = (value, digits = 1) => {
    if (!finite(value)) return '-';
    const rounded = Number((value * 100).toFixed(digits));
    return (rounded > 0 ? '+' : '') + (rounded === 0 ? 0 : rounded).toFixed(digits) + '%';
  };
  const share = value => finite(value) ? Math.round(value * 100) + '%' : '-';
  const money = value => !finite(value) ? '-' : value >= 1e12 ? '$' + (value / 1e12).toFixed(2) + 'T' : '$' + (value / 1e9).toFixed(1) + 'B';
  function mix(value, period) {
    const t = Math.min(Math.abs(value) / SCALE[period], 1), end = value >= 0 ? UP : DOWN;
    return FLAT.map((start, i) => Math.round(start + (end[i] - start) * t));
  }
  const color = (value, period) => finite(value) ? 'rgb(' + mix(value, period).join(',') + ')' : EMPTY;
  // WCAG relative luminance.
  const luminance = rgb => rgb.map(c => (c /= 255) <= .03928 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4).reduce((a, c, i) => a + c * [.2126, .7152, .0722][i], 0);
  const contrast = (a, b) => (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
  // True when white text reads better than dark text on the tile color.
  function strong(value, period) {
    if (!finite(value)) return false;
    const background = luminance(mix(value, period));
    return contrast(background, 1) > contrast(background, luminance(DARK));
  }

  // Squarified treemap (Bruls, Huizing, van Wijk). Items need a positive `size`.
  function worst(row, side) {
    const sum = row.reduce((a, item) => a + item.area, 0), max = Math.max(...row.map(item => item.area)), min = Math.min(...row.map(item => item.area));
    return Math.max(side * side * max / (sum * sum), sum * sum / (side * side * min));
  }
  function treemap(items, x, y, width, height) {
    const total = items.reduce((a, item) => a + item.size, 0), out = [];
    if (!total || width <= 0 || height <= 0) return out;
    const queue = items.filter(item => item.size > 0).sort((a, b) => b.size - a.size).map(item => ({ item, area: item.size / total * width * height }));
    let row = [];
    while (queue.length) {
      const side = Math.min(width, height), next = queue[0];
      if (!row.length || worst([...row, next], side) <= worst(row, side)) { row.push(queue.shift()); continue; }
      ({ x, y, width, height } = place(row, x, y, width, height, out)); row = [];
    }
    if (row.length) place(row, x, y, width, height, out);
    return out;
  }
  function place(row, x, y, width, height, out) {
    const sum = row.reduce((a, item) => a + item.area, 0);
    if (width >= height) {
      const w = sum / height; let top = y;
      for (const entry of row) { const h = entry.area / w; out.push({ item: entry.item, x, y: top, width: w, height: h }); top += h; }
      return { x: x + w, y, width: width - w, height };
    }
    const h = sum / width; let left = x;
    for (const entry of row) { const w = entry.area / h; out.push({ item: entry.item, x: left, y, width: w, height: h }); left += w; }
    return { x, y: y + h, width, height: height - h };
  }
  function leaders(stocks, sector) {
    return stocks.filter(stock => (stock.sector || '기타') === sector && finite(stock.market_cap) && stock.market_cap > 0 && !stock.duplicate)
      .sort((a,b) => b.market_cap - a.market_cap).slice(0,5);
  }
  return { leaders, SCALE, finite, percent, share, money, color, strong, treemap, luminance, contrast, DARK };
})();

if (typeof document !== 'undefined' && document.getElementById('market-results')) (() => {
  const { percent, share, money, color, strong, treemap, finite } = marketView;
  const $ = id => document.getElementById(id);
  const element = (tag, text, className) => {
    const node = document.createElement(tag); if (text !== undefined) node.textContent = text;
    if (className) node.className = className; return node;
  };
  const PERIODS = ['1w', '1m', '3m', '6m', '1y'], LABELS = { '1w': '1주', '1m': '1개월', '3m': '3개월', '6m': '6개월', '1y': '1년' };
  const INDICES = [['', '전체'], ['SP500', 'S&P 500'], ['NASDAQ100', '나스닥 100']];
  const query = new URLSearchParams(location.search);
  let period = PERIODS.includes(query.get('period')) ? query.get('period') : '1m';
  let index = INDICES.some(([key]) => key && key === query.get('index')) ? query.get('index') : '';
  let data = null, version = 0, resizeTimer;

  function remember() {
    const next = new URLSearchParams();
    if (period !== '1m') next.set('period', period);
    if (index) next.set('index', index);
    history.replaceState(null, '', next.size ? '?' + next : location.pathname);
  }
  function buttons(area, choices, current, pick) {
    area.replaceChildren(...choices.map(([key, label]) => {
      const button = element('button', label); button.type = 'button'; button.setAttribute('aria-pressed', String(key === current));
      button.addEventListener('click', () => pick(key)); return button;
    }));
  }
  function controls() {
    buttons($('market-periods'), PERIODS.map(key => [key, LABELS[key]]), period, key => { period = key; remember(); controls(); draw(); });
    buttons($('market-indices'), INDICES, index, key => { index = key; remember(); controls(); load(); });
  }
  function summary() {
    const m = data.market, items = [
      [LABELS[period] + ' 수익률', percent(m.returns[period]), m.returns[period]],
      [LABELS[period] + ' 상승 종목', share(m.rising[period])],
      ['200일선 위 종목', share(m.above_sma200)],
      ['52주 고점 근접', m.near_high + '개'],
      ['52주 저점 근접', m.near_low + '개'],
    ];
    $('market-summary').replaceChildren(...items.map(([label, value, signed]) => {
      const card = element('div', undefined, 'market-card'), number = element('strong', value);
      if (finite(signed) && signed !== 0) number.className = signed > 0 ? 'up' : 'down';
      card.append(element('span', label), number); return card;
    }));
  }
  const expanded = new Set();
  function sectors() {
    const list = [...data.sectors].sort((a, b) => (finite(b.returns[period]) ? b.returns[period] : -Infinity) - (finite(a.returns[period]) ? a.returns[period] : -Infinity));
    const largest = Math.max(.0001, ...list.map(item => Math.abs(item.returns[period] || 0)));
    $('market-sectors').replaceChildren(...list.map(item => {
      const value = item.returns[period], container = element('li'), row = element('button', undefined, 'market-sector');
      const link = element('span', undefined, 'sector-link'), bar = element('span', undefined, 'sector-bar'), fill = element('span', undefined, 'sector-fill');
      const target = new URLSearchParams({ sector: item.sector }); if (index) target.set('index', index);
      link.append(element('strong', item.sector), element('span', item.count + '개', 'muted'));
      if (finite(value)) {
        fill.style.width = (Math.abs(value) / largest * 50) + '%';
        fill.style[value >= 0 ? 'left' : 'right'] = '50%'; fill.className += value >= 0 ? ' up' : ' down';
      }
      bar.append(fill); bar.setAttribute('aria-hidden', 'true');
      const number = element('span', percent(value), 'sector-value' + (finite(value) && value !== 0 ? value > 0 ? ' up' : ' down' : ''));
      const details = element('span', `상승 ${share(item.rising[period])}, 200일선 위 ${share(item.above_sma200)}, 고점 근접 ${item.near_high}개, 저점 근접 ${item.near_low}개`, 'sector-details muted');
      row.append(link, bar, number, details);
      const panel = element('div', undefined, 'sector-panel');
      const table = element('table', undefined, 'matches-table');
      const header = element('tr');
      for (const title of ['종목', LABELS[period] + ' 수익률', '200일선 위']) header.append(element('th', title));
      table.append(header);
      for (const stock of marketView.leaders(data.stocks, item.sector)) {
        const line = element('tr'), name = element('td'), anchor = element('a', stock.name);
        anchor.href = '/stocks/' + encodeURIComponent(stock.symbol);
        name.append(anchor);
        const above = !finite(stock.sma200_gap) ? '-' : stock.sma200_gap > 0 ? '예' : '아니요';
        line.append(name, element('td', percent(stock['return_' + period])), element('td', above));
        table.append(line);
      }
      const more = element('a', '스크리너에서 ' + item.sector + ' 전체 보기');
      more.href = '/screener?' + target;
      panel.append(table, more);
      function sync() {
        panel.hidden = !expanded.has(item.sector);
        row.setAttribute('aria-expanded', String(!panel.hidden));
      }
      row.addEventListener('click', () => {
        if (panel.hidden) expanded.add(item.sector);
        else expanded.delete(item.sector);
        sync();
      });
      sync();
      container.append(row, panel);
      return container;
    }));
  }
  function heatmap() {
    const area = $('market-heatmap'), width = area.clientWidth || 960, height = innerWidth <= 720 ? 420 : 560;
    area.style.height = height + 'px';
    const key = 'return_' + period, groups = new Map();
    for (const stock of data.stocks) if (finite(stock.market_cap) && stock.market_cap > 0 && !stock.duplicate) {
      const name = stock.sector || '기타'; if (!groups.has(name)) groups.set(name, []); groups.get(name).push(stock);
    }
    const nodes = [];
    for (const box of treemap([...groups].map(([name, stocks]) => ({ name, stocks, size: stocks.reduce((a, s) => a + s.market_cap, 0) })), 0, 0, width, height)) {
      const header = box.width > 70 && box.height > 60 ? 18 : 0, frame = element('div', undefined, 'heat-sector');
      Object.assign(frame.style, { left: box.x + 'px', top: box.y + 'px', width: box.width + 'px', height: box.height + 'px' });
      if (header) frame.append(element('span', box.item.name, 'heat-sector-name'));
      nodes.push(frame);
      for (const tile of treemap(box.item.stocks.map(stock => ({ ...stock, size: stock.market_cap })), box.x + 1, box.y + header + 1, box.width - 2, box.height - header - 2)) {
        const stock = tile.item, value = stock[key], cell = element('a', undefined, 'heat-tile' + (strong(value, period) ? ' strong' : ''));
        cell.href = '/stocks/' + encodeURIComponent(stock.symbol); cell.tabIndex = -1;
        cell.title = `${stock.name} (${stock.symbol}) ${LABELS[period]} ${percent(value)}, 시가총액 ${money(stock.market_cap)}`;
        Object.assign(cell.style, { left: tile.x + 'px', top: tile.y + 'px', width: Math.max(tile.width - 1, 0) + 'px', height: Math.max(tile.height - 1, 0) + 'px', background: color(value, period) });
        if (tile.width > 38 && tile.height > 22) {
          cell.append(element('span', stock.symbol, 'heat-symbol'));
          if (tile.height > 38) cell.append(element('span', percent(value), 'heat-value'));
        }
        nodes.push(cell);
      }
    }
    area.replaceChildren(...nodes);
    area.setAttribute('aria-label', `${LABELS[period]} 수익률 히트맵, 종목 ${nodes.filter(node => node.tagName === 'A').length}개`);
    const duplicates = data.stocks.filter(stock => stock.duplicate).map(stock => stock.symbol);
    $('heatmap-excluded').textContent = [
      data.without_cap && `시가총액을 계산하지 못한 ${data.without_cap}개 종목은 히트맵과 가중 수익률에서 빠집니다.`,
      duplicates.length && `같은 회사의 다른 주식(${duplicates.join(', ')})은 시가총액이 겹쳐 한 번만 셉니다.`,
    ].filter(Boolean).join(' ');
    const scale = marketView.SCALE[period];
    $('heatmap-scale').replaceChildren(...[-1, -.5, 0, .5, 1].map(step => {
      const swatch = element('span', percent(step * scale, 0)); swatch.style.background = color(step * scale, period);
      if (strong(step * scale, period)) swatch.className = 'strong'; return swatch;
    }));
  }
  function draw() {
    if (!data) return;
    const notes = [data.session && `${data.session} 종가 기준`, !data.complete && '수집 중이라 일부 값이 비어 있을 수 있습니다'].filter(Boolean);
    $('market-status').textContent = data.stocks.length ? `${notes.length ? notes.join(', ') + '. ' : ''}종목 ${data.market.count}개.` : '스크리너 데이터가 아직 없습니다. 스크리너에서 데이터를 먼저 수집해 주세요.';
    $('market-results').hidden = !data.stocks.length;
    if (!data.stocks.length) return;
    summary(); sectors(); heatmap();
  }
  async function load() {
    const revision = ++version;
    try {
      const response = await fetch('/api/market' + (index ? '?index=' + index : ''), { cache: 'no-store' }), body = await response.json();
      if (revision !== version) return;
      if (!response.ok) throw new Error(body.detail || '시장 데이터를 가져오지 못했습니다.');
      data = body; draw();
    } catch (error) { if (revision === version) $('market-status').textContent = error.message || '시장 데이터를 가져오지 못했습니다.'; }
  }
  addEventListener('resize', () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => data && heatmap(), 150); });
  controls(); load();
})();

if (typeof module !== 'undefined') module.exports = marketView;
