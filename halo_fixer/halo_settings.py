"""Parse and patch Halo Infinite SpecControlSettings.json."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


# Known / fuzzy key fragments → logical setting names (Halo uses spec_control_* names)
KEY_ALIASES: dict[str, tuple[str, ...]] = {
    "resolution_width": (
        "windowed_display_resolution_x",
        "display_resolution_x",
        "resolution_width",
        "window_resolution_width",
        "render_resolution_width",
    ),
    "resolution_height": (
        "windowed_display_resolution_y",
        "display_resolution_y",
        "resolution_height",
        "window_resolution_height",
        "render_resolution_height",
    ),
    "window_mode": ("window_mode", "fullscreen_mode", "display_mode", "screen_mode"),
    "window_position_x": ("window_position_x",),
    "window_position_y": ("window_position_y",),
    "use_cached_window_position": ("use_cached_window_position",),
    # Halo packs borderless/windowed size as (height << 16) | width
    "window_size": ("window_size",),
    "hdr": ("hdr_wcg", "hdr_enabled", "enable_hdr", "allow_hdr", "hdr"),
    "fps_min": ("minimum_framerate", "min_framerate", "fps_min", "framerate_minimum"),
    "fps_max": (
        "target_framerate",
        "maximum_framerate",
        "max_framerate",
        "fps_max",
        "framerate_maximum",
        "framerate_limit",
    ),
    "vsync": ("vsync", "v_sync", "vertical_sync"),
    "preset": (
        "device_preset",
        "quality_preset",
        "graphics_quality",
        "overall_quality",
        "spec_control_preset",
    ),
    "async_compute": ("async_compute", "asynchronous_compute"),
    "raytracing": (
        "raytraced_sun_shadows",
        "raytracing",
        "ray_tracing",
        "dxr",
        "rt_enabled",
    ),
    "resolution_scale": ("resolution_scale", "render_scale", "resolution_scale_percentage"),
    "fsr": ("fsr", "amd_fsr", "upscaling_method", "upscale_mode"),
    "texture_quality": ("texture_quality",),
    "shader_quality": ("shader_quality",),
}


GRAPHICS_HINTS = re.compile(
    r"resolut|framerate|fps|vsync|hdr|quality|preset|window|fullscreen|"
    r"ray|async|fsr|scale|shadow|texture|reflection|ao_|ambient|lod|aniso",
    re.I,
)


@dataclass
class HaloGraphicsSettings:
    path: Path | None
    raw: dict[str, Any] = field(default_factory=dict)
    mapped: dict[str, Any] = field(default_factory=dict)
    graphics_keys: dict[str, Any] = field(default_factory=dict)
    language: str | None = None
    language_path: Path | None = None
    other_files: list[str] = field(default_factory=list)

    @property
    def width(self) -> int | None:
        v = self.mapped.get("resolution_width")
        return _as_int(v)

    @property
    def height(self) -> int | None:
        v = self.mapped.get("resolution_height")
        return _as_int(v)

    @property
    def hdr_on(self) -> bool | None:
        v = self.mapped.get("hdr")
        if v is None:
            return None
        return _as_bool(v)

    @property
    def fps_max(self) -> int | None:
        return _as_int(self.mapped.get("fps_max"))

    @property
    def fps_min(self) -> int | None:
        return _as_int(self.mapped.get("fps_min"))

    @property
    def window_position_x(self) -> int | None:
        return _as_int(self.mapped.get("window_position_x"))

    @property
    def window_position_y(self) -> int | None:
        return _as_int(self.mapped.get("window_position_y"))

    @property
    def window_size(self) -> int | None:
        return _as_int(self.mapped.get("window_size"))


def pack_halo_window_size(width: int, height: int) -> int:
    """Encode Halo's ``spec_control_window_size`` as ``(height << 16) | width``."""
    return (int(height) << 16) | int(width)


def _as_int(v: Any) -> int | None:
    if v is None:
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(v)
    if isinstance(v, dict) and "value" in v:
        return _as_int(v["value"])
    if isinstance(v, str) and v.strip().lstrip("-").isdigit():
        return int(v.strip())
    return None


def _as_bool(v: Any) -> bool | None:
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, dict) and "value" in v:
        return _as_bool(v["value"])
    if isinstance(v, (int, float)):
        return bool(v)
    if isinstance(v, str):
        low = v.lower()
        if low in ("1", "true", "yes", "on"):
            return True
        if low in ("0", "false", "no", "off"):
            return False
    return None


def _flatten(obj: Any, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict) and not _looks_leaf(v):
                out.update(_flatten(v, key))
            else:
                out[key] = v
                out[str(k)] = v  # also short key
    return out


def _looks_leaf(d: dict[str, Any]) -> bool:
    # Halo sometimes wraps as {"value": X, ...}
    keys = set(d.keys())
    return "value" in keys and len(keys) <= 6


def _leaf_matches(leaf: str, alias: str) -> bool:
    """True if dict key leaf corresponds to alias (avoid hdr matching hdr_max_nits)."""
    leaf = leaf.lower()
    alias = alias.lower()
    if leaf == alias:
        return True
    if leaf.endswith("_" + alias):
        return True
    # Allow alias to be a middle segment only when equal to a full underscore token
    parts = leaf.split("_")
    return alias in parts and alias != "hdr"  # 'hdr' alone too ambiguous


def _match_alias(flat: dict[str, Any], aliases: tuple[str, ...]) -> Any:
    lower_items = [(k.lower(), v) for k, v in flat.items()]
    for alias in aliases:
        al = alias.lower()
        # Exact full-key match first
        for k, v in lower_items:
            if k == al or k.split(".")[-1] == al:
                return v
        for k, v in lower_items:
            leaf = k.split(".")[-1]
            if _leaf_matches(leaf, al):
                return v
    return None


def _set_by_aliases(obj: Any, aliases: tuple[str, ...], new_value: Any) -> bool:
    changed = False
    if isinstance(obj, dict):
        for k, v in list(obj.items()):
            leaf = k.lower()
            matched = False
            for alias in aliases:
                if _leaf_matches(leaf, alias) or leaf == alias.lower():
                    matched = True
                    break
            if matched:
                if isinstance(v, dict) and "value" in v:
                    if v["value"] != new_value:
                        v["value"] = new_value
                        changed = True
                elif v != new_value:
                    obj[k] = new_value
                    changed = True
            else:
                if _set_by_aliases(v, aliases, new_value):
                    changed = True
    return changed


def _display_val(v: Any) -> Any:
    if isinstance(v, dict) and "value" in v:
        return v["value"]
    return v


def summary_lines(settings: HaloGraphicsSettings) -> list[str]:
    lines: list[str] = []
    if settings.path:
        lines.append(f"Settings file: {settings.path}")
    else:
        lines.append("SpecControlSettings.json: not found (launch the game once to generate it)")
    if settings.width and settings.height:
        lines.append(f"Resolution: {settings.width}x{settings.height}")
    for key in (
        "window_mode",
        "preset",
        "fps_min",
        "fps_max",
        "vsync",
        "hdr",
        "async_compute",
        "raytracing",
        "fsr",
        "resolution_scale",
        "texture_quality",
        "shader_quality",
    ):
        if key in settings.mapped:
            lines.append(f"{key}: {_display_val(settings.mapped[key])}")
    if settings.language is not None:
        lines.append(f"language_selection.bin: {settings.language!r}")
    if settings.graphics_keys and len(lines) < 4:
        for k, v in sorted(settings.graphics_keys.items())[:12]:
            lines.append(f"  {k} = {_display_val(v)}")
    return lines


def load_settings(settings_dir: Path) -> HaloGraphicsSettings:
    result = HaloGraphicsSettings(path=None)
    if not settings_dir.is_dir():
        return result

    for p in sorted(settings_dir.iterdir()):
        if p.is_file():
            result.other_files.append(p.name)

    lang = settings_dir / "language_selection.bin"
    if lang.is_file():
        result.language_path = lang
        try:
            result.language = lang.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            try:
                result.language = lang.read_bytes().decode("utf-8", errors="replace").strip()
            except OSError:
                result.language = None

    spec = settings_dir / "SpecControlSettings.json"
    if not spec.is_file():
        # Sometimes nested differently
        candidates = list(settings_dir.glob("**/SpecControlSettings.json"))
        spec = candidates[0] if candidates else spec
    if not spec.is_file():
        return result

    result.path = spec
    try:
        raw = json.loads(spec.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return result
    if not isinstance(raw, dict):
        return result
    result.raw = raw
    flat = _flatten(raw)
    for logical, aliases in KEY_ALIASES.items():
        val = _match_alias(flat, aliases)
        if val is not None:
            result.mapped[logical] = val
    for k, v in flat.items():
        if GRAPHICS_HINTS.search(k):
            result.graphics_keys[k] = v
    return result


def set_mapped_value(raw: dict[str, Any], logical: str, new_value: Any) -> bool:
    """Set a known logical setting in the raw JSON if the key exists. Returns True if changed."""
    aliases = KEY_ALIASES.get(logical, ())
    return _set_by_aliases(raw, aliases, new_value)


def is_ultrawide(width: int, height: int) -> bool:
    """True for ~21:9 / 32:9 panels (aspect ≥ 2.3).

    These must not be force-patched to a 16:9 target like 2560×1440 — that
    squashes the image inside a matching gamescope/ultrawide surface and can
    stall on Halo's first loading screen.
    """
    if width <= 0 or height <= 0:
        return False
    return (width / height) >= 2.3


def is_heavy_resolution(width: int, height: int) -> bool:
    """4K/5K-class pixel count or dimension — candidates for a lighter preset."""
    if width <= 0 or height <= 0:
        return False
    return width >= 3840 or height >= 2160 or width * height >= 3840 * 2160


def recommended_patch_for_heavy_display(
    settings: HaloGraphicsSettings,
    *,
    target_w: int = 2560,
    target_h: int = 1440,
    fps_cap: int = 120,
) -> dict[str, Any]:
    """Return logical key → value patches we can confidently apply.

    Resolution is only rewritten for roughly 16:9 4K/5K. Ultrawide (21:9 / 32:9)
    keeps native width×height so aspect stays correct under gamescope; use
    Halo's resolution-scale slider (or a smaller gamescope size) for performance.
    """
    patch: dict[str, Any] = {}
    w, h = settings.width, settings.height
    if w and h and is_heavy_resolution(w, h) and not is_ultrawide(w, h):
        if "resolution_width" in settings.mapped:
            patch["resolution_width"] = target_w
        if "resolution_height" in settings.mapped:
            patch["resolution_height"] = target_h
    if settings.hdr_on:
        # Halo stores HDR as 0/1 in hdr_wcg
        patch["hdr"] = 0
    fps = settings.fps_max
    if fps is not None and (fps <= 0 or fps > 200):
        if "fps_max" in settings.mapped:
            patch["fps_max"] = fps_cap
    rt = settings.mapped.get("raytracing")
    if rt is not None:
        # String "Off"/"On" or bool/int
        disp = _display_val(rt)
        if disp in (True, 1, "On", "on", "ON"):
            patch["raytracing"] = "Off"
        elif isinstance(disp, str) and disp.lower() not in ("off", "0", "false"):
            if disp.lower() in ("on", "medium", "high", "ultra"):
                patch["raytracing"] = "Off"
    tex = _display_val(settings.mapped.get("texture_quality"))
    if isinstance(tex, str) and tex.lower() in ("ultra", "high"):
        patch["texture_quality"] = "Medium"
    return patch


def stale_window_geometry(
    settings: HaloGraphicsSettings,
    displays: list[dict[str, Any]],
    *,
    margin: int = 500,
) -> list[str]:
    """Detect a saved window position/resolution that can't correspond to any
    currently-connected display.

    Halo caches the borderless/windowed window's last position and size in
    SpecControlSettings.json. If that cache goes stale (e.g. left over from a
    since-removed monitor, a bad monitors.xml layout, or a resolution that no
    longer exists), re-selecting "Windowed Borderless" can appear to silently
    fail: the window gets placed/sized using the bogus cached values instead
    of covering the real screen. Returns a list of human-readable reasons
    found (empty if geometry looks fine or there isn't enough data to judge).
    """
    if not displays:
        return []
    widths = [int(d.get("width") or 0) for d in displays if d.get("width")]
    heights = [int(d.get("height") or 0) for d in displays if d.get("height")]
    if not widths or not heights:
        return []

    total_width = sum(widths)
    max_height = max(heights)
    reasons: list[str] = []

    px, py = settings.window_position_x, settings.window_position_y
    if px is not None and (px < -margin or px > total_width + margin):
        reasons.append(f"window_position_x={px} is outside the current display span (0..{total_width})")
    if py is not None and (py < -margin or py > max_height + margin):
        reasons.append(f"window_position_y={py} is outside the current display span (0..{max_height})")

    w, h = settings.width, settings.height
    if w and h:
        known_sizes = set(zip(widths, heights)) | {(total_width, max_height)}
        # Allow the saved windowed size to be smaller than any display (a real windowed size)
        # but flag it if it's larger than every display AND doesn't match the combined span —
        # that shape only makes sense if a display that produced it is no longer connected.
        fits_some_display = any(w <= dw + margin and h <= dh + margin for dw, dh in known_sizes)
        if not fits_some_display:
            reasons.append(
                f"windowed resolution {w}x{h} doesn't fit any currently-connected display"
            )

    return reasons


def recommended_patch_for_window_geometry(
    settings: HaloGraphicsSettings, displays: list[dict[str, Any]]
) -> dict[str, Any]:
    """Return a safe patch that resets cached window position/size to sane defaults."""
    if not stale_window_geometry(settings, displays):
        return {}
    patch: dict[str, Any] = {}
    if "window_position_x" in settings.mapped:
        patch["window_position_x"] = 0
    if "window_position_y" in settings.mapped:
        patch["window_position_y"] = 0
    primary = next((d for d in displays if d.get("primary")), displays[0] if displays else None)
    if primary and primary.get("width") and primary.get("height"):
        if "resolution_width" in settings.mapped:
            patch["resolution_width"] = int(primary["width"])
        if "resolution_height" in settings.mapped:
            patch["resolution_height"] = int(primary["height"])
    if "use_cached_window_position" in settings.mapped:
        patch["use_cached_window_position"] = 0
    return patch


def _target_play_display(
    displays: list[dict[str, Any]], preferred_output: str | None
) -> dict[str, Any] | None:
    """Display Halo is expected to run on (GPU-wired connector, else primary)."""
    if not displays:
        return None
    if preferred_output:
        match = next((d for d in displays if d.get("name") == preferred_output), None)
        if match:
            return match
    return next((d for d in displays if d.get("primary")), displays[0])


def _target_display_for_fps(
    displays: list[dict[str, Any]], preferred_output: str | None
) -> dict[str, Any] | None:
    return _target_play_display(displays, preferred_output)


# Heavy 32:9 panels (e.g. 5120×1440) under Proton+DXVK on mid laptop GPUs:
# full-native and even ~70% scale have busy-spin locked without gamescope.
# Keep the *window* at native (fills the panel, no black bars) but cap render
# scale hard.
#
# Halo's Borderless Fullscreen toggle is ``spec_control_window_mode``:
#   0 = windowed (borderless unchecked)
#   1 = borderless fullscreen (checked)
STABLE_HEAVY_ULTRAWIDE_SCALE = 60
HALO_WINDOW_MODE_BORDERLESS = 1


def stable_resolution_scale_cap(width: int, height: int) -> int | None:
    """Max recommended Halo resolution_scale for this native panel, or None."""
    if width <= 0 or height <= 0:
        return None
    if width >= 5120 or width * height >= 5120 * 1440:
        return STABLE_HEAVY_ULTRAWIDE_SCALE
    return None


def mismatched_native_resolution(
    settings: HaloGraphicsSettings,
    displays: list[dict[str, Any]],
    *,
    preferred_output: str | None = None,
) -> tuple[int, int, dict[str, Any]] | None:
    """Detect Spec geometry/scale that isn't a stable match for the play display.

    Live resolution cycling under Proton/DXVK often leaves non-mode sizes
    (e.g. 2560×1371 / 5120×1371), windowed-instead-of-borderless, or too-high
    scale on a heavy ultrawide — which then crash or busy-spin. Returns
    (current_w, current_h, target) when a restore is warranted, else None.
    """
    w, h = settings.width, settings.height
    if not w or not h:
        return None
    target = _target_play_display(displays, preferred_output)
    if not target:
        return None
    tw = int(target.get("width") or 0)
    th = int(target.get("height") or 0)
    if tw <= 0 or th <= 0:
        return None
    if (w, h) != (tw, th):
        return w, h, target
    stored = settings.window_size
    if stored is not None and stored != pack_halo_window_size(tw, th):
        return w, h, target
    if "window_mode" in settings.mapped:
        mode = _as_int(settings.mapped.get("window_mode"))
        if mode is not None and mode != HALO_WINDOW_MODE_BORDERLESS:
            return w, h, target
    cap = stable_resolution_scale_cap(tw, th)
    if cap is not None and "resolution_scale" in settings.mapped:
        scale = _as_int(settings.mapped.get("resolution_scale"))
        if scale is not None and scale > cap:
            return w, h, target
    return None


def recommended_patch_for_native_resolution(
    settings: HaloGraphicsSettings,
    displays: list[dict[str, Any]],
    *,
    preferred_output: str | None = None,
) -> dict[str, Any]:
    """Restore native borderless window; hard-cap scale on heavy ultrawides."""
    result = mismatched_native_resolution(
        settings, displays, preferred_output=preferred_output
    )
    if not result:
        return {}
    _, _, target = result
    tw = int(target["width"])
    th = int(target["height"])
    patch: dict[str, Any] = {}
    if settings.width != tw and "resolution_width" in settings.mapped:
        patch["resolution_width"] = tw
    if settings.height != th and "resolution_height" in settings.mapped:
        patch["resolution_height"] = th
    packed = pack_halo_window_size(tw, th)
    if "window_size" in settings.mapped and settings.window_size != packed:
        patch["window_size"] = packed
    if "window_position_x" in settings.mapped and settings.window_position_x not in (0, None):
        patch["window_position_x"] = 0
    if "window_position_y" in settings.mapped and settings.window_position_y not in (0, None):
        patch["window_position_y"] = 0
    if "use_cached_window_position" in settings.mapped:
        cached = _as_int(settings.mapped.get("use_cached_window_position"))
        if cached not in (0, None):
            patch["use_cached_window_position"] = 0
    if (settings.width, settings.height) != (tw, th):
        if "window_position_x" in settings.mapped:
            patch["window_position_x"] = 0
        if "window_position_y" in settings.mapped:
            patch["window_position_y"] = 0
        if "use_cached_window_position" in settings.mapped:
            patch["use_cached_window_position"] = 0
    if "window_mode" in settings.mapped:
        mode = _as_int(settings.mapped.get("window_mode"))
        if mode is None or mode != HALO_WINDOW_MODE_BORDERLESS:
            patch["window_mode"] = HALO_WINDOW_MODE_BORDERLESS
    cap = stable_resolution_scale_cap(tw, th)
    if cap is not None and "resolution_scale" in settings.mapped:
        scale = _as_int(settings.mapped.get("resolution_scale"))
        if scale is None or scale > cap:
            patch["resolution_scale"] = cap
    return patch


def mismatched_fps_cap(
    settings: HaloGraphicsSettings,
    displays: list[dict[str, Any]],
    *,
    preferred_output: str | None = None,
    tolerance_hz: float = 3.0,
) -> tuple[int, dict[str, Any], dict[str, Any] | None] | None:
    """Detect an FPS cap set above the refresh rate of the display Halo actually
    runs on — most often because it was set (or copied) while a *different*
    connected display, with a higher refresh rate, was the active/primary one.

    On multi-monitor hybrid-GPU laptops it's easy to end up with a saved FPS
    cap that matches one monitor's refresh rate (e.g. a 165Hz laptop panel)
    while actually gaming on a different, lower-refresh monitor (e.g. a 120Hz
    external display) — DXVK/Proton then has to keep pacing/presenting frames
    faster than the real display can show, which can manifest as stutter or,
    in the worst case on an already present/swapchain-fragile PRIME dual-GPU
    setup, a hard lockup under sustained load (e.g. loading into multiplayer).

    Returns (fps, target_display, matching_other_display) if a mismatch is
    found, else None. `matching_other_display` is set when the fps cap almost
    exactly matches a *different* connected display's refresh rate — strong
    evidence of exactly this "copied from the wrong monitor" pattern.
    """
    fps = settings.fps_max
    if fps is None or fps <= 0:
        return None
    target = _target_display_for_fps(displays, preferred_output)
    if not target:
        return None
    target_refresh = target.get("refresh_hz")
    if not target_refresh:
        return None
    if fps <= target_refresh + tolerance_hz:
        return None
    other_match = next(
        (
            d
            for d in displays
            if d.get("name") != target.get("name")
            and d.get("refresh_hz")
            and abs(d["refresh_hz"] - fps) <= tolerance_hz
        ),
        None,
    )
    return fps, target, other_match


def recommended_patch_for_fps_cap(
    settings: HaloGraphicsSettings,
    displays: list[dict[str, Any]],
    *,
    preferred_output: str | None = None,
) -> dict[str, Any]:
    """Return a patch capping fps_max (and fps_min if it's also above the
    target refresh rate) to the actual display's refresh rate."""
    result = mismatched_fps_cap(settings, displays, preferred_output=preferred_output)
    if not result:
        return {}
    _, target, _ = result
    target_refresh = int(target["refresh_hz"])
    patch: dict[str, Any] = {}
    if "fps_max" in settings.mapped:
        patch["fps_max"] = target_refresh
    fmin = settings.fps_min
    if fmin is not None and fmin > target_refresh and "fps_min" in settings.mapped:
        patch["fps_min"] = target_refresh
    return patch


def apply_patch(path: Path, patch: dict[str, Any]) -> tuple[bool, str, dict[str, Any]]:
    """Apply logical patch to SpecControlSettings.json. Returns (ok, message, applied)."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return False, f"Failed to read settings: {e}", {}
    if not isinstance(raw, dict):
        return False, "SpecControlSettings.json root is not an object", {}
    applied: dict[str, Any] = {}
    for logical, value in patch.items():
        if set_mapped_value(raw, logical, value):
            applied[logical] = value
    if not applied:
        return False, "No recognized keys could be patched", {}
    try:
        path.write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")
    except OSError as e:
        return False, f"Failed to write settings: {e}", {}
    return True, f"Patched keys: {', '.join(applied)}", applied
