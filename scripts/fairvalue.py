"""Reference prices from sector multiples and the growth the current price implies (reverse DCF)."""
import bisect
from collections import Counter
import math
import statistics
import threading

import peers

# (key, label, price scales with sector median / own value when lower is better, else own / sector median)
METHODS = (('per', 'PER'), ('pbr', 'PBR'), ('psr', 'PSR'), ('fcf_yield', '잉여현금흐름 수익률'))
DISCOUNT, TERMINAL, YEARS = .09, .025, 10
LOW, HIGH = -.5, 1.0  # implied growth search range
FINANCIAL = '금융'
# Revenue and free cash flow mean something else for banks and insurers.
NOT_FOR_FINANCIAL = {'psr', 'fcf_yield'}
CAP_ONLY = '실적과 주식 수의 기준이 다를 수 있어 시가총액만 쓰고 계산하지 않습니다.'
PREFERRED = '우선주는 시가총액이 우선주만의 값이라 회사 전체 실적과 비교하지 않습니다.'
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
    if row.get('preferred'):
        return dict(base, note=PREFERRED)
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


def estimate(snapshot, symbol, summary=None, currency='USD'):
    standing = peers.standing(snapshot, symbol)
    message = standing['message'] and standing['message'].replace('섹터 순위를', '적정 주가 참고를')
    base = dict(symbol=symbol, session=standing['session'], sector=standing['sector'], price=None, methods=[],
                low=None, high=None, middle=None, dcf=None, message=message,
                residual=residual_missing(message), regression=dict(note=message))
    if message:
        return base
    row = next(item for item in snapshot['stocks'] if item.get('symbol') == symbol)
    price = row.get('price')
    if not (peers.finite(price) and price > 0):
        return dict(base, message='현재가가 없어 계산하지 않습니다.')
    base.update(residual=residual_income(row, summary or {}, currency), regression=regression(snapshot, row))
    rows = peers.members(snapshot, row['sector'])
    methods = []
    for key, label in METHODS:
        own = row.get(key)
        values = [item[key] for item in rows if usable(key, item.get(key))]
        median = peers.median(values) if len(values) >= peers.MINIMUM else None
        item = dict(key=key, label=label, own=own if peers.finite(own) else None, median=median, price=None, note=None, summary=False)
        if row['sector'] == FINANCIAL and key in NOT_FOR_FINANCIAL:
            item['note'] = '금융사는 매출과 잉여현금흐름의 의미가 달라 계산하지 않습니다.'
        elif row.get('preferred') and key in ('psr', 'fcf_yield'):
            item['note'] = PREFERRED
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


def residual_income(row, summary, currency='USD', cost=.09, years=10):
    base = dict(price=None, cost=cost, years=years)
    if row.get('preferred'):
        return residual_missing(PREFERRED)
    if row.get('cap_only'):
        return residual_missing(CAP_ONLY)
    if summary.get('currency', currency) != currency:
        return residual_missing('재무 통화와 주가 통화가 달라 계산하지 않습니다.')
    equity = (summary.get('latest_equity') or {}).get('value')
    income = (summary.get('net_income_ttm') or {}).get('value')
    parent_income = (summary.get('parent_income_ttm') or {}).get('value')
    periods = summary.get('years', []) + summary.get('quarters', [])
    balances = [p for p in periods if peers.finite(p.get('equity')) or peers.finite(p.get('parent_equity'))]
    if balances:
        latest = max(balances, key=lambda p: p.get('end', ''))
        if equity is None or latest.get('end', '') >= (summary.get('latest_equity') or {}).get('end', ''):
            equity = latest.get('equity')
            # 자본과 순이익은 둘 다 지배주주 몫이거나 둘 다 전체여야 ROE가 맞는다.
            if peers.finite(latest.get('parent_equity')) and peers.finite(parent_income):
                equity, income = latest['parent_equity'], parent_income
    if peers.finite(equity) and equity <= 0:
        return residual_missing('자본이 0 이하라 계산하지 않습니다.')
    if not all(map(peers.finite, (income, equity))):
        return residual_missing('최근 4개 분기 순이익이나 자본이 없어 계산하지 않습니다.')
    cap, price = row.get('market_cap'), row.get('price')
    if not all(peers.finite(x) and x > 0 for x in (cap, price)):
        return residual_missing('시가총액이나 현재가가 없어 계산하지 않습니다.')
    payout = row.get('payout_ratio')
    last = (summary.get('years') or [{}])[-1]
    if not peers.finite(payout) and peers.finite(last.get('dps')) and last.get('eps'):
        payout = last['dps']/last['eps']
    payout = min(1, max(0, payout)) if peers.finite(payout) else 0
    roe, shares = income/equity, cap/price
    value = residual_value(equity, roe, payout, years, cost)
    implied = implied_cost(equity, roe, payout, years, cap)
    return dict(base, equity=equity, roe=roe, payout=payout, shares=shares, price=value/shares, note=None,
                market_cap=cap, implied_cost=implied, implied_note=None if implied is not None else COST_NOTE)


COST_NOTE = '1%에서 40% 사이에 지금 주가를 맞추는 자본비용이 없습니다.'


def residual_missing(note):
    return dict(price=None, note=note, implied_cost=None, implied_note=note)


def residual_value(equity, roe, payout, years, cost):
    book = value = equity
    for t in range(1, years+1):
        rate = roe + (cost-roe)*t/years
        value += (rate-cost)*book/(1+cost)**t
        book *= 1+rate*(1-payout)
    return value


def implied_cost(equity, roe, payout, years, cap):
    def error(rate):
        return residual_value(equity, roe, payout, years, rate)-cap

    low, high = .01, .40
    left, right = error(low), error(high)
    if left == 0 or right == 0:
        return low if left == 0 else high
    if (left > 0) == (right > 0):
        return None
    for _ in range(100):
        mid = (low+high)/2
        delta = error(mid)
        if abs(delta) <= cap*1e-10:
            break
        if (delta > 0) == (left > 0):
            low = mid
        else:
            high = mid
    return mid


LEVELS = ('revenue', 'operating_income', 'net_income', 'equity', 'liabilities', 'operating_cash', 'capex')
FINANCE = {'금융', '은행', '증권', '생명보험', '손해보험', '기타금융', '카드'}
REGRESSIONS = {}
REGRESSION_LOCK = threading.Lock()


def levels(year):
    return {k: year[k] for k in LEVELS if peers.finite(year.get(k))}


def solve(matrix):
    """Solve an augmented normal system in place with partial pivoting."""
    n = len(matrix)
    tolerance = max(abs(matrix[i][i]) for i in range(n))*1e-10
    for i in range(n):
        pivot = max(range(i, n), key=lambda j: abs(matrix[j][i]))
        matrix[i], matrix[pivot] = matrix[pivot], matrix[i]
        divisor = matrix[i][i]
        if abs(divisor) < tolerance:
            return None
        matrix[i] = [v/divisor for v in matrix[i]]
        for j in range(n):
            if j != i:
                matrix[j] = [a-matrix[j][i]*b for a, b in zip(matrix[j], matrix[i])]
    return [row[n:] for row in matrix]


def log_inputs(row):
    data = row.get('levels') or {}
    equity, income = data.get('equity'), data.get('net_income')
    return peers.finite(equity) and equity > 0 and peers.finite(income) and income != 0


def fit(rows, domestic=False):
    sample, sectors = {}, {}
    for row in rows:
        cap = row.get('market_cap')
        if row.get('cap_only') or row.get('sector') in FINANCE or not peers.finite(cap) or cap <= 0 or not log_inputs(row):
            continue
        data = row['levels']
        equity, income, debt = data['equity'], data['net_income'], data.get('liabilities')
        if not peers.finite(debt) or debt + equity <= 0:
            continue
        symbol = row['symbol']
        earnings = math.log(abs(income))
        x = dict(log_equity=math.log(equity), log_income=earnings,
                 loss_log_income=earnings if income < 0 else 0, leverage=debt/(debt+equity))
        sample[symbol] = (x, cap)
        sectors[symbol] = row.get('sector') or '기타'
    keys = ['log_equity', 'log_income', 'loss_log_income', 'leverage']
    if not domestic:
        counts = Counter(sectors.values())
        groups = {s: k if counts[k] >= 5 else '기타' for s, k in sectors.items()}
        for sector in sorted(set(groups.values()))[1:]:
            key = 'sector_' + sector
            keys.append(key)
            for symbol, (x, _) in sample.items():
                x[key] = int(groups[symbol] == sector)
    n = len(sample)
    base = dict(n=n, variables=keys)
    if n < max(30, 3*len(keys)):
        return dict(base, note=f'회귀에 쓸 종목이 {n}개라 계산하지 않습니다.')
    # Centering handles the intercept. Restore slopes in the original log model.
    y = [math.log(cap) for _, cap in sample.values()]
    columns = [[x[k] for x, _ in sample.values()] for k in keys] + [y]
    means = [statistics.fmean(c) for c in columns]
    scales = [statistics.pstdev(c) for c in columns]
    singular = dict(base, note='회귀 행렬이 특이해 계산하지 않습니다.')
    if not all(scales):
        return singular
    z = [[(v-m)/sd for v in c] for c, m, sd in zip(columns, means, scales)]
    # Solve for the standardized slopes and inverse Gram matrix in one pass.
    solution = solve([[math.sumprod(a, b) for b in z] + [int(i == j) for j in range(len(keys))]
                      for i, a in enumerate(z[:-1])])
    if solution is None:
        return singular
    slopes = [row[0] for row in solution]
    inverse = [row[1:] for row in solution]
    coefficients = {k: b*scales[-1]/sd for k, b, sd in zip(keys, slopes, scales)}
    intercept = means[-1]-math.sumprod(coefficients.values(), means[:-1])
    predictions, results = {}, {}
    sse = press = 0
    for symbol, log_cap, values in zip(sample, y, zip(*z)):
        x = values[:-1]
        error = (values[-1]-math.sumprod(x, slopes))*scales[-1]
        sse += error**2
        leverage = 1/n + math.sumprod(x, [math.sumprod(r, x) for r in inverse])
        results[symbol] = dict(h_ii=leverage, market_cap=sample[symbol][1])
        if 1-leverage <= 1e-9:
            results[symbol]['note'] = '표본에서 영향이 너무 커 계산하지 않습니다.'
            continue
        excluded_error = error/(1-leverage)
        press += excluded_error**2
        prediction = log_cap-excluded_error
        if not -700 < prediction < 700 or log_cap-prediction > 700:
            results[symbol]['note'] = '예측값이 계산 범위를 벗어났습니다.'
            continue
        predictions[symbol] = math.exp(prediction)
    sst = n*scales[-1]**2
    gaps = {s: sample[s][1]/v-1 for s, v in predictions.items() if v > 0}
    ordered = sorted(gaps.values())
    for s, v in predictions.items():
        percentile = bisect.bisect_right(ordered, gaps[s])/len(ordered)
        results[s].update(predicted=v, gap=gaps[s], percentile=percentile,
                          top=(len(ordered)-bisect.bisect_left(ordered, gaps[s]))/len(ordered), note=None)
    return dict(base, r2=1-press/sst, r2_in_sample=1-sse/sst, coefficients=coefficients, intercept=intercept, results=results)


def regression(snapshot, row):
    if row.get('sector') in FINANCE:
        return dict(note='금융 종목은 회계 회귀를 계산하지 않습니다.')
    if row.get('preferred'):
        return dict(note=PREFERRED)
    rows = snapshot.get('regression_rows', snapshot['stocks'])
    if not any('levels' in item for item in rows):
        return dict(note='다음 수집 뒤에 계산합니다.')
    target = next((r for r in rows if r['symbol'] == row['symbol']), row)
    if target.get('cap_only'):
        return dict(note=CAP_ONLY)
    if not log_inputs(target):
        return dict(note='자본이 0 이하이거나 순이익이 없어 로그 회귀를 계산하지 않습니다.')
    scope, updated = snapshot.get('industry_code', 'US'), snapshot.get('updated')
    with REGRESSION_LOCK:
        stamp, model = REGRESSIONS.get(scope, (None, None))
        if updated is None or stamp != updated or model is None:
            model = fit(rows, domestic=scope != 'US')
            if updated is not None:
                REGRESSIONS[scope] = updated, model
    if model.get('note'):
        return model
    result = model['results'].get(row['symbol'])
    if not result:
        return dict(note='시가총액이나 회계 항목이 없어 계산하지 않습니다.')
    price = None if result['note'] else row['price']*result['predicted']/result['market_cap']
    return dict(result, n=model['n'], variables=model['variables'], r2=model['r2'],
                r2_in_sample=model['r2_in_sample'], price=price,
                coefficients=model['coefficients'], intercept=model['intercept'])
