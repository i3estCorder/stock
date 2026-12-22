"""리서치: 증권팀이 team/research/에 쓴 분석 결과를 읽기 전용으로 보여 준다."""
from pathlib import Path
import re

from fastapi import APIRouter, HTTPException, Request
from markupsafe import Markup

import memo
from web.stocks import NO_STORE, templates

RESEARCH = Path(__file__).resolve().parents[1]/'team'/'research'
SLUG = re.compile(r'(\d{4}-\d{2}-\d{2})-[a-z0-9-]{1,60}')
# 이름: (아바타와 앵커, 맡은 일, 결과 파일)
TEAM = {'버핏': ('buffett', '종합 보고', '07-report.md'), '그레이엄': ('graham', '기업 분석', '01-company.md'),
        '린치': ('lynch', '섹터 분석', '02-sector.md'), '달리오': ('dalio', '시장 분석', '03-market.md'),
        '다모다란': ('damodaran', '밸류에이션', '04-valuation.md'), '멍거': ('munger', '반대 의견', '05-redteam.md'),
        '막스': ('marks', '리스크 점검', '06-risk.md')}
VERDICT = re.compile(r'깊이 볼 만함|관찰|제외')

router = APIRouter()


def read(path):
    try:
        return path.read_text(encoding='utf-8')
    except (OSError, UnicodeError):
        return None


def note(folder, date, name):
    """팀원 한 명의 결과. 파일이 없으면 대기, 첫 줄이 완료가 아니면 작성 중이다."""
    key, role, file = TEAM[name]
    text = read(folder/file)
    market = read(folder.parent/'market'/f'{date}.md') if name == '달리오' else None
    if text is None:
        text, market = market, None
    first, _, body = (text or '').lstrip('\ufeff').partition('\n')
    state = '대기' if text is None else '완료' if re.fullmatch(r'상태: *완료\s*', first) else '작성 중'
    if market and state == '완료' and re.match(r'상태: *완료', market):
        body += '\n\n## 시장 전체 분석\n'+re.sub(r'^## ', '### ', market.partition('\n')[2], flags=re.M)
    body = re.sub(r'\A\s*# .+\n', '', body)        # 파일 제목은 화면의 제목과 겹친다
    return dict(name=name, key=key, role=role, state=state, body=body if state == '완료' else '')


def study(folder):
    """분석 폴더 하나. 작업 파일을 읽지 못하면 None."""
    slug = SLUG.fullmatch(folder.name)
    task = read(folder/'00-task.md') if slug else None
    if task is None:
        return None
    title = re.search(r'^# +(.+)$', task, re.M)
    fields = dict(re.findall(r'^(요청|흐름): *(.+)$', task, re.M))
    flow = [name for name in re.findall('|'.join(TEAM), fields.get('흐름', '')) if name in TEAM]
    notes = [note(folder, slug[1], name) for name in dict.fromkeys(flow or TEAM)]
    report = next((item for item in notes if item['name'] == '버핏'), dict(body=''))
    parts = memo.sections(report['body'])
    conclusion = next((body for head, body in parts if '결론' in head), '')
    against = next((body for head, body in parts if '반대 의견' in head), '')
    report['body'] = '\n\n'.join((f'## {head}\n{body}' if head else body) for head, body in parts
                                 if not (conclusion and '결론' in head) and not (against and '반대 의견' in head))
    verdict = VERDICT.search(conclusion)
    return dict(slug=folder.name, date=slug[1], title=title[1] if title else folder.name, request=fields.get('요청', ''), notes=notes,
                conclusion=conclusion, against=against, verdict=verdict[0] if verdict else '', done=all(item['state'] == '완료' for item in notes))


def html(text):
    return Markup(memo.render(text))


@router.get('/research')
def research_page(request: Request):
    folders = sorted((path for path in RESEARCH.glob('*') if path.is_dir()), key=lambda path: path.name[:10], reverse=True) if RESEARCH.is_dir() else []
    studies = [item for item in map(study, folders) if item]
    return templates.TemplateResponse(request=request, name='research.html', context=dict(studies=studies, html=html), headers=NO_STORE)


@router.get('/research/{slug}')
def study_page(request: Request, slug: str):
    item = study(RESEARCH/slug) if SLUG.fullmatch(slug) else None
    if not item:
        raise HTTPException(404, '분석을 찾지 못했습니다.')
    return templates.TemplateResponse(request=request, name='study.html', context=dict(study=item, html=html), headers=NO_STORE)
