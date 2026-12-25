(() => {
  const categories = {earnings:'실적', guidance:'가이던스', filing:'공시', market:'업종 또는 시장', other:'기타', unknown:'원인 미확인'};
  const confidences = {high:'확신도 높음', medium:'확신도 보통', low:'확신도 낮음'};
  const timings = {late:'사후 기사', unknown:'날짜 미확인'};
  const percent = change => (change > 0 ? '+' : '') + (change * 100).toFixed(1) + '%';
  const badge = reason => categories[reason.category] + (reason.category === 'unknown' ? '' : ', ' + confidences[reason.confidence]);
  // The server checks the links too; never put anything but a web address in href.
  const safe = url => /^https?:\/\//i.test(url);

  if (typeof module !== 'undefined') module.exports = {percent, badge, safe};
  if (typeof document === 'undefined') return;
  const section = document.getElementById('moves');
  if (!section) return;
  const base = '/api/stocks/' + encodeURIComponent(document.getElementById('stock-page').dataset.symbol) + '/moves';
  const status = document.getElementById('moves-status');
  const table = document.getElementById('moves-table');
  const body = document.getElementById('moves-body');
  let timer, busy = false, moves = [], notice = {}, drawn;

  function node(tag, parent, text, name) {
    const item = document.createElement(tag);
    if (text != null) item.textContent = text;
    if (name) item.className = name;
    parent.append(item);
    return item;
  }

  function reasonCell(cell, move) {
    const {reason} = move, running = move.state === 'running';
    if (reason) {
      node('span', cell, badge(reason), 'thesis-badge');
      node('p', cell, reason.summary);
      if (reason.sources.length) {
        const list = node('ul', cell);
        for (const source of reason.sources) {
          const item = node('li', list);
          const link = node(safe(source.url) ? 'a' : 'span', item, source.title);
          if (safe(source.url)) { link.className = 'text-link'; link.href = source.url; link.target = '_blank'; link.rel = 'noopener noreferrer'; }
          node('small', item, ' ' + [source.publisher, source.host, timings[source.timing] === '날짜 미확인' ? null : source.published,
            timings[source.timing]].filter(Boolean).join(', '));
        }
      }
      node('small', cell, reason.written + ' 작성');
    }
    const error = notice[move.date] || move.error;
    if (error) node('p', cell, error, 'error').setAttribute('role', 'alert');
    const button = node('button', cell, running ? '찾는 중' : reason ? '다시 찾기' : '이유 찾기', 'secondary');
    button.type = 'button';
    button.disabled = busy || running;
    button.setAttribute('aria-label', move.date + ' ' + button.textContent);
    button.onclick = () => load(move.date);
    if (running) node('small', cell, ' Claude가 뉴스와 공시를 찾고 있습니다. 몇 분 걸리며 이 화면을 떠나도 계속됩니다.').setAttribute('role', 'status');
  }

  function render() {
    // Polling mostly brings the same rows; leave the open popup, focus and screen readers alone.
    const now = JSON.stringify([moves, notice, busy]);
    if (now === drawn) return;
    drawn = now;
    const focused = document.activeElement?.closest?.('#moves-body tr')?.id;
    body.replaceChildren();
    table.hidden = !moves.length;
    for (const move of moves) {
      const row = node('tr', body);
      row.id = 'move-' + move.date;
      row.tabIndex = -1;
      const day = node('th', row, move.date, 'plain');
      day.scope = 'row';
      node('td', row, percent(move.change), 'number ' + (move.change > 0 ? 'up' : 'down'));
      const cell = node('td', row, null, 'move-reason');
      reasonCell(cell, move);
      if (cell.children.length === 1) row.className = 'move-plain';
    }
    // Drawing the rows again must not throw keyboard users back to the top of the page.
    const row = focused && document.getElementById(focused);
    if (row) (row.querySelector('button:not(:disabled)') || row).focus({preventScroll:true});
    window.setMoveData?.(moves.map(move => ({date:move.date, change:move.change, text:move.reason?.summary || ''})));
  }

  async function load(date) {
    if (busy) return;
    busy = true;
    clearTimeout(timer);
    if (date) { delete notice[date]; render(); }
    try {
      const response = await fetch(base + (date ? '/' + date : ''), {method: date ? 'POST' : 'GET', cache: 'no-store'});
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '급변일을 불러오지 못했습니다.');
      moves = data.moves;
      status.textContent = data.error || (moves.length ? `${data.session} 거래일까지의 완료된 일봉 기준입니다.` :
        '최근 1년 동안 평소보다 크게 움직인 날이 없거나, 판단할 가격 자료가 부족합니다.');
    } catch (error) {
      if (date) notice[date] = error.message;
      else status.textContent = error.message;
    } finally {
      busy = false;
      render();
      schedule();
    }
  }

  function schedule() {
    clearTimeout(timer);
    if (!document.hidden && moves.some(move => move.state === 'running')) timer = setTimeout(load, 5000);
  }
  document.addEventListener('visibilitychange', schedule);
  load();
})();
