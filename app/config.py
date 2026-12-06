"""Runtime configuration for the classroom platform."""
from __future__ import annotations

import os
import sys
from pathlib import Path

if sys.version_info[:2] != (3, 12):
    raise RuntimeError(
        "本项目固定使用 Python 3.12（见 .python-version 与 requires-python），"
        f"当前为 {sys.version_info.major}.{sys.version_info.minor}。"
    )

BASE_DIR = Path(__file__).resolve().parent.parent

DATA_DIR = Path(os.environ.get("CP_DATA_DIR", BASE_DIR / "data"))
STORAGE_DIR = Path(os.environ.get("CP_STORAGE_DIR", BASE_DIR / "storage"))
DB_PATH = DATA_DIR / "platform.db"

MAX_UPLOAD_BYTES = int(os.environ.get("CP_MAX_UPLOAD_BYTES", 50 * 1024 * 1024))
MAX_FILES = int(os.environ.get("CP_MAX_FILES", 500))
MAX_OUTPUT_CHARS = int(os.environ.get("CP_MAX_OUTPUT_CHARS", 12000))
RUN_TIMEOUT_SECONDS = int(os.environ.get("CP_RUN_TIMEOUT", 12))
BUILD_TIMEOUT_SECONDS = int(os.environ.get("CP_BUILD_TIMEOUT", 20))

SESSION_COOKIE = "cp_session"
SESSION_MAX_AGE = 60 * 60 * 8

for _directory in (DATA_DIR, STORAGE_DIR):
    _directory.mkdir(parents=True, exist_ok=True)
(STORAGE_DIR / "submissions").mkdir(exist_ok=True)
(STORAGE_DIR / "screenshots").mkdir(exist_ok=True)
(STORAGE_DIR / "builds").mkdir(exist_ok=True)
