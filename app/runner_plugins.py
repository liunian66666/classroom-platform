"""Preview-type plugins for the runner.

Adding a new preview mode only requires registering a function that mutates
the child process environment.
"""
from __future__ import annotations

from collections.abc import Callable

PLUGINS: dict[str, Callable[[dict[str, str]], None]] = {}


def register(name: str):
    def decorator(func: Callable[[dict[str, str]], None]):
        PLUGINS[name] = func
        return func

    return decorator


@register("log")
def _log(_env: dict[str, str]) -> None:
    return None


@register("pygame")
def _pygame(env: dict[str, str]) -> None:
    env["SDL_VIDEODRIVER"] = "dummy"
    env["SDL_AUDIODRIVER"] = "dummy"


@register("static")
def _static(_env: dict[str, str]) -> None:
    return None


def apply(preview: str, env: dict[str, str]) -> None:
    PLUGINS.get(preview, _log)(env)
