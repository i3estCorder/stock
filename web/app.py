"""Local US stock analysis web app."""
from pathlib import Path
import sys

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from web import stocks

app = FastAPI(title='미국 주식 분석', docs_url=None, redoc_url=None)
app.mount('/static', StaticFiles(directory=Path(__file__).parent/'static'), name='static')
app.include_router(stocks.router)
