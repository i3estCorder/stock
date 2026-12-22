"""증권팀 결과 파일(마크다운)을 화면용 HTML로 바꾼다.

봇이 웹 자료를 옮겨 적은 글이라 믿지 않는다. 모든 글자를 이스케이프하고 링크는 http(s)만 만든다.
shortcut: 결과 파일에 나오는 문법(제목, 목록, 표, 인용, 코드, 굵게, 링크)만 안다. 더 필요해지면 markdown-it-py로 바꾼다.
"""
from html import escape
import re

BREAK = re.compile(r'\s*([-*_])(\s*\1){2,}\s*')
INLINE = re.compile(r'`([^`]+)`|\[([^\]]+)\]\((https?://[^\s()]*(?:\([^\s()]*\)[^\s()]*)*)\)|\*\*(.+?)\*\*|(https?://[^\s<>()|]*[^\s<>()|.,;:\'"])')
ITEM = re.compile(r'^(\s*)([-*]|\d+[.)])\s+(.*)$')
HEADING = re.compile(r'^(#{1,6})\s+(.*?)\s*#*$')
RULE = re.compile(r'^\|?[\s:|-]*-[\s:|-]*$')
NUMBER = re.compile(r'^(약 )?[-+]?[$₩]?[\d,.]+ ?(%|%p|배|원|조원|억원|조|억|달러|[BMT])?$')


def link(url, label):
    return f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">{label}</a>'


def inline(text):
    out, last = [], 0
    for m in INLINE.finditer(text):
        out.append(escape(text[last:m.start()]))
        code, label, url, bold, bare = m.groups()
        out.append(f'<code>{escape(code)}</code>' if code else link(url, escape(label)) if label
                   else f'<strong>{inline(bold)}</strong>' if bold else link(bare, escape(re.sub(r'^https?://(www\.)?', '', bare))))
        last = m.end()
    return ''.join(out)+escape(text[last:])


def cells(line):
    return [cell.strip().replace('\\|', '|') for cell in re.split(r'(?<!\\)\|', line.strip().removeprefix('|').removesuffix('|'))]


def table(rows):
    head, body = cells(rows[0]), [cells(row) for row in rows[2:]]
    # 줄마다 정렬이 달라지지 않게 열 단위로, 값이 모두 숫자인 열만 오른쪽에 맞춘다.
    numeric = {i for i in range(len(head)) if any(NUMBER.match(row[i].replace('**', '')) for row in body if i < len(row))
               and all(NUMBER.match(row[i].replace('**', '')) or row[i] in ('', '-', '없음', '확인 못 함') for row in body if i < len(row))}

    mark = ' class="number"'

    def line(row, tag):
        return '<tr>'+''.join(f'<{tag}{mark if i in numeric else ""}>{inline(text)}</{tag}>' for i, text in enumerate(row))+'</tr>'
    return ('<div class="table-scroll" tabindex="0"><table><thead>'+line(head, 'th')+'</thead><tbody>'
            + ''.join(line(row, 'td') for row in body)+'</tbody></table></div>')


def listing(lines):
    """들여쓰기로 겹친 목록. 표시가 없는 줄은 바로 앞 항목에 이어 붙인다."""
    first = ITEM.match(lines[0])
    depth, ordered = len(first[1]), first[2][0].isdigit()
    items = []
    for line in lines:
        m = ITEM.match(line)
        if m and len(m[1]) <= depth:
            items.append([m[3], []])
        elif m or items[-1][1]:
            items[-1][1].append(line)
        else:
            items[-1][0] += ' '+line.strip()
    tag = f'ol start="{int(re.match(r"[0-9]+", first[2])[0])}"' if ordered else 'ul'
    return f'<{tag}>'+''.join(f'<li>{inline(text)}{listing(rest) if rest else ""}</li>' for text, rest in items)+f'</{tag[:2]}>'


def render(text):
    """마크다운을 HTML 문자열로. 제목은 화면의 h2 아래에 오도록 h3부터 시작한다."""
    lines, out, i = text.splitlines(), [], 0

    def block(test):
        nonlocal i
        start = i
        while i < len(lines) and lines[i].strip() and test(lines[i]):
            i += 1
        return lines[start:i]
    while i < len(lines):
        line = lines[i]
        if not line.strip() or BREAK.fullmatch(line):
            i += 1
        elif line.startswith('```'):
            i += 1
            start = i
            while i < len(lines) and not lines[i].startswith('```'):
                i += 1
            out.append('<pre tabindex="0">'+escape('\n'.join(lines[start:i]))+'</pre>')
            i += 1
        elif m := HEADING.match(line):
            level = min(5, max(3, len(m[1])+1))
            out.append(f'<h{level}>{inline(m[2])}</h{level}>')
            i += 1
        elif line.lstrip().startswith('|') and i+1 < len(lines) and RULE.match(lines[i+1].strip()):
            out.append(table(block(lambda row: '|' in row)))
        elif ITEM.match(line):
            same = ITEM.match(line)[2][0].isdigit()
            base = len(ITEM.match(line)[1])
            out.append(listing(block(lambda row: not HEADING.match(row) and not BREAK.fullmatch(row) and not row.startswith(('|', '>', '```')) and not (
                (m := ITEM.match(row)) and len(m[1]) <= base and m[2][0].isdigit() != same))))
        elif line.startswith('>'):
            out.append('<blockquote>'+render('\n'.join(row[1:].removeprefix(' ') for row in block(lambda row: row.startswith('>'))))+'</blockquote>')
        else:
            i += 1
            more = block(lambda row: not (HEADING.match(row) or ITEM.match(row) or row.startswith(('|', '>', '```'))))
            out.append('<p>'+inline(' '.join(row.strip() for row in [line, *more]))+'</p>')
    return '\n'.join(out)


def sections(text):
    """'## 제목' 단위로 (제목, 본문)을 나눈다. 첫 제목 앞의 글은 제목이 빈 문자열이다."""
    found = [['', []]]
    for line in text.splitlines():
        if line.startswith('## '):
            found.append([line[3:].strip(), []])
        else:
            found[-1][1].append(line)
    return [(title, '\n'.join(body).strip()) for title, body in found]
