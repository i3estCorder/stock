// Last twelve months of revenue, net income and EPS for the top of the page. Anything unknown stays null, never 0.
function keyFigures(data) {
  const income = data.net_income_ttm, known = value => Number.isFinite(value) ? value : null;
  const days = (from, to) => (Date.parse(to) - Date.parse(from)) / 864e5;
  let quarters = (data.quarters || []).filter(quarter => !quarter.estimated).slice(-8);
  // Some foreign filers stopped quarterly reports years ago; those rows say nothing about the last twelve months.
  if (quarters.length && income && days(quarters.at(-1).end, income.end) > 120) quarters = [];
  const consecutive = rows => rows.slice(1).every((row, i) => {
    const gap = days(rows[i].end, row.end);
    return gap >= 70 && gap <= 120;
  });
  // Naver and DART can put different items in the same line; the server leaves net_income_ttm empty for a mix too.
  const sameSource = rows => new Set(rows.map(row => row.source)).size === 1;
  const total = (rows, name) => rows.length === 4 && consecutive(rows) && sameSource(rows) && rows.every(row => Number.isFinite(row[name])) ?
    rows.reduce((sum, row) => sum + row[name], 0) : null;
  const near = (value, reference) => Math.abs(value - reference) <= Math.abs(reference) * .01;
  function figure(name) {
    const recent = quarters.slice(-4), value = total(recent, name), before = total(quarters.slice(0, -4), name);
    let growth = value !== null && before > 0 && consecutive(quarters) && sameSource(quarters) ? value / before - 1 : null;
    // After a spin-off or restatement the older four quarters are on another basis than the year earlier values filed with the recent four.
    const changes = recent.map(row => row[name + '_growth']);
    if (growth !== null && changes.every(change => Number.isFinite(change) && change !== -1) &&
        !near(before, recent.reduce((sum, row, i) => sum + row[name] / (1 + changes[i]), 0))) growth = null;
    return { value, growth, end: value === null ? null : recent.at(-1).end };
  }
  let net = figure('net_income');
  // PER of US stocks uses net_income_ttm, so the page must not show a different profit.
  if (Number.isFinite(income?.value) && (!quarters.length || net.value !== null && !near(net.value, income.value))) {
    net = { value: income.value, growth: null, end: income.end };
  }
  // Domestic EPS is the one behind the portal PER; it comes without a year earlier value.
  const eps = known(data.eps) ?? (data.currency === 'KRW' ? known(data.portal?.eps) : null);
  // The growth is for the fiscal year; beside a loss over the last twelve months it could read as a rise.
  return { revenue: figure('revenue'), net_income: net, eps: { value: eps, growth: eps > 0 ? known(data.eps_growth_1y) : null, end: null } };
}

(() => {
  const page = document.getElementById('stock-page'), symbol = page.dataset.symbol, path = encodeURIComponent(symbol);
  let originalTitle;
  const opened = new Set();
  const links = [...(page.querySelectorAll?.('.detail-nav a') || [])];
  links.sort((a,b) => document.getElementById(a.hash.slice(1)).compareDocumentPosition(
    document.getElementById(b.hash.slice(1))) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1);
  function markSection() {
    const visible = links.filter(link => {
      const target = document.getElementById(link.hash.slice(1));
      link.hidden = !target.offsetHeight;
      return !link.hidden;
    });
    const current = visible.filter(link => document.getElementById(link.hash.slice(1)).getBoundingClientRect().top <= 125).at(-1) || visible[0];
    for (const link of visible) {
      if (link === current) link.setAttribute('aria-current', 'location');
      else link.removeAttribute('aria-current');
    }
  }
  window.addEventListener('scroll', markSection, {passive:true});
  if (window.ResizeObserver) new ResizeObserver(markSection).observe(page);
  markSection();
  document.getElementById('export-pdf').addEventListener('click', () => window.print());
  window.addEventListener('beforeprint', () => {
    for (const disclosure of page.querySelectorAll?.('.method-info, .thesis-more') || []) {
      if (!disclosure.open) {
        opened.add(disclosure);
        disclosure.open = true;
      }
    }
    originalTitle ??= document.title;
    const now = new Date();
    const date = [now.getFullYear(), now.getMonth() + 1, now.getDate()]
      .map(part => String(part).padStart(2, '0')).join('-');
    document.title = `${symbol} ${page.dataset.name} ${date}`;
  });
  window.addEventListener('afterprint', () => {
    if (originalTitle === undefined) return;
    for (const disclosure of opened) disclosure.open = false;
    opened.clear();
    document.title = originalTitle;
    originalTitle = undefined;
  });

  const text = (id, value) => { document.getElementById(id).textContent = value; };
  const element = (tag, className, content) => { const node = document.createElement(tag); if (className) node.className = className; if (content !== undefined) node.textContent = content; return node; };
  const missing = value => value === null || value === undefined;
  const billions = value => missing(value) ? '-' : (value / 1e9).toLocaleString('ko-KR', { minimumFractionDigits: 1, maximumFractionDigits: Math.abs(value) < 1e9 ? 2 : 1 });
  const times = value => missing(value) ? '-' : value.toLocaleString('ko-KR', { maximumFractionDigits: 1 }) + '배';

  async function get(url) {
    const response = await fetch(url, { cache: 'no-store' });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || '데이터를 가져오지 못했습니다.');
    return data;
  }

  window.openStockChart(symbol);

  function showScores(scores) {
    document.getElementById('scores').replaceChildren(...scores.map(score => {
      const card = element('article', 'score'), head = element('div', 'score-head');
      head.append(element('h3', '', score.label), element('strong', '', score.score === null ? '계산 안 함' : score.score + '점'));
      card.append(head);
      if (score.score !== null) {
        const meter = element('div', 'score-meter'), fill = element('i');
        fill.style.width = score.score + '%'; meter.append(fill); card.append(meter);
        const list = element('dl');
        for (const item of score.items) {
          const row = element('div'), name = element('dt', '', item.label), value = element('dd', '', item.value);
          name.append(element('small', '', item.rule)); value.append(element('small', '', item.score + '점')); row.append(name, value); list.append(row);
        }
        card.append(list);
      }
      if (score.note) card.append(element('p', 'score-note', score.note));
      return card;
    }));
  }

  function showKeyFigures(data) {
    const money = value => data.currency === 'KRW' ? quarterView.won(value) : missing(value) ? '-' :
      (value < 0 ? '-' : '') + (data.currency && data.currency !== 'USD' ? data.currency + ' ' : '$') + billions(Math.abs(value)) + 'B';
    for (const [name, { value, growth, end }] of Object.entries(keyFigures(data))) {
      const node = document.getElementById('fact-' + name), change = quarterView.growth(growth);
      node.textContent = name === 'eps' ? quarterView.eps(value, data.currency) : money(value);
      if (change) {
        node.append(element('span', 'growth-note', '전년 대비'), element('span', 'quarter-growth ' + change.sign, change.text.replace('전년 대비 ', '')));
        if (name === 'eps') node.append(element('span', 'growth-note', '(회계연도 기준)'));
      }
      if (end) text(`fact-${name}-end`, `(${quarterView.label(end)})`);
    }
  }

  const measures = [['revenue', '매출'], ['operating_income', '영업이익'], ['net_income', '순이익'], ['free_cash', '잉여현금흐름']];
  function showResults(data) {
    if (!data.years.length) return;
    const years = [...data.years, ...(data.consensus?.years || [])];
    const label = year => year.end.slice(0, 7).replace('-', '.') + (year.estimated ? ' (예상)' : '');
    const korean = data.currency === 'KRW';
    const amount = korean ? quarterView.won : billions;
    const foreign = data.currency && data.currency !== 'USD', unit = foreign ? data.currency : '달러';
    text('results-unit', korean ? '조원 또는 억원' : '10억 ' + unit);
    if (korean) {
      const source = data.years.some(year => year.source === 'DART') ?
        'DART 공시를 우선 사용하고 빠진 값은 네이버 증권 자료로 보완했습니다.' : '네이버 증권 자료를 사용했습니다.';
      text('results-period', `${data.company}, ${label(data.years[0])} ~ ${label(data.years.at(-1))} 결산. ${source} “(예상)”은 네이버 증권의 전망치이며 그래프마다 눈금이 다릅니다.`);
      text('score-description', `${source} 실제 연간 실적을 고정된 기준으로 환산하며 예상치, 업종 차이와 주가 수준은 반영하지 않습니다.`);
    } else {
      text('results-period', `${data.company}, ${label(years[0])} ~ ${label(years.at(-1))} 결산. 그래프마다 눈금이 다릅니다.` + (foreign ? ` 금액은 ${unit} 기준입니다.` : '') + years.slice(1).filter(y => y.revenue_comparable === false).map(y => ` ${label(y)}부터 매출이 새 기준으로 재작성되어 그 이전 매출과 직접 비교할 수 없습니다.`).join(''));
    }
    document.getElementById('results-charts').replaceChildren(...measures.filter(([name]) => years.some(y => !missing(y[name]))).map(([name, title]) => {
      const figure = element('figure', 'result-chart'), caption = element('figcaption', '', title), plot = element('div', 'bars-plot'), readout = element('span');
      const values = years.map(y => y[name] ?? 0), high = Math.max(0, ...values), low = Math.min(0, ...values), span = high - low || 1;
      const latest = data.years.findLast(y => !missing(y[name])) || years.findLast(y => !missing(y[name]));
      const show = year => { readout.textContent = `${label(year)}  ${missing(year[name]) ? '자료 없음' : (korean ? amount(year[name]) : (year[name] < 0 ? '-' : '') + (foreign ? unit + ' ' : '$') + billions(Math.abs(year[name])) + 'B')}`; };
      for (const year of years) {
        const column = element('button', 'bar-column' + (year.estimated ? ' estimated' : '')), area = element('span', 'bar-area'), bar = element('i'), value = year[name];
        column.type = 'button'; column.setAttribute('aria-label', `${title} ${label(year)} ${missing(value) ? '자료 없음' : (korean ? amount(value) : billions(value) + '십억 ' + unit)}`);
        if (!missing(value)) { bar.style.top = (high - Math.max(value, 0)) / span * 100 + '%'; bar.style.height = Math.abs(value) / span * 100 + '%'; if (value < 0) bar.className = 'negative'; area.append(bar); }
        const zero = element('b'); zero.style.top = high / span * 100 + '%'; area.append(zero);
        column.append(area, element('small', '', label(year).slice(2)));
        for (const event of ['pointerenter', 'focus', 'click']) column.addEventListener(event, () => show(year));
        plot.append(column);
      }
      plot.addEventListener('pointerleave', () => show(latest)); show(latest);
      caption.append(readout); figure.append(caption, plot); return figure;
    }));
    const head = element('tr'); head.append(element('th', '', '항목'), ...years.map(y => element('th', y.estimated ? 'number estimated' : 'number', label(y))));
    for (const cell of head.children) cell.scope = 'col';
    document.getElementById('results-head').replaceChildren(head);
    document.getElementById('results-body').replaceChildren(...[...measures, ['equity', '자본'], ['liabilities', '부채']].map(([name, title]) => {
      const row = element('tr'), header = element('th', 'plain', title); header.scope = 'row';
      row.append(header, ...years.map(y => element('td', y.estimated ? 'number estimated' : 'number', amount(y[name])))); return row;
    }));
    document.getElementById('sec-link').href = data.source_url;
    document.getElementById('results-section').hidden = false;
  }

  if (page.dataset.korean === 'true') {
    get(`/api/stocks/${path}/candles?interval=1d`).then(({daily_range: range}) => {
      if (range?.every(Number.isFinite)) {
        text('fact-range', range.map(value => Math.round(value).toLocaleString('ko-KR') + '원').join(' ~ '));
      }
    }).catch(() => {});
  }

  get(`/api/stocks/${path}/fundamentals`).then(data => {
    if (data.currency === 'KRW') {
      const source = data.source === 'DART' ? 'DART, 네이버 증권(비공식)' : '네이버 증권(비공식)';
      text('domestic-source', source);
      text('domestic-footer-source', source);
      if (data.source === 'DART') document.getElementById('dart-priority').hidden = true;
      const {low52, high52} = data.portal || {};
      const range = document.getElementById('fact-range');
      if (range.textContent.trim() === '-' && Number.isFinite(low52) && Number.isFinite(high52)) {
        range.textContent = [low52, high52].map(value => Math.round(value).toLocaleString('ko-KR') + '원').join(' ~ ');
      }
    }
    document.getElementById('fundamentals-status').hidden = true;
    document.getElementById('scores').closest('section').hidden = !data.scores.length;
    showKeyFigures(data); showScores(data.scores); showResults(data); window.showQuarters(data);
    for (const table of page.querySelectorAll('#performance .table-scroll')) {
      table.scrollLeft = table.scrollWidth;
    }
    const value = data.valuation, cap = value.market_cap, note = document.getElementById('valuation-note');
    text('fact-cap', missing(cap) ? '-' : data.currency === 'KRW' ? quarterView.won(cap) : cap >= 1e12 ? `$${(cap / 1e12).toFixed(2)}T` : `$${billions(cap)}B`);
    // An empty multiple means a loss or negative equity only when multiples were calculated at all.
    const judged = (!data.currency || data.currency === 'USD') && !missing(cap) && value.multiples !== false;
    text('fact-per', judged && missing(value.per) ? '순손실' : times(value.per));
    text('fact-pbr', judged && missing(value.pbr) ? '자본 마이너스' : times(value.pbr));
    note.hidden = !value.note; note.textContent = value.note || '';
  }).catch(error => text('fundamentals-status', error.message));

  const button = document.getElementById('watch-button'), status = document.getElementById('watch-status');
  button.addEventListener('click', async () => {
    const add = page.dataset.watched !== 'true'; button.disabled = true; status.hidden = true;
    try {
      const response = await fetch('/api/watchlist/' + path, { method: add ? 'PUT' : 'DELETE' });
      if (!response.ok) throw new Error((await response.json()).detail);
      try { localStorage.setItem('watchlist-changed', String(Date.now())); } catch {}
      page.dataset.watched = String(add); button.textContent = add ? '관심종목에서 제거' : '관심종목에 추가';
    } catch (error) { status.hidden = false; status.textContent = error.message || '저장하지 못했습니다. 다시 시도해 주세요.'; }
    button.disabled = false;
  });
})();
