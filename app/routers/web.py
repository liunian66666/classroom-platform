"""Server-rendered pages for the MVP gallery."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import AuditLog, Project, Run, Submission
from ..security import current_user

router = APIRouter(tags=["web"])
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "templates"))


def _context(request: Request, db: Session, **extra):
    context = {"request": request, "user": current_user(request, db)}
    context.update(extra)
    return context


@router.get("/")
def gallery(request: Request, db: Session = Depends(get_db)):
    projects = db.execute(
        select(Project).where(Project.published.is_(True)).order_by(Project.created_at.desc())
    ).scalars().all()
    return templates.TemplateResponse(
        request,
        "gallery.html",
        _context(request, db, projects=projects),
    )


@router.get("/login")
def login_page(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse(request, "login.html", _context(request, db))


@router.get("/submit")
def submit_page(request: Request, db: Session = Depends(get_db)):
    if current_user(request, db) is None:
        return RedirectResponse("/login", status_code=302)
    return templates.TemplateResponse(request, "submit.html", _context(request, db))


@router.get("/projects/{project_id}")
def detail_page(project_id: int, request: Request, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    user = current_user(request, db)
    if project is None:
        return RedirectResponse("/", status_code=302)
    if not project.published and (user is None or (user.role != "teacher" and user.id != project.owner_id)):
        return RedirectResponse("/", status_code=302)
    submission = db.execute(
        select(Submission)
        .where(Submission.project_id == project_id)
        .order_by(Submission.version.desc())
    ).scalars().first()
    runs = []
    if submission:
        runs = db.execute(
            select(Run).where(Run.submission_id == submission.id).order_by(Run.created_at.desc()).limit(5)
        ).scalars().all()
    return templates.TemplateResponse(
        request,
        "detail.html",
        _context(request, db, project=project, runs=runs),
    )


@router.get("/audit")
def audit_page(request: Request, db: Session = Depends(get_db)):
    user = current_user(request, db)
    if user is None or user.role != "teacher":
        return RedirectResponse("/", status_code=302)
    rows = db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(100)).scalars().all()
    return templates.TemplateResponse(request, "audit.html", _context(request, db, rows=rows))
