"""Local US stock analysis web app."""
from pathlib import Path
import sys

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from web import office, research, stocks

app = FastAPI(title='주식 분석', docs_url=None, redoc_url=None)
# 다른 도메인이 127.0.0.1을 가리키게 해 출처 검사를 통과하는 것(DNS 리바인딩)을 막는다. testserver는 TestClient가 쓴다.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost', 'testserver'])
app.mount('/static', StaticFiles(directory=Path(__file__).parent/'static'), name='static')
app.include_router(stocks.router)
app.include_router(office.router)
app.include_router(research.router)
