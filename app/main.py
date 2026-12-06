"""FastAPI entry point for the classroom platform MVP."""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import STORAGE_DIR
from .db import init_db
from .routers import api, web


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Classroom Project Platform", version="0.1.0", lifespan=lifespan)
app.include_router(api.router)
app.include_router(web.router)


@app.get("/files/{file_path:path}", include_in_schema=False)
def files(file_path: str):
    root = STORAGE_DIR.resolve()
    target = (root / file_path).resolve()
    if root not in target.parents or not target.is_file():
        raise HTTPException(404, "文件不存在")
    return FileResponse(target)


static_dir = Path(__file__).resolve().parent / "static"
static_dir.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
