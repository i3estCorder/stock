(() => {
  function recent(list, stock) {
    return [stock, ...list.filter(item => item.symbol !== stock.symbol)].slice(0, 8);
  }
  function shortcut(event) {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') return true;
    return event.key === '/' && !event.target.isContentEditable &&
      !['INPUT','TEXTAREA','SELECT'].includes(event.target.tagName);
  }
  if (typeof module !== 'undefined') module.exports = {recent, shortcut};
  if (typeof document === 'undefined') return;
  const $ = id => document.getElementById(id);
  const dialog = $('finder-modal'), input = $('quick-query'), list = $('quick-results');
  const key = 'recent-stocks';
  let history = [], opener, timer, controller, options = [], selected = -1;
  const page = $('stock-page');
  try {
    const stored = JSON.parse(localStorage.getItem(key));
    if (Array.isArray(stored)) history = stored.filter(item => item?.name && item.symbol).slice(0,8);
    if (page) {
      history = recent(history, {symbol:page.dataset.symbol, name:page.dataset.name});
      localStorage.setItem(key, JSON.stringify(history));
    }
  } catch {}
  $('quick-hint').textContent = navigator.platform.startsWith('Win') ? 'Ctrl K' : 'Cmd K';
  function choose(index) {
    selected = index;
    options.forEach((node, i) => node.setAttribute('aria-selected', String(i === index)));
    if (options[index]) {
      input.setAttribute('aria-activedescendant', options[index].id);
      options[index].scrollIntoView({block:'nearest'});
    } else input.removeAttribute('aria-activedescendant');
  }
  function group(title, stocks) {
    if (!stocks.length) return;
    const section = document.createElement('div');
    section.setAttribute('role','group');
    section.setAttribute('aria-label', title);
    const heading = document.createElement('strong');
    heading.textContent = title;
    section.append(heading);
    for (const stock of stocks) {
      if (!/^[A-Z0-9.-]{1,30}$/.test(stock.symbol)) continue;
      const item = document.createElement('div');
      item.id = 'quick-option-' + options.length;
      item.setAttribute('role','option');
      item.textContent = [stock.name, stock.symbol, stock.market_label || stock.market].filter(Boolean).join('  ');
      item.onclick = () => location.assign('/stocks/' + encodeURIComponent(stock.symbol));
      options.push(item);
      section.append(item);
    }
    list.append(section);
  }
  function search() {
    clearTimeout(timer);
    controller?.abort();
    controller = new AbortController();
    const {signal} = controller, query = input.value.trim();
    list.replaceChildren();
    options = [];
    choose(-1);
    $('quick-status').textContent = '불러오는 중';
    async function load() {
      try {
        const response = await fetch(query ? '/api/stocks/search?q=' + encodeURIComponent(query) : '/api/watchlist/names', {signal});
        if (!response.ok) throw new Error();
        const data = await response.json();
        if (signal.aborted) return;
        group(query ? '검색 결과' : '관심종목', data.stocks);
        if (!query) group('최근 본 종목', history);
        $('quick-status').textContent = options.length ? '' : query ?
          `'${query}'와 맞는 종목이 없습니다. 종목명이나 코드(예: 005930, MU)로 찾아 보세요.` : '종목명이나 코드를 입력하세요.';
      } catch {
        if (!signal.aborted) $('quick-status').textContent = '종목을 불러오지 못했습니다.';
      }
    }
    if (query) timer = setTimeout(load, 150);
    else load();
  }
  function open() {
    if (dialog.open || document.querySelector('dialog[open]')) return;
    opener = document.activeElement;
    dialog.showModal();
    input.value = '';
    input.focus();
    search();
  }
  $('quick-open').onclick = open;
  $('quick-close').onclick = () => dialog.close();
  dialog.onclose = () => {
    controller?.abort();
    clearTimeout(timer);
    opener?.focus();
  };
  input.oninput = search;
  document.addEventListener('keydown', event => {
    if (event.isComposing || event.defaultPrevented) return;
    if (shortcut(event)) { event.preventDefault(); open(); return; }
    if (!dialog.open) return;
    if (event.key === 'Escape') { event.preventDefault(); dialog.close(); return; }
    if (event.target !== input || !options.length) return;
    if (event.key === 'Enter') options[Math.max(0, selected)].click();
    else if (event.key === 'ArrowDown') choose((selected + 1) % options.length);
    else if (event.key === 'ArrowUp') choose(selected <= 0 ? options.length - 1 : selected - 1);
    else return;
    event.preventDefault();
  });
})();
