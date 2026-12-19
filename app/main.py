"""Local web app. Run from the project root: python -m uvicorn app.main:app --port 8765"""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.service import get_snapshot

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

STATIC = Path(__file__).resolve().parent / "static"
app = FastAPI(title="Debt Bubble Tape")


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/dashboard")
def dashboard(refresh: bool = False) -> dict:
    try:
        return get_snapshot(force=refresh)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
