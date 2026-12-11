(() => {
  const up = '#f04452', down = '#3182f6', averages = {5:'#1b9c67',20:'#d22f3d',60:'#f58a1f',120:'#8e3bb5'};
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
  if (typeof module !== 'undefined') { module.exports = {histogramColor, extremeText, volumeLabel, dateLabel, cash}; return; }
  window.openStockChart = symbol => {
    const L = LightweightCharts, $ = id => document.getElementById(id);
    const host = $('market-plot'), labels = $('plot-labels'), status = $('chart-message');
    let prefs = {interval:'1d', minute:'5', type:'candle', ma:true, volume:true, rsi:true, macd:true};
    try { Object.assign(prefs,JSON.parse(localStorage.getItem('stock-chart-51'))); } catch {}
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
        let top = 0;
        const titles = ['price', ...['volume','rsi','macd'].filter(k => prefs[k])];
        titles.forEach((k,i) => {
          const title = node('span', {price:prefs.ma?'이동평균선 ':'',volume:'거래량 (20)',rsi:'RSI (14, 14)',macd:'MACD (12, 26, 9)'}[k],'pane-caption');
          if (k === 'price' && prefs.ma) for (const n of [120,60,20,5]) {
            const v = node('b',n+' '); v.style.color=averages[n]; title.append(v);
          }
          title.style.top=(top+4)+'px'; labels.append(title); top += panes[i].getHeight()+1;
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
          tag.style.top=Math.max(24,Math.min(panes[0].getHeight()-24,y+(high?-26:8)))+'px';
        }
      });
    }
    function header(i) {
      const p=points[i]; if (!p) return;
      const prev=points[i-1], change=prev?signed((p.close/prev.close-1)*100):'-';
      $('bar-readout').textContent=dateLabel(p.time,prefs.interval)+'  시가 '+cash(p.open,points.at(-1).close)+'  고가 '+cash(p.high,points.at(-1).close)+'  저가 '+cash(p.low,points.at(-1).close)+'  종가 '+cash(p.close,points.at(-1).close)+'  등락 '+change+'  거래량 '+p.volume.toLocaleString('ko-KR');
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
      if (prefs.ma) for(const [n,color] of Object.entries(averages)) line('ma'+n,color,0);
      let pane=0;
      if(prefs.volume){
        series.volume=chart.addSeries(L.HistogramSeries,{priceLineVisible:false,priceFormat:{type:'custom',formatter:volumeLabel}},++pane);
        line('volume_ma20',averages[5],pane,{priceFormat:{type:'custom',formatter:volumeLabel}});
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
        for (const n of Object.keys(averages)) series['ma'+n]?.applyOptions({priceFormat});
        price.applyOptions({priceFormat,priceLineVisible:true,lastValueVisible:true,priceLineColor:color,priceLineStyle:L.LineStyle.Dotted,...(prefs.type==='line'?{color}:{})});
        if(prefs.type!=='line') price.setData(points);
        for(const [key,s] of Object.entries(series)){
          s.setData(points.map((p,i)=>{
            if(p[key]==null)return {time:p.time};
            const bar={time:p.time,value:p[key]};
            if(key==='volume')bar.color=p.close>=p.open?up:down;
            if(key==='histogram')bar.color=histogramColor(p[key],points[i-1]?.histogram??0);
            return bar;
          }));
        }
        chart.timeScale().setVisibleLogicalRange(range||{from:Math.max(-.5,points.length-(innerWidth<=620?60:120)),to:points.length+1});
        header(keyboard>=0?keyboard:points.length-1);overlay();
      } finally {painting=false;}
    }
    function controls(){
      $('minute-label').textContent=prefs.minute+'분';
      $('minute-label').classList.toggle('selected',minute());
      document.querySelectorAll('[data-minute]').forEach(b=>b.setAttribute('aria-pressed',String(prefs.interval===b.dataset.minute)));
      document.querySelectorAll('[data-period]').forEach(b=>b.setAttribute('aria-pressed',String(prefs.interval===b.dataset.period)));
      document.querySelectorAll('[data-indicator]').forEach(b=>b.checked=prefs[b.dataset.indicator]);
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
        if(more && (points.length<300||interval==='1y'||chart.timeScale().getVisibleLogicalRange()?.from<15)){next=200;extendNext=true;}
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
    function redraw(){const range=chart.timeScale().getVisibleLogicalRange();save();controls();build();draw(range);}
    $('chart-type').onclick=()=>{prefs.type=prefs.type==='line'?'candle':'line';redraw();};
    document.querySelectorAll('[data-indicator]').forEach(b=>b.onchange=()=>{prefs[b.dataset.indicator]=b.checked;redraw();});
    for(const menu of [$('indicators-menu'),$('minute-menu')]) {
    document.addEventListener('click',e=>{if(!menu.contains(e.target))menu.open=false;});
    document.addEventListener('keydown',e=>{if(e.key==='Escape'&&menu.open){menu.open=false;menu.querySelector('summary').focus();}});
    }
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
