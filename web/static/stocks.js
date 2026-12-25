(() => {
  const query = document.getElementById('finder-query'), options = document.getElementById('finder-options'), status = document.getElementById('finder-status');
  let timer, version = 0;

  query.addEventListener('input', () => {
    const revision = ++version, text = query.value.trim();
    clearTimeout(timer); options.hidden = true;
    status.textContent = text ? '검색 중...' : '';
    if (!text) return;
    timer = setTimeout(async () => {
      try {
        const response = await fetch('/api/stocks/search?q=' + encodeURIComponent(text), { cache: 'no-store' });
        const data = await response.json();
        if (revision !== version) return;
        if (!response.ok) throw new Error(data.error || '검색 결과를 가져오지 못했습니다.');
        options.replaceChildren(...data.stocks.map(stock => {
          const item = document.createElement('li'), link = document.createElement('a'), name = document.createElement('strong'), code = document.createElement('span');
          link.href = '/stocks/' + encodeURIComponent(stock.symbol);
          name.textContent = stock.name; code.textContent = [stock.symbol, stock.market_label || stock.market].filter(Boolean).join(' ');
          link.append(name, code); item.append(link); return item;
        }));
        options.hidden = !data.stocks.length;
        status.textContent = data.stocks.length ? '' : '검색 결과가 없습니다. 티커로 다시 검색해 보세요.';
      } catch (error) { if (revision === version) status.textContent = error.message; }
    }, 300);
  });
  query.addEventListener('keydown', event => {
    const links = [...options.querySelectorAll('a')];
    if (options.hidden || !links.length) return;
    if (event.key === 'ArrowDown') { event.preventDefault(); links[0].focus(); }
    if (event.key === 'Enter') { event.preventDefault(); links[0].click(); }
    if (event.key === 'Escape') options.hidden = true;
  });
  options.addEventListener('keydown', event => {
    const links = [...options.querySelectorAll('a')], index = links.indexOf(document.activeElement);
    if (event.key === 'ArrowDown') { event.preventDefault(); links[Math.min(index + 1, links.length - 1)].focus(); }
    if (event.key === 'ArrowUp') { event.preventDefault(); (links[index - 1] || query).focus(); }
    if (event.key === 'Escape') { options.hidden = true; query.focus(); }
  });

  const body = document.getElementById('watch-rows'), message = document.getElementById('watchlist-status');
  const rows = [...document.querySelectorAll('tr[data-symbol]')], heads = [...document.querySelectorAll('[data-sort]')];
  const select = document.getElementById('watch-sort'), toggle = document.getElementById('watch-order');
  const params = new URLSearchParams(location.search);
  let sort = params.get('sort'), descending = params.get('order') !== 'asc';
  if (sort === 'target') sort = 'target_gap';
  if (!heads.some(head => head.dataset.sort === sort)) sort = '';
  let interval, editor, session, refreshed, quoteError, loading = false;
  const money = (value, currency) => value == null ? '-' : currency === 'KRW' ?
    Math.round(value).toLocaleString('ko-KR') + '원' : '$' + value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 4 });
  const cell = (row, key) => row.querySelector('[data-cell=' + key + ']');
  function percent(node, value) {
    node.textContent = value == null ? '-' : (value > 0 ? '+' : '') + (value * 100).toFixed(1) + '%';
    node.className = 'number' + (value > 0 ? ' positive' : value < 0 ? ' negative' : '');
  }
  function spark(node, values) {
    node.replaceChildren();
    if (values.length < 2) return;
    const create = tag => document.createElementNS('http://www.w3.org/2000/svg', tag);
    const svg = create('svg'), line = create('polyline'), low = Math.min(...values), span = Math.max(...values) - low;
    const change = values.at(-1) / values[0] - 1;
    svg.setAttribute('viewBox', '0 0 96 28'); svg.setAttribute('preserveAspectRatio', 'none');
    svg.setAttribute('width', '88'); svg.setAttribute('height', '28'); svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', '최근 3개월 종가 ' + (Math.abs(change) * 100).toFixed(1) + '% ' + (change < 0 ? '하락' : change > 0 ? '상승' : '보합'));
    line.setAttribute('fill', 'none'); line.setAttribute('stroke', change >= 0 ? '#f04452' : '#3182f6');
    line.setAttribute('stroke-width', '1.5');
    line.setAttribute('points', values.map((v, i) => [1 + i * 94 / (values.length - 1), span ? 26 - 24 * (v - low) / span : 14].join(',')).join(' '));
    svg.append(line); node.append(svg);
  }
  const calendar = document.getElementById('catalyst-calendar');
  let calendarRevision = 0;
  function add(parent, tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    parent.append(node);
    return node;
  }
  const levels = {alert:['경고','bad'], stale:['새 실적','watch'], ok:['이상 없음','good'],
    none:['논리 없음','none'], error:['확인 실패','none']};
  const positions = {long:'매수 관점', short:'매도 관점', avoid:'관망'};
  const convictions = {high:'높음', medium:'보통', low:'낮음'};
  let theses = [];
  let events = Array.from(document.querySelectorAll('[data-event-symbol]'), row => ({
    symbols:row.dataset.eventSymbol.split(' '), when:row.cells[0].textContent, event:row.cells[2].textContent
  }));
  function detailLines(item) {
    if (item.level === 'alert') return [...item.trigger_bad, ...item.check_bad].map(w => w.label + ': ' + w.value);
    if (item.level === 'stale') return [`새 분기 실적(${item.latest})이 반영되지 않았습니다.`];
    if (item.level === 'none') return [item.financials_unavailable ?
      '재무 자료가 없어 자동 점검을 하지 않습니다.' : '투자 논리를 쓰면 조건을 매일 점검합니다.'];
    return item.error ? [item.error] : [];
  }
  function fillDetail(row) {
    if (!row.detail) return;
    const container = row.detail.children[0];
    container.replaceChildren();
    const item = theses.find(t => t.symbol === row.dataset.symbol || t.basis_symbol === row.dataset.symbol);
    if (item) {
      const [label, style] = levels[item.level];
      add(container, 'span', label, 'thesis-badge ' + style);
      add(container, 'span', ' ' + (detailLines(item)[0] || ''));
    }
    if (item?.level === 'ok') add(container, 'span', ' 경고 조건이 없습니다.');
    const next = events.find(event => event.symbols.includes(row.dataset.symbol) && event.when !== '날짜 미정');
    add(container, 'div', '다음 일정 ' + (next ? next.when + ' ' + next.event : '-'));
    add(container, 'div', '메모 ' + (row.stock?.memo || '-'));
  }
  const withDetails = list => list.flatMap(row => row.detail ? [row, row.detail] : [row]);
  let thesesRevision = 0;
  async function refreshTheses() {
    const revision = ++thesesRevision;
    const section = document.getElementById('watch-theses');
    const summary = document.getElementById('theses-summary');
    const container = document.getElementById('theses-table');
    try {
      const payload = await request('/api/watchlist/theses');
      if (revision !== thesesRevision) return;
      theses = payload.theses;
      rows.forEach(fillDetail);
      section.hidden = !theses.length;
      container.replaceChildren();
      if (section.hidden) return;
      const alerts = theses.filter(item => item.level === 'alert').length;
      const stale = theses.filter(item => item.stale).length;
      summary.textContent = alerts || stale ? `경고 ${alerts}개 종목, 새 실적 반영 안 됨 ${stale}개 종목` :
        '다시 볼 투자 논리가 없습니다.';
      const table = add(container, 'table', undefined, 'matches-table');
      const header = add(add(table, 'thead'), 'tr');
      for (const title of ['종목', '상태', '내용', '작성']) add(header, 'th', title).scope = 'col';
      const body = add(table, 'tbody');
      for (const item of theses) {
        const row = add(body, 'tr');
        const stock = add(row, 'th', undefined, 'plain');
        stock.scope = 'row';
        window.stockRelations.name(stock, item.symbol, item.name);
        if (item.symbol !== item.basis_symbol) add(stock, 'small', `원주 ${item.basis_symbol} 기준`);
        const [label, style] = levels[item.level];
        add(add(row, 'td'), 'span', label, 'thesis-badge ' + style);
        const content = add(row, 'td');
        for (const line of detailLines(item)) add(content, 'div', line);
        add(row, 'td', item.has_thesis ?
          `${item.written}, ${positions[item.position]}, 확신도 ${convictions[item.conviction]}` : '');
      }
    } catch {
      if (revision === thesesRevision) summary.textContent = '투자 논리 점검을 불러오지 못했습니다.';
    }
  }
  refreshTheses();
  let linksRevision = 0;
  async function refreshLinks() {
    const container = document.getElementById('watch-links');
    if (!container) return;
    const revision = ++linksRevision;
    try {
      const {links} = await request('/api/watchlist/links');
      if (revision !== linksRevision) return;
      container.replaceChildren();
      if (!links.length) {
        container.textContent = '투자 논리에서 서로 언급한 관심종목이 아직 없습니다.';
        return;
      }
      const wrapper = add(container, 'div', undefined, 'table-scroll');
      const table = add(wrapper, 'table', undefined, 'matches-table');
      const header = add(add(table, 'thead'), 'tr');
      for (const label of ['종목', '관계', '상대 종목', '근거']) add(header, 'th', label).scope = 'col';
      for (const pair of links) {
        const body = add(table, 'tbody');
        for (const [index, mention] of pair.mentions.entries()) {
          const row = add(body, 'tr');
          if (index === 0) {
            const source = add(row, 'th', undefined, 'plain');
            source.scope = 'rowgroup';
            source.rowSpan = pair.mentions.length;
            window.stockRelations.name(source, pair.symbol, pair.name);
          }
          add(row, 'td', mention.symbol + ' 기준 ' + window.stockRelations.labels[mention.relation]);
          if (index === 0) {
            const other = add(row, 'td');
            other.rowSpan = pair.mentions.length;
            window.stockRelations.name(other, pair.other, pair.other_name);
          }
          add(row, 'td', mention.note);
        }
      }
    } catch {
      if (revision === linksRevision) container.textContent = '관심종목 연결을 불러오지 못했습니다.';
    }
  }
  refreshLinks();
  // The first eight events are shown (style.css) until the button is pressed.
  const moreEvents = document.getElementById('catalyst-more');
  function showMore() {
    moreEvents.hidden = calendar.dataset.all === 'true' || events.length <= 8;
    moreEvents.textContent = `일정 ${events.length}건 모두 보기`;
  }
  moreEvents.addEventListener('click', () => { calendar.dataset.all = 'true'; showMore(); });
  let calendarTimer, collecting;
  function pollCalendar(pending) {
    collecting = pending;
    clearTimeout(calendarTimer);
    if (pending) calendarTimer = setTimeout(loadCalendar, 4000);
  }
  function refreshCalendar() {
    refreshTheses();
    refreshLinks();
    return loadCalendar();
  }
  async function loadCalendar() {
    if (!calendar) return;
    const revision = ++calendarRevision;
    const status = document.getElementById('catalyst-status');
    try {
      const {catalysts, pending} = await request('/api/watchlist/catalysts');
      if (revision !== calendarRevision) return;
      status.textContent = pending ? '실적 발표일을 확인하는 중입니다.' : '';
      pollCalendar(pending);
      events = catalysts;
      showMore();
      rows.forEach(fillDetail);
      calendar.replaceChildren();
      if (!catalysts.length) {
        add(calendar, 'p', '확인된 일정이 없습니다. 미국 종목의 실적 발표일은 자동으로 표시하고, 국내 종목과 그 밖의 일정은 투자 논리를 쓰면 여기에 모입니다.');
        return;
      }
      const wrapper = add(calendar, 'div', undefined, 'table-scroll catalyst-scroll');
      const table = add(wrapper, 'table', undefined, 'matches-table catalyst-table');
      const header = add(add(table, 'thead'), 'tr');
      for (const label of ['시기', '종목', '이벤트', '메모']) add(header, 'th', label).scope = 'col';
      const body = add(table, 'tbody');
      for (const item of catalysts) {
        const row = add(body, 'tr');
        add(row, 'td', item.when);
        const stock = add(row, 'th', undefined, 'plain');
        stock.scope = 'row';
        add(stock, 'a', item.name).href = '/stocks/' + encodeURIComponent(item.symbol);
        add(row, 'td', item.event);
        const note = add(row, 'td', item.note);
        if (item.source) add(note, 'div', item.source, 'muted');
      }
    } catch {
      if (revision === calendarRevision) {
        status.textContent = '다가오는 일정을 갱신하지 못했습니다.';
        pollCalendar(collecting);
      }
    }
  }
  pollCalendar(calendar?.dataset.pending === 'true');
  window.addEventListener('storage', event => {
    if (event.key === 'watchlist-changed') refreshCalendar();
  });
  window.addEventListener('pageshow', event => {
    if (event.persisted) refreshCalendar();
  });

  function prices(row) {
    const stock = row.stock;
    cell(row, 'price').textContent = money(stock.price, stock.currency);
    percent(cell(row, 'change'), stock.change);
    const target = cell(row, 'target');
    row.dataset.target = String(Boolean(stock.target));
    target.textContent = money(stock.target, stock.currency);
    stock.target_gap = stock.target && stock.price != null ? stock.price / stock.target - 1 : null;
    if (stock.target) {
      const gap = document.createElement('span');
      gap.setAttribute('aria-label', '목표가 대비'); percent(gap, stock.target_gap); target.append(gap);
    }
  }
  function render(row) {
    const stock = row.stock;
    prices(row);
    fillDetail(row);
    spark(row.querySelector('[data-spark]'), stock.spark);
    for (const key of ['rsi', 'per', 'growth']) {
      const node = cell(row, key);
      node.textContent = stock[key] == null ? '-' : stock[key].toFixed(key === 'growth' ? 0 : 1);
      if (stock.currency === 'KRW' && key !== 'rsi') {
        const basis = key === 'per' ? '네이버 증권의 최근 4개 분기 순이익 기준 PER' : '네이버 증권 연간 실적 기반 성장성 점수';
        node.title = stock[key] == null ? basis + ' 자료가 없습니다.' : basis + '입니다.';
      } else {
        node.title = !stock.in_screener && key !== 'rsi' ? '스크리너 대상이 아니어서 재무 지표가 없습니다.' : stock.note || '';
      }
    }
    for (const key of ['return_1m', 'high52_gap']) percent(cell(row, key), stock[key]);
    const memo = cell(row, 'memo');
    memo.textContent = memo.title = stock.memo || ''; memo.hidden = !stock.memo;
    row.querySelector('[data-edit]').disabled = false;
  }
  function orderRows() {
    select.value = sort; toggle.disabled = !sort;
    toggle.textContent = descending ? '높은 순' : '낮은 순';
    for (const head of heads) head.setAttribute('aria-sort', head.dataset.sort !== sort ? 'none' : descending ? 'descending' : 'ascending');
    if (editor) return;
    if (!sort) { body.append(...withDetails(rows)); return; }
    const sorted = [...rows].sort((a, b) => {
      const x = a.stock?.[sort], y = b.stock?.[sort];
      if (x == null || y == null || x === '' || y === '') return Number(x == null || x === '') - Number(y == null || y === '');
      return (typeof x === 'string' ? x.localeCompare(y) : x - y) * (descending ? -1 : 1);
    });
    body.append(...withDetails(sorted));
  }
  function changeSort(key, desc) {
    sort = key; descending = desc;
    if (sort) { params.set('sort', sort); params.set('order', descending ? 'desc' : 'asc'); }
    else { params.delete('sort'); params.delete('order'); }
    history.replaceState(null, '', params.size ? '?' + params : location.pathname);
    orderRows();
  }
  for (const head of heads) head.querySelector('button').addEventListener('click', () => {
    changeSort(head.dataset.sort, sort !== head.dataset.sort || !descending);
  });
  select.addEventListener('change', () => changeSort(select.value, true));
  toggle.addEventListener('click', () => changeSort(sort, !descending));
  function report() {
    const notes = rows.filter(row => row.stock?.note).map(row => row.dataset.symbol + ' ' + row.stock.note);
    message.textContent = rows.length ? ['기준: ' + (session || '-') + ' 종가 지표, 현재가 ' + (refreshed || '-') + ' 갱신', quoteError, ...notes].filter(Boolean).join(' / ') : '';
  }
  const clock = () => new Date().toTimeString().slice(0, 8);
  async function request(url, options) {
    const response = await fetch(url, { cache: 'no-store', ...options }), data = await response.json();
    if (!response.ok) throw new Error(data.detail || '요청에 실패했습니다.');
    return data;
  }
  async function dashboard(retry = false) {
    if (!rows.length) return;
    loading = true;
    try {
      const data = await request('/api/watchlist/dashboard');
      session = data.session; quoteError = data.quote_error;
      if (!quoteError) refreshed = clock();
      for (const row of rows) {
        const stock = data.stocks.find(item => item.symbol === row.dataset.symbol);
        if (!stock) continue;
        if (row.saved) Object.assign(stock, row.saved);
        row.stock = stock; render(row);
      }
      orderRows(); report();
      if (!retry && data.stocks.some(item => item.pending)) setTimeout(() => dashboard(true), 10000);
    } catch (error) { message.textContent = error.message; }
    finally { loading = false; }
  }
  async function refresh() {
    if (loading || !rows.length || document.visibilityState !== 'visible') return;
    loading = true;
    try {
      const data = await request('/api/quotes?symbols=' + encodeURIComponent(rows.map(row => row.dataset.symbol).join(',')));
      quoteError = '';
      for (const row of rows) {
        if (!row.stock) continue;
        const quote = data.quotes[row.dataset.symbol], previous = row.stock.previous_close;
        row.stock.price = quote?.price ?? null;
        row.stock.change = quote && previous ? quote.price / previous - 1 : null;
        if (!quote) quoteError = '현재가를 가져오지 못했습니다.';
        prices(row);
      }
      refreshed = clock(); orderRows();
    } catch (error) { quoteError = error.message; }
    finally { loading = false; report(); }
  }
  function schedule() {
    clearInterval(interval);
    if (document.visibilityState === 'visible' && rows.length) interval = setInterval(refresh, 15000);
  }
  document.addEventListener('visibilitychange', () => { schedule(); refresh(); });
  function closeEditor() {
    if (!editor) return;
    const button = editor.button;
    editor.expand.disabled = false;
    editor.remove(); editor = null; orderRows(); button.focus();
  }
  function edit(row, button) {
    closeEditor();
    const panel = document.createElement('tr'), container = document.createElement('td'), form = document.createElement('form');
    const target = document.createElement('input'), memo = document.createElement('input');
    const save = document.createElement('button'), cancel = document.createElement('button'), error = document.createElement('span');
    panel.expand = row.querySelector('[data-expand]');
    panel.expand.disabled = true;
    panel.button = button; editor = panel; container.colSpan = 10; form.className = 'watch-editor';
    target.type = 'number'; target.step = 'any'; target.value = row.stock.target ?? '';
    memo.maxLength = 200; memo.value = row.stock.memo;
    for (const [input, label] of [[target, '목표 매수가'], [memo, '메모']]) {
      input.placeholder = label; input.setAttribute('aria-label', label);
    }
    save.textContent = '저장'; cancel.textContent = '취소'; cancel.type = 'button'; cancel.className = 'secondary';
    cancel.addEventListener('click', closeEditor);
    form.addEventListener('keydown', event => { if (event.key === 'Escape') closeEditor(); });
    form.addEventListener('submit', async event => {
      event.preventDefault(); save.disabled = true;
      try {
        row.saved = await request('/api/watchlist/' + encodeURIComponent(row.dataset.symbol) + '/note', {
          method: 'PUT', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ target: target.value === '' ? null : Number(target.value), memo: memo.value })
        });
        Object.assign(row.stock, row.saved); render(row);
        if (editor === panel) closeEditor();
      } catch (failure) { error.textContent = failure.message; save.disabled = false; }
    });
    const remove = document.createElement('button');
    remove.type = 'button'; remove.className = 'secondary'; remove.textContent = '관심종목에서 제거';
    remove.addEventListener('click', async () => {
      remove.disabled = true;
      try {
        await request('/api/watchlist/' + encodeURIComponent(row.dataset.symbol), { method: 'DELETE' });
        if (editor?.button === button) closeEditor();
        row.detail?.remove();
        row.remove(); rows.splice(rows.indexOf(row), 1);
        document.getElementById('watchlist-empty').hidden = !!rows.length;
        document.getElementById('watchlist-table').hidden = !rows.length;
        const compare = document.getElementById('watch-compare');
        const eligible = rows.filter(item => item.dataset.korean !== 'true');
        compare.hidden = !eligible.length;
        compare.href = '/compare?symbols=' + eligible.slice(0, 5).map(item => item.dataset.symbol).join(',');
        const notice = document.getElementById('watch-compare-notice');
        if (notice) notice.hidden = eligible.length === rows.length;
        refreshCalendar();
        try { localStorage.setItem('watchlist-changed', String(Date.now())); } catch {}
        schedule(); report();
      } catch (error) { remove.disabled = false; message.textContent = error.message; }
    });
    form.append(target, memo, save, cancel, remove, error);
    container.append(form); panel.append(container); row.after(panel); target.focus();
  }
  for (const row of rows) {
    const expand = row.querySelector('[data-expand]');
    expand.addEventListener('click', () => {
      if (row.detail) {
        row.detail.remove();
        row.detail = null;
      } else {
        row.detail = document.createElement('tr');
        row.detail.className = 'watch-detail';
        add(row.detail, 'td').colSpan = 10;
        fillDetail(row);
        row.after(row.detail);
      }
      expand.textContent = row.detail ? '접기' : '펼치기';
      expand.setAttribute('aria-expanded', String(Boolean(row.detail)));
    });
    const button = row.querySelector('[data-edit]');
    button.addEventListener('click', () => edit(row, button));
  }
  dashboard(); schedule();
})();
