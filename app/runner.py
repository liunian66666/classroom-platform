"""Background run/build workers.

The MVP uses an in-process thread pool. The same job functions are intended to
be moved to separate worker processes/containers in production.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sqlalchemy import select

from .config import (
    BUILD_TIMEOUT_SECONDS,
    MAX_OUTPUT_CHARS,
    RUN_TIMEOUT_SECONDS,
    STORAGE_DIR,
)
from .db import SessionLocal
from .manifest import Manifest, ManifestError, suggest_dockerfile
from .models import AuditLog, Build, Project, Run, Submission
from .runner_plugins import apply as apply_preview_plugin
from .storage import ArtifactError, ensure_screenshot, safe_extract

executor = ThreadPoolExecutor(max_workers=int(os.environ.get("CP_RUN_WORKERS", "2")))
RUNNER_DIR = Path(__file__).resolve().parent.parent / "runner"


def _clip(value: str) -> str:
    value = value or ""
    if len(value) <= MAX_OUTPUT_CHARS:
        return value
    return value[:MAX_OUTPUT_CHARS] + f"\n... [输出已截断，共 {len(value)} 字符]"


def _resolve_entry(source_dir: Path, entry: str) -> Path:
    target = (source_dir / entry).resolve()
    root = source_dir.resolve()
    if root not in target.parents and target != root:
        raise ArtifactError("入口文件越界")
    if not target.is_file():
        raise ArtifactError(f"入口文件不存在: {entry}")
    return target


def submit_run(run_id: int) -> None:
    executor.submit(execute_run, run_id)


def execute_run(run_id: int) -> None:
    db = SessionLocal()
    started = time.monotonic()
    run = db.get(Run, run_id)
    if run is None:
        db.close()
        return
    try:
        submission = db.get(Submission, run.submission_id)
        if submission is None:
            raise ArtifactError("提交记录不存在")
        project = db.get(Project, submission.project_id)
        if project is None:
            raise ArtifactError("项目不存在")
        manifest = Manifest.from_json(project.manifest)
        payload = Path(submission.artifact_path).read_bytes()

        with tempfile.TemporaryDirectory(prefix="cp-run-") as tmp_name:
            source_dir = Path(tmp_name)
            safe_extract(payload, source_dir)
            entry = _resolve_entry(source_dir, manifest.entry)

            env = os.environ.copy()
            env["PYTHONPATH"] = str(RUNNER_DIR) + os.pathsep + env.get("PYTHONPATH", "")
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            env["MPLBACKEND"] = "Agg"
            apply_preview_plugin(manifest.preview, env)

            result = subprocess.run(
                [sys.executable, str(entry)],
                cwd=source_dir,
                env=env,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=RUN_TIMEOUT_SECONDS,
            )
            run.stdout = _clip(result.stdout)
            run.stderr = _clip(result.stderr)
            run.exit_code = result.returncode
            run.status = "success" if result.returncode == 0 else "failed"
            if manifest.mode == "self":
                run.stderr += "\n[提示] 当前为本地演示环境；生产环境应使用构建出的自带依赖镜像。\n"
            run.screenshot_path = ensure_screenshot(submission.id, source_dir)
    except subprocess.TimeoutExpired:
        run.status = "timeout"
        run.stderr = _clip(f"运行超过 {RUN_TIMEOUT_SECONDS} 秒，已被终止。")
        run.exit_code = 124
    except (ArtifactError, ManifestError, OSError, ValueError) as exc:
        run.status = "failed"
        run.stderr = _clip(str(exc))
        run.exit_code = 1
    finally:
        run.duration_ms = int((time.monotonic() - started) * 1000)
        db.add(AuditLog(actor="runner", action="run", target=f"run:{run_id}"))
        db.commit()
        db.close()


def submit_build(build_id: int) -> None:
    executor.submit(execute_build, build_id)


def execute_build(build_id: int) -> None:
    db = SessionLocal()
    build = db.get(Build, build_id)
    if build is None:
        db.close()
        return
    try:
        submission = db.get(Submission, build.submission_id)
        if submission is None:
            raise ArtifactError("提交记录不存在")
        project = db.get(Project, submission.project_id)
        if project is None:
            raise ArtifactError("项目不存在")
        manifest = Manifest.from_json(project.manifest)
        payload = Path(submission.artifact_path).read_bytes()

        with tempfile.TemporaryDirectory(prefix="cp-build-") as tmp_name:
            source_dir = Path(tmp_name)
            safe_extract(payload, source_dir)
            detected = [name for name in manifest.detected_env_files if (source_dir / name).is_file()]
            dockerfile = suggest_dockerfile(manifest)
            output = STORAGE_DIR / "builds" / f"build-{build_id}-Dockerfile"
            output.write_text(dockerfile, encoding="utf-8")
            build.log = (
                f"模式: {manifest.mode}\n"
                f"检测到环境文件: {', '.join(detected) if detected else '无'}\n"
                f"入口: {manifest.entry}\n"
                f"建议 Dockerfile: {output}\n"
                f"说明: 本地演示不执行真实构建；生产环境由 repo2docker/buildpacks 完成。\n"
            )
            build.status = "ready" if detected or manifest.mode == "self" else "skipped"
            build.image_digest = None
    except (ArtifactError, ManifestError, OSError, ValueError) as exc:
        build.status = "failed"
        build.log = str(exc)
    finally:
        db.add(AuditLog(actor="builder", action="build", target=f"build:{build_id}"))
        db.commit()
        db.close()
