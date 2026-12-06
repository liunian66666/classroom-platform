"""Apply retention policies to run and build records."""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import delete  # noqa: E402

from app.db import SessionLocal, init_db  # noqa: E402
from app.models import Build, Run  # noqa: E402

RUN_DAYS = int(os.environ.get("CP_RUN_RETENTION_DAYS", 30))
BUILD_DAYS = int(os.environ.get("CP_BUILD_RETENTION_DAYS", 90))


def main() -> None:
    init_db()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    db = SessionLocal()
    try:
        runs = db.execute(delete(Run).where(Run.created_at < now - timedelta(days=RUN_DAYS))).rowcount
        builds = db.execute(delete(Build).where(Build.created_at < now - timedelta(days=BUILD_DAYS))).rowcount
        db.commit()
        print(f"已清理运行记录 {runs} 条，构建记录 {builds} 条。")
    finally:
        db.close()


if __name__ == "__main__":
    main()
