"""Project manifest parsing and environment detection."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import yaml


class ManifestError(ValueError):
    pass


ENV_FILES = (
    "Dockerfile",
    "requirements.txt",
    "pyproject.toml",
    "environment.yml",
    "Pipfile",
    "Pipfile.lock",
    "apt.txt",
    "postBuild",
    "start",
    "package.json",
)


@dataclass
class Manifest:
    mode: str = "platform"
    entry: str = "main.py"
    preview: str = "log"
    description: str = ""
    resources: dict = field(default_factory=dict)
    detected_env_files: list[str] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps(
            {
                "mode": self.mode,
                "entry": self.entry,
                "preview": self.preview,
                "description": self.description,
                "resources": self.resources,
                "detected_env_files": self.detected_env_files,
            },
            ensure_ascii=False,
        )

    @classmethod
    def from_json(cls, value: str) -> "Manifest":
        data = json.loads(value or "{}")
        return cls(
            mode=data.get("mode", "platform"),
            entry=data.get("entry", "main.py"),
            preview=data.get("preview", "log"),
            description=data.get("description", ""),
            resources=data.get("resources", {}),
            detected_env_files=data.get("detected_env_files", []),
        )


def load_manifest(source_dir: Path) -> Manifest:
    manifest = Manifest()
    path = source_dir / "project.yaml"
    if path.is_file():
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise ManifestError(f"project.yaml 解析失败: {exc}") from exc
        if not isinstance(raw, dict):
            raise ManifestError("project.yaml 顶层必须是映射")
        mode = str(raw.get("mode", "platform"))
        if mode not in {"platform", "self"}:
            raise ManifestError("mode 只能是 platform 或 self")
        manifest.mode = mode
        manifest.entry = str(raw.get("entry", manifest.entry))
        manifest.preview = str(raw.get("preview", manifest.preview))
        manifest.description = str(raw.get("description", ""))
        resources = raw.get("resources", {})
        manifest.resources = resources if isinstance(resources, dict) else {}

    if manifest.mode == "self":
        manifest.detected_env_files = [
            name for name in ENV_FILES if (source_dir / name).is_file()
        ]

    if manifest.preview not in {"log", "pygame", "static"}:
        raise ManifestError("preview 只能是 log、pygame 或 static")

    entry = (source_dir / manifest.entry).resolve()
    if source_dir.resolve() not in entry.parents and entry != source_dir.resolve():
        raise ManifestError("entry 不允许指向项目目录之外")
    if manifest.mode == "platform" and not entry.is_file():
        python_files = sorted(
            p for p in source_dir.rglob("*.py") if "site-packages" not in p.parts
        )
        if python_files:
            manifest.entry = str(python_files[0].relative_to(source_dir)).replace("\\", "/")
    return manifest


def suggest_dockerfile(manifest: Manifest) -> str:
    detected = set(manifest.detected_env_files)
    lines = ["# 由平台根据 project.yaml 与检测到的配置文件生成，仅作构建建议"]
    if "Dockerfile" in detected:
        lines.append("# 项目自带 Dockerfile，repo2docker/buildpacks 将直接使用它。")
        return "\n".join(lines)
    lines.append("FROM python:3.12-slim")
    lines.append("WORKDIR /app")
    if "apt.txt" in detected:
        lines.append("# apt.txt 中的包应由构建器安装")
    if "requirements.txt" in detected:
        lines += ["COPY requirements.txt .", "RUN pip install -r requirements.txt"]
    elif "pyproject.toml" in detected:
        lines += ["COPY pyproject.toml .", "RUN pip install ."]
    elif "environment.yml" in detected:
        lines.append("# environment.yml 由 repo2docker 的 conda buildpack 处理")
    elif "Pipfile" in detected:
        lines.append("# Pipfile/Pipfile.lock 由 repo2docker 的 pipenv buildpack 处理")
    lines += ["COPY . .", f'CMD ["python", "{manifest.entry}"]']
    return "\n".join(lines)
