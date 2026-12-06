"""Artifact storage and safe ZIP handling."""
from __future__ import annotations

import hashlib
import io
import stat
import zipfile
from pathlib import Path

from .config import MAX_FILES, MAX_UPLOAD_BYTES, STORAGE_DIR


class ArtifactError(ValueError):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def artifact_path(sha256: str) -> Path:
    directory = STORAGE_DIR / "submissions" / sha256[:2]
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"{sha256}.zip"


def store_artifact(data: bytes) -> tuple[str, str]:
    digest = sha256_bytes(data)
    path = artifact_path(digest)
    if not path.exists():
        path.write_bytes(data)
    return str(path), digest


def _safe_member_name(name: str) -> str:
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or ":" in normalized.split("/")[0]:
        raise ArtifactError(f"不允许绝对路径: {name}")
    parts = []
    for part in normalized.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            raise ArtifactError(f"不允许目录穿越: {name}")
        parts.append(part)
    if not parts:
        raise ArtifactError(f"空路径: {name}")
    return "/".join(parts)


def safe_extract(zip_bytes: bytes, dest: Path) -> list[Path]:
    """Extract a ZIP while rejecting path traversal, symlinks and zip bombs."""
    dest.mkdir(parents=True, exist_ok=True)
    root = dest.resolve()
    extracted: list[Path] = []
    total_uncompressed = 0

    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        infos = archive.infolist()
        if len(infos) > MAX_FILES:
            raise ArtifactError(f"文件数超过限制 {MAX_FILES}")
        for info in infos:
            mode = stat.S_IFMT(info.external_attr >> 16)
            if mode == stat.S_IFLNK:
                raise ArtifactError(f"不允许符号链接: {info.filename}")
            name = _safe_member_name(info.filename)
            if info.file_size > MAX_UPLOAD_BYTES:
                raise ArtifactError(f"单文件过大: {name}")
            if info.file_size > 1024 * 1024 and info.file_size > 100 * max(info.compress_size, 1):
                raise ArtifactError(f"疑似解压炸弹: {name}")
            total_uncompressed += info.file_size
            if total_uncompressed > MAX_UPLOAD_BYTES * 4:
                raise ArtifactError("解压后总大小超过限制")
            target = (root / name).resolve()
            if root not in target.parents and target != root:
                raise ArtifactError(f"非法目标路径: {name}")
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, target.open("wb") as sink:
                while chunk := source.read(64 * 1024):
                    sink.write(chunk)
            extracted.append(target)
    return extracted


def screenshot_path(submission_id: int) -> Path:
    directory = STORAGE_DIR / "screenshots"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"submission-{submission_id}.png"


PLACEHOLDER_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc``\x00"
    b"\x00\x00\x02\x00\x01\xe2!\xbc3\x00\x00\x00\x00IEND\xaeB`\x82"
)


def ensure_screenshot(submission_id: int, source_dir: Path) -> str:
    """Use an uploaded screenshot when present, otherwise a tiny placeholder."""
    target = screenshot_path(submission_id)
    for candidate in ("screenshot.png", "preview.png", "screenshot.jpg"):
        found = source_dir / candidate
        if found.is_file():
            target.write_bytes(found.read_bytes())
            return str(target)
    target.write_bytes(PLACEHOLDER_PNG)
    return str(target)
