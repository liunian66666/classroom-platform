"""Seed demo users, course and runnable sample projects.

The Star Defender lessons are imported when the teaching workspace is present;
otherwise the self-contained demo project keeps the repository runnable.
"""
from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.db import SessionLocal, init_db  # noqa: E402
from app.manifest import Manifest  # noqa: E402
from app.models import AuditLog, Course, Project, Submission, User  # noqa: E402
from app.security import hash_password  # noqa: E402
from app.storage import store_artifact  # noqa: E402

SOURCE = ROOT.parent / "Project" / "star-defender"
DEMO = ROOT / "examples" / "demo_project"


def zip_paths(base: Path, paths: list[Path]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in paths:
            if path.is_file():
                archive.write(path, str(path.relative_to(base)).replace("\\", "/"))
    return buffer.getvalue()


def lesson_paths(entry: str) -> list[Path]:
    paths = [SOURCE / entry]
    for directory in ("assets", "font"):
        base = SOURCE / directory
        if base.is_dir():
            paths.extend(path for path in base.rglob("*") if path.is_file())
    return paths


def add_project(
    db,
    owner: User,
    course: Course,
    title: str,
    description: str,
    entry: str,
    payload: bytes,
) -> Project:
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        file_count = len(archive.infolist())
    artifact_path, digest = store_artifact(payload)
    manifest = Manifest(mode="platform", entry=entry, preview="pygame", description=description)
    project = Project(
        title=title,
        description=description,
        owner_id=owner.id,
        course_id=course.id,
        mode=manifest.mode,
        entrypoint=entry,
        manifest=manifest.to_json(),
        published=True,
    )
    db.add(project)
    db.flush()
    db.add(
        Submission(
            project_id=project.id,
            version=1,
            artifact_path=artifact_path,
            sha256=digest,
            file_count=file_count,
        )
    )
    db.add(AuditLog(actor="seed", action="publish", target=f"project:{project.id}"))
    return project


def main() -> None:
    init_db()
    db = SessionLocal()
    try:
        if db.query(User).count():
            print("数据库已有数据，跳过种子写入。")
            return

        teacher = User(
            username="teacher",
            display_name="李老师",
            role="teacher",
            password_hash=hash_password("teacher123"),
        )
        student = User(
            username="student",
            display_name="王同学",
            role="student",
            password_hash=hash_password("student123"),
        )
        course = Course(name="Python 游戏编程入门", description="从骨架到完整 pygame 小游戏")
        db.add_all([teacher, student, course])
        db.flush()

        demo_paths = [path for path in DEMO.rglob("*") if path.is_file()]
        add_project(
            db,
            student,
            course,
            "Pygame 最小示例",
            "平台自带的可运行示例：绘制三帧后退出，用于验证运行与截图链路。",
            "main.py",
            zip_paths(DEMO, demo_paths),
        )

        if (SOURCE / "lesson1_skeleton.py").is_file():
            add_project(
                db,
                student,
                course,
                "星际保卫战 · 骨架版",
                "第一节课产出的游戏骨架：窗口、玩家、子弹与敌机。",
                "lesson1_skeleton.py",
                zip_paths(SOURCE, lesson_paths("lesson1_skeleton.py")),
            )
        if (SOURCE / "lesson2_complete.py").is_file():
            add_project(
                db,
                student,
                course,
                "星际保卫战 · 完整版",
                "第二节课产出的完整版本：计分、爆炸特效、字体缓存与打包。",
                "lesson2_complete.py",
                zip_paths(SOURCE, lesson_paths("lesson2_complete.py")),
            )

        db.commit()
        print("种子数据已写入：teacher/teacher123, student/student123")
        print(f"示例目录：{DEMO}")
        if SOURCE.is_dir():
            print(f"已导入星际保卫战样例：{SOURCE}")
        else:
            print("未找到星际保卫战源码，仅导入自带示例。")
    finally:
        db.close()


if __name__ == "__main__":
    main()
