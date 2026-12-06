"""End-to-end smoke tests for the classroom platform MVP."""
from __future__ import annotations

import io
import os
import tempfile
import time
import zipfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="cp-test-")
os.environ["CP_DATA_DIR"] = str(Path(_TMP) / "data")
os.environ["CP_STORAGE_DIR"] = str(Path(_TMP) / "storage")
os.environ["CP_RUN_TIMEOUT"] = "6"

from fastapi.testclient import TestClient  # noqa: E402

from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Course, User  # noqa: E402
from app.security import hash_password  # noqa: E402

client = TestClient(app)


def setup_module():
    init_db()
    db = SessionLocal()
    try:
        if db.query(User).count() == 0:
            db.add_all(
                [
                    User(
                        username="teacher",
                        display_name="老师",
                        role="teacher",
                        password_hash=hash_password("teacher123"),
                    ),
                    User(
                        username="student",
                        display_name="学生",
                        role="student",
                        password_hash=hash_password("student123"),
                    ),
                    Course(name="测试课程"),
                ]
            )
            db.commit()
    finally:
        db.close()


def _zip(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def test_healthz():
    assert client.get("/api/healthz").json() == {"status": "ok"}


def test_submit_review_run_and_build():
    assert client.post("/api/login", json={"username": "student", "password": "student123"}).status_code == 200

    script = """
import socket
try:
    socket.create_connection(("127.0.0.1", 9), timeout=0.1)
except Exception:
    print("NETWORK_BLOCKED")
print("HELLO_FROM_SANDBOX")
"""
    payload = _zip(
        {
            "project.yaml": "mode: platform\nentry: main.py\npreview: log\n",
            "main.py": script,
        }
    )
    response = client.post(
        "/api/projects",
        data={"title": "沙箱测试", "description": "验证运行与隔离", "mode": "platform", "preview": "log"},
        files={"file": ("demo.zip", payload, "application/zip")},
    )
    assert response.status_code == 201, response.text
    project_id = response.json()["id"]
    assert response.json()["published"] is False

    teacher = TestClient(app)
    assert teacher.post("/api/login", json={"username": "teacher", "password": "teacher123"}).status_code == 200
    assert teacher.post(f"/api/projects/{project_id}/publish").status_code == 200

    listed = client.get("/api/projects").json()
    assert any(item["id"] == project_id for item in listed)

    run_response = client.post(f"/api/projects/{project_id}/run")
    assert run_response.status_code == 202, run_response.text
    run_id = run_response.json()["run_id"]

    deadline = time.time() + 8
    result = {}
    while time.time() < deadline:
        result = client.get(f"/api/runs/{run_id}").json()
        if result["status"] != "queued":
            break
        time.sleep(0.05)
    assert result["status"] == "success", result
    assert "HELLO_FROM_SANDBOX" in result["stdout"]
    assert "NETWORK_BLOCKED" in result["stdout"]
    assert result["screenshot_url"]

    build_response = client.post(f"/api/projects/{project_id}/build")
    assert build_response.status_code == 202
    build_id = build_response.json()["build_id"]
    deadline = time.time() + 8
    build = {}
    while time.time() < deadline:
        build = client.get(f"/api/builds/{build_id}").json()
        if build["status"] != "queued":
            break
        time.sleep(0.05)
    assert build["status"] in {"skipped", "ready"}, build
    assert "本地演示" in build["log"]

    audit = teacher.get("/api/audit")
    assert audit.status_code == 200
    assert any(row["action"] == "run" for row in audit.json())


def test_rejects_zip_slip():
    client.post("/api/login", json={"username": "student", "password": "student123"})
    payload = _zip({"../evil.py": "print('bad')"})
    response = client.post(
        "/api/projects",
        data={"title": "恶意路径", "mode": "platform"},
        files={"file": ("evil.zip", payload, "application/zip")},
    )
    assert response.status_code == 400
    assert "目录穿越" in response.json()["detail"]
