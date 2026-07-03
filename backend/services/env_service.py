"""Minimal local .env reader without mutating process-wide environment."""

from __future__ import annotations

import os
from pathlib import Path

from backend.config import APP_ROOT


def env_path() -> str:
    return os.path.join(APP_ROOT, ".env")


def get_env_value(name: str, default: str = "") -> str:
    """Read one value, preferring an explicit process environment variable."""
    process_value = os.environ.get(name)
    if process_value is not None:
        return process_value.strip()

    path = Path(env_path())
    if not path.is_file():
        return default
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return default
    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key.strip() != name:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        return value.strip()
    return default
