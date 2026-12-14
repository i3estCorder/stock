const fairValue = (() => {
  const finite = value => typeof value === 'number' && Number.isFinite(value);
  const money = (value, currency) => !finite(value) ? '-' : currency === 'KRW' ?
    Math.round(value).toLocaleString('ko-KR') + '원' :
    '$' + value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const gap = (target, price) => {
    if (!finite(target) || !finite(price) || price <= 0) return '';
    const rounded = Number(((target / price - 1) * 100).toFixed(1));
    return `현재가 대비 ${rounded > 0 ? '+' : ''}${(rounded === 0 ? 0 : rounded).toFixed(1)}%`;
  };
  const percent = value => finite(value) ? (value * 100).toFixed(1) + '%' : '-';
  const multiple = (key, value) => !finite(value) ? '-' : key === 'fcf_yield' ? percent(value) : value.toFixed(2) + '배';
  function dcfText(dcf) {
    if (!dcf) return '';
    const rule = `할인율 ${percent(dcf.discount)}, ${dcf.years}년 뒤 영구 성장률 ${percent(dcf.terminal)}, 최근 회계연도 잉여현금흐름 기준, 순부채를 반영하지 않아 부채가 많은 회사는 필요 성장률이 낮게 나올 수 있음`;
    if (!finite(dcf.growth)) return `역DCF: ${dcf.note} (${rule})`;
    return `역DCF: 지금 주가가 정당하려면 앞으로 ${dcf.years}년간 잉여현금흐름이 연 ${percent(dcf.growth)}씩 늘어야 합니다. (${rule})`;
  }
  function impliedPrice(key, own, target, price) {
    return key === 'fcf_yield' ? price * own / target : price * target / own;
  }
  function presentValue(cash, growth, discount, terminal, years) {
    let total = 0;
    for (let year = 1; year <= years; year++) {
      cash *= 1 + growth;
      total += cash / (1 + discount) ** year;
    }
    return total + cash * (1 + terminal) / (discount - terminal) / (1 + discount) ** years;
  }
  function impliedGrowth(cash, marketCap, discount, terminal, years) {
    const value = growth => presentValue(cash, growth, discount, terminal, years);
    let low = -.5, high = 1;
    if (marketCap < value(low) || marketCap > value(high)) return null;
    for (let i = 0; i < 100; i++) {
      const mid = (low + high) / 2;
      if (value(mid) < marketCap) low = mid;
      else high = mid;
    }
    return (low + high) / 2;
  }
  function residualValue({equity, roe, cost, years, payout}) {
    let book = equity, value = equity;
    for (let t = 1; t <= years; t++) {
      const rate = roe + (cost - roe) * t / years;
      value += (rate - cost) * book / (1 + cost) ** t;
      book *= 1 + rate * (1 - payout);
    }
    return value;
  }
  function residualIncome(model) {
    return residualValue(model) / model.shares;
  }
  function impliedCost(model) {
    const cap = model.market_cap;
    if (!(cap > 0)) return null;
    const error = cost => residualValue({...model, cost}) - cap;
    let low = .01, high = .4, mid;
    const left = error(low), right = error(high);
    if (left === 0 || right === 0) return left === 0 ? low : high;
    if ((left > 0) === (right > 0)) return null;
    for (let i = 0; i < 100; i++) {
      mid = (low + high) / 2;
      const delta = error(mid);
      if (Math.abs(delta) <= cap * 1e-10) break;
      if ((delta > 0) === (left > 0)) low = mid;
      else high = mid;
    }
    return mid;
  }
  function costText(model) {
    if (!finite(model.implied_cost)) return model.implied_note || '1%에서 40% 사이에 지금 주가를 맞추는 자본비용이 없습니다.';
    return `지금 주가는 자본비용 ${percent(model.implied_cost)}를 뜻합니다. 가정한 자본비용 ${percent(model.cost)}보다 높으면 잔여이익 기준으로 주가가 싸다는 뜻입니다.`;
  }
  function regressionText(model, industry) {
    if (!model?.predicted) return '';
    const scope = industry ? '네이버 업종 ' + industry : 'S&P 500과 나스닥 100 중';
    const warning = model.h_ii > 3 * (model.variables.length + 1) / model.n ?
      ' 표본에서 회계 수치가 특이한 종목이라 회귀 값이 불안정합니다.' : '';
    const fields = '자본, 순이익, 적자 여부, 부채비율' + (industry ? '' : ', 섹터');
    return `${scope} ${model.n}개 종목에서 이 종목을 제외하고 로그 시가총액을 ${fields}에 회귀한 예측값입니다. 제외 예측 설명력 R² ${model.r2.toFixed(2)}(로그 기준). 이 종목은 표본에서 괴리율 상위 ${percent(model.top)}입니다.${warning}`;
  }
  function scenario(data, factor) {
    if (factor === 1) return data;
    const methods = data.methods.map(item => {
      if (item.price == null) return item;
      const median = item.key === 'fcf_yield' ? item.median / factor : item.median * factor;
      return {...item, median, price:impliedPrice(item.key, item.own, median, data.price)};
    });
    const scaled = value => value == null ? null : value * factor;
    return {...data, methods, low:scaled(data.low), high:scaled(data.high), middle:scaled(data.middle)};
  }
  return { residualIncome, impliedCost, costText, regressionText, impliedPrice, presentValue, impliedGrowth, scenario, money, gap, percent, multiple, dcfText };
})();

if (typeof document !== 'undefined' && document.getElementById('value-body')) (() => {
  const { money, gap, multiple, dcfText } = fairValue;
  const $ = id => document.getElementById(id);
  const element = (tag, text, className) => { const node = document.createElement(tag); if (text !== undefined) node.textContent = text; if (className) node.className = className; return node; };
  const symbol = $('stock-page').dataset.symbol;
  function render(data, scope) {
    const korean = data.currency === 'KRW';
    const cards = [[`${scope} 배수 기준 중앙값`, data.middle], ['요약 범위 최저', data.low], ['요약 범위 최고', data.high]];
    $('value-summary').replaceChildren(...cards.map(([label, value]) => {
      const card = element('div', undefined, 'value-card');
      card.append(element('span', label), element('strong', money(value, data.currency)), element('small', gap(value, data.price) || '계산할 수 있는 기준이 없습니다.'));
      return card;
    }));
    const methods = [...data.methods];
    const r = data.residual, g = data.regression;
    const cap = v => !Number.isFinite(v) ? '-' : korean ? (v / 1e12).toFixed(2) + '조원' : '$' + (v / 1e9).toFixed(2) + 'B';
    if (r) methods.push({...r, label:'잔여이익', cells:['ROE ' + fairValue.percent(r.roe), '자본비용 ' + fairValue.percent(r.cost)]});
    if (g) methods.push({...g, label:'회계 회귀', cells:[cap(g.market_cap), cap(g.predicted)]});
    $('value-rows').replaceChildren(...methods.map(item => {
      const row = element('tr'), head = element('th', item.label, 'plain'); head.scope = 'row';
      const price = element('td', money(item.price, data.currency), 'number');
      const note = korean ? item.note?.replaceAll('섹터', '업종') : item.note;
      price.append(element('small', item.price == null ? note : gap(item.price, data.price)));
      if (item.price != null && note) price.append(element('small', note));
      const cells = item.cells || [multiple(item.key, item.own), multiple(item.key, item.median)];
      row.append(head, ...cells.map(text => element('td', text, 'number')), price);
      return row;
    }));
  }
  function controls(data, scope) {
    const root = $('value-controls'), dcf = data.dcf;
    const hasDCF = dcf?.cash > 0 && dcf.market_cap > 0 && Number.isFinite(dcf.growth);
    const ruler = element('div', undefined, 'price-ruler');
    const band = element('div', undefined, 'price-band');
    const tick = element('div', undefined, 'price-tick');
    const current = element('span', '현재가 ' + money(data.price, data.currency), 'price-current');
    const estimate = element('span', '', 'price-estimate');
    ruler.append(band, tick, current);
    const residual = data.residual, regression = data.regression;
    const hasResidual = Number.isFinite(residual?.price);
    const book = element('span', '', 'price-estimate price-book');
    const fitted = element('span', '', 'price-estimate price-fit');
    const marks = [];
    if (hasDCF) marks.push(estimate);
    if (hasResidual) marks.push(book);
    if (Number.isFinite(regression?.price)) marks.push(fitted);
    ruler.append(...marks);
    ruler.style.setProperty('--lanes', Math.max(0, marks.length - 1) * 22 + 'px');
    marks.forEach((mark, i) => mark.style.setProperty('--lane', i * 22 + 'px'));
    const axis = ['low', 'middle', 'high'].map(key => {
      const label = element('span', '', 'price-axis');
      ruler.append(label);
      return {label, key};
    });
    function layoutAxis() {
      const right = [];
      const width = ruler.clientWidth;
      for (const {label} of axis) {
        if (label.hidden) continue;
        const left = (width - label.offsetWidth) * label.position / 100;
        let lane = right.findIndex(edge => edge + 6 <= left);
        if (lane < 0) lane = right.length;
        right[lane] = left + label.offsetWidth;
        label.style.left = left + 'px';
        label.style.top = 51 + lane * 17 + 'px';
      }
      ruler.style.setProperty('--extra', Math.max(0, right.length - 1) * 17 + 'px');
    }
    const panel = element('details');
    panel.open = true;
    panel.append(element('summary', '가정 바꿔 보기'));
    const inputs = [];
    function slider(name, min, max, step, initial, unit = '%') {
      const input = element('input'), output = element('output'), label = element('label', name);
      input.type = 'range';
      input.id = 'assumption-' + inputs.length;
      label.htmlFor = input.id;
      Object.assign(input, {min, max, step, value:initial});
      const row = element('div', undefined, 'assumption');
      row.append(label, input, output);
      panel.append(row);
      inputs.push({input, output, initial, unit});
      input.oninput = () => { input.changed = true; update(); };
      return () => (input.changed ? Number(input.value) : initial) / (unit === '%' ? 100 : 1);
    }
    const factor = slider(scope + ' 배수', 50, 150, 5, 100);
    const growth = hasDCF && slider('성장률', -20, 40, .5, dcf.growth * 100);
    const discount = hasDCF && slider('할인율', 6, 14, .5, 9);
    const terminal = hasDCF && slider('영구성장률', 0, 4, .25, 2.5);
    const start = residual?.roe * 100;
    const roe = hasResidual && slider('시작 ROE', Math.min(-20, Math.floor(start)), Math.max(60, Math.ceil(start)), .5, start);
    const cost = hasResidual && slider('자본비용', 6, 14, .5, residual.cost * 100);
    const years = hasResidual && slider('초과이익 기간', 3, 20, 1, residual.years, '년');
    const reset = element('button', '기본값으로', 'secondary');
    reset.type = 'button';
    const result = element('div');
    result.setAttribute('aria-live', 'polite');
    panel.append(reset, result);
    root.replaceChildren(ruler, panel);
    function update(printing = false) {
      let adjusted = fairValue.scenario(data, printing ? 1 : factor());
      if (hasResidual && !printing) {
        const model = {...residual, roe:roe(), cost:cost(), years:years()};
        adjusted = {...adjusted, residual:{...model, price:fairValue.residualIncome(model), implied_cost:fairValue.impliedCost(model)}};
      }
      render(adjusted, scope);
      $('value-cost').textContent = hasResidual ? fairValue.costText(adjusted.residual) : '';
      const header = $('value-target');
      header.textContent = printing || factor() === 1 ? '비교 기준' : '가정값 / 기준';
      inputs.forEach(({input, output, initial, unit}) => {
        output.textContent = Number((input.changed ? Number(input.value) : initial).toFixed(2)) + unit;
      });
      let value = null;
      if (hasDCF) {
        const rate = discount(), perpetual = Math.min(terminal(), rate - .01);
        value = data.price * fairValue.presentValue(dcf.cash, growth(), rate, perpetual, dcf.years) / dcf.market_cap;
        const implied = fairValue.impliedGrowth(dcf.cash, dcf.market_cap, rate, perpetual, dcf.years);
        estimate.textContent = 'DCF 가정 가치 ' + money(value, data.currency);
        result.replaceChildren(element('p', '이 가정의 주당 가치 ' + money(value, data.currency) + ', ' + gap(value, data.price)),
          element('p', '할인율 ' + fairValue.percent(rate) + ', 영구성장 ' + Number((perpetual * 100).toFixed(2)) +
            '%에서 지금 주가가 필요로 하는 성장률 연 ' + fairValue.percent(implied)));
      }
      const bookPrice = adjusted.residual?.price;
      if (hasResidual) {
        if (!hasDCF) result.replaceChildren();
        book.textContent = '잔여이익 ' + money(bookPrice, data.currency);
        result.append(element('p', '잔여이익 가정의 주당 가치 ' + money(bookPrice, data.currency) + ', ' + gap(bookPrice, data.price)),
          element('p', fairValue.costText(adjusted.residual)));
      }
      fitted.textContent = '회계 회귀 ' + money(regression?.price, data.currency);
      const values = [adjusted.low, adjusted.high, data.price, value, bookPrice, regression?.price].filter(Number.isFinite);
      const low = Math.min(...values), span = Math.max(...values) - low;
      const position = price => span ? 5 + 90 * (price - low) / span : 50;
      for (const {label, key} of axis) {
        label.hidden = adjusted[key] == null;
        label.textContent = money(adjusted[key], data.currency);
        label.position = position(adjusted[key]);
      }
      layoutAxis();
      band.hidden = tick.hidden = adjusted.low == null;
      band.style.left = position(adjusted.low) + '%';
      band.style.width = position(adjusted.high) - position(adjusted.low) + '%';
      tick.style.left = position(adjusted.middle) + '%';
      for (const [marker, price] of [[current, data.price], [estimate, value], [book, bookPrice], [fitted, regression?.price]]) {
        if (!Number.isFinite(price)) continue;
        marker.style.left = position(price) + '%';
        marker.style.setProperty('--offset', -position(price) + '%');
      }
    }
    reset.onclick = () => {
      inputs.forEach(({input, initial}) => { input.changed = false; input.value = initial; });
      update();
    };
    update();
    if (typeof ResizeObserver !== 'undefined') new ResizeObserver(layoutAxis).observe(ruler);
    window.addEventListener('beforeprint', () => update(true));
    window.addEventListener('afterprint', () => update());
  }
  async function load() {
    try {
      const response = await fetch('/api/stocks/' + encodeURIComponent(symbol) + '/value', { cache: 'no-store' }), data = await response.json();
      if (!response.ok) throw new Error(data.detail || '적정 주가를 계산하지 못했습니다.');
      if (data.pending) setTimeout(load, 5000);
      if (data.message) { $('value-status').textContent = [data.message, data.residual?.note].filter((s,i) => s && (!i || s !== data.message)).join(' '); return; }
      const korean = data.currency === 'KRW';
      const scope = korean ? '업종' : '섹터';
      $('value-status').textContent = `${korean ? '네이버 업종 ' + data.sector : data.sector + ' 섹터'} 기준${data.session ? ', ' + data.session + ' 종가 ' + money(data.price, data.currency) : ''}.`;
      controls(data, scope);
      $('value-regression').textContent = fairValue.regressionText(data.regression, korean && data.sector);
      $('value-dcf').textContent = dcfText(data.dcf);
      $('value-body').hidden = false;
    } catch (error) { $('value-status').textContent = error.message || '적정 주가를 계산하지 못했습니다.'; }
  }
  load();
})();

if (typeof module !== 'undefined') module.exports = fairValue;
