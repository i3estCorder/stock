(() => {
  const { groups, fields } = JSON.parse(document.getElementById('screener-definitions').textContent);
  const { factors, units, missing } = stockFields;
  const fieldOrder = [...new Set(groups.flatMap(group => group.fields))];
  const technicalFields = new Set(groups.find(group => group.key === 'technical').fields);
  const form = document.getElementById('screener-form'), body = document.getElementById('screener-body');
  const status = document.getElementById('screener-status'), bar = document.getElementById('screener-progress');
  const refresh = document.getElementById('refresh-button'), headers = document.getElementById('screener-headers');
  const tabs = [...document.querySelectorAll('[role=tab]')], inputs = [...form.querySelectorAll('input')];
  const active = document.getElementById('screener-active'), presetArea = document.getElementById('screener-presets');
  const savedList = document.getElementById('saved-list'), message = document.getElementById('saved-message');
  const saveButton = document.getElementById('save-condition'), saveForm = document.getElementById('save-form');
  const nameInput = document.getElementById('save-name'), endpoint = '/api/screener/conditions';
  const changePanel = document.getElementById('saved-changes');
  let saved = [], saving = false, changes = null;
  const selects = Object.fromEntries(['index', 'sector', 'industry'].map(key => [key, form.querySelector(`select[name=${key}]`)]));
  const ascending = new Set(['per', 'pbr', 'psr', 'debt_ratio', 'rsi', 'volatility', 'payout_ratio']);
  const presets = [
    { label: '저평가 우량주', values: { per_max: 15, pbr_max: 3, roe_min: 15, debt_ratio_max: 1.5 } },
    { label: '고성장주', values: { revenue_growth_min: 15, revenue_growth_1y_min: 15, net_income_growth_min: 15 } },
    { label: '현금 창출력', values: { fcf_yield_min: 5, operating_margin_min: 15 } },
    { label: '꾸준한 배당주', group: 'dividend', values: { dividend_yield_min: 2.5, payout_ratio_max: 70, dividend_growth_min: 3 } },
    { label: '과매도', values: { rsi_max: 30, market_cap_min: 10 } },
    { label: '52주 고점 근접', values: { high52_gap_min: -5, sma200_gap_min: 0 } },
  ];
  let stocks = [], updated = null, requestedSession = null, group = 'basic', sort = 'market_cap', descending = true;
  let values = {}, selection = { index: '', sector: '', industry: '' }, loaded = false, timer, collectingPrices = false;
  const number = (value, digits = 1) => value.toLocaleString('ko-KR', { maximumFractionDigits: digits });
  const element = (tag, text, className) => {
    const node = document.createElement(tag); if (text !== undefined) node.textContent = text;
    if (className) node.className = className; return node;
  };
  function invalid(key) {
    return values[key + '_min'] !== undefined && values[key + '_max'] !== undefined && values[key + '_min'] > values[key + '_max'];
  }
  function bounds(key) { return ['min', 'max'].filter(bound => values[key + '_' + bound] !== undefined); }
  function samePreset(preset) {
    return Object.keys(values).length === Object.keys(preset.values).length && Object.entries(preset.values).every(([key, value]) => values[key] === value);
  }
  function syncInputs(except = null) {
    for (const input of inputs) {
      if (input !== except) input.value = values[input.name] ?? '';
      input.setAttribute('aria-invalid', String(invalid(input.dataset.key)));
    }
    for (const field of form.querySelectorAll('[data-field]')) field.querySelector('.range-error').hidden = !invalid(field.dataset.field);
  }
  function changeGroup(key, focus = false) {
    group = key;
    for (const tab of tabs) {
      const selected = tab.dataset.group === key;
      tab.setAttribute('aria-selected', String(selected)); tab.tabIndex = selected ? 0 : -1;
      document.getElementById(tab.getAttribute('aria-controls')).hidden = !selected;
      if (selected && focus) tab.focus();
    }
    const stock = element('th', '순위 / 종목'), sector = element('th', '섹터'); stock.scope = sector.scope = 'col'; headers.replaceChildren(stock, sector);
    for (const key of groups.find(item => item.key === group).fields) {
      const head = element('th', undefined, 'number'), button = element('button', fields[key].label, 'sort-button');
      head.scope = 'col'; head.dataset.column = key; button.type = 'button';
      button.addEventListener('click', () => { descending = sort === key ? !descending : !ascending.has(key); sort = key; remember(); show(); });
      head.append(button); headers.append(head);
    }
  }
  function parse(search) {
    const query = new URLSearchParams(search), values = {};
    for (const key of fieldOrder) for (const bound of ['min', 'max']) {
      const name = key + '_' + bound, raw = query.get(name);
      if (raw !== null && raw.trim() && Number.isFinite(Number(raw))) values[name] = Number(raw);
    }
    const selection = { index: ['SP500', 'NASDAQ100'].includes(query.get('index')) ? query.get('index') : '', sector: query.get('sector') || '', industry: query.get('industry') || '' };
    const sort = Object.hasOwn(fields, query.get('sort')) ? query.get('sort') : 'market_cap', descending = query.get('order') !== 'asc';
    const group = groups.some(item => item.key === query.get('group')) ? query.get('group') : 'basic';
    return { values, selection, group, sort, descending };
  }
  function apply(state) {
    ({ values, selection, group, sort, descending } = state);
    syncInputs(); changeGroup(group); updateSelects(); show();
  }
  function restore() { apply(parse(location.search)); }
  function serialize(state = { values, selection, group, sort, descending }) {
    const { values: ranges, selection: filters, group: tab, sort: column, descending: desc } = state;
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(filters)) if (value) query.set(key, value);
    if (tab !== 'basic') query.set('group', tab);
    if (column !== 'market_cap' || !desc) { query.set('sort', column); query.set('order', desc ? 'desc' : 'asc'); }
    for (const key of fieldOrder) for (const bound of ['min', 'max']) {
      const name = key + '_' + bound;
      if (ranges[name] !== undefined) query.set(name, ranges[name]);
    }
    return query.toString();
  }
  function canonical(query) { return serialize(parse('?' + query)); }
  function remember() {
    const query = serialize();
    history.replaceState(null, '', query ? '?' + query : location.pathname);
  }
  function options(select, choices, value) {
    const option = element('option', '전체'); option.value = '';
    select.replaceChildren(option, ...choices.map(text => { const node = element('option', text); node.value = text; return node; })); select.value = value;
  }
  function updateSelects() {
    selects.index.value = selection.index;
    if (!loaded) return;
    const sectors = [...new Set(stocks.map(stock => stock.sector).filter(Boolean))].sort();
    if (!sectors.includes(selection.sector)) selection.sector = '';
    const industries = selection.sector ? [...new Set(stocks.filter(stock => stock.sector === selection.sector).map(stock => stock.industry).filter(Boolean))].sort() : [];
    if (!industries.includes(selection.industry)) selection.industry = '';
    options(selects.sector, sectors, selection.sector); options(selects.industry, industries, selection.industry); selects.industry.disabled = !selection.sector;
  }
  function drawSaved() {
    const current = serialize();
    const pairs = saved.map(item => {
      const pair = element('span', undefined, 'saved-pair'), button = element('button', item.name);
      const pressed = canonical(item.query) === current, remove = element('button', '삭제', 'secondary');
      const change = changeFor(item);
      if (change && changes.previous_session && (change.entered.length || change.exited.length)) {
        const parts = [], spoken = [];
        if (change.entered.length) { parts.push('+' + change.entered.length); spoken.push('신규 편입 ' + change.entered.length + '개'); }
        if (change.exited.length) { parts.push('-' + change.exited.length); spoken.push('이탈 ' + change.exited.length + '개'); }
        const badge = element('span', ' ' + parts.join(' '), 'saved-badge'); badge.setAttribute('aria-label', ', ' + spoken.join(', '));
        button.append(badge);
      }
      button.type = remove.type = 'button'; button.setAttribute('aria-pressed', String(pressed));
      button.addEventListener('click', () => {
        const state = pressed ? { ...parse(''), group, sort, descending } : parse('?' + item.query);
        apply(state); remember();
        savedList.children[saved.indexOf(item)]?.children[0].focus();
      });
      remove.setAttribute('aria-label', item.name + ' 삭제');
      remove.addEventListener('click', async () => {
        if (!confirm(item.name + ' 조건을 삭제할까요?')) return;
        try {
          saved = (await request(endpoint + '?name=' + encodeURIComponent(item.name), { method: 'DELETE' })).conditions;
          drawSaved(); loadChanges(); message.textContent = item.name + ' 조건을 삭제했습니다.';
        } catch (error) { message.textContent = error.message; }
      });
      pair.append(button, remove); return pair;
    });
    savedList.replaceChildren(...(pairs.length ? pairs : [element('span', '저장한 조건이 없습니다.', 'muted')]));
    drawChanges();
  }
  function changeFor(item) { return changes?.conditions.find(entry => entry.name === item.name && entry.query === item.query) || null; }
  function activeChange() {
    const current = serialize(), item = saved.find(entry => canonical(entry.query) === current);
    return item ? { item, change: changeFor(item) } : null;
  }
  function describe(entry) {
    if (entry.key === 'index') return `${entry.limit === 'SP500' ? 'S&P 500' : '나스닥 100'} 편입 종목 아님`;
    if (entry.key === 'sector' || entry.key === 'industry') return `${entry.key === 'sector' ? '섹터' : '세부 산업'} ${entry.value || '-'} (조건 ${entry.limit})`;
    const label = fields[entry.key].label;
    if (entry.missing) return `${label} 자료 없음`;
    return `${label} ${stockFields.format(fields, entry.key, entry.value)} (${entry.bound === 'min' ? '최소' : '최대'} ${stockFields.format(fields, entry.key, entry.limit)})`;
  }
  function stockLink(entry) {
    const link = element('a', undefined, 'match-select'); link.href = '/stocks/' + encodeURIComponent(entry.symbol);
    link.append(element('strong', entry.name), element('span', entry.symbol)); return link;
  }
  function changeList(title, entries, detail) {
    const box = element('div', undefined, 'change-group'), list = element('ul');
    box.append(element('h3', `${title} ${entries.length}개`));
    for (const entry of entries) { const row = element('li'); row.append(stockLink(entry), element('span', detail(entry), 'muted')); list.append(row); }
    if (!entries.length) list.append(element('li', '없음', 'muted'));
    box.append(list); return box;
  }
  function drawChanges() {
    const found = activeChange();
    changePanel.hidden = !found || !changes;
    if (changePanel.hidden) { changePanel.replaceChildren(); return; }
    const { item, change } = found, nodes = [element('h2', item.name + ' 편입과 이탈')];
    if (!change || !changes.previous_session) {
      nodes.push(element('p', changes.message || '비교할 기록이 없습니다.', 'muted'));
      changePanel.replaceChildren(...nodes); return;
    }
    const conditionExits = change.exited.filter(entry => entry.kind === 'condition'), missingExits = change.exited.filter(entry => entry.kind === 'missing');
    nodes.push(element('p', `${changes.previous_session} 대비 ${changes.session}: 조건에 맞는 종목 ${change.count}개, 신규 편입 ${change.entered.length}개, 조건 이탈 ${conditionExits.length}개, 계속 유지 ${change.count - change.entered.length}개`));
    if (changes.warning) nodes.push(element('p', changes.warning, 'muted'));
    nodes.push(changeList('신규 편입', change.entered, entry => entry.first_seen ? '이번에 처음 수집된 종목' : '전날 미충족: ' + (entry.passed.map(describe).join(', ') || '-')));
    nodes.push(changeList('조건 이탈', conditionExits, entry => entry.failed.map(describe).join(', ') + (entry.reason ? ' ' + entry.reason : '')));
    if (missingExits.length) nodes.push(changeList('자료 문제로 빠짐', missingExits, entry => entry.reason + (entry.failed.length ? ' ' + entry.failed.map(describe).join(', ') : '')));
    changePanel.replaceChildren(...nodes);
  }
  async function loadChanges() {
    try { changes = await request(endpoint + '/changes'); }
    catch { changes = null; }
    drawSaved(); if (loaded) show();
  }
  function canSave() {
    if (fieldOrder.some(invalid)) message.textContent = '최소가 최대보다 큰 조건을 먼저 고쳐 주세요.';
    else if (!Object.keys(values).length && !Object.values(selection).some(Boolean)) message.textContent = '저장할 조건이 없습니다. 조건을 먼저 입력해 주세요.';
    else return true;
    return false;
  }
  function closeSave() { saveForm.hidden = true; saveButton.hidden = false; saveButton.focus(); }
  saveButton.addEventListener('click', () => {
    if (!canSave()) return;
    const query = serialize();
    nameInput.value = saved.find(item => canonical(item.query) === query)?.name || '';
    message.textContent = ''; saveForm.hidden = false; saveButton.hidden = true; nameInput.focus();
  });
  document.getElementById('save-cancel').addEventListener('click', closeSave);
  nameInput.addEventListener('keydown', event => { if (event.key === 'Escape') { event.preventDefault(); closeSave(); } });
  nameInput.addEventListener('invalid', () => { message.textContent = '조건 이름을 입력해 주세요.'; });
  saveForm.addEventListener('submit', async event => {
    event.preventDefault();
    if (saving || !canSave()) return;
    const name = nameInput.value.trim(), query = serialize();
    if (!name) { message.textContent = '조건 이름을 입력해 주세요.'; return; }
    const existing = saved.find(item => item.name === name);
    if (existing && canonical(existing.query) !== query && !confirm('같은 이름의 조건이 있습니다. 덮어쓸까요?')) return;
    saving = true;
    try {
      saved = (await request(endpoint, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name, query }) })).conditions;
      closeSave(); drawSaved(); loadChanges(); message.textContent = name + ' 조건을 저장했습니다.';
    } catch (error) { message.textContent = error.message; }
    finally { saving = false; }
  });
  async function loadSaved() {
    try { saved = (await request(endpoint)).conditions; drawSaved(); loadChanges(); }
    catch (error) { message.textContent = error.detail || '내 조건을 불러오지 못했습니다.'; }
  }
  function showConditions() {
    drawSaved();
    for (const tab of tabs) {
      const item = groups.find(item => item.key === tab.dataset.group), count = item.fields.filter(key => bounds(key).length && !invalid(key)).length;
      tab.textContent = item.label + (count ? ' ' + count : '');
    }
    for (const [index, button] of [...presetArea.children].entries()) button.setAttribute('aria-pressed', String(samePreset(presets[index])));
    const chips = [];
    const chip = (text, remove) => {
      const button = element('button', text + ' 지우기'); button.type = 'button';
      button.addEventListener('click', () => { remove(); syncInputs(); updateSelects(); remember(); show(); }); chips.push(button);
    };
    for (const [key, label] of [['index', '지수'], ['sector', '섹터'], ['industry', '세부 산업']]) {
      if (selection[key]) chip(label + ' ' + selection[key], () => { selection[key] = ''; if (key === 'sector') selection.industry = ''; });
    }
    for (const key of fieldOrder) {
      if (!bounds(key).length) continue;
      const factor = fields[key].unit === 'usd_billion' ? 10 : 1;
      const min = values[key + '_min'] === undefined ? undefined : values[key + '_min'] * factor;
      const max = values[key + '_max'] === undefined ? undefined : values[key + '_max'] * factor;
      const unit = fields[key].unit === 'usd_billion' ? '억 달러' : units[fields[key].unit];
      const text = min !== undefined && max !== undefined ? `${number(min, 6)} ~ ${number(max, 6)}${unit}` : min !== undefined ? `${number(min, 6)}${unit} 이상` : `${number(max, 6)}${unit} 이하`;
      chip(fields[key].label + ' ' + text + (invalid(key) ? ' (범위 오류)' : ''), () => { delete values[key + '_min']; delete values[key + '_max']; });
    }
    if (chips.length) {
      const clear = element('button', '조건 지우기'); clear.type = 'button';
      clear.addEventListener('click', () => { values = {}; selection = { index: '', sector: '', industry: '' }; syncInputs(); updateSelects(); remember(); show(); }); chips.push(clear);
    }
    active.replaceChildren(...chips); active.hidden = !chips.length;
  }
  const compareBar = document.getElementById('compare-bar'), chosen = new Set();
  const edge = document.getElementById('screener-edge'), scroller = document.getElementById('screener-scroll');
  function markMore() {
    edge.classList.toggle('more', scroller.scrollWidth - scroller.clientWidth - scroller.scrollLeft > 1);
  }
  // What stands above the table changes height, so its place is measured to keep the scrollbar on screen.
  function fitTable() {
    edge.style.setProperty('--top', Math.ceil(scroller.getBoundingClientRect().top + scrollY) + 'px');
    edge.style.setProperty('--bar-x', scroller.offsetWidth - scroller.clientWidth - 1 + 'px');
    edge.style.setProperty('--bar-y', scroller.offsetHeight - scroller.clientHeight - 1 + 'px');
    markMore();
  }
  const resized = new ResizeObserver(fitTable);
  for (const node of [status, bar, active, compareBar, document.getElementById('screener-count'), document.getElementById('screener-table')]) resized.observe(node);
  addEventListener('resize', fitTable);
  scroller.addEventListener('scroll', markMore, { passive: true });
  try {
    for (const symbol of JSON.parse(sessionStorage.getItem('compare-symbols') || '[]').slice(0, 5)) chosen.add(symbol);
  } catch {}
  function selectionBar() {
    compareBar.hidden = !chosen.size;
    document.getElementById('compare-count').textContent = '선택 ' + chosen.size + '개' + (chosen.size === 5 ? ' / 최대 5개까지 비교할 수 있습니다.' : '');
    try { sessionStorage.setItem('compare-symbols', JSON.stringify([...chosen])); } catch {}
  }
  document.getElementById('compare-go').addEventListener('click', () => {
    location.href = '/compare?symbols=' + [...chosen].map(encodeURIComponent).join(',');
  });
  document.getElementById('compare-clear').addEventListener('click', () => { chosen.clear(); show(); });
  function compareBox(stock) {
    const box = element('input');
    box.type = 'checkbox'; box.checked = chosen.has(stock.symbol); box.disabled = !box.checked && chosen.size >= 5;
    box.setAttribute('aria-label', stock.name + ' 비교에 담기');
    box.addEventListener('change', () => {
      if (box.checked && chosen.size < 5) chosen.add(stock.symbol);
      else chosen.delete(stock.symbol);
      selectionBar();
      for (const row of body.children) {
        const input = row.children[0].children[0];
        input.disabled = !input.checked && chosen.size >= 5;
      }
    });
    return box;
  }
  const capRanks = new Map();
  function rankByCap(snapshot) {
    capRanks.clear();
    const ranked = snapshot.filter(stock => !missing(stock.market_cap)).sort((a, b) => b.market_cap - a.market_cap);
    let rank = 0;
    ranked.forEach((stock, index) => {
      if (!index || stock.market_cap !== ranked[index - 1].market_cap) rank = index + 1;
      capRanks.set(stock.symbol, rank);
    });
  }
  function show() {
    selectionBar();
    showConditions();
    const keys = groups.find(item => item.key === group).fields, rules = Object.keys(fields).filter(key => bounds(key).length && !invalid(key));
    const pool = stocks.filter(stock => !selection.index || stock.indices.includes(selection.index));
    const active = activeChange(), tracked = active?.change ? { change: active.change, previous: Boolean(changes.previous_session) } : null;
    const found = pool.filter(stock => (!selection.sector || stock.sector === selection.sector) && (!selection.industry || stock.industry === selection.industry) && rules.every(key => {
      if (missing(stock[key])) return false;
      const factor = factors[fields[key].unit] || 1, min = values[key + '_min'], max = values[key + '_max'];
      return (min === undefined || stock[key] >= min * factor) && (max === undefined || stock[key] <= max * factor);
    }));
    found.sort((a, b) => Number(missing(a[sort])) - Number(missing(b[sort])) || (missing(a[sort]) ? 0 : descending ? b[sort] - a[sort] : a[sort] - b[sort]) || a.symbol.localeCompare(b.symbol));
    body.replaceChildren(...found.map(stock => {
      const row = element('tr'), head = element('th'), link = element('a', undefined, 'match-select');
      if (stock.financials_note) head.title = stock.financials_note;
      const capRank = capRanks.get(stock.symbol), rank = element('span', capRank ?? '', 'cap-rank');
      if (capRank) {
        rank.title = '시가총액 ' + capRank + '위';
        rank.setAttribute('aria-label', rank.title);
      }
      head.scope = 'row'; link.href = '/stocks/' + encodeURIComponent(stock.symbol);
      link.title = stock.name;
      link.append(rank, element('strong', stock.name), element('span', stock.symbol)); head.append(compareBox(stock), link);
      if (tracked?.previous && tracked.change.entered.some(entry => entry.symbol === stock.symbol)) link.append(element('span', '신규 편입', 'new-badge'));
      const run = tracked?.change.streaks[stock.symbol];
      if (run?.days) head.title = [head.title, `${run.since}부터 ${run.days}거래일${run.capped ? ' 이상' : ''} 연속 조건 충족`].filter(Boolean).join(' ');
      row.append(head, element('td', stock.sector || '-')); for (const key of keys) row.append(element('td', stockFields.format(fields, key, stock[key]), 'number')); return row;
    }));
    for (const head of headers.querySelectorAll('[data-column]')) head.setAttribute('aria-sort', head.dataset.column !== sort ? 'none' : descending ? 'descending' : 'ascending');
    const extra = keys.includes(sort) ? '' : `, ${fields[sort].label} ${descending ? '높은' : '낮은'} 순`;
    const technicalRules = rules.filter(key => technicalFields.has(key));
    const waiting = collectingPrices && technicalRules.length && pool.length &&
      pool.filter(stock => technicalRules.some(key => missing(stock[key]))).length > pool.length / 2;
    document.getElementById('screener-count').textContent = found.length ? `${pool.length}개 중 ${found.length}개${extra}` :
      waiting ? '기술 지표를 아직 수집하고 있습니다. 수집이 끝나면 조건에 맞는 종목을 확인할 수 있습니다.' : '조건에 맞는 종목이 없습니다. 조건을 완화해 보세요.';
  }
  function report(state) {
    const wasCollecting = collectingPrices;
    collectingPrices = state.running && state.stage === 'prices';
    if (wasCollecting !== collectingPrices) show();
    refresh.disabled = state.running; bar.hidden = !state.running;
    if (state.running && state.total) { bar.max = state.total; bar.value = state.done; } else bar.removeAttribute('value');
    const lines = [];
    if (updated) lines.push(new Date(updated).toLocaleString('ko-KR') + ' 수집 결과입니다.');
    if (state.running) {
      lines.push(`${state.stage === 'prices' ? '기술 지표' : '재무와 현재가'} 수집 중 (${state.done} / ${state.total})`);
      lines.push(state.stage === 'prices' ? '재무 조건은 이미 사용할 수 있으며 기술 지표를 채우고 있습니다.' : '첫 수집은 재무 수집 후 일봉 수집까지 약 20분 이상 걸릴 수 있습니다.');
    }
    const dates = [...new Set(stocks.map(stock => stock.technical_date).filter(Boolean))].sort();
    if (dates.length) lines.push(`기술 지표 기준일: ${dates[0]}${dates.length > 1 ? ' ~ ' + dates.at(-1) : ''}.`);
    else if (requestedSession) lines.push(`기술 지표 요청 기준일: ${requestedSession}.`);
    if (state.error) lines.push(state.error); status.textContent = lines.join(' ');
  }
  async function request(url, options) {
    const response = await fetch(url, { cache: 'no-store', ...options }), data = await response.json();
    if (!response.ok) throw Object.assign(new Error(data.detail || '데이터를 가져오지 못했습니다.'), { detail: data.detail }); return data;
  }
  async function load() {
    clearTimeout(timer); timer = null;
    try {
      const data = await request('/api/screener');
      if (data.updated !== updated) {
        if (updated !== null) loadChanges();
        stocks = data.stocks; rankByCap(stocks); updated = data.updated; requestedSession = data.requested_session;
        // Pending URL selections survive until real snapshot options are available.
        loaded = updated !== null; updateSelects();
        const notes = [];
        if (data.without_financials.length) notes.push(`재무 자료가 없어 재무 조건에는 맞지 않는 종목: ${data.without_financials.join(', ')}.`);
        if (data.listings_failed) notes.push('신규 상장주를 확인하지 못해 이번 결과에서 빠졌을 수 있습니다.');
        if (data.failed.length) notes.push(`재무 또는 현재가 수집 실패: ${data.failed.join(', ')}.`);
        if (data.price_failed?.length) notes.push(`일봉 수집 실패: ${data.price_failed.join(', ')}.`);
        document.getElementById('screener-excluded').textContent = notes.join(' '); document.getElementById('screener-results').hidden = false; show();
      }
      report(data.status); if (data.status.running) poll();
    } catch (error) { status.textContent = error.message; refresh.disabled = false; }
  }
  function poll() {
    timer = setTimeout(async () => {
      timer = null;
      try {
        const state = await request('/api/screener/status');
        if (state.updated !== updated || !state.running) await load(); else { report(state); poll(); }
      } catch { poll(); }
    }, 1500);
  }
  // The daily collection may have finished while this tab was in the background.
  addEventListener('focus', async () => {
    if (timer) return;
    try { const state = await request('/api/screener/status'); if (!timer && (state.running || state.updated !== updated)) await load(); } catch { }
  });
  for (const preset of presets) {
    const button = element('button', preset.label); button.type = 'button'; button.setAttribute('aria-pressed', 'false');
    button.addEventListener('click', () => {
      const pressed = samePreset(preset); values = pressed ? {} : { ...preset.values }; syncInputs();
      if (!pressed) { const first = Object.keys(preset.values)[0].replace(/_(min|max)$/, ''); changeGroup(preset.group || groups.find(item => item.fields.includes(first)).key); }
      remember(); show();
    }); presetArea.append(button);
  }
  form.addEventListener('submit', event => event.preventDefault());
  form.addEventListener('input', event => {
    const input = event.target; if (input.tagName !== 'INPUT') return;
    if (input.value !== '' && Number.isFinite(input.valueAsNumber)) values[input.name] = input.valueAsNumber; else delete values[input.name];
    syncInputs(input); remember(); show();
  });
  for (const [key, select] of Object.entries(selects)) select.addEventListener('change', () => {
    selection[key] = select.value; if (key === 'sector') selection.industry = ''; updateSelects(); remember(); show();
  });
  for (const [index, tab] of tabs.entries()) {
    tab.addEventListener('click', () => { changeGroup(tab.dataset.group); remember(); show(); });
    tab.addEventListener('keydown', event => {
      const positions = { ArrowRight: (index + 1) % tabs.length, ArrowLeft: (index + tabs.length - 1) % tabs.length, Home: 0, End: tabs.length - 1 };
      if (Object.hasOwn(positions, event.key)) { event.preventDefault(); changeGroup(tabs[positions[event.key]].dataset.group, true); remember(); show(); }
    });
  }
  refresh.addEventListener('click', async () => {
    refresh.disabled = true;
    try { await request('/api/screener/refresh', { method: 'POST' }); await load(); }
    catch (error) { status.textContent = error.message; refresh.disabled = false; }
  });
  addEventListener('popstate', restore); restore(); loadSaved(); load();
})();
