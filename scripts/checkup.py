"""Financial checks based on consecutive reported quarters."""
from datetime import date

from fundamentals import finite


def consecutive(first, second):
    return 70 <= (date.fromisoformat(second['end']) - date.fromisoformat(first['end'])).days <= 110


def change(previous, current):
    return (current - previous) / abs(previous) if previous and current is not None else None


def won_amount(value):
    if abs(value) >= 1e12:
        return f'{value / 1e12:,.1f}조원'
    return f'{value / 1e8:,.0f}억원'


def checks(summary, value):
    quarters = sorted(summary.get('quarters', []), key=lambda row: row['end'])
    latest = quarters[-1] if quarters else {}
    pair = len(quarters) >= 2 and consecutive(*quarters[-2:])
    previous = quarters[-2] if pair else {}
    currency = summary.get('currency', 'USD')
    prefix = '' if currency == 'USD' else currency + ' '
    items = []

    def amount(number):
        return won_amount(number) if currency == 'KRW' else f'{prefix}{number / 1e9:.1f}B'

    def add(key, label, detail, status='none', value=None):
        items.append(dict(key=key, label=label, status=status, value=value, detail=detail))

    revenue = finite(latest.get('revenue'))
    recent = change(finite(previous.get('revenue')), revenue)
    add('revenue_qoq', '분기 매출', '전 분기보다 매출이 늘면 양호, 줄면 경고.',
        'none' if recent is None else 'good' if recent >= 0 else 'bad',
        None if recent is None else f'{amount(revenue)}, 전 분기 대비 {recent:+.1%}')
    prior = change(finite(quarters[-3].get('revenue')), finite(previous.get('revenue'))) if pair and len(quarters) >= 3 and consecutive(*quarters[-3:-1]) else None
    add('growth_pace', '성장 속도', '매출이 줄면 경고, 성장률이 둔화하면 주의.',
        'none' if recent is None or prior is None else 'bad' if recent < 0 else 'good' if recent >= prior else 'watch',
        None if recent is None or prior is None else f'{recent:+.1%}, 직전 분기 {prior:+.1%}')

    def margin(quarter):
        sales, profit = finite(quarter.get('revenue')), finite(quarter.get('operating_income'))
        return profit / sales if sales and profit is not None else None

    current, before = margin(latest), margin(previous)
    points = round((current - before) * 100, 10) if current is not None and before is not None else None
    add('margin', '영업이익률', '전 분기보다 1%p 넘게 하락하면 주의, 5%p 넘게 하락하면 경고.',
        'none' if points is None else 'good' if points >= -1 else 'watch' if points >= -5 else 'bad',
        None if points is None else f'{current:.1%}, 전 분기 대비 {points:+.1f}%p')
    method = next((item for item in (value or {}).get('methods', []) if item['key'] == 'per'), {})
    own, median = finite(method.get('own')), finite(method.get('median'))
    income = finite((summary.get('net_income_ttm') or {}).get('value'))
    ratio = own / median if own and own > 0 and median and median > 0 else None
    add('per_vs_sector', '섹터 대비 PER',
        '순손실이라 PER을 계산하지 않습니다.' if ratio is None and income is not None and income < 0 else
        '섹터 중앙값 이상이면 주의, 1.5배를 넘으면 경고.',
        'none' if ratio is None else 'good' if ratio < 1 else 'watch' if ratio <= 1.5 else 'bad',
        None if ratio is None else f'{own:.1f}배, 섹터 중앙값 {median:.1f}배')
    years = sorted(summary.get('years', []), key=lambda row: row.get('end', ''))
    cash = [finite(year.get('free_cash')) for year in years]
    last = cash[-1] if cash else None
    add('free_cash', '잉여현금흐름', '최근 회계연도 흑자면 양호, 적자면 경고.',
        'none' if last is None else 'good' if last > 0 else 'bad',
        None if last is None else f'{amount(last)}, {sum(n is not None for n in cash)}년 중 {sum(n is not None and n > 0 for n in cash)}년 흑자')
    return dict(basis=latest.get('end'), items=items)


def triggers(summary, triggers, price, per):
    quarters = sorted(summary.get('quarters', []), key=lambda row: row['end'])
    latest = quarters[-1] if quarters else {}
    previous = quarters[-2] if len(quarters) > 1 and consecutive(*quarters[-2:]) else {}
    revenue = finite(latest.get('revenue'))
    profit = finite(latest.get('operating_income'))
    qoq = change(finite(previous.get('revenue')), revenue)
    yoy = finite(latest.get('revenue_growth'))
    currency = summary.get('currency', 'USD')
    korean = currency == 'KRW'
    divisor = 1e8 if korean else 1e9
    percentage = lambda number: f'{number:,.1f}%'
    revenue_amount = (lambda number: won_amount(number * divisor)) if korean else (lambda number: f'{number:,.1f}B')
    price_amount = (lambda number: f'{number:,.0f}원') if korean else (lambda number: f'${number:,.2f}')
    values = {
        'revenue': (revenue / divisor if revenue is not None and currency in ('USD', 'KRW') else None, revenue_amount),
        'revenue_qoq': (qoq * 100 if qoq is not None else None, percentage),
        'revenue_yoy': (yoy * 100 if yoy is not None else None, percentage),
        'operating_margin': (100 * profit / revenue if revenue and profit is not None else None, percentage),
        'price': (finite(price), price_amount),
        'per': (finite(per), lambda number: f'{number:,.1f}배'),
    }
    rows = []
    for i, trigger in enumerate(triggers):
        current, format_value = values[trigger['metric']]
        limit = trigger['value']
        hit = current is not None and (current < limit if trigger['op'] == 'below' else current > limit)
        rows.append(dict(key=f'trigger_{i}', label=trigger['text'],
                         status='none' if current is None else 'bad' if hit else 'good',
                         value=f'현재 {format_value(current)}, 기준 {format_value(limit)}' if current is not None else None,
                         detail='현재 값을 확인하지 못했습니다.' if current is None else '저장된 조건을 최신 값으로 점검했습니다.'))
    return rows
