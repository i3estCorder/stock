(() => {
  const up = '#f04452', down = '#3182f6';
  const registry = typeof module !== 'undefined' ? require('./chart_registry.js') : window.ChartRegistry;
  const {INDICATORS, OPTIONS, milliseconds} = registry;
  const validPeriod = value => Number.isInteger(value) && value >= 1 && value <= 500;
  const lineSet = () => [[5,'#1b9c67'],[20,'#d22f3d'],[60,'#f58a1f'],[120,'#8e3bb5']].map(([period,color]) => ({on:true,period,color}));
  function defaults() {
    return {...Object.fromEntries(INDICATORS.map(item => [item.key, Boolean(item.on)])),
      ...Object.fromEntries(OPTIONS.map(([key, , , on]) => [key, on])),
      lines:lineSet(), emaLines:lineSet(),
      params:Object.fromEntries(INDICATORS.map(item => [item.key, Object.fromEntries((item.params || []).map(([key, , value]) => [key, value]))]))};
  }
  // Stored settings may come from an older version or be damaged; keep only what is usable.
  function settings(stored) {
    const result = {interval:'1d', minute:'5', type:'candle', ...defaults()};
    if (!stored || typeof stored !== 'object') return result;
    if (['1','3','5','10','15','30','60','1d','1w','1M','1y'].includes(stored.interval)) result.interval = stored.interval;
    if (['1','3','5','10','15','30','60'].includes(stored.minute)) result.minute = stored.minute;
    if (stored.type === 'line') result.type = 'line';
    for (const name of Object.keys(result)) if (typeof result[name] === 'boolean' && typeof stored[name] === 'boolean') result[name] = stored[name];
    for (const group of ['lines','emaLines']) if (Array.isArray(stored[group])) result[group] = result[group].map((line, i) => {
      const saved = stored[group][i] || {};
      return {on: typeof saved.on === 'boolean' ? saved.on : line.on, period: validPeriod(saved.period) ? saved.period : line.period,
        color: /^#[0-9a-f]{6}$/i.test(saved.color) ? saved.color : line.color};
    });
    for (const item of INDICATORS) for (const [key, , , min, max, step] of item.params || []) {
      const value = stored.params?.[item.key]?.[key];
      if (typeof value === 'number' && value >= min && value <= max && (step !== 1 || Number.isInteger(value))) result.params[item.key][key] = value;
    }
    return result;
  }
  // Dates after the newest candle, so that the leading spans have somewhere to be drawn.
  function futureTimes(time, interval, count) {
    const result = [];
    if (typeof time === 'number') {
      for (let i = 1; i <= count; i++) result.push(time+i*Number(interval)*60);
      return result;
    }
    const date = new Date(time+'T00:00:00Z');
    while (result.length < count) {
      if (interval === '1w') date.setUTCDate(date.getUTCDate()+7);
      else if (interval === '1M') date.setUTCMonth(date.getUTCMonth()+1, 1);
      else if (interval === '1y') date.setUTCFullYear(date.getUTCFullYear()+1);
      else do date.setUTCDate(date.getUTCDate()+1); while ([0,6].includes(date.getUTCDay()));
      result.push(date.toISOString().slice(0,10));
    }
    return result;
  }
  const histogramColor = (v, prior) => v >= 0 ? (v >= prior ? up : '#f9a7ad') : (v <= prior ? down : '#9cc5fb');
  function dateLabel(time, interval) {
    if (typeof time === 'number') {
      return new Date(time*1000).toISOString().slice(5,16).replace('-', '.').replace('T',' ');
    }
    const pad = value => String(value).padStart(2,'0');
    const date = typeof time === 'string' ? time : time.year+'-'+pad(time.month)+'-'+pad(time.day);
    return interval === '1y' ? date.slice(0,4) : interval === '1M' ? date.slice(0,7) : date;
  }
  function volumeLabel(value) {
    if (value < 0) return '-'+volumeLabel(-value);
    if (value < 10000) return String(Math.round(value));
    const man = (value/10000).toFixed(1);
    return Number(man) >= 10000 ? (value/100000000).toFixed(1)+'억' : man+'만';
  }
  // Time left in the newest minute candle; empty when it has already closed.
  function countdownText(time, interval, now, korean = false) {
    if (korean) {
      const local = new Date((now + 32400) * 1000);
      const minutes = local.getUTCHours() * 60 + local.getUTCMinutes();
      if ([0, 6].includes(local.getUTCDay()) || minutes < 540 || minutes >= 930) return '';
    }
    const left = Math.ceil(time-32400-now);
    if (!(left > 0 && left <= Number(interval)*60)) return '';
    return String(Math.floor(left/60)).padStart(2,'0')+':'+String(left%60).padStart(2,'0');
  }
  function extremeTop(tag, markers) {
    let top = tag.top;
    // From the lowest marker up, so a tag moved above one marker also clears those stacked on it.
    for (const mark of [...markers].sort((a, b) => b.top - a.top)) {
      if (tag.left < mark.right && tag.right > mark.left &&
          top < mark.bottom && top + tag.height + 6 > mark.top) {
        top = Math.min(top, mark.top - tag.height - 6);
      }
    }
    return top;
  }
  // The first of these left edges where the tag clears the markers within one row of buttons, so its arrow stays by the price.
  function extremeSpot(tag, lefts, markers) {
    for (const left of lefts) {
      const top = Math.max(0, extremeTop({...tag, left, right:left+tag.width, bottom:tag.top+tag.height}, markers));
      if (tag.top - top <= 26) return {left, top};
    }
    return null;
  }
  function filingIndex(points, filed) {
    if (!filed || !points.length || filed < points[0].time) return -1;
    return points.findIndex(point => point.time >= filed);
  }
  // The bar that holds a day: weekly bars carry the first trading day of their week.
  const tradeIndex = (points, date) => points.findLastIndex(point => point.time <= date);
  // Whether a mark at x shares the button at `lead`, which is null when that day is before the loaded bars.
  const joinsMark = (lead, x) => lead != null && x != null && lead >= 0 && x - lead < 14;
  const precision = close => close < 1 ? 4 : 2;
  const cash = (value, close=value, korean=false) => korean ? Math.round(value).toLocaleString('ko-KR')+'원' : '$'+value.toFixed(precision(close));
  const signed = v => (v > 0 ? '+' : '') + v.toFixed(1)+'%';
  const extremeText = (v, close, time, interval, korean=false) => cash(v,close,korean)+' ('+signed((close/v-1)*100)+', '+dateLabel(time,interval)+')';
  if (typeof module !== 'undefined') { module.exports = {extremeTop, extremeSpot, filingIndex, tradeIndex, joinsMark, histogramColor, extremeText, volumeLabel, dateLabel, cash, settings, futureTimes, countdownText}; return; }
  window.openStockChart = symbol => {
    const L = LightweightCharts, $ = id => document.getElementById(id);
    const host = $('market-plot'), labels = $('plot-labels'), status = $('chart-message');
    const I = window.ChartIndicators;
    const korean = $('stock-page')?.dataset?.korean === 'true';
    const formatCash = (value, close) => cash(value, close, korean);
    let prefs = settings(null), bands = {}, future = [], drawn = [], panel, markers, anchor = null, picking = false;
    try { prefs = settings(JSON.parse(localStorage.getItem('stock-chart-51'))); } catch {}
    try { const saved = Number(localStorage.getItem('stock-anchor-'+symbol)); if (saved) anchor = saved; } catch {}
    const rise = () => prefs.greenRed ? '#26a69a' : up, fall = () => prefs.greenRed ? '#ef5350' : down;
    // The indicators of the initial screen keep their places above the others.
    const rank = item => ['volume','rsi','macd'].indexOf(item.key)+1 || 4;
    const active = place => INDICATORS.filter(item => item.place === place && prefs[item.key]).sort((a, b) => rank(a)-rank(b));
    const save = () => { try { localStorage.setItem('stock-chart-51',JSON.stringify(prefs)); } catch {} };
    const minute = () => /^\d+$/.test(prefs.interval);
    let points = [], series = {}, price, chart, more = false, busy = false, generation = 0, timer, delay = 0;
    let painting = false, keyboard = -1, rangeNeeded = true, overlayFrame;
    const node = (tag, text, cls) => { const el = document.createElement(tag); el.textContent = text; if (cls) el.className = cls; return el; };
    const printMedia = window.matchMedia?.('print');
    let printTimer, snapshotVersion = 0, printSnapshot, capturing = false;
    function overlay() {
      if (printMedia?.matches) return;
      cancelAnimationFrame(overlayFrame);
      overlayFrame = requestAnimationFrame(drawOverlay);
      if (capturing) return;
      clearTimeout(printTimer);
      printTimer = setTimeout(() => cachePrintChart(++snapshotVersion).catch(error => {
        console.warn('인쇄용 차트 이미지를 만들지 못했습니다.', error);
      }), 300);
    }

    async function cachePrintChart(version) {
      if (printMedia?.matches || !points.length || !host.clientWidth || !host.clientHeight) return;
      const width = host.clientWidth, height = host.clientHeight;
      const image = document.createElement('img');
      image.className = 'print-chart';
      image.alt = '가격 차트';
      image.width = width;
      image.height = height;
      capturing = true;
      try {
        image.src = chart.takeScreenshot().toDataURL('image/png');
      } finally {
        capturing = false;
      }
      const snapshot = document.createElement('div');
      snapshot.className = 'print-plot';
      snapshot.style.width = width + 'px';
      // A4 printable width minus the chart's side padding.
      snapshot.style.setProperty('--print-chart-scale', Math.min(1, (186 * 96 / 25.4 - 20) / width));
      const captions = labels.cloneNode(true);
      captions.removeAttribute('id');
      captions.classList.add('print-labels');
      for (const {button} of allMarks()) {
        if (button.hidden) continue;
        const mark = node('span', button.textContent, button.className);
        mark.style.cssText = button.style.cssText;
        captions.append(mark);
      }
      snapshot.append(image, captions);
      await image.decode();
      if (version !== snapshotVersion || printMedia?.matches) return;
      if (printSnapshot) printSnapshot.replaceWith(snapshot);
      else host.after(snapshot);
      printSnapshot = snapshot;
    }
    const marks = $('filing-marks'), popup = $('filing-info');
    let reports = [], moves = [], insiders = [], highlighted, opener;
    const allMarks = () => [...reports, ...moves, ...insiders];
    function openPopup(button, title, text, action, target) {
      opener = button;
      const jump = node('button', action);
      jump.onclick = () => {
        popup.hidden = true;
        const row = typeof target === 'function' ? target() : $(target);
        window.openPanelOf?.(row);
        row.focus();
        row.scrollIntoView({block:'center',inline:'nearest'});
        row.classList.add('quarter-focus');
        setTimeout(() => row.classList.remove('quarter-focus'), 1600);
      };
      popup.replaceChildren(node('strong', title), node('p', text), jump);
      popup.hidden = false;
      jump.focus({preventScroll:true});
    }
    function addMark(text, label, name, open) {
      const button = node('button', text, name);
      button.type = 'button';
      button.setAttribute('aria-label', label);
      button.onclick = () => open(button);
      button.hidden = true;
      marks.append(button);
      return button;
    }
    window.setMoveData = data => {
      if (moves.some(move => move.button === opener)) popup.hidden = true;
      for (const move of moves) move.button.remove();
      // Oldest first, for the placement from left to right.
      moves = [...data].reverse().map(move => {
        const change = signed(move.change*100), title = move.date + ' ' + change;
        return {...move, button:addMark(change, title + ' 급변일', 'filing-button move-button', button =>
          openPopup(button, title, move.text || '아직 찾은 이유가 없습니다.', move.text ? '목록에서 자세히 보기' : '목록에서 이유 찾기', 'move-' + move.date))};
      });
      overlay();
    };
    // `rowOf` finds the table row of a day.
    window.setInsiderData = (data, rowOf) => {
      insiders = [...data].reverse().map(day => {
        const mark = {...day, days:[day]};
        mark.button = addMark('', '', 'filing-button insider-button', button => openPopup(button, '내부자 장내 거래',
          mark.days.map(({date, text}) => date + '\n' + text).join('\n'), '거래 목록에서 보기', () => rowOf(mark.days.at(-1).date)));
        return mark;
      });
      overlay();
    };
    window.setFilingData = data => {
      const yearEnd = data.years?.at(-1)?.end;
      reports = data.quarters.filter(q => q.filed).map(q => {
        const index = data.quarters.indexOf(q), previous = data.quarters[index-1]?.revenue;
        const date = new Date(q.end), closing = new Date(yearEnd || q.end);
        const delta = Math.round((date - closing) / (91.31 * 86400000));
        const fiscal = yearEnd ? 'FY' + String(closing.getUTCFullYear()+Math.ceil(delta/4)).slice(-2) +
          ' ' + (4 + delta - 4*Math.ceil(delta/4)) + '분기, ' : '';
        const amount = q.revenue == null ? '-' : korean ? quarterView.won(q.revenue) : quarterView.amount(q.revenue) + 'B ' + data.currency;
        const change = previous && q.revenue != null ? signed((q.revenue/previous-1)*100) : '-';
        const margin = q.revenue && q.operating_income != null ? signed(q.operating_income/q.revenue*100) : '-';
        return {...q, title:fiscal + q.end + ' 끝, ' + q.filed + ' 공시',
          detail:'매출 ' + amount + ', 전 분기 대비 ' + change + ', 영업이익률 ' + margin};
      });
      if (more && !busy && !delay && points.length < wanted()) schedule(0, true);
      marks.replaceChildren(...[...moves, ...insiders].map(mark => mark.button));
      for (const q of reports) {
        q.button = addMark('실적', q.title, 'filing-button', button =>
          openPopup(button, q.title, q.detail, '분기 실적 표에서 보기', 'quarter-' + q.end));
      }
      overlay();
    };
    window.highlightFiling = end => { highlighted = end; overlay(); };
    document.addEventListener('pointerdown', event => {
      if (!popup.contains(event.target) && !marks.contains(event.target)) popup.hidden = true;
    });
    document.addEventListener('keydown', event => {
      if (event.key === 'Escape' && !popup.hidden) {
        popup.hidden = true;
        opener?.focus();
        event.stopImmediatePropagation();
      }
    }, true);
    function drawOverlay() {
      labels.replaceChildren();
      if (!points.length || !chart) return;
      const panes = chart.panes(), width = chart.timeScale().width();
      const caption = (text, top, parts = []) => {
        const title = node('span', text, 'pane-caption');
        for (const [name, color] of parts) { const part = node('b', ' '+name); part.style.color = color; title.append(part); }
        title.style.top = top+'px'; labels.append(title);
      };
      const range = chart.timeScale().getVisibleLogicalRange();
      const first = range ? Math.max(0,Math.ceil(range.from)) : 0;
      const bars = range ? points.slice(first,Math.min(points.length,Math.floor(range.to)+1)) : [];
      const main = panes[0].getHeight();
      for (const q of reports) {
        const index = prefs.filings && ['1d','1w'].includes(prefs.interval) ? filingIndex(points,q.filed) : -1;
        const x = index < 0 ? null : chart.timeScale().logicalToCoordinate(index);
        q.button.hidden = x == null || x < 0 || x > width;
        if (q.button.hidden && opener === q.button) popup.hidden = true;
        if (q.button.hidden) continue;
        q.button.style.left = x + 'px';
        q.button.style.top = main - 27 + 'px';
        if (highlighted === q.end) {
          const line = node('span', '', 'filing-line');
          line.style.left = x + 'px';
          labels.append(line);
        }
      }
      // Above the filing buttons. Days close together go to higher rows.
      const rowEnds = [], shown = [];
      for (const move of moves) shown.push({...move, index:prefs.moves && prefs.interval === '1d' ? points.findIndex(point => point.time === move.date) : -1});
      // Trades of one bar, or of bars closer than half a button, share the button of the first. Otherwise they pile up over the candles.
      let lead;
      for (const mark of insiders) {
        const index = prefs.insiders && ['1d','1w'].includes(prefs.interval) ? tradeIndex(points, mark.date) : -1;
        const x = index < 0 ? null : chart.timeScale().logicalToCoordinate(index);
        const joined = joinsMark(lead?.x, x);
        shown.push({button:mark.button, index:joined ? -1 : index});
        if (joined) lead.mark.days.push(mark);
        else { mark.days = [mark]; lead = {x, mark}; }
      }
      for (const {button, days} of insiders) {
        const buy = days.some(day => day.buy), sell = days.some(day => day.sell);
        button.textContent = buy && sell ? '매수, 매도' : buy ? '매수' : '매도';
        button.classList.toggle('insider-bought', buy);
        button.setAttribute('aria-label', days.map(day => day.date).join(', ') + ' 내부자 ' + button.textContent);
      }
      for (const {button, index} of shown.sort((a, b) => a.index-b.index)) {
        const x = index < 0 ? null : chart.timeScale().logicalToCoordinate(index);
        button.hidden = x == null || x < 0 || x > width;
        if (button.hidden && opener === button) popup.hidden = true;
        if (button.hidden) continue;
        const half = button.offsetWidth/2;
        let row = rowEnds.findIndex(end => end + 2 <= x - half);
        if (row < 0) row = rowEnds.length;
        rowEnds[row] = x + half;
        button.style.left = x + 'px';
        button.style.top = main - 53 - 26*row + 'px';
      }
      if (prefs.profile) {
        const bands = I.profile(bars, prefs.params.profile.rows), most = Math.max(...bands.map(b => b.volume), 1);
        const all = bands.reduce((sum, b) => sum+b.volume, 0);
        for (const band of bands) {
          const top = price.priceToCoordinate(band.high), bottom = price.priceToCoordinate(band.low);
          if (top === null || bottom === null || bottom > main) continue;
          const bar = node('span', band.volume/all >= .005 ? (band.volume/all*100).toFixed(1)+'%' : '', 'profile-bar');
          bar.style.top = top+'px'; bar.style.height = Math.max(1, bottom-top-1)+'px'; bar.style.width = band.volume/most*width*.3+'px';
          labels.append(bar);
        }
      }
      if (prefs.dayLines && minute() && range) {
        // A candle is stamped with its end, so the one ending at midnight belongs to the day before.
        const day = point => new Date((point.time-1)*1000).getUTCDate();
        const height = panes.reduce((sum, pane) => sum+pane.getHeight()+1, 0);
        for (let i = Math.max(1, first); i < first+bars.length; i++) {
          if (day(points[i]) === day(points[i-1])) continue;
          const divider = node('i', '', 'day-line');
          divider.style.left = (chart.timeScale().logicalToCoordinate(i-1)+chart.timeScale().logicalToCoordinate(i))/2+'px'; divider.style.height = height+'px';
          labels.append(divider);
        }
      }
      let row = 4;
      for (const {item, result} of drawn.filter(entry => entry.item.place === 'top')) {
        const values = Object.values(prefs.params[item.key]);
        const parts = item.lines ? prefs[item.lines].filter(line => line.on).sort((a, b) => b.period-a.period).map(line => [line.period, line.color])
          : result.series.filter(s => s.legend).map(s => [s.legend, s.color]);
        let note = values.length && !parts.length ? ' ('+values.join(', ')+')' : '';
        if (item.key === 'vwap' && !minute()) note = ' (분봉에서 표시)';
        if (item.key === 'avwap') note = picking ? ' (시작할 봉을 눌러 주세요)' : anchor == null ? ' (지표 설정에서 시작 지점 선택)' : result.series.length ? '' : ' (시작 지점까지 과거 데이터 필요)';
        caption(item.label+note, row, parts); row += 18;
      }
      let top = main+1;
      drawn.filter(entry => entry.item.place === 'bottom').forEach(({item, result}, i) => {
        const values = Object.values(prefs.params[item.key]);
        caption(item.label+(values.length ? ' ('+values.join(', ')+')' : ''), top+4, result.series.filter(s => s.legend).map(s => [s.legend, s.color]));
        top += panes[i+1].getHeight()+1;
      });
      if (prefs.countdown && minute()) {
        const text = countdownText(points.at(-1).time, prefs.interval, Date.now()/1000, korean), y = price.priceToCoordinate(points.at(-1).close);
        if (text && y !== null) {
          const timer = node('span', text, 'countdown');
          timer.style.left = width+'px'; timer.style.top = (y+11)+'px'; labels.append(timer);
        }
      }
      if (!prefs.extremes || !bars.length) return;
      const markers = allMarks().filter(q => !q.button.hidden).map(q => q.button.getBoundingClientRect());
      const origin = labels.getBoundingClientRect();
      const blocked = markers.map(r => ({left:r.left-origin.left, right:r.right-origin.left, top:r.top-origin.top, bottom:r.bottom-origin.top}));
      for (const key of ['high','low']) {
        const high = key==='high';
        const bar=bars.reduce((a,b)=>(high?b[key]>a[key]:b[key]<a[key])?b:a);
        const tag=node('span',extremeText(bar[key],points.at(-1).close,bar.time,prefs.interval,korean),'extreme '+key);
        labels.append(tag);
        const x=chart.timeScale().timeToCoordinate(bar.time), y=price.priceToCoordinate(bar[key]);
        const box=()=>({top:Math.min(main-24,Math.max(row,y+(high?-26:8))), width:tag.offsetWidth, height:tag.offsetHeight});
        const inside=left=>Math.max(0,Math.min(width-tag.offsetWidth,left));
        let spot=extremeSpot(box(),[inside(x-tag.offsetWidth/2)],blocked);
        if (!spot) {
          tag.textContent=formatCash(bar[key],points.at(-1).close);
          spot=extremeSpot(box(),[x-tag.offsetWidth/2,x-2,x-tag.offsetWidth+7].map(inside),blocked);
        }
        if (!spot) { tag.remove(); continue; }
        tag.style.left=spot.left+'px'; tag.style.setProperty('--tip',Math.max(2,x-spot.left)+'px');
        tag.style.top=spot.top+'px';
      }
    }
    function header(i) {
      const p=points[i]; if (!p) return;
      const prev=points[i-1], change=prev?signed((p.close/prev.close-1)*100):'-';
      $('bar-readout').textContent=dateLabel(p.time,prefs.interval)+'  시가 '+formatCash(p.open,points.at(-1).close)+'  고가 '+formatCash(p.high,points.at(-1).close)+'  저가 '+formatCash(p.low,points.at(-1).close)+'  종가 '+formatCash(p.close,points.at(-1).close)+'  등락 '+change+'  거래량 '+p.volume.toLocaleString('ko-KR');
    }
    // Fills the area between two series that share the chart's bar positions.
    function fill(first, second, above, below = above) {
      const draw = target => target.useBitmapCoordinateSpace(({context, horizontalPixelRatio:h, verticalPixelRatio:v}) => {
        const a = bands[first], b = bands[second], range = chart.timeScale().getVisibleLogicalRange();
        if (!a || !b || !range) return;
        const at = i => ({x:chart.timeScale().logicalToCoordinate(i)*h, a:price.priceToCoordinate(a[i])*v, b:price.priceToCoordinate(b[i])*v});
        for (let i = Math.max(0, Math.floor(range.from)-1); i <= Math.min(a.length-2, Math.ceil(range.to)); i++) {
          if ([a[i],b[i],a[i+1],b[i+1]].some(value => value == null)) continue;
          const left = at(i), right = at(i+1), before = a[i]-b[i], after = a[i+1]-b[i+1];
          const shape = (points, sign) => {
            context.fillStyle = sign >= 0 ? above : below; context.beginPath();
            points.forEach(([x,y], n) => n ? context.lineTo(x,y) : context.moveTo(x,y));
            context.closePath(); context.fill();
          };
          if (before*after >= 0) shape([[left.x,left.a],[right.x,right.a],[right.x,right.b],[left.x,left.b]], before+after);
          else {
            const part = before/(before-after), x = left.x+(right.x-left.x)*part, y = left.a+(right.a-left.a)*part;
            shape([[left.x,left.a],[x,y],[left.x,left.b]], before); shape([[right.x,right.a],[x,y],[right.x,right.b]], after);
          }
        }
      });
      const view = {zOrder:() => 'bottom', renderer:() => ({draw})};
      price.attachPrimitive({paneViews:() => [view]});
    }
    function calculate() {
      const ctx = {prefs, more, korean, minute:minute(), anchor, up:rise(), down:fall(), histogramColor};
      return [...active('top'), ...active('bottom')].map(item => ({item, result:item.draw(points, prefs.params[item.key], ctx)}));
    }
    // The price pane keeps its size; every lower indicator makes the chart taller.
    function resize() {
      const count = active('bottom').length, narrow = innerWidth <= 620, main = narrow ? 320 : 352, small = narrow ? 80 : 96;
      host.style.height = (main+count*small)+'px';
      return {main, small};
    }
    function build() {
      if (chart) chart.remove();
      popup.hidden = true;
      for (const q of allMarks()) q.button.hidden = true;
      series={}; drawn=[]; bands={}; labels.replaceChildren();
      const size = resize();
      chart=L.createChart(host,{autoSize:true,layout:{background:{type:'solid',color:'#17171c'},textColor:'#8b8b94',attributionLogo:true,panes:{separatorColor:'#2f2f37',separatorHoverColor:'#393940'}},
        localization:{locale:'ko-KR',timeFormatter:time=>dateLabel(time,prefs.interval)},
        grid:{vertLines:{color:'#24242b'},horzLines:{color:'#24242b'}},timeScale:{timeVisible:minute(),secondsVisible:false},
        handleScroll:{vertTouchDrag:false,horzTouchDrag:true},crosshair:{mode:L.CrosshairMode.Normal}});
      const base={lineWidth:1,lastValueVisible:false,priceLineVisible:false};
      price=prefs.type==='line'?(series.close=chart.addSeries(L.LineSeries,{...base,color:rise()},0))
        :chart.addSeries(L.CandlestickSeries,{upColor:rise(),downColor:fall(),borderVisible:false,wickUpColor:rise(),wickDownColor:fall()},0);
      markers = prefs.fractal && L.createSeriesMarkers ? L.createSeriesMarkers(price, []) : null;
      // Series are created from the indicator's shape; draw() fills in the values.
      const ctx = {prefs, more:false, korean, minute:minute(), anchor, up:rise(), down:fall(), histogramColor};
      let pane = 0;
      for (const item of [...active('top'), ...active('bottom')]) {
        const index = item.place === 'top' ? 0 : ++pane;
        const result = item.draw([], prefs.params[item.key], ctx);
        // VWAP lines depend on the data, so reserve their series even while empty.
        if (item.key === 'vwap' || item.key === 'avwap') result.series = [{name:item.key, color:item.key === 'vwap' ? '#ffd54f' : '#ff8a65', width:item.key === 'avwap' ? 2 : 1}];
        const format = item.format === 'volume' ? {type:'custom',formatter:volumeLabel} : item.precision ? {type:'price',precision:4,minMove:.0001} : undefined;
        let host_series;
        for (const spec of result.series) {
          const options = {...base, color:spec.color, lineWidth:spec.width || 1, lastValueVisible:Boolean(spec.axis),
            ...(index === 0 ? {crosshairMarkerVisible:false} : {}), ...(spec.dots ? {lineVisible:false, pointMarkersVisible:true, pointMarkersRadius:1.5} : {}), ...(format ? {priceFormat:format} : {})};
          const created = chart.addSeries(spec.histogram ? L.HistogramSeries : L.LineSeries, options, index);
          series[item.key+'.'+spec.name] = created; host_series ||= created;
        }
        for (const level of result.levels || []) host_series?.createPriceLine({price:level,color:'#8b8b94',lineWidth:1,lineStyle:L.LineStyle.Dashed,axisLabelVisible:false});
        if (result.fill) fill(item.key+'.'+result.fill[0], item.key+'.'+result.fill[1], ...result.fill.slice(2));
      }
      chart.panes().forEach((p,i)=>p.setStretchFactor(i===0?size.main:size.small));
      chart.subscribeCrosshairMove(e=>{const i=e.time==null?-1:points.findIndex(p=>p.time===e.time);keyboard=i;header(i<0?points.length-1:i);});
      chart.subscribeClick?.(e=>{
        if(!picking||e.time==null)return;
        picking=false;anchor=milliseconds(e.time);
        try{localStorage.setItem('stock-anchor-'+symbol,String(anchor));}catch{}
        redraw();
      });
      chart.timeScale().subscribeVisibleLogicalRangeChange(range=>{
        overlay();
        if(range && range.from<15 && more && !painting && !busy && !delay) schedule(180,true);
      });
    }
    function draw(range=null) {
      if(!points.length)return;
      painting=true;
      try {
        const last=points.at(-1), color=last.close>=last.open?rise():fall();
        const digits=korean ? 0 : precision(last.close);
        const priceFormat=korean ? {type:'custom',minMove:1,formatter:formatCash} :
          {type:'price',precision:digits,minMove:10**-digits};
        for (const s of Object.values(series)) if (s.getPane().paneIndex() === 0) s.applyOptions({priceFormat});
        price.applyOptions({priceFormat,priceLineVisible:true,lastValueVisible:true,priceLineColor:color,priceLineStyle:L.LineStyle.Dotted,...(prefs.type==='line'?{color}:{})});
        if(prefs.type!=='line') price.setData(points); else price.setData(points.map(p=>({time:p.time,value:p.close})));
        drawn = calculate();
        const ahead = Math.max(0, ...drawn.map(entry => entry.result.ahead || 0));
        future = ahead ? futureTimes(last.time, prefs.interval, ahead) : [];
        const times = [...points.map(p => p.time), ...future];
        bands = {};
        for (const {item, result} of drawn) {
          for (const spec of result.series) {
            const key = item.key+'.'+spec.name; bands[key] = spec.values;
            series[key]?.setData(spec.values.map((value,i)=>{
              const bar={time:times[i]};
              if(value===null||value===undefined||!Number.isFinite(value))return bar;
              bar.value=value;
              if(spec.colors)bar.color=spec.colors[i];
              return bar;
            }));
          }
          if (result.markers) markers?.setMarkers(result.markers);
        }
        // Leave room above the candles for one title line per indicator and the high label.
        const titles=active('top').length;
        price.priceScale().applyOptions({mode:prefs.logScale?1:0,scaleMargins:{top:Math.min(.45,Math.max(.2,(titles*18+36)/(host.clientHeight*.5||350))),bottom:.1}});
        chart.timeScale().setVisibleLogicalRange(range||{from:Math.max(-.5,points.length-(innerWidth<=620?60:120)),to:points.length+1+future.length});
        header(keyboard>=0?keyboard:points.length-1);overlay();
      } finally {painting=false;}
    }
    function controls(){
      $('minute-label').textContent=prefs.minute+'분';
      $('minute-label').classList.toggle('selected',minute());
      document.querySelectorAll('[data-minute]').forEach(b=>b.setAttribute('aria-pressed',String(prefs.interval===b.dataset.minute)));
      document.querySelectorAll('[data-period]').forEach(b=>b.setAttribute('aria-pressed',String(prefs.interval===b.dataset.period)));
      $('chart-controls').hidden=!prefs.controlBar;
      panel?.sync();
      $('chart-type').textContent=prefs.type==='line'?'선':'캔들';
    }
    function schedule(ms,extend=false){
      clearTimeout(timer);
      if(!document.hidden)timer=setTimeout(()=>run(extend),ms);
    }
    async function request(interval,extend){
      const r=await fetch('/api/stocks/'+encodeURIComponent(symbol)+'/candles?interval='+interval+'&extend='+Number(extend)+(prefs.adjusted?'':'&adjusted=0'),{cache:'no-store'});
      if(!r.ok)throw Error();return r.json();
    }
    // Enough candles for a full screen of the longest average.
    const wanted = () => Math.max(prefs.interval === '1d' && prefs.filings && reports.length ? 540 : 300, ...INDICATORS.filter(item => prefs[item.key]).flatMap(item => item.lines
      ? prefs[item.lines].filter(line => line.on).map(line => line.period+120)
      : Object.values(prefs.params[item.key]).map(value => value+120)));
    async function run(extend=false){
      if(busy||document.hidden)return;
      busy=true;const gen=generation,interval=prefs.interval;
      let next=minute()?5000:15000, extendNext=false;
      try{
        if(extend)status.textContent='과거 데이터를 불러오는 중';
        const data=await request(interval,extend);
        if(gen!==generation)return;
        let range=points.length?chart.timeScale().getVisibleLogicalRange():null;
        if(range){
          const offset=data.points.findIndex(p=>p.time===points[0].time);
          const shift=range.to>=points.length-1?data.points.length-points.length:Math.max(0,offset);
          range={from:range.from+shift,to:range.to+shift};
          if(keyboard>=0)keyboard+=Math.max(0,offset);
        }
        points=data.points;more=data.more;draw(range);delay=0;
        function showPrice(value, session) {
          $('stock-price').textContent = formatCash(value);
          $('stock-price').dataset.price = value;
          const prev = prefs.interval === '1d' && points.findLast(p => p.time < session)?.close;
          const change = $('stock-change');
          const percent = prev > 0 ? Number(((value/prev-1)*100).toFixed(1)) : null;
          change.textContent = percent == null ? '' : signed(percent);
          change.className = percent < 0 ? 'down' : percent > 0 ? 'up' : '';
        }
        showPrice(points.at(-1).close, points.at(-1).time);
        $('stock-price-time').textContent=minute()?dateLabel(Date.parse(data.last_stamp)/1000+32400)+' 분봉 종료 시각 (한국 시간)':(data.session || data.last_stamp.slice(0,10))+' 거래일 일봉 기준';
        if(korean) {
          try {
            const quoteResponse = await fetch('/api/quotes?symbols=' + encodeURIComponent(symbol));
            const quote = (await quoteResponse.json()).quotes?.[symbol];
            if(gen!==generation)return;
            if (quoteResponse.ok && quote?.currency === 'KRW' && Number.isFinite(quote.price)) {
              showPrice(quote.price, new Date(quote.time).toLocaleDateString('sv-SE', {timeZone:'Asia/Seoul'}));
              $('stock-price-time').textContent = dateLabel(Date.parse(quote.time)/1000+32400) + ' 시세 (한국 시간)';
            }
          } catch {
            if(gen!==generation)return;
          }
        }
        let daily=prefs.adjusted?data.daily_range:null;
        if(!daily && rangeNeeded){
          daily=(await (await fetch('/api/stocks/'+encodeURIComponent(symbol)+'/candles?interval=1d&extend=0',{cache:'no-store'})).json()).daily_range;
          if(gen!==generation)return;
        }
        if(daily){$('fact-range').textContent=daily.map(value=>formatCash(value,points.at(-1).close)).join(' ~ ');rangeNeeded=false;}
        status.textContent='';
        if(more && (points.length<wanted()||interval==='1y'||chart.timeScale().getVisibleLogicalRange()?.from<15)){next=200;extendNext=true;}
      }catch{
        if(gen===generation){
          if(!points.length)$('stock-price-time').textContent='현재가를 가져오지 못했습니다';
          status.textContent='가격 데이터를 가져오지 못했습니다. 잠시 후 다시 시도합니다.';delay=Math.min(60000,(delay||next)*2);next=delay;}
      }finally{
        busy=false;
        if(gen!==generation)schedule(0);else schedule(next,extendNext);
      }
    }
    function reload(){
      generation++;points=[];more=false;keyboard=-1;delay=0;controls();build();status.textContent='가격 데이터를 불러오는 중';schedule(0);
    }
    function select(interval){
      if(interval===prefs.interval)return;
      prefs.interval=interval;if(minute())prefs.minute=interval;
      save();reload();
    }
    document.querySelectorAll('[data-minute]').forEach(b=>b.onclick=()=>{
      $('minute-menu').open=false;select(b.dataset.minute);$('minute-label').focus();
    });
    document.querySelectorAll('[data-period]').forEach(b=>b.onclick=()=>select(b.dataset.period));
    function redraw(){
      const range=chart.timeScale().getVisibleLogicalRange(), before=future.length;
      save();controls();build();draw(range);
      // Open or close the space for the leading spans when the newest candle is on screen.
      if(range&&future.length!==before&&range.to>=points.length-1)chart.timeScale().setVisibleLogicalRange({from:range.from,to:points.length+1+future.length});
      if(more&&points.length<wanted()&&!busy&&!delay)schedule(0,true);
    }
    $('chart-type').onclick=()=>{prefs.type=prefs.type==='line'?'candle':'line';redraw();};
    panel=window.mountChartSettings?.({prefs,
      change:key=>{if(key==='adjusted'){save();reload();}else redraw();},
      reset:()=>{const adjusted=prefs.adjusted;Object.assign(prefs,defaults());if(adjusted===prefs.adjusted)redraw();else{save();reload();}},
      pickAnchor:()=>{picking=true;panel.close();overlay();}});
    const move=(shift,zoom=1)=>{
      const range=chart.timeScale().getVisibleLogicalRange();if(!range)return;
      const span=(range.to-range.from)*zoom, to=range.to+shift*(range.to-range.from);
      chart.timeScale().setVisibleLogicalRange({from:to-Math.max(10,span),to});
    };
    for(const [id,action] of Object.entries({'move-left':()=>move(-.3),'move-right':()=>move(.3),'zoom-in':()=>move(0,.7),'zoom-out':()=>move(0,1.4),
      'move-latest':()=>{const range=chart.timeScale().getVisibleLogicalRange(),to=points.length+1+future.length;
        if(range)chart.timeScale().setVisibleLogicalRange({from:to-(range.to-range.from),to});}}))$(id).onclick=action;
    // Tick the countdown without redrawing the chart.
    if(typeof setInterval==='function')setInterval(()=>{if(prefs.countdown&&minute()&&!document.hidden)overlay();},1000);
    const menu=$('minute-menu');
    document.addEventListener('click',e=>{if(!menu.contains(e.target))menu.open=false;});
    document.addEventListener('keydown',e=>{if(e.key==='Escape'&&menu.open){menu.open=false;menu.querySelector('summary').focus();}});
    const fullscreen=$('fullscreen-chart');
    fullscreen.hidden=document.fullscreenEnabled!==true;
    document.addEventListener('fullscreenchange',()=>{
      fullscreen.textContent=document.fullscreenElement===$('market-chart')?'전체 화면 닫기':'전체 화면';
    });
    fullscreen.onclick=async()=>{
      try {
        if(document.fullscreenElement)await document.exitFullscreen();
        else await $('market-chart').requestFullscreen();
      } catch { status.textContent='전체 화면을 전환하지 못했습니다.'; }
    };
    host.onkeydown=e=>{
      if(e.key==='Escape'&&picking){picking=false;overlay();return;}
      if(!points.length||!['ArrowLeft','ArrowRight'].includes(e.key))return;
      e.preventDefault(); keyboard=Math.min(points.length-1,Math.max(0,(keyboard<0?points.length-1:keyboard)+(e.key==='ArrowRight'?1:-1)));
      const range=chart.timeScale().getVisibleLogicalRange(),shift=keyboard<range.from?keyboard-range.from:keyboard>range.to?keyboard-range.to:0;
      if(shift)chart.timeScale().setVisibleLogicalRange({from:range.from+shift,to:range.to+shift});
      const p=points[keyboard];chart.setCrosshairPosition(p.close,p.time,price);header(keyboard);
    };
    document.addEventListener('visibilitychange',()=>{clearTimeout(timer);if(!document.hidden)schedule(0);});
    new ResizeObserver(overlay).observe(host);
    controls();build();run();
  };
})();
