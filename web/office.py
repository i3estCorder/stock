"""AI Office: 직원 프로필 카드. 내용은 team/roles/*.md, 쓰는 모델은 실행 중인 세션(scripts/team_status.py)에서 읽는다."""
from pathlib import Path
import re

from fastapi import APIRouter, Request

import team_status
from web.stocks import NO_STORE, templates

ROLES = Path(__file__).resolve().parents[1]/'team'/'roles'
STAFF = ['elon', 'karpathy', 'jobs', 'sherlock', 'tani', 'jony', 'mitnick']
TITLE = re.compile(r'^# (\S+) \((.+)\)\s*$')

router = APIRouter()


def parts(text):
    """백틱으로 감싼 글자를 (글자, 코드 여부) 조각으로 나눈다."""
    return [(piece, i % 2 == 1) for i, piece in enumerate(text.split('`')) if piece]


def section(lines, heading):
    """'## heading' 아래의 '- ' 항목들."""
    if '## '+heading not in lines:
        return []
    rest = lines[lines.index('## '+heading)+1:]
    items = []
    for line in rest:
        if line.startswith('## '):
            break
        if line.startswith('- '):
            items.append(parts(line[2:].strip()))
    return items


def read_profile(key, folder=None):
    """역할 파일 하나를 카드용 dict로. 읽지 못하면 None."""
    try:
        lines = ((folder or ROLES)/f'{key}.md').read_text(encoding='utf-8').splitlines()
    except (OSError, UnicodeError):
        return None
    title = TITLE.match(lines[0]) if lines else None
    does, avoids = section(lines, '하는 일'), section(lines, '하지 않는 일')
    if not title or not does or not avoids:
        return None
    return dict(name=title[1], role=title[2], does=does, avoids=avoids)


@router.get('/office')
def office_page(request: Request):
    team = team_status.team_status()
    unknown = dict(reason='세션이 등록되지 않음')
    cards = [dict(key=key, profile=profile, model=team.get(profile['name'], unknown) if profile else None)
             for key, profile in ((key, read_profile(key)) for key in STAFF)]
    return templates.TemplateResponse(request=request, name='office.html', context=dict(cards=cards), headers=NO_STORE)
