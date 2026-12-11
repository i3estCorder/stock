(() => {
  const up = '#f04452', down = '#3182f6';
  const cloud = {turn:'#2f9bf4', standard:'#d9534f', lagging:'#1b9c67', leading1:'#f58a8f', leading2:'#7fb2f9'};
  const defaults = () => ({ma:true, ichimoku:false, bollinger:false, supertrend:false, volume:true, rsi:true, macd:true,
    lines:[[5,'#1b9c67'],[20,'#d22f3d'],[60,'#f58a1f'],[120,'#8e3bb5']].map(([period,color]) => ({on:true,period,color}))});
  // Stored settings may come from an older version or be damaged; keep only what is usable.
  function settings(stored) {
    const result = {interval:'1d', minute:'5', type:'candle', ...defaults()};
    if (!stored || typeof stored !== 'object') return result;
    if (['1','3','5','10','15','30','60','1d','1w','1M','1y'].includes(stored.interval)) result.interval = stored.interval;
    if (['1','3','5','10','15','30','60'].includes(stored.minute)) result.minute = stored.minute;
    if (stored.type === 'line') result.type = 'line';
    for (const name of Object.keys(result)) if (typeof result[name] === 'boolean' && typeof stored[name] === 'boolean') result[name] = stored[name];
    if (Array.isArray(stored.lines)) result.lines = result.lines.map((line, i) => {
      const saved = stored.lines[i] || {};
      return {on: typeof saved.on === 'boolean' ? saved.on : line.on, period: validPeriod(saved.period) ? saved.period : line.period,
        color: /^#[0-9a-f]{6}$/i.test(saved.color) ? saved.color : line.color};
    });
    return result;
  }
  const validPeriod = value => Number.isInteger(value) && value >= 1 && value <= 500;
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
    if (value < 10000) return String(Math.round(value));
    const man = (value/10000).toFixed(1);
    return Number(man) >= 10000 ? (value/100000000).toFixed(1)+'억' : man+'만';
  }
  const precision = close => close < 1 ? 4 : 2;
  const cash = (value, close=value) => '$'+value.toFixed(precision(close));
  const signed = v => (v > 0 ? '+' : '') + v.toFixed(1)+'%';
  const extremeText = (v, close, time, interval) => cash(v,close)+' ('+signed((close/v-1)*100)+', '+dateLabel(time,interval)+')';
  if (typeof module !== 'undefined') { module.exports = {histogramColor, extremeText, volumeLabel, dateLabel, cash, settings, futureTimes}; return; }
  window.openStockChart = symbol => {
    const L = LightweightCharts, $ = id => document.getElementById(id);
    const host = $('market-plot'), labels = $('plot-labels'), status = $('chart-message');
    const I = window.ChartIndicators;
    let prefs = settings(null), bands = {}, future = [];
    try { prefs = settings(JSON.parse(localStorage.getItem('stock-chart-51'))); } catch {}
    const save = () => { try { localStorage.setItem('stock-chart-51',JSON.stringify(prefs)); } catch {} };
    const minute = () => /^\d+$/.test(prefs.interval);
    let points = [], series = {}, price, chart, more = false, busy = false, generation = 0, timer, delay = 0;
    let painting = false, keyboard = -1, rangeNeeded = true, overlayFrame;
    const node = (tag, text, cls) => { const el = document.createElement(tag); el.textContent = text; if (cls) el.className = cls; return el; };
    function overlay() {
      cancelAnimationFrame(overlayFrame);
      overlayFrame = requestAnimationFrame(() => {
        labels.replaceChildren();
        if (!points.length || !chart) return;
        const panes = chart.panes(), width = chart.timeScale().width();
        const caption = (text, top, parts = []) => {
          const title = node('span', text, 'pane-caption');
          for (const [name, color] of parts) { const part = node('b', ' '+name); part.style.color = color; title.append(part); }
          title.style.top = top+'px'; labels.append(title);
        };
        let row = 4;
        for (const [name, text, parts] of [
          ['ma', '이동평균선', prefs.lines.filter(line => line.on).sort((a, b) => b.period-a.period).map(line => [line.period, line.color])],
          ['ichimoku', '일목균형표', [['전환',cloud.turn],['기준',cloud.standard],['후행',cloud.lagging],['선행1',cloud.leading1],['선행2',cloud.leading2]]],
          ['bollinger', '볼린저 밴드 (20, 2)', []], ['supertrend', '슈퍼트렌드 (10, 3)', []]]) {
          if (prefs[name]) { caption(text, row, parts); row += 18; }
        }
        let top = panes[0].getHeight()+1;
        ['volume','rsi','macd'].filter(k => prefs[k]).forEach((k,i) => {
          caption({volume:'거래량 (20)',rsi:'RSI (14, 14)',macd:'MACD (12, 26, 9)'}[k], top+4);
          top += panes[i+1].getHeight()+1;
        });
        const range = chart.timeScale().getVisibleLogicalRange();
        if (!range) return;
        const bars = points.slice(Math.max(0,Math.ceil(range.from)),Math.min(points.length,Math.floor(range.to)+1));
        if (!bars.length) return;
        for (const key of ['high','low']) {
          const high = key==='high';
          const bar=bars.reduce((a,b)=>(high?b[key]>a[key]:b[key]<a[key])?b:a);
          const tag=node('span',extremeText(bar[key],points.at(-1).close,bar.time,prefs.interval),'extreme '+key);
          labels.append(tag);
          const x=chart.timeScale().timeToCoordinate(bar.time), y=price.priceToCoordinate(bar[key]);
          const left=Math.max(0,Math.min(width-tag.offsetWidth,x-tag.offsetWidth/2));
          tag.style.left=left+'px'; tag.style.setProperty('--tip',Math.max(2,x-left)+'px');
          tag.style.top=Math.max(row,Math.min(panes[0].getHeight()-24,y+(high?-26:8)))+'px';
        }
      });
    }
    function header(i) {
      const p=points[i]; if (!p) return;
      const prev=points[i-1], change=prev?signed((p.close/prev.close-1)*100):'-';
      $('bar-readout').textContent=dateLabel(p.time,prefs.interval)+'  시가 '+cash(p.open,points.at(-1).close)+'  고가 '+cash(p.high,points.at(-1).close)+'  저가 '+cash(p.low,points.at(-1).close)+'  종가 '+cash(p.close,points.at(-1).close)+'  등락 '+change+'  거래량 '+p.volume.toLocaleString('ko-KR');
    }
    // Fills the area between two series that share the chart's bar positions.
    function fill(first, second, color) {
      const draw = target => target.useBitmapCoordinateSpace(({context, horizontalPixelRatio:h, verticalPixelRatio:v}) => {
        const a = bands[first], b = bands[second], range = chart.timeScale().getVisibleLogicalRange();
        if (!a || !b || !range) return;
        const at = i => ({x:chart.timeScale().logicalToCoordinate(i)*h, a:price.priceToCoordinate(a[i])*v, b:price.priceToCoordinate(b[i])*v});
        for (let i = Math.max(0, Math.floor(range.from)-1); i <= Math.min(a.length-2, Math.ceil(range.to)); i++) {
          if ([a[i],b[i],a[i+1],b[i+1]].some(value => value == null)) continue;
          const left = at(i), right = at(i+1), before = a[i]-b[i], after = a[i+1]-b[i+1];
          const shape = (points, sign) => {
            context.fillStyle = color(sign); context.beginPath();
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
    // All indicator values for the loaded candles, keyed like the series in build().
    function calculate() {
      const closes = points.map(p => p.close), volumes = points.map(p => p.volume), result = {close:closes};
      prefs.lines.forEach((line, i) => { if (prefs.ma && line.on) result['ma'+i] = I.sma(closes, line.period); });
      if (prefs.ichimoku) Object.assign(result, I.ichimoku(points, 9, 26, 52));
      if (prefs.bollinger) Object.assign(result, I.bollinger(closes, 20, 2));
      if (prefs.supertrend) { const trend = I.supertrend(points, 10, 3); result.trend = trend.line; result.direction = trend.direction; }
      if (prefs.volume) { result.volume = volumes; result.volume_ma = I.sma(volumes, 20); }
      if (prefs.rsi) { result.rsi = I.rsi(closes, 14); result.rsi_signal = I.sma(result.rsi, 14); }
      if (prefs.macd) Object.assign(result, I.macd(closes, 12, 26, 9));
      return result;
    }
    function build() {
      if (chart) chart.remove();
      series={}; labels.replaceChildren();
      chart=L.createChart(host,{autoSize:true,layout:{background:{type:'solid',color:'#17171c'},textColor:'#8b8b94',attributionLogo:true,panes:{separatorColor:'#2f2f37',separatorHoverColor:'#393940'}},
        localization:{locale:'ko-KR',timeFormatter:time=>dateLabel(time,prefs.interval)},
        grid:{vertLines:{color:'#24242b'},horzLines:{color:'#24242b'}},timeScale:{timeVisible:minute(),secondsVisible:false},
        handleScroll:{vertTouchDrag:false,horzTouchDrag:true},crosshair:{mode:L.CrosshairMode.Normal}});
      const line=(k,color,pane,opts={}) => series[k]=chart.addSeries(L.LineSeries,{color,lineWidth:1,lastValueVisible:false,priceLineVisible:false,...opts},pane);
      price=prefs.type==='line'?line('close',up,0):chart.addSeries(L.CandlestickSeries,{upColor:up,downColor:down,borderVisible:false,wickUpColor:up,wickDownColor:down},0);
      if (prefs.ichimoku) {
        for (const [name, color] of Object.entries(cloud)) line(name, color, 0, {crosshairMarkerVisible:false});
        fill('leading1', 'leading2', sign => sign >= 0 ? '#f0445226' : '#3182f626');
      }
      if (prefs.bollinger) {
        for (const name of ['upper','lower']) line(name, '#26a69a', 0, {crosshairMarkerVisible:false});
        line('middle', '#8b8b94', 0, {crosshairMarkerVisible:false}); fill('upper', 'lower', () => '#26a69a14');
      }
      if (prefs.ma) prefs.lines.forEach((item, i) => { if (item.on) line('ma'+i, item.color, 0); });
      if (prefs.supertrend) line('trend', up, 0, {lineWidth:2, crosshairMarkerVisible:false});
      let pane=0;
      if(prefs.volume){
        series.volume=chart.addSeries(L.HistogramSeries,{priceLineVisible:false,priceFormat:{type:'custom',formatter:volumeLabel}},++pane);
        line('volume_ma','#1b9c67',pane,{priceFormat:{type:'custom',formatter:volumeLabel}});
      }
      if(prefs.rsi){
        line('rsi','#a540d9',++pane,{lastValueVisible:true});
        line('rsi_signal',down,pane);
        for(const level of [30,70]) series.rsi.createPriceLine({price:level,color:'#8b8b94',lineWidth:1,lineStyle:L.LineStyle.Dashed,axisLabelVisible:false});
      }
      if(prefs.macd){
        const format={type:'price',precision:4,minMove:.0001};
        series.histogram=chart.addSeries(L.HistogramSeries,{priceFormat:format,priceLineVisible:false},++pane);
        line('macd','#2f9bf4',pane,{priceFormat:format}); line('signal','#f5801f',pane,{priceFormat:format});
      }
      chart.panes().forEach((p,i)=>p.setStretchFactor(i===0?55:15));
      chart.subscribeCrosshairMove(e=>{const i=e.time==null?-1:points.findIndex(p=>p.time===e.time);keyboard=i;header(i<0?points.length-1:i);});
      chart.timeScale().subscribeVisibleLogicalRangeChange(range=>{
        overlay();
        if(range && range.from<15 && more && !painting && !busy && !delay) schedule(180,true);
      });
    }
    function draw(range=null) {
      if(!points.length)return;
      painting=true;
      try {
        const last=points.at(-1), color=last.close>=last.open?up:down;
        const digits=precision(last.close);
        const priceFormat={type:'price',precision:digits,minMove:10**-digits};
        for (const [name, s] of Object.entries(series)) if (s.getPane().paneIndex() === 0) s.applyOptions({priceFormat});
        price.applyOptions({priceFormat,priceLineVisible:true,lastValueVisible:true,priceLineColor:color,priceLineStyle:L.LineStyle.Dotted,...(prefs.type==='line'?{color}:{})});
        if(prefs.type!=='line') price.setData(points);
        bands = calculate();
        future = prefs.ichimoku ? futureTimes(last.time, prefs.interval, 25) : [];
        const times = [...points.map(p => p.time), ...future];
        for(const [key,s] of Object.entries(series)){
          const values = bands[key];
          s.setData(values.map((value,i)=>{
            const bar={time:times[i]};
            if(value==null)return bar;
            bar.value=value;
            if(key==='volume')bar.color=points[i].close>=points[i].open?up:down;
            if(key==='histogram')bar.color=histogramColor(value,values[i-1]??0);
            // A bar's color covers the piece of line up to the next bar; hide the jump when the trend flips.
            if(key==='trend')bar.color=i+1<points.length&&bands.direction[i]!==bands.direction[i+1]?'transparent':bands.direction[i]>0?up:down;
            return bar;
          }));
        }
        // Leave room above the candles for one title line per indicator and the high label.
        const titles=['ma','ichimoku','bollinger','supertrend'].filter(name=>prefs[name]).length;
        price.priceScale().applyOptions({scaleMargins:{top:Math.max(.2,(titles*18+36)/(host.clientHeight*.5)),bottom:.1}});
        chart.timeScale().setVisibleLogicalRange(range||{from:Math.max(-.5,points.length-(innerWidth<=620?60:120)),to:points.length+1+future.length});
        header(keyboard>=0?keyboard:points.length-1);overlay();
      } finally {painting=false;}
    }
    function controls(){
      $('minute-label').textContent=prefs.minute+'분';
      $('minute-label').classList.toggle('selected',minute());
      document.querySelectorAll('[data-minute]').forEach(b=>b.setAttribute('aria-pressed',String(prefs.interval===b.dataset.minute)));
      document.querySelectorAll('[data-period]').forEach(b=>b.setAttribute('aria-pressed',String(prefs.interval===b.dataset.period)));
      document.querySelectorAll('[data-indicator]').forEach(b=>b.checked=prefs[b.dataset.indicator]);
      document.querySelectorAll('[data-average]').forEach(row=>{
        const line=prefs.lines[row.dataset.average], input=name=>row.querySelector('[data-field='+name+']');
        input('on').checked=line.on;input('period').value=line.period;input('color').value=line.color;
      });
      $('chart-type').textContent=prefs.type==='line'?'선':'캔들';
    }
    function schedule(ms,extend=false){
      clearTimeout(timer);
      if(!document.hidden)timer=setTimeout(()=>run(extend),ms);
    }
    async function request(interval,extend){
      const r=await fetch('/api/stocks/'+encodeURIComponent(symbol)+'/candles?interval='+interval+'&extend='+Number(extend),{cache:'no-store'});
      if(!r.ok)throw Error();return r.json();
    }
    // Enough candles for a full screen of the longest average.
    const wanted = () => Math.max(300, ...(prefs.ma ? prefs.lines.filter(line => line.on).map(line => line.period+120) : []));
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
        $('stock-price').textContent=cash(points.at(-1).close);
        $('stock-price-time').textContent=minute()?dateLabel(Date.parse(data.last_stamp)/1000+32400)+' 분봉 종료 시각 (한국 시간)':data.last_stamp.slice(0,10)+' 거래일 일봉 기준';
        let daily=data.daily_range;
        if(!daily && rangeNeeded){
          daily=(await request('1d',false)).daily_range;
          if(gen!==generation)return;
        }
        if(daily){$('fact-range').textContent=daily.map(value=>cash(value,points.at(-1).close)).join(' ~ ');rangeNeeded=false;}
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
    function select(interval){
      if(interval===prefs.interval)return;
      generation++;prefs.interval=interval;if(minute())prefs.minute=interval;
      save();points=[];more=false;keyboard=-1;delay=0;controls();build();status.textContent='가격 데이터를 불러오는 중';schedule(0);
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
    document.querySelectorAll('[data-indicator]').forEach(b=>b.onchange=()=>{prefs[b.dataset.indicator]=b.checked;redraw();});
    document.querySelectorAll('[data-average]').forEach(row=>{
      const line=()=>prefs.lines[row.dataset.average];
      row.querySelectorAll('[data-field]').forEach(input=>input.onchange=()=>{
        const name=input.dataset.field, value=name==='on'?input.checked:name==='period'?Number(input.value):input.value;
        if(name==='period'&&!validPeriod(value)){$('average-error').textContent='기간은 1부터 500까지 정수로 입력해 주세요.';input.value=line().period;return;}
        $('average-error').textContent='';line()[name]=value;redraw();
      });
    });
    const dialog=$('chart-settings'), tabs=[...document.querySelectorAll('[data-settings-tab]')];
    function tab(name){
      tabs.forEach(b=>{const on=b.dataset.settingsTab===name;b.setAttribute('aria-selected',String(on));b.tabIndex=on?0:-1;$('settings-'+b.dataset.settingsTab).hidden=!on;});
    }
    tabs.forEach((b,i)=>{
      b.onclick=()=>tab(b.dataset.settingsTab);
      b.onkeydown=e=>{if(!['ArrowLeft','ArrowRight'].includes(e.key))return;const next=tabs[(i+(e.key==='ArrowRight'?1:tabs.length-1))%tabs.length];tab(next.dataset.settingsTab);next.focus();};
    });
    $('open-settings').onclick=()=>dialog.showModal();
    $('close-settings').onclick=()=>dialog.close();
    dialog.onclick=e=>{if(e.target===dialog)dialog.close();};
    $('reset-settings').onclick=()=>{Object.assign(prefs,defaults());$('average-error').textContent='';redraw();};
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
