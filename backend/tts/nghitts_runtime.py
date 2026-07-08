"""Runtime discovery helpers for the separated local NghiTTS engine."""

from __future__ import annotations

import os
import subprocess
import sys
from functools import lru_cache
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_ROOT = PROJECT_ROOT / "runtime" / "tts"
PIPER_RUNTIME_SCRIPT = RUNTIME_ROOT / "piper_runtime.py"
RUNTIME_PYTHON_ENV = "NGHITTS_PIPER_PYTHON"


def find_nghitts_runtime_python() -> str | None:
    for candidate in _runtime_python_candidates():
        candidate_path = Path(candidate)
        if candidate_path.is_file() and _is_inside_project_root(candidate_path):
            return str(candidate)
    return None


@lru_cache(maxsize=1)
def is_nghitts_runtime_available() -> bool:
    python_exe = find_nghitts_runtime_python()
    if not python_exe or not PIPER_RUNTIME_SCRIPT.is_file():
        return False
    cmd = [
        python_exe,
        "-X",
        "utf8",
        str(PIPER_RUNTIME_SCRIPT),
        "--check-runtime",
    ]
    try:
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            timeout=20,
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except Exception:
        return False
    return result.returncode == 0


def _runtime_python_candidates() -> list[str]:
    candidates: list[str] = []
    env_python = os.environ.get(RUNTIME_PYTHON_ENV, "").strip()
    if env_python and _is_inside_project_root(Path(env_python)):
        candidates.append(env_python)

    if os.name == "nt":
        candidates.extend(
            [
                str(RUNTIME_ROOT / "piper" / ".venv" / "Scripts" / "python.exe"),
                str(RUNTIME_ROOT / "piper" / "venv" / "Scripts" / "python.exe"),
                str(RUNTIME_ROOT / ".venv" / "Scripts" / "python.exe"),
                str(PROJECT_ROOT / "venv" / "Scripts" / "python.exe"),
            ]
        )
    else:
        candidates.extend(
            [
                str(RUNTIME_ROOT / "piper" / ".venv" / "bin" / "python"),
                str(RUNTIME_ROOT / "piper" / "venv" / "bin" / "python"),
                str(RUNTIME_ROOT / ".venv" / "bin" / "python"),
                str(PROJECT_ROOT / "venv" / "bin" / "python"),
            ]
        )

    current = Path(sys.executable)
    if current.name.lower().startswith("python") and _is_inside_project_root(current):
        candidates.append(str(current))
    return _dedupe(candidates)


def _is_inside_project_root(path: Path) -> bool:
    try:
        path.resolve().relative_to(PROJECT_ROOT.resolve())
    except Exception:
        return False
    return True


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        key = value.lower() if os.name == "nt" else value
        if key in seen:
            continue
        seen.add(key)
        result.append(value)
    return result
