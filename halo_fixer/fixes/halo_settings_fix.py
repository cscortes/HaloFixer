"""SpecControlSettings.json and language_selection.bin fixes."""

from __future__ import annotations

import shutil
from datetime import datetime, timezone
from pathlib import Path

from halo_fixer.halo_settings import (
    apply_patch,
    load_settings,
    mismatched_fps_cap,
    mismatched_native_resolution,
    recommended_patch_for_fps_cap,
    recommended_patch_for_heavy_display,
    recommended_patch_for_native_resolution,
    recommended_patch_for_window_geometry,
    stale_window_geometry,
)
from halo_fixer.fix_ids import registerable_fix_ids
from halo_fixer.models import DiagnosisContext, Fix
from halo_fixer.steam_paths import preferred_steam, halo_settings_dir
from halo_fixer.util import steam_or_halo_running


def _backup(path: Path) -> Path:
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    bak = path.with_suffix(path.suffix + f".bak.{ts}")
    shutil.copy2(path, bak)
    print(f"  backup: {bak}")
    return bak


def register(ctx: DiagnosisContext) -> None:
    needed = registerable_fix_ids(ctx)
    installs = ctx.meta.get("_steam_installs") or []
    steam = preferred_steam(installs) if installs else preferred_steam()
    if not steam:
        return

    if "fix.spec_settings" in needed:

        def apply_spec() -> tuple[bool, str]:
            running = steam_or_halo_running()
            if running:
                return False, f"Close Steam/Halo first (running: {', '.join(running)})"
            path_str = ctx.meta.get("spec_control_path")
            if not path_str:
                return False, "SpecControlSettings.json path unknown"
            path = Path(path_str)
            if not path.is_file():
                return False, f"Missing {path}"
            settings = load_settings(path.parent)
            patch = ctx.meta.get("spec_settings_patch") or recommended_patch_for_heavy_display(
                settings
            )
            if not patch:
                return (
                    True,
                    "Already optimal — no SpecControlSettings keys need patching "
                    "(ultrawide resolution is left alone; HDR/RT/FPS already fine)",
                )
            print(f"  patch => {patch}")
            _backup(path)
            ok, msg, applied = apply_patch(path, patch)
            return ok, msg if ok else msg

        ctx.register_fix(
            Fix(
                id="fix.spec_settings",
                title="Patch SpecControlSettings.json (1440p / HDR off / FPS / RT)",
                description="Backs up and edits recognized in-game graphics keys only.",
                apply=apply_spec,
                requires_steam_closed=True,
            )
        )

    if "fix.window_geometry" in needed:

        def apply_window_geometry() -> tuple[bool, str]:
            running = steam_or_halo_running()
            if running:
                return False, f"Close Steam/Halo first (running: {', '.join(running)})"
            path_str = ctx.meta.get("spec_control_path")
            if not path_str:
                return False, "SpecControlSettings.json path unknown"
            path = Path(path_str)
            if not path.is_file():
                return False, f"Missing {path}"
            displays = ctx.meta.get("displays") or []
            settings = load_settings(path.parent)
            patch = ctx.meta.get("window_geometry_patch")
            if not patch:
                if not stale_window_geometry(settings, displays):
                    return True, "Already fine — window geometry no longer looks stale"
                patch = recommended_patch_for_window_geometry(settings, displays)
            if not patch:
                return True, "Already fine — no recognized patchable keys needed changing"
            print(f"  patch => {patch}")
            _backup(path)
            ok, msg, applied = apply_patch(path, patch)
            return ok, msg if ok else msg

        ctx.register_fix(
            Fix(
                id="fix.window_geometry",
                title="Reset stale saved window position/size",
                description=(
                    "Backs up SpecControlSettings.json and resets the cached window "
                    "position (and, if mismatched, the windowed resolution) to values "
                    "that match your currently-connected display(s) — fixes Windowed/"
                    "Borderless mode silently placing or sizing the window off-screen."
                ),
                apply=apply_window_geometry,
                requires_steam_closed=True,
            )
        )

    if "fix.native_resolution" in needed:

        def apply_native_resolution() -> tuple[bool, str]:
            running = steam_or_halo_running()
            if running:
                return False, f"Close Steam/Halo first (running: {', '.join(running)})"
            path_str = ctx.meta.get("spec_control_path")
            if not path_str:
                return False, "SpecControlSettings.json path unknown"
            path = Path(path_str)
            if not path.is_file():
                return False, f"Missing {path}"
            displays = ctx.meta.get("displays") or []
            preferred_output = ctx.meta.get("gamescope_preferred_output")
            settings = load_settings(path.parent)
            patch = ctx.meta.get("native_resolution_patch")
            if not patch:
                if not mismatched_native_resolution(
                    settings, displays, preferred_output=preferred_output
                ):
                    return True, "Already fine — Spec resolution matches the play display"
                patch = recommended_patch_for_native_resolution(
                    settings, displays, preferred_output=preferred_output
                )
            if not patch:
                return True, "Already fine — no recognized patchable keys needed changing"
            print(f"  patch => {patch}")
            _backup(path)
            ok, msg, applied = apply_patch(path, patch)
            return ok, msg if ok else msg

        ctx.register_fix(
            Fix(
                id="fix.native_resolution",
                title="Restore Spec to a stable native window (scale-capped on heavy UW)",
                description=(
                    "Backs up SpecControlSettings.json and sets windowed resolution "
                    "(plus packed window_size and position) to the play display's native "
                    "mode, enables Borderless Fullscreen (window_mode=1). On heavy "
                    "ultrawides (e.g. 5120×1440), also caps resolution_scale to ~60% so "
                    "the panel fills without full-pixel lockups under Proton."
                ),
                apply=apply_native_resolution,
                requires_steam_closed=True,
            )
        )

    if "fix.fps_cap" in needed:

        def apply_fps_cap() -> tuple[bool, str]:
            running = steam_or_halo_running()
            if running:
                return False, f"Close Steam/Halo first (running: {', '.join(running)})"
            path_str = ctx.meta.get("spec_control_path")
            if not path_str:
                return False, "SpecControlSettings.json path unknown"
            path = Path(path_str)
            if not path.is_file():
                return False, f"Missing {path}"
            displays = ctx.meta.get("displays") or []
            preferred_output = ctx.meta.get("gamescope_preferred_output")
            settings = load_settings(path.parent)
            patch = ctx.meta.get("fps_cap_patch")
            if not patch:
                if not mismatched_fps_cap(settings, displays, preferred_output=preferred_output):
                    return True, "Already fine — FPS cap no longer looks mismatched"
                patch = recommended_patch_for_fps_cap(
                    settings, displays, preferred_output=preferred_output
                )
            if not patch:
                return True, "Already fine — no recognized patchable keys needed changing"
            print(f"  patch => {patch}")
            _backup(path)
            ok, msg, applied = apply_patch(path, patch)
            return ok, msg if ok else msg

        ctx.register_fix(
            Fix(
                id="fix.fps_cap",
                title="Cap FPS to the actual display's refresh rate",
                description=(
                    "Backs up SpecControlSettings.json and lowers the max (and, if "
                    "needed, min) FPS cap to match the refresh rate of the display "
                    "Halo actually runs on — fixes a cap left over from a different, "
                    "higher-refresh monitor (e.g. 165Hz laptop panel vs. a 120Hz "
                    "external display), which can cause frame-pacing/present-timing "
                    "issues or contribute to lockups under sustained load."
                ),
                apply=apply_fps_cap,
                requires_steam_closed=True,
            )
        )

    if "fix.language" in needed:

        def apply_lang() -> tuple[bool, str]:
            running = steam_or_halo_running()
            if running:
                return False, f"Close Steam/Halo first (running: {', '.join(running)})"
            sdir = halo_settings_dir(steam.libraries)
            if not sdir:
                return False, "Settings dir not found"
            lang = sdir / "language_selection.bin"
            if not lang.is_file():
                return True, "Already gone — language_selection.bin not present"
            _backup(lang)
            lang.unlink()
            return (
                True,
                "Deleted language_selection.bin — set Halo language to English in Steam and relaunch",
            )

        ctx.register_fix(
            Fix(
                id="fix.language",
                title="Remove bad language_selection.bin",
                description="Deletes the language file (backed up). Set Steam language to English.",
                apply=apply_lang,
                requires_steam_closed=True,
            )
        )
