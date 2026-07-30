"""NVIDIA PowerMizer / GameMode helpers for Halo on hybrid laptops."""

from __future__ import annotations

import configparser
from pathlib import Path
from typing import Any

from halo_fixer.util import run, which

# NV_CTRL_GPU_POWER_MIZER_MODE
POWERMIZER_ADAPTIVE = 0
POWERMIZER_PREFER_MAXIMUM = 1
POWERMIZER_AUTO = 2

POWERMIZER_LABELS: dict[int, str] = {
    POWERMIZER_ADAPTIVE: "Adaptive",
    POWERMIZER_PREFER_MAXIMUM: "Prefer Maximum Performance",
    POWERMIZER_AUTO: "Auto (Prefer Consistent Performance)",
}

GAMEMODE_INI_USER = Path.home() / ".config" / "gamemode.ini"
# GameMode treats $HOME/.config as "unsafe" — [gpu] options there are IGNORED.
# Prefer Maximum / overclocks must live in the system config:
GAMEMODE_INI_SYSTEM = Path("/etc/gamemode.ini")


def powermizer_label(mode: int | None) -> str:
    if mode is None:
        return "unknown"
    return POWERMIZER_LABELS.get(mode, f"mode {mode}")


def query_powermizer_mode(*, timeout: float = 8) -> int | None:
    """Return current GPUPowerMizerMode via nvidia-settings, or None if unavailable."""
    if not which("nvidia-settings"):
        return None
    proc = run(
        ["nvidia-settings", "-q", "GPUPowerMizerMode", "-t"],
        timeout=timeout,
    )
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    if proc.returncode != 0 or not out:
        return None
    # nvidia-settings -t may print just "0" or multiple lines; take first int token.
    for token in out.replace("\n", " ").split():
        if token.lstrip("-").isdigit():
            return int(token)
    return None


def set_powermizer_mode(mode: int = POWERMIZER_PREFER_MAXIMUM, *, timeout: float = 8) -> tuple[bool, str]:
    """Set GPUPowerMizerMode for gpu:0.

    Returns (ok, message). On many laptop NVIDIA GPUs with fine-grained Dynamic
    Power Management, NV-CONTROL accepts the assign but readback stays Adaptive —
    that is reported as failure with an explanatory message (not a crash).
    """
    if not which("nvidia-settings"):
        return False, "nvidia-settings not found"
    if mode not in POWERMIZER_LABELS:
        return False, f"Unsupported PowerMizer mode {mode}"
    current = query_powermizer_mode(timeout=timeout)
    if current == mode:
        return True, f"Already {powermizer_label(mode)} ({mode})"
    attr = f"[gpu:0]/GPUPowerMizerMode={mode}"
    proc = run(["nvidia-settings", "-a", attr], timeout=timeout)
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    if proc.returncode != 0:
        return False, out or f"nvidia-settings exited {proc.returncode}"
    new = query_powermizer_mode(timeout=timeout)
    if new == mode:
        return True, f"Set GPUPowerMizerMode={mode} ({powermizer_label(mode)})"
    # Phantom assign: common on Optimus / NVreg_DynamicPowerManagement laptops.
    return (
        False,
        f"nvidia-settings accepted GPUPowerMizerMode={mode} but readback is still "
        f"{powermizer_label(new)} ({new}). On this laptop GPU, NV-CONTROL PowerMizer "
        f"is effectively a no-op under Dynamic Power Management — Prefer Maximum cannot "
        f"be forced from userspace this way.",
    )


def read_gamemode_powermizer(path: Path | None = None) -> int | None:
    """Return nv_powermizer_mode from a gamemode.ini, or None if unset/unreadable."""
    ini = path or GAMEMODE_INI_SYSTEM
    if not ini.is_file():
        return None
    cp = configparser.ConfigParser()
    try:
        cp.read(ini, encoding="utf-8")
    except (OSError, configparser.Error):
        return None
    if not cp.has_section("gpu") or not cp.has_option("gpu", "nv_powermizer_mode"):
        return None
    raw = cp.get("gpu", "nv_powermizer_mode", fallback="").strip()
    if raw.lstrip("-").isdigit():
        return int(raw)
    return None


def gamemode_powermizer_effective() -> tuple[int | None, str]:
    """Return (mode, source_note) for the config GameMode will actually honor.

    User ~/.config/gamemode.ini [gpu] is ignored by GameMode ("unsafe").
    """
    sys_mode = read_gamemode_powermizer(GAMEMODE_INI_SYSTEM)
    if sys_mode is not None:
        return sys_mode, str(GAMEMODE_INI_SYSTEM)
    user_mode = read_gamemode_powermizer(GAMEMODE_INI_USER)
    if user_mode is not None:
        return None, (
            f"{GAMEMODE_INI_USER} has nv_powermizer_mode={user_mode} but GameMode "
            "ignores [gpu] in user config (unsafe) — needs /etc/gamemode.ini"
        )
    return None, "not set in /etc/gamemode.ini"


def ensure_gamemode_powermizer(
    mode: int = POWERMIZER_PREFER_MAXIMUM,
    path: Path | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    """Ensure /etc/gamemode.ini asks GameMode to set NVIDIA PowerMizer on game start.

    ``[gpu]`` settings in ``~/.config/gamemode.ini`` are ignored by GameMode; this
    writes the system file via ``sudo tee``. Idempotent when already correct.
    """
    import subprocess
    from io import StringIO

    ini = path or GAMEMODE_INI_SYSTEM
    cp = configparser.ConfigParser()
    if ini.is_file():
        try:
            cp.read(ini, encoding="utf-8")
        except (OSError, configparser.Error) as e:
            return False, f"Failed to read {ini}: {e}", {}

    if not cp.has_section("gpu"):
        cp.add_section("gpu")

    applied: dict[str, Any] = {}
    want_apply = "accept-responsibility"
    current_apply = cp.get("gpu", "apply_gpu_optimisations", fallback="").strip()
    if current_apply != want_apply:
        cp.set("gpu", "apply_gpu_optimisations", want_apply)
        applied["apply_gpu_optimisations"] = want_apply

    current_mode = cp.get("gpu", "nv_powermizer_mode", fallback="").strip()
    if current_mode != str(mode):
        cp.set("gpu", "nv_powermizer_mode", str(mode))
        applied["nv_powermizer_mode"] = mode

    if not cp.has_option("gpu", "gpu_device"):
        cp.set("gpu", "gpu_device", "0")
        applied["gpu_device"] = "0"

    if not applied and ini.is_file():
        return (
            True,
            f"Already configured: {ini} nv_powermizer_mode={mode} "
            f"({powermizer_label(mode)})",
            {},
        )

    buf = StringIO()
    buf.write(
        "; Written/updated by HaloFixer — NVIDIA PowerMizer for gamemoderun\n"
        "; [gpu] MUST be here (/etc/gamemode.ini). User ~/.config is ignored for [gpu].\n"
    )
    cp.write(buf)
    body = buf.getvalue()

    # Tests / non-root writable paths: write directly.
    if path is not None and path != GAMEMODE_INI_SYSTEM:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")
        except OSError as e:
            return False, f"Failed to write {path}: {e}", {}
        return (
            True,
            f"Updated {path}: {', '.join(f'{k}={v}' for k, v in applied.items())}",
            applied,
        )

    print(f"  $ sudo tee {ini}")
    try:
        proc = subprocess.run(
            ["sudo", "tee", str(ini)],
            input=body,
            text=True,
            timeout=60,
            capture_output=True,
        )
    except Exception as e:  # noqa: BLE001
        return False, str(e), {}
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        return False, f"sudo tee {ini} failed: {err or proc.returncode}", {}

    # Drop a pointer in user config so we don't keep a misleading [gpu] there.
    _annotate_user_gamemode_ini(mode)

    return (
        True,
        f"Updated {ini}: {', '.join(f'{k}={v}' for k, v in applied.items()) or 'verified'}",
        applied or {"nv_powermizer_mode": mode},
    )


def _annotate_user_gamemode_ini(mode: int) -> None:
    """Remove ineffective [gpu] from user config; leave a comment pointing at /etc."""
    ini = GAMEMODE_INI_USER
    note = (
        "; HaloFixer: [gpu] in this file is IGNORED by GameMode (unsafe user config).\n"
        f"; Effective NVIDIA PowerMizer pin lives in {GAMEMODE_INI_SYSTEM} "
        f"(nv_powermizer_mode={mode}).\n"
    )
    if not ini.is_file():
        try:
            ini.parent.mkdir(parents=True, exist_ok=True)
            ini.write_text(note, encoding="utf-8")
        except OSError:
            pass
        return
    try:
        text = ini.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return
    # Strip an existing [gpu] section we may have written earlier.
    lines = text.splitlines(keepends=True)
    out: list[str] = []
    skip = False
    for line in lines:
        stripped = line.strip()
        if stripped.lower().startswith("[gpu]"):
            skip = True
            continue
        if skip and stripped.startswith("[") and stripped.endswith("]"):
            skip = False
        if skip:
            continue
        if "HaloFixer: [gpu] in this file is IGNORED" in line:
            continue
        out.append(line)
    new_text = note + "".join(out)
    try:
        ini.write_text(new_text, encoding="utf-8")
    except OSError:
        pass


def nvidia_powerd_active() -> bool | None:
    """True/False if systemctl knows nvidia-powerd; None if systemctl missing."""
    if not which("systemctl"):
        return None
    proc = run(["systemctl", "is-active", "nvidia-powerd"], timeout=5)
    out = (proc.stdout or "").strip().lower()
    if out == "active":
        return True
    if out in ("inactive", "failed", "dead"):
        return False
    return None
