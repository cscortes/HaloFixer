"""Subprocess and filesystem helpers."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Sequence


def which(cmd: str) -> str | None:
    return shutil.which(cmd)


def run(
    cmd: Sequence[str],
    *,
    timeout: float = 30,
    env: dict[str, str] | None = None,
    check: bool = False,
) -> subprocess.CompletedProcess[str]:
    merged = os.environ.copy()
    if env:
        merged.update(env)
    return subprocess.run(
        list(cmd),
        capture_output=True,
        text=True,
        timeout=timeout,
        env=merged,
        check=check,
    )


def run_ok(
    cmd: Sequence[str],
    *,
    timeout: float = 30,
    env: dict[str, str] | None = None,
) -> str:
    try:
        proc = run(cmd, timeout=timeout, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if proc.returncode != 0:
        return ""
    return (proc.stdout or "") + (proc.stderr or "")


def read_text(path: Path, default: str = "") -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return default


def process_running(names: Sequence[str]) -> list[str]:
    """Return matching running process names (best-effort via pgrep).

    Ignores this process and its parent so a command line that merely
    *mentions* ``HaloInfinite`` (diagnostics, ``--fix``, shells) does not
    falsely trip the closed-Steam gate.
    """
    found: list[str] = []
    if not which("pgrep"):
        return found
    ignore_pids = {os.getpid(), os.getppid()}
    for name in names:
        proc = run(["pgrep", "-af", name], timeout=5)
        if proc.returncode != 0 or not proc.stdout.strip():
            continue
        for line in proc.stdout.splitlines():
            parts = line.split(None, 1)
            if not parts:
                continue
            try:
                pid = int(parts[0])
            except ValueError:
                continue
            if pid in ignore_pids:
                continue
            cmd = parts[1] if len(parts) > 1 else ""
            if "pgrep" in cmd or "halo_fixer" in cmd or "steam_or_halo" in cmd:
                continue
            found.append(name)
            break
    return found


def rpm_verify(package: str) -> list[tuple[str, str]]:
    """Return (status_flags, path) pairs from `rpm -V package` (e.g. missing/corrupt files)."""
    if not which("rpm"):
        return []
    proc = run(["rpm", "-V", package], timeout=30)
    out = (proc.stdout or "") + (proc.stderr or "")
    results: list[tuple[str, str]] = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        results.append((parts[0], parts[-1]))
    return results


def rpm_missing_files(package: str) -> list[str]:
    return [path for flags, path in rpm_verify(package) if flags == "missing"]


def steam_or_halo_running() -> list[str]:
    return process_running(
        [
            "steam$",
            "steamwebhelper",
            "HaloInfinite",
            "com.valvesoftware.Steam",
        ]
    )


def home() -> Path:
    return Path.home()


def expand(path: str | Path) -> Path:
    return Path(os.path.expanduser(str(path))).resolve()
