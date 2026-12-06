"""JSON API for submissions, review, runs and builds."""
from __future__ import annotations

import io
import tempfile
import threading
import time
import zipfile
from collections import defaultdict, deque
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import MAX_UPLOAD_BYTES
from ..db import get_db
from ..manifest import Manifest, ManifestError, load_manifest
from ..models import AuditLog, Build, Project, Run, Submission, User
from ..runner import submit_build, submit_run
from ..security import (
    create_session,
    current_user,
    hash_password,
    require_teacher,
    require_user,
    set_session_cookie,
    verify_password,
)
from ..storage import ArtifactError, safe_extract, store_artifact

router = APIRouter(prefix="/api", tags=["api"])

_rate_lock = threading.Lock()
_rate_hits: dict[tuple[int, str], deque[float]] = defaultdict(deque)


def _rate_limit(user_id: int, action: str, limit: int = 10, window: int = 60) -> None:
    """Simple in-process quota; replace with Redis in production."""
    key = (user_id, action)
    now = time.monotonic()
    with _rate_lock:
        hits = _rate_hits[key]
        while hits and hits[0] <= now - window:
            hits.popleft()
        if len(hits) >= limit:
            raise HTTPException(status_code=429, detail="操作过于频繁，请稍后再试")
        hits.append(now)


def _project_dict(project: Project, db: Session) -> dict:
    latest = db.execute(
        select(Submission)
        .where(Submission.project_id == project.id)
        .order_by(Submission.version.desc())
    ).scalars().first()
    return {
        "id": project.id,
        "title": project.title,
        "description": project.description,
        "author": project.owner.display_name,
        "course": project.course.name if project.course else "",
        "mode": project.mode,
        "published": project.published,
        "version": project.version,
        "created_at": project.created_at.isoformat(),
        "submission_id": latest.id if latest else None,
    }


def _run_dict(run: Run) -> dict:
    return {
        "id": run.id,
        "status": run.status,
        "stdout": run.stdout,
        "stderr": run.stderr,
        "exit_code": run.exit_code,
        "duration_ms": run.duration_ms,
        "screenshot_url": f"/files/{Path(run.screenshot_path).name}" if run.screenshot_path else None,
    }


@router.get("/healthz")
def healthz():
    return {"status": "ok"}


@router.post("/login")
def login(payload: dict, response: Response, db: Session = Depends(get_db)):
    username = str(payload.get("username", "")).strip()
    password = str(payload.get("password", ""))
    user = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
    if user is None or not verify_password(password, user.password_hash):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    token = create_session(db, user)
    set_session_cookie(response, token)
    return {"username": user.username, "role": user.role, "display_name": user.display_name}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    token = request.cookies.get("cp_session")
    if token:
        from ..models import Session as DBSession

        session = db.get(DBSession, token)
        if session:
            db.delete(session)
            db.commit()
    response.delete_cookie("cp_session")
    return {"status": "ok"}


@router.get("/me")
def me(request: Request, db: Session = Depends(get_db)):
    user = current_user(request, db)
    if not user:
        return None
    return {"username": user.username, "role": user.role, "display_name": user.display_name}


@router.post("/projects", status_code=status.HTTP_201_CREATED)
async def create_project(
    request: Request,
    title: str = Form(...),
    description: str = Form(""),
    mode: str = Form("platform"),
    preview: str = Form("log"),
    entry: str = Form("main.py"),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    _rate_limit(user.id, "submit")
    if mode not in {"platform", "self"}:
        raise HTTPException(400, "mode 只能是 platform 或 self")
    if preview not in {"log", "pygame", "static"}:
        raise HTTPException(400, "preview 只能是 log、pygame 或 static")

    payload = await file.read()
    if not payload or len(payload) > MAX_UPLOAD_BYTES:
        raise HTTPException(400, "文件为空或超过大小限制")

    filename = file.filename or "project.zip"
    if filename.lower().endswith(".zip"):
        zip_bytes = payload
    elif filename.lower().endswith(".py"):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(filename, payload)
        zip_bytes = buffer.getvalue()
    else:
        raise HTTPException(400, "仅支持 .zip 或 .py 文件")

    try:
        with tempfile.TemporaryDirectory(prefix="cp-upload-") as tmp_name:
            source_dir = Path(tmp_name)
            extracted = safe_extract(zip_bytes, source_dir)
            manifest = load_manifest(source_dir)
            # 表单值作为默认，project.yaml 优先。
            if not (source_dir / "project.yaml").is_file():
                manifest.mode = mode
                manifest.preview = preview
                manifest.entry = entry
                manifest.description = description
    except (ArtifactError, ManifestError, zipfile.BadZipFile) as exc:
        raise HTTPException(400, str(exc)) from exc

    artifact_path, digest = store_artifact(zip_bytes)
    project = Project(
        title=title.strip()[:160],
        description=description.strip(),
        owner_id=user.id,
        mode=manifest.mode,
        entrypoint=manifest.entry,
        manifest=manifest.to_json(),
        published=False,
    )
    db.add(project)
    db.flush()
    submission = Submission(
        project_id=project.id,
        version=1,
        artifact_path=artifact_path,
        sha256=digest,
        file_count=len(extracted),
    )
    db.add(submission)
    db.add(
        AuditLog(
            actor=user.username,
            action="submit",
            target=f"project:{project.id}",
        )
    )
    db.commit()
    return _project_dict(project, db)


@router.get("/projects")
def list_projects(
    request: Request,
    db: Session = Depends(get_db),
    own: bool = False,
):
    stmt = select(Project)
    if own:
        user = require_user(request, db)
        stmt = stmt.where(Project.owner_id == user.id)
    else:
        stmt = stmt.where(Project.published.is_(True))
    projects = db.execute(stmt.order_by(Project.created_at.desc())).scalars().all()
    return [_project_dict(project, db) for project in projects]


@router.get("/projects/{project_id}")
def get_project(project_id: int, request: Request, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    user = current_user(request, db)
    if project is None:
        raise HTTPException(404, "项目不存在")
    if not project.published and (user is None or (user.role != "teacher" and user.id != project.owner_id)):
        raise HTTPException(404, "项目不存在")
    return _project_dict(project, db)


@router.post("/projects/{project_id}/publish")
def publish_project(project_id: int, request: Request, db: Session = Depends(get_db)):
    teacher = require_teacher(request, db)
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "项目不存在")
    project.published = True
    db.add(AuditLog(actor=teacher.username, action="publish", target=f"project:{project_id}"))
    db.commit()
    return _project_dict(project, db)


@router.post("/projects/{project_id}/run", status_code=status.HTTP_202_ACCEPTED)
def run_project(project_id: int, request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    _rate_limit(user.id, "run")
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "项目不存在")
    submission = db.execute(
        select(Submission)
        .where(Submission.project_id == project_id)
        .order_by(Submission.version.desc())
    ).scalars().first()
    if submission is None:
        raise HTTPException(400, "项目没有可运行的提交")
    run = Run(submission_id=submission.id, status="queued")
    db.add(run)
    db.add(AuditLog(actor=user.username, action="run", target=f"project:{project_id}"))
    db.commit()
    db.refresh(run)
    submit_run(run.id)
    return {"run_id": run.id, "status": run.status}


@router.get("/runs/{run_id}")
def get_run(run_id: int, db: Session = Depends(get_db)):
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(404, "运行记录不存在")
    return _run_dict(run)


@router.post("/projects/{project_id}/build", status_code=status.HTTP_202_ACCEPTED)
def build_project(project_id: int, request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    _rate_limit(user.id, "build")
    submission = db.execute(
        select(Submission)
        .where(Submission.project_id == project_id)
        .order_by(Submission.version.desc())
    ).scalars().first()
    if submission is None:
        raise HTTPException(400, "项目没有可构建的提交")
    build = Build(submission_id=submission.id, status="queued")
    db.add(build)
    db.add(AuditLog(actor=user.username, action="build", target=f"project:{project_id}"))
    db.commit()
    db.refresh(build)
    submit_build(build.id)
    return {"build_id": build.id, "status": build.status}


@router.get("/builds/{build_id}")
def get_build(build_id: int, db: Session = Depends(get_db)):
    build = db.get(Build, build_id)
    if build is None:
        raise HTTPException(404, "构建记录不存在")
    return {
        "id": build.id,
        "status": build.status,
        "log": build.log,
        "image_digest": build.image_digest,
    }


@router.get("/audit")
def audit(request: Request, db: Session = Depends(get_db)):
    teacher = require_teacher(request, db)
    rows = db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(100)).scalars().all()
    return [
        {
            "actor": row.actor,
            "action": row.action,
            "target": row.target,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]
