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
          name.textContent = stock.name; code.textContent = stock.symbol;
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

  const rows = () => [...document.querySelectorAll('tr[data-symbol]')], message = document.getElementById('watchlist-status');
  async function loadQuotes() {
    if (!rows().length) return;
    try {
      const response = await fetch('/api/quotes?symbols=' + encodeURIComponent(rows().map(row => row.dataset.symbol).join(',')), { cache: 'no-store' });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail);
      for (const row of rows()) {
        const quote = data.quotes[row.dataset.symbol];
        if (quote) row.querySelector('[data-price]').textContent = '$' + quote.price.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 4 });
      }
    } catch (error) { message.textContent = error.message || '현재가를 가져오지 못했습니다.'; }
  }
  for (const button of document.querySelectorAll('[data-remove]')) button.addEventListener('click', async () => {
    const row = button.closest('tr'); button.disabled = true; message.textContent = '';
    try {
      const response = await fetch('/api/watchlist/' + encodeURIComponent(row.dataset.symbol), { method: 'DELETE' });
      if (!response.ok) throw new Error((await response.json()).detail);
      row.remove();
      const empty = !rows().length;
      document.getElementById('watchlist-empty').hidden = !empty; document.getElementById('watchlist-table').hidden = empty;
    } catch (error) { button.disabled = false; message.textContent = error.message || '제거하지 못했습니다. 다시 시도해 주세요.'; }
  });
  loadQuotes();
})();
