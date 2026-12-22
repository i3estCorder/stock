"""AI Office: 직원 프로필 카드. 내용은 team/roles/*.md, 쓰는 모델은 실행 중인 세션(scripts/team_status.py)에서 읽는다."""
from pathlib import Path
import re

from fastapi import APIRouter, Request

import team_status
from web.stocks import NO_STORE, templates

ROLES = Path(__file__).resolve().parents[1]/'team'/'roles'
STAFF = ['elon', 'karpathy', 'jobs', 'sherlock', 'tani', 'jony', 'mitnick',
         'buffett', 'graham', 'damodaran', 'lynch', 'dalio', 'munger', 'marks']
TITLE = re.compile(r'^# (\S+) \((.+)\)\s*$')
TEAM = re.compile(r'^팀: *(\S.*?)\s*$')
ON_CALL = re.compile(r'^운영: *(호출|봇)\s*$')
IDLE = {'호출': '필요할 때 세션을 엽니다', '봇': '메시지를 받으면 일합니다'}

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
    team = TEAM.match(lines[1]) if len(lines) > 1 else None
    on_call = ON_CALL.match(lines[2]) if len(lines) > 2 else None
    does, avoids = section(lines, '하는 일'), section(lines, '하지 않는 일')
    if not title or not team or not does or not avoids:
        return None
    return dict(name=title[1], team=team[1], role=title[2], on_call=on_call and on_call[1], does=does, avoids=avoids)


def by_team(cards):
    """팀이 처음 나오는 순서로 묶는다. 읽지 못한 카드는 팀을 알 수 없어 목록에서 바로 앞 직원의 팀에 둔다."""
    team = next((card['profile']['team'] for card in cards if card['profile']), '')
    teams = {}
    for card in cards:
        if card['profile']:
            team = card['profile']['team']
        teams.setdefault(team, []).append(card)
    return teams


def model_of(profile, status):
    """카드에 보일 모델 정보. 호출형 직원과 봇은 세션이 없는 것이 정상이라 다른 문구를 쓴다."""
    model = status.get(profile['name'], dict(reason=team_status.NO_SESSION))
    if profile['on_call'] and model.get('reason') == team_status.NO_SESSION:
        return dict(label='호출 대기', reason=IDLE[profile['on_call']])
    return model


@router.get('/office')
def office_page(request: Request):
    status = team_status.team_status()
    cards = [dict(key=key, profile=profile, model=model_of(profile, status) if profile else None)
             for key, profile in ((key, read_profile(key)) for key in STAFF)]
    return templates.TemplateResponse(request=request, name='office.html', context=dict(teams=by_team(cards)), headers=NO_STORE)
