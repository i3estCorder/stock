"""Reference prices from sector multiples and the growth the current price implies (reverse DCF)."""
import peers

# (key, label, price scales with sector median / own value when lower is better, else own / sector median)
METHODS = (('per', 'PER'), ('pbr', 'PBR'), ('psr', 'PSR'), ('fcf_yield', '잉여현금흐름 수익률'))
DISCOUNT, TERMINAL, YEARS = .09, .025, 10
LOW, HIGH = -.5, 1.0  # implied growth search range
FINANCIAL = '금융'
# Revenue and free cash flow mean something else for banks and insurers.
NOT_FOR_FINANCIAL = {'psr', 'fcf_yield'}
OUTLIER = 5  # own multiple more than this many times off the sector median stays out of the summary range


def implied(key, own, median, price):
    """Price at which the stock would trade on the sector median of this multiple."""
    if key in peers.LOWER:
        return price*median/own
    return price*own/median


def present_value(cash, growth):
    """Equity value of `cash` growing at `growth` for YEARS, then at TERMINAL forever, discounted at DISCOUNT."""
    total, flow = 0.0, cash
    for year in range(1, YEARS+1):
        flow *= 1+growth
        total += flow/(1+DISCOUNT)**year
    return total+flow*(1+TERMINAL)/(DISCOUNT-TERMINAL)/(1+DISCOUNT)**YEARS


def implied_growth(cash, market_cap):
    """Yearly free cash flow growth over YEARS that makes present_value equal the market cap, or None outside LOW..HIGH."""
    low, high = LOW, HIGH
    if not present_value(cash, low) <= market_cap <= present_value(cash, high):
        return None
    for _ in range(100):
        middle = (low+high)/2
        low, high = (middle, high) if present_value(cash, middle) < market_cap else (low, middle)
    return (low+high)/2


def reverse_dcf(row):
    cap, yield_ = row.get('market_cap'), row.get('fcf_yield')
    base = dict(market_cap=cap if peers.finite(cap) else None, discount=DISCOUNT, terminal=TERMINAL, years=YEARS, growth=None, cash=None)
    if row.get('sector') == FINANCIAL:
        return dict(base, note='금융사는 잉여현금흐름의 의미가 달라 계산하지 않습니다.')
    if not (peers.finite(cap) and cap > 0 and peers.finite(yield_)):
        return dict(base, note='시가총액이나 잉여현금흐름이 없어 계산하지 않습니다.')
    cash = cap*yield_
    if cash <= 0:
        return dict(base, cash=cash, note='최근 회계연도 잉여현금흐름이 0 이하라 계산하지 않습니다.')
    growth = implied_growth(cash, cap)
    if growth is None:
        side = '-50%보다 낮은' if present_value(cash, LOW) > cap else '100%보다 높은'
        return dict(base, cash=cash, note=f'지금 주가를 설명하려면 연 {side} 성장이 필요해 범위 밖으로 표시합니다.')
    return dict(base, cash=cash, growth=growth, note=None)


def usable(key, value):
    """Like peers, but a free cash flow yield must be positive to stand for the sector or the stock."""
    return peers.usable(key, value) and (key != 'fcf_yield' or value > 0)


def estimate(snapshot, symbol):
    standing = peers.standing(snapshot, symbol)
    message = standing['message'] and standing['message'].replace('섹터 순위를', '적정 주가 참고를')
    base = dict(symbol=symbol, session=standing['session'], sector=standing['sector'], price=None, methods=[],
                low=None, high=None, middle=None, dcf=None, message=message)
    if message:
        return base
    row = next(item for item in snapshot['stocks'] if item.get('symbol') == symbol)
    price = row.get('price')
    if not (peers.finite(price) and price > 0):
        return dict(base, message='현재가가 없어 계산하지 않습니다.')
    rows = peers.members(snapshot, row['sector'])
    methods = []
    for key, label in METHODS:
        own = row.get(key)
        values = [item[key] for item in rows if usable(key, item.get(key))]
        median = peers.median(values) if len(values) >= peers.MINIMUM else None
        item = dict(key=key, label=label, own=own if peers.finite(own) else None, median=median, price=None, note=None, summary=False)
        if row['sector'] == FINANCIAL and key in NOT_FOR_FINANCIAL:
            item['note'] = '금융사는 매출과 잉여현금흐름의 의미가 달라 계산하지 않습니다.'
        elif not usable(key, own):
            item['note'] = {'per': '적자이거나 값이 없어 계산하지 않습니다.', 'fcf_yield': '잉여현금흐름이 0 이하이거나 값이 없어 계산하지 않습니다.',
                            'pbr': '자본이 마이너스이거나 값이 없어 계산하지 않습니다.'}.get(key, '값이 없어 계산하지 않습니다.')
        elif median is None:
            item['note'] = '섹터에 비교할 값이 5개보다 적어 계산하지 않습니다.'
        else:
            item['price'] = implied(key, own, median, price)
            item['summary'] = 1/OUTLIER <= own/median <= OUTLIER
            if not item['summary']:
                item['note'] = '섹터 중앙값과 5배 넘게 달라 요약 범위에서 뺐습니다.'
        methods.append(item)
    prices = sorted(item['price'] for item in methods if item['summary'])
    return dict(base, price=price, methods=methods, low=prices[0] if prices else None, high=prices[-1] if prices else None,
                middle=peers.median(prices) if prices else None, dcf=reverse_dcf(row))
