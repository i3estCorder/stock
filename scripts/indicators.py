"""RSI (Wilder) and MACD (SMA-seeded EMA); no future-price lookahead."""
import math
import statistics


TECHNICAL_FIELDS = ('rsi', 'sma20_gap', 'sma50_gap', 'sma200_gap', 'high52_gap', 'low52_gap',
                    'return_1w', 'return_1m', 'return_3m', 'return_6m', 'return_1y',
                    'volatility', 'average_volume', 'relative_volume')


def technical_values(candles):
    """Independent metrics from completed daily candles, oldest first; missing inputs stay missing."""
    result = dict.fromkeys(TECHNICAL_FIELDS)
    stamp = candles[-1].get('timestamp') if candles else None
    result['technical_date'] = stamp[:10] if isinstance(stamp, str) else None
    def series(name, positive=False):
        values = []
        for candle in candles:
            try:
                value = float(candle[name])
                if not math.isfinite(value) or (value <= 0 if positive else value < 0):
                    value = None
            except (KeyError, TypeError, ValueError, OverflowError):
                value = None
            values.append(value)
        return values
    closes, highs, lows, volumes = (series('closePrice', True), series('highPrice', True),
                                  series('lowPrice', True), series('volume'))
    def tail(values, count):
        return len(values) >= count and all(value is not None for value in values[-count:])
    close = closes[-1] if closes else None
    if close is not None:
        for period in (20, 50, 200):
            if tail(closes, period):
                result[f'sma{period}_gap'] = close/statistics.mean(closes[-period:])-1
        for name, values, function in (('high52_gap', highs, max), ('low52_gap', lows, min)):
            if tail(values, 252):
                result[name] = close/function(values[-252:])-1
        for name, period in (('1w', 5), ('1m', 21), ('3m', 63), ('6m', 126), ('1y', 252)):
            if len(closes) > period and closes[-period-1] is not None:
                result['return_'+name] = close/closes[-period-1]-1
    # RSI restarts after a missing close rather than treating the gap as a zero return.
    valid = []
    for value in closes:
        if value is None:
            valid = []
        else:
            valid.append(value)
    if valid:
        result['rsi'] = rsi(valid)[-1]
    if tail(closes, 21):
        logs = [math.log(b)-math.log(a) for a, b in zip(closes[-21:-1], closes[-20:])]
        result['volatility'] = statistics.stdev(logs)*math.sqrt(252)
    if tail(volumes, 20):
        result['average_volume'] = statistics.mean(volumes[-20:])
    if tail(volumes, 21):
        mean = statistics.mean(volumes[-21:-1])
        result['relative_volume'] = volumes[-1]/mean if mean > 0 else None
    return {name: value if not isinstance(value, (int, float)) or math.isfinite(value) else None
            for name, value in result.items()}


def ema(values, period):
    result=[None]*len(values)
    seed=[];previous=None
    alpha=2/(period+1)
    for i,value in enumerate(values):
        if value is None:continue
        if previous is None:
            seed.append(value)
            if len(seed)<period:continue
            previous=math.fsum(seed[-period:])/period
        else:previous=alpha*value+(1-alpha)*previous
        result[i]=previous
    return result


def rsi(values, period=14):
    result=[None]*len(values)
    if len(values)<=period:return result
    gains=[max(0,values[i]-values[i-1]) for i in range(1,period+1)]
    losses=[max(0,values[i-1]-values[i]) for i in range(1,period+1)]
    gain,loss=math.fsum(gains)/period,math.fsum(losses)/period
    def value():
        if loss==0:return 50.0 if gain==0 else 100.0
        return 100-100/(1+gain/loss)
    result[period]=value()
    for i in range(period+1,len(values)):
        change=values[i]-values[i-1]
        gain=(gain*(period-1)+max(0,change))/period
        loss=(loss*(period-1)+max(0,-change))/period
        result[i]=value()
    return result


def chart_indicators(points):
    closes = [p['close'] for p in points]
    volumes = [p['volume'] for p in points]
    strength = rsi(closes)
    fast, slow = ema(closes,12), ema(closes,26)
    macd = [a-b if b is not None else None for a,b in zip(fast,slow)]
    signal = ema(macd,9)
    for i,p in enumerate(points):
        for name, values, period in [(f'ma{n}',closes,n) for n in (5,20,60,120)]+[
                ('volume_ma20',volumes,20), ('rsi_signal',strength,14)]:
            p[name] = math.fsum(values[i-period+1:i+1])/period if i>=period-1 and values[i-period+1] is not None else None
        p.update(rsi=strength[i], macd=macd[i], signal=signal[i],
                 histogram=macd[i]-signal[i] if signal[i] is not None else None)
