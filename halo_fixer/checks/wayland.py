"""Wayland / session environment checks."""

from __future__ import annotations

import os
from pathlib import Path

from halo_fixer.display_util import desktop_environment, session_type
from halo_fixer.models import CheckResult, DiagnosisContext, Severity
from halo_fixer.util import home, which

SECTION = "Wayland"


def run_checks(ctx: DiagnosisContext) -> None:
    st = session_type()
    de = desktop_environment()
    ctx.meta["session_type"] = st
    ctx.meta["desktop"] = de

    ctx.add(
        CheckResult(
            id="wayland.session",
            section=SECTION,
            severity=Severity.OK if st in ("wayland", "x11") else Severity.WARN,
            message=f"Session: {st} ({de})",
            details=f"WAYLAND_DISPLAY={os.environ.get('WAYLAND_DISPLAY', '')!r} "
            f"DISPLAY={os.environ.get('DISPLAY', '')!r}",
        )
    )

    gamescope = which("gamescope")
    ctx.meta["gamescope"] = bool(gamescope)
    if gamescope:
        ctx.add(
            CheckResult(
                id="wayland.gamescope",
                section=SECTION,
                severity=Severity.OK,
                message=f"gamescope available: {gamescope}",
            )
        )
    else:
        ctx.add(
            CheckResult(
                id="wayland.gamescope",
                section=SECTION,
                severity=Severity.INFO,
                message="gamescope not installed (useful for 4K/5K + Wayland caps)",
                fix_id="fix.gamescope",
            )
        )

    # Bad global env
    sdl = os.environ.get("SDL_VIDEODRIVER", "")
    if sdl.lower() == "wayland":
        ctx.add(
            CheckResult(
                id="wayland.sdl",
                section=SECTION,
                severity=Severity.FAIL,
                message="SDL_VIDEODRIVER=wayland is set globally (breaks Halo login for many players)",
                details="Unset globally or use launch option: unset SDL_VIDEODRIVER; %command%",
                fix_id="fix.launch_options",
            )
        )
        ctx.meta["sdl_wayland_global"] = True
    elif sdl:
        ctx.add(
            CheckResult(
                id="wayland.sdl",
                section=SECTION,
                severity=Severity.INFO,
                message=f"SDL_VIDEODRIVER={sdl}",
            )
        )

    if os.environ.get("PROTON_ENABLE_WAYLAND") == "1":
        ctx.add(
            CheckResult(
                id="wayland.proton_wayland",
                section=SECTION,
                severity=Severity.WARN,
                message="PROTON_ENABLE_WAYLAND=1 set globally — only use with a known-good GE-Proton HDR setup",
            )
        )

    # environment.d scan
    env_hits: list[str] = []
    for conf in sorted((home() / ".config/environment.d").glob("*.conf")):
        try:
            text = conf.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for key in ("SDL_VIDEODRIVER", "PROTON_ENABLE_WAYLAND", "GDK_BACKEND", "QT_QPA_PLATFORM"):
            if key in text:
                env_hits.append(f"{conf.name}: mentions {key}")
    etc = Path("/etc/environment")
    if etc.is_file():
        try:
            text = etc.read_text(encoding="utf-8", errors="replace")
            for key in ("SDL_VIDEODRIVER", "PROTON_ENABLE_WAYLAND"):
                if key in text:
                    env_hits.append(f"/etc/environment: mentions {key}")
        except OSError:
            pass

    if env_hits:
        ctx.add(
            CheckResult(
                id="wayland.env_dropins",
                section=SECTION,
                severity=Severity.WARN,
                message="Environment drop-ins may force display backends",
                details="\n".join(env_hits),
                fix_id="fix.env_sdl",
            )
        )

    if st == "wayland" and any(
        d.get("vendor") == "nvidia" for d in ctx.meta.get("gpus", [])
    ):
        ctx.add(
            CheckResult(
                id="wayland.nvidia",
                section=SECTION,
                severity=Severity.INFO,
                message="NVIDIA + Wayland: prefer unset SDL_VIDEODRIVER for Halo; HDR path is fragile",
            )
        )
