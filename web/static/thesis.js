(() => {
  const positions = {long: '매수 관점', short: '매도 관점', avoid: '관망'};
  const convictions = {high: '확신도 높음', medium: '확신도 보통', low: '확신도 낮음'};
  const labels = {good: '양호', watch: '주의', bad: '경고', none: '자료 없음'};

  function view(data) {
    const {state, error, thesis, latest, stale} = data;
    const running = state === 'running';
    return {
      running, error,
      button: running ? '작성하는 중' : thesis || error ? '다시 쓰기' : 'AI로 투자 논리 쓰기',
      message: running ? 'Claude가 작성하고 있습니다. 1~3분 걸리며 이 화면을 떠나도 계속됩니다.' :
        !thesis && !error ? '아직 작성한 투자 논리가 없습니다. 버튼을 누르면 1~3분 안에 작성합니다.' : '',
      stale: stale ? `새 분기 실적(${latest})이 반영되지 않았습니다. 다시 쓰면 반영됩니다.` : '',
      meta: thesis ? [positions[thesis.position], convictions[thesis.conviction], `${thesis.written} 작성`,
        thesis.basis && `${thesis.basis} 분기 기준`].filter(Boolean).join(', ') : ''
    };
  }

  if (typeof module !== 'undefined') module.exports = {view, positions, convictions};
  if (typeof document === 'undefined') return;
  const section = document.getElementById('thesis-section');
  if (!section) return;
  const symbol = document.getElementById('stock-page').dataset.symbol;
  const base = '/api/stocks/' + encodeURIComponent(symbol);
  const button = document.getElementById('thesis-write');
  const result = document.getElementById('thesis-result');
  const checks = document.getElementById('thesis-checks');
  let timer, pending = false, data = {}, history = [], historyDetails, financialError, missingReport = false;

  function node(tag, parent, text, name) {
    const item = document.createElement(tag);
    if (text != null) item.textContent = text;
    if (name) item.className = name;
    parent.append(item);
    return item;
  }

  // The next event stays on screen whatever happens to the thesis; only the place it opens depends on it.
  let openSchedule;
  async function loadEvents() {
    let payload;
    try { payload = await request('/events', 'GET'); } catch { return; }
    const {events, earnings, failed} = payload;
    const note = document.getElementById('event-note');
    const next = events.find(item => item.when !== '날짜 미정') || events[0];
    note.textContent = [
      next && !next.event.includes('실적') && `다음 일정은 ${next.event}입니다.`,
      earnings && `다음 실적 발표 ${earnings.when} (출처 ${earnings.source}).`,
      failed && '오늘은 실적 발표일을 새로 확인하지 못했습니다.'].filter(Boolean).join(' ');
    note.hidden = !note.textContent;
    const fact = document.getElementById('fact-event');
    const shortcut = document.getElementById('next-event');
    shortcut.hidden = !next || next.when === '날짜 미정';
    fact.textContent = !next ? (failed ? '확인 못 함' : '없음') : !next.day ? next.when :
      next.day.slice(5) + (!next.estimated ? '' : next.source ? ' (예상)' : ' (추정)');
    fact.title = next ? next.when + ' ' + next.event : '';
    fact.removeAttribute('href');
    fact.onclick = shortcut.onclick = null;
    if (!next) return;
    shortcut.textContent = '다음 일정 ' + fact.textContent + ' ' + next.event;
    fact.href = next.ai ? '#thesis-section' : '#event-note';
    fact.onclick = shortcut.onclick = event => {
      event.preventDefault();
      if (next.ai && openSchedule) return openSchedule();
      const target = next.ai ? section : note;
      target.scrollIntoView({block: next.ai ? 'start' : 'center'});
      target.focus();
    };
  }

  let items;
  function summary() {
    const link = document.getElementById('check-summary');
    link.hidden = !data.thesis || !items?.length;
    link.replaceChildren();
    if (link.hidden) return;
    node('span', link, '투자 논리');
    for (const key of ['bad','watch','good']) {
      node('span', link, labels[key] + ' ' + items.filter(item => item.status === key).length, 'thesis-badge ' + key);
    }
  }

  function render() {
    summary();
    section.hidden = missingReport && !data.mentioned_by?.length && !data.thesis;
    const origin = document.getElementById('thesis-origin');
    origin.hidden = !data.basis_symbol || data.basis_symbol === symbol;
    if (!origin.hidden) {
      origin.textContent = '국내 원주 ' + data.basis_name + '(';
      window.stockRelations.name(origin, data.basis_symbol, data.basis_symbol);
      node('span', origin, ')의 재무와 투자 논리를 보여 줍니다.');
    }
    const model = view(data);
    button.disabled = model.running || pending || Boolean(financialError) || missingReport;
    button.textContent = model.button;
    const wasOpen = historyDetails?.open;
    result.replaceChildren();
    if (model.error) node('p', result, model.error, 'error').setAttribute('role', 'alert');
    if (model.message) node('p', result, model.message).setAttribute('role', 'status');
    const thesis = data.thesis;
    openSchedule = null;
    let more;
    function details() {
      if (!more) {
        more = node('details', result, null, 'thesis-more');
        node('summary', more, '근거와 리스크, 관련 회사 및 일정');
      }
      return more;
    }
    function companies(title, items, reverse = false) {
      if (!items?.length) return;
      node('h4', details(), title);
      const ul = node('ul', details());
      for (const item of items) {
        const li = node('li', ul);
        const label = window.stockRelations.labels[item.relation];
        if (!reverse) node('span', li, label, 'thesis-badge');
        window.stockRelations.name(li, item.symbol, item.name).className = 'thesis-company-name';
        if (reverse) node('span', li, ' 투자 논리에서 이 종목을 ' + label + (label === '인수 대상' ? '으로' : '로') + ' 언급');
        if (data.watched?.includes(item.symbol)) node('small', li, ' 관심종목', 'thesis-meta');
        node('span', li, ' ' + item.note, 'thesis-company-note');
      }
    }
    if (!thesis) {
      companies('다른 투자 논리에서 언급', data.mentioned_by, true);
      return;
    }
    const previous = history[0];
    let meta = model.meta;
    if (previous) {
      if (previous.conviction === thesis.conviction) meta += ', 확신도 유지';
      else meta += `, ${convictions[previous.conviction]}에서 ${convictions[thesis.conviction].slice(4)}으로 (${previous.written} 대비)`;
    }
    node('p', result, meta, 'thesis-meta');
    if (thesis.peers_used?.length) {
      const line = node('p', result, '참고한 다른 투자 논리: ', 'thesis-meta');
      thesis.peers_used.forEach((code, index) => {
        if (index) node('span', line, ', ');
        window.stockRelations.name(line, code, code);
      });
    }
    if (model.stale) node('p', result, model.stale, 'thesis-stale');
    node('p', result, thesis.statement, 'thesis-statement');
    function list(parent, title, values, style) {
      const group = node('div', parent, null, style);
      node('h4', group, title);
      const ul = node('ul', group);
      values.forEach(value => node('li', ul, value));
    }
    if (thesis.changes?.length) list(details(), '지난번과 달라진 점', thesis.changes);
    const columns = node('div', details(), null, 'thesis-columns');
    list(columns, '근거', thesis.pillars);
    list(columns, '리스크', thesis.risks);
    companies('관련 회사', thesis.related);
    companies('다른 투자 논리에서 언급', data.mentioned_by, true);
    list(details(), '이럴 때 다시 본다', thesis.exits, 'thesis-exits');
    if (thesis.catalysts.length) {
      const heading = node('h4', details(), '일정');
      heading.tabIndex = -1;
      openSchedule = () => { more.open = true; heading.focus(); heading.scrollIntoView({block:'center'}); };
      const table = node('table', node('div', details(), null, 'table-scroll'), null, 'matches-table');
      const header = node('tr', node('thead', table));
      ['시기', '이벤트', '메모'].forEach(title => node('th', header, title).scope = 'col');
      const body = node('tbody', table);
      thesis.catalysts.forEach(item => {
        const row = node('tr', body);
        [item.when, item.event, item.note].forEach(value => node('td', row, value));
      });
    }
    node('p', result, 'Claude가 앱 데이터와 웹 검색으로 작성했습니다. 작성일 이후 정보는 반영되지 않습니다.', 'thesis-meta');
    if (history.length) {
      historyDetails = node('details', result, null, 'thesis-history');
      historyDetails.open = Boolean(wasOpen);
      node('summary', historyDetails, `이전 논리 ${history.length}개`);
      history.forEach(item => {
        const entry = node('article', historyDetails);
        node('p', entry, [item.written, positions[item.position], convictions[item.conviction]].join(', '), 'thesis-meta');
        node('p', entry, item.statement);
      });
    }

  }

  async function request(path, method) {
    const response = await fetch(base + path, {method});
    const payload = await response.json();
    if (!response.ok) throw Object.assign(new Error(payload.detail || '자료를 가져오지 못했습니다.'), {status: response.status});
    return payload;
  }

  function schedule() {
    clearTimeout(timer);
    if (!document.hidden && !section.hidden && data.state === 'running') timer = setTimeout(refresh, 5000);
  }

  async function refresh(method = 'GET') {
    if (pending || section.hidden) return;
    pending = true;
    button.disabled = true;
    try {
      const oldState = data.state;
      data = {...data, ...await request('/thesis', method)};
      if (data.thesis && data.state !== 'running') {
        try { history = (await request('/thesis/history', 'GET')).history; } catch {}
        if (oldState === 'running') { loadChecks(); loadEvents(); }
      }
    } catch (error) {
      data = {...data, state: error.status === 409 ? 'idle' : data.state, error: error.message};
    } finally {
      pending = false;
      render();
      schedule();
    }
  }

  button.addEventListener('click', () => refresh('POST'));
  document.addEventListener('visibilitychange', () => {
    clearTimeout(timer);
    if (!document.hidden && data.state === 'running') refresh();
  });

  function renderChecks(parent, items) {
    items.forEach(item => {
      const row = node('div', parent, null, 'thesis-check');
      node('span', row, labels[item.status], 'thesis-badge ' + item.status);
      node('strong', row, item.label);
      const values = node('div', row, item.value ?? '-');
      node('small', values, item.detail);
    });
  }

  function loadChecks() {
    return request('/checkup', 'GET').then(payload => {
      const basis = document.getElementById('thesis-basis');
      basis.textContent = payload.basis ? payload.basis + ' 분기 기준' : '';
      checks.replaceChildren();
      items = payload.items;
      summary();
      renderChecks(checks, items);
      if (payload.triggers?.length) {
        node('h3', checks, '투자 논리 조건');
        renderChecks(node('div', checks, null, 'thesis-triggers'), payload.triggers);
      }
    }).catch(error => {
      if (error.status === 404 && document.getElementById('stock-page').dataset.korean === 'true') {
        financialError = error.message;
        button.disabled = true;
        checks.replaceChildren();
        node('p', checks, error.message, 'error').setAttribute('role', 'alert');
      } else if (error.status === 404) {
        missingReport = true;
        render();
        clearTimeout(timer);
      } else {
        checks.replaceChildren();
        node('p', checks, error.message, 'error').setAttribute('role', 'alert');
      }
    });
  }

  loadChecks();
  loadEvents();
  refresh();
})();
