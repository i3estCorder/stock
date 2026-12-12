"""Durable daily snapshots of completed screener collections."""
import datetime as dt
import gzip
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
import zlib

FOLDER = Path(__file__).resolve().parents[1]/'data'/'screener-history'
SUFFIX = '.json.gz'


def session_date(value):
    if type(value) is dt.date:
        return value
    if isinstance(value, str):
        try:
            date = dt.date.fromisoformat(value)
        except ValueError:
            return None
        if date.isoformat() == value:
            return date
    return None


def session_path(snapshot):
    if not snapshot or snapshot.get('complete') is not True:
        return None
    value = snapshot.get('requested_session')
    if isinstance(value, str) and session_date(value):
        return FOLDER/(value+SUFFIX)
    return None


def archive(snapshot, *, overwrite=True):
    path = session_path(snapshot)
    if not path or (not overwrite and path.exists()):
        return None
    FOLDER.mkdir(parents=True, exist_ok=True)
    temp = NamedTemporaryFile(dir=FOLDER, suffix='.tmp', delete=False)
    source = Path(temp.name)
    try:
        with temp:
            payload = json.dumps(snapshot, ensure_ascii=False, allow_nan=False).encode('utf-8')
            temp.write(gzip.compress(payload))
        if overwrite:
            source.replace(path)
        else:
            # Publish only if a concurrent collection has not already saved this day.
            try:
                path.hardlink_to(source)
            except FileExistsError:
                return None
    finally:
        source.unlink(missing_ok=True)
    return path


def ensure(snapshot):
    return archive(snapshot, overwrite=False)


def sessions():
    return sorted(date for path in FOLDER.glob('*'+SUFFIX)
                  if path.is_file() and (date := session_date(path.name.removesuffix(SUFFIX))))


def load(session):
    date = session_date(session)
    if not date:
        raise ValueError('거래일은 YYYY-MM-DD 형식으로 입력해 주세요.')
    path = FOLDER/(date.isoformat()+SUFFIX)
    try:
        data = json.loads(gzip.decompress(path.read_bytes()).decode('utf-8'))
        if not isinstance(data, dict) or session_path(data) != path:
            raise ValueError
        return data
    except FileNotFoundError:
        return None
    except (ValueError, gzip.BadGzipFile, EOFError, zlib.error) as exc:
        raise ValueError(f'{path.name} 보관 파일이 손상되었습니다.') from exc


def summary():
    dates = sessions()
    return dict(count=len(dates), first=dates[0].isoformat() if dates else None,
                last=dates[-1].isoformat() if dates else None,
                bytes=sum((FOLDER/(date.isoformat()+SUFFIX)).stat().st_size for date in dates))
