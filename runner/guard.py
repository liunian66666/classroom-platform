"""In-process guard installed into every untrusted Python run.

This is a teaching-grade defense, not a security boundary. Production must
use a container/microVM with no network namespace access.
"""
from __future__ import annotations

import builtins
import socket


class SandboxViolation(RuntimeError):
    pass


def _blocked(*_args, **_kwargs):
    raise SandboxViolation("平台运行器已禁用网络访问")


def install() -> None:
    socket.socket = _blocked  # type: ignore[assignment]
    socket.create_connection = _blocked  # type: ignore[assignment]
    socket.getaddrinfo = _blocked  # type: ignore[assignment]
    socket.gethostbyname = _blocked  # type: ignore[assignment]

    original_open = builtins.open

    def guarded_open(file, mode="r", *args, **kwargs):
        if isinstance(file, (str, bytes)) and str(file).startswith(("/etc/shadow", "C:\\Windows\\System32\\config")):
            raise SandboxViolation("禁止读取敏感系统文件")
        return original_open(file, mode, *args, **kwargs)

    builtins.open = guarded_open  # type: ignore[assignment]
