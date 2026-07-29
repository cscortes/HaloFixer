"""In-game SpecControlSettings / language checks."""

from __future__ import annotations

from pathlib import Path

from halo_fixer.halo_settings import (
    is_heavy_resolution,
    is_ultrawide,
    load_settings,
    mismatched_fps_cap,
    mismatched_native_resolution,
    recommended_patch_for_fps_cap,
    recommended_patch_for_heavy_display,
    recommended_patch_for_native_resolution,
    recommended_patch_for_window_geometry,
    stale_window_geometry,
    summary_lines,
)
from halo_fixer.models import CheckResult, DiagnosisContext, Severity
from halo_fixer.steam_paths import preferred_steam, halo_settings_dir

SECTION = "In-Game Settings"


def run_checks(ctx: DiagnosisContext) -> None:
    installs = ctx.meta.get("_steam_installs") or []
    steam = preferred_steam(installs) if installs else preferred_steam()
    if not steam:
        return

    settings_path = halo_settings_dir(steam.libraries)
    if settings_path is None:
        ctx.add(
            CheckResult(
                id="gamesettings.no_prefix",
                section=SECTION,
                severity=Severity.INFO,
                message="No compatdata prefix — in-game settings unavailable until first launch",
            )
        )
        ctx.set_verdict("in_game_settings", "unavailable (no prefix)")
        return

    ctx.meta["halo_settings_dir"] = str(settings_path)
    settings = load_settings(settings_path)
    ctx.meta["halo_settings_summary"] = summary_lines(settings)
    if settings.path:
        ctx.meta["spec_control_path"] = str(settings.path)
        ctx.meta["halo_settings_mapped"] = {k: str(v) for k, v in settings.mapped.items()}

    lines = summary_lines(settings)
    if not settings.path:
        ctx.add(
            CheckResult(
                id="gamesettings.missing",
                section=SECTION,
                severity=Severity.INFO,
                message="SpecControlSettings.json not found — launch Halo once and change a setting to generate it",
                details=f"Expected under {settings_path}",
            )
        )
        ctx.set_verdict("in_game_settings", "missing SpecControlSettings.json")
    else:
        ctx.add(
            CheckResult(
                id="gamesettings.summary",
                section=SECTION,
                severity=Severity.OK,
                message="Loaded SpecControlSettings.json",
                details="\n".join(lines),
            )
        )

    # Language
    lang = (settings.language or "").strip().lower()
    if lang and lang not in ("en", "eng", "english", ""):
        bad = lang in ("chs", "zh", "zh-cn", "zh_cn", "chinese") or "ch" == lang
        ctx.add(
            CheckResult(
                id="gamesettings.language",
                section=SECTION,
                severity=Severity.FAIL if bad or lang not in ("en", "eng") else Severity.WARN,
                message=f"language_selection.bin = {settings.language!r} (non-English can crash on load)",
                details="Set Steam game language to English and remove language_selection.bin if needed.",
                fix_id="fix.language",
            )
        )
    elif settings.language_path and settings.language_path.is_file():
        ctx.add(
            CheckResult(
                id="gamesettings.language",
                section=SECTION,
                severity=Severity.OK,
                message=f"Language selection: {settings.language!r}",
            )
        )

    if not settings.path:
        return

    w, h = settings.width, settings.height
    heavy = bool(w and h and is_heavy_resolution(w, h))
    ultrawide = bool(w and h and is_ultrawide(w, h))
    if heavy and ultrawide:
        # Keep native aspect (e.g. 5120×1440). Auto-patching to 2560×1440
        # would squash 32:9 → 16:9 under gamescope and can hang on first load.
        ctx.add(
            CheckResult(
                id="gamesettings.resolution",
                section=SECTION,
                severity=Severity.INFO,
                message=(
                    f"In-game resolution {w}x{h} is ultrawide/native — leaving aspect alone"
                ),
                details=(
                    "Pixel count is high for Proton, but this is a wide-aspect panel. "
                    "Do not force 2560×1440 (that breaks 21:9/32:9). Prefer Halo's "
                    "resolution-scale slider, or a smaller matching-aspect gamescope "
                    "size, if frames are too heavy."
                ),
            )
        )
        ctx.set_verdict("in_game_settings", f"{w}x{h} ultrawide")
    elif heavy:
        ctx.add(
            CheckResult(
                id="gamesettings.resolution",
                section=SECTION,
                severity=Severity.WARN,
                message=(
                    f"In-game resolution {w}x{h} is 4K/5K-class — likely too heavy "
                    "on a mid-range GPU under Proton"
                ),
                details="Recommend ~2560x1440 (or 1080p) internal.",
                fix_id="fix.spec_settings",
            )
        )
        ctx.set_verdict("in_game_settings", f"{w}x{h} native — too heavy")
    elif w and h:
        ctx.set_verdict("in_game_settings", f"{w}x{h}")
    else:
        ctx.set_verdict("in_game_settings", "loaded (resolution keys not mapped)")

    if settings.hdr_on:
        ctx.add(
            CheckResult(
                id="gamesettings.hdr",
                section=SECTION,
                severity=Severity.WARN,
                message="In-game HDR appears enabled — recommend OFF for Linux stability",
                fix_id="fix.spec_settings",
            )
        )

    fps = settings.fps_max
    if fps is not None and (fps <= 0 or fps > 200):
        ctx.add(
            CheckResult(
                id="gamesettings.fps",
                section=SECTION,
                severity=Severity.WARN,
                message=f"Max FPS setting looks uncapped/high ({fps})",
                fix_id="fix.spec_settings",
            )
        )

    displays = ctx.meta.get("displays") or []
    preferred_output = ctx.meta.get("gamescope_preferred_output")
    native_mismatch = mismatched_native_resolution(
        settings, displays, preferred_output=preferred_output
    )
    if native_mismatch:
        cur_w, cur_h, target = native_mismatch
        tw = int(target["width"])
        th = int(target["height"])
        target_name = target.get("name", "the display you play on")
        ctx.add(
            CheckResult(
                id="gamesettings.native_resolution",
                section=SECTION,
                severity=Severity.WARN,
                message=(
                    f"In-game resolution {cur_w}x{cur_h} does not match "
                    f"{target_name}'s native {tw}x{th}"
                ),
                details=(
                    "Halo caches windowed/borderless size in SpecControlSettings.json. "
                    "Cycling resolutions in-menu under Proton/DXVK often leaves a "
                    "non-mode size (e.g. 2560×1371) — and full-native / even ~70% scale "
                    "on a heavy ultrawide (5120×1440) has busy-spin locked this hybrid "
                    "NVIDIA setup without gamescope. Prefer a native window at "
                    "resolution scale ≤~60%, with Borderless Fullscreen enabled "
                    "(window_mode=1; 0 is windowed), and don't flip resolution "
                    "presets live."
                ),
                fix_id="fix.native_resolution",
            )
        )
        ctx.meta["native_resolution_patch"] = recommended_patch_for_native_resolution(
            settings, displays, preferred_output=preferred_output
        )

    fps_mismatch = mismatched_fps_cap(settings, displays, preferred_output=preferred_output)
    if fps_mismatch:
        cap, target, other_match = fps_mismatch
        target_name = target.get("name", "the display you play on")
        target_refresh = int(target["refresh_hz"])
        details = [
            f"FPS cap is set to {cap}, but {target_name} only refreshes at {target_refresh}Hz."
        ]
        if other_match:
            details.append(
                f"{cap} matches {other_match.get('name')}'s refresh rate "
                f"({int(other_match['refresh_hz'])}Hz) almost exactly — this looks like the cap "
                f"was set (or left over) from gaming on that other monitor, not {target_name}."
            )
        details.append(
            "An FPS cap above what the target display can actually present can cause "
            "frame-pacing/present-timing problems under Proton/DXVK — on an already "
            "present/swapchain-fragile hybrid PRIME dual-GPU setup (see halo.compat), this "
            "can look like stutter or a hard lockup under sustained load (e.g. loading into "
            "multiplayer), not just dropped frames."
        )
        ctx.add(
            CheckResult(
                id="gamesettings.fps_refresh_mismatch",
                section=SECTION,
                severity=Severity.WARN,
                message=f"FPS cap ({cap}) exceeds {target_name}'s refresh rate ({target_refresh}Hz)",
                details="\n".join(details),
                fix_id="fix.fps_cap",
            )
        )
        ctx.meta["fps_cap_patch"] = recommended_patch_for_fps_cap(
            settings, displays, preferred_output=preferred_output
        )

    if "raytracing" in settings.mapped:
        from halo_fixer.halo_settings import _as_bool

        if _as_bool(settings.mapped["raytracing"]):
            ctx.add(
                CheckResult(
                    id="gamesettings.rt",
                    section=SECTION,
                    severity=Severity.WARN,
                    message="Ray tracing appears enabled — recommend OFF for Proton performance",
                    fix_id="fix.spec_settings",
                )
            )

    geometry_reasons = stale_window_geometry(settings, displays)
    if geometry_reasons:
        ctx.add(
            CheckResult(
                id="gamesettings.window_geometry",
                section=SECTION,
                severity=Severity.WARN,
                message="Saved window position/size looks stale — can make Windowed/Borderless mode appear broken",
                details=(
                    "\n".join(geometry_reasons)
                    + "\n\nHalo caches its last window position and size; if that cache no "
                    "longer matches your connected display(s) (e.g. left over from a "
                    "different monitor layout), re-selecting Windowed Borderless can place "
                    "or size the window using the stale values instead of covering the "
                    "real screen — which looks like the option 'doesn't work'."
                ),
                fix_id="fix.window_geometry",
            )
        )
        ctx.meta["window_geometry_patch"] = recommended_patch_for_window_geometry(
            settings, displays
        )

    patch = recommended_patch_for_heavy_display(settings)
    if patch:
        ctx.meta["spec_settings_patch"] = patch
        ctx.add(
            CheckResult(
                id="gamesettings.patchable",
                section=SECTION,
                severity=Severity.INFO,
                message=f"Recognized settings that can be auto-patched: {', '.join(patch)}",
                fix_id="fix.spec_settings",
            )
        )
