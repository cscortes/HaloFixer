"""Enumerate displays: DRM sysfs, xrandr, compositor tools."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from halo_fixer.util import run_ok, which


@dataclass
class DisplayOutput:
    name: str
    width: int = 0
    height: int = 0
    refresh_hz: float | None = None
    max_width: int = 0
    max_height: int = 0
    scale: float = 1.0
    primary: bool = False
    hdr_capable: bool | None = None
    hdr_active: bool | None = None
    connected: bool = True
    source: str = ""
    notes: list[str] = field(default_factory=list)

    @property
    def pixels(self) -> int:
        return self.width * self.height

    @property
    def is_4k_class(self) -> bool:
        return self.width >= 3840 or self.height >= 2160 or self.pixels >= 3840 * 2160

    @property
    def is_5k_class(self) -> bool:
        # 5120x2880, 5120x2160, Apple-ish 5K, etc.
        return self.width >= 5120 or self.pixels >= 5120 * 2160

    @property
    def scale_percent(self) -> int:
        return int(round(self.scale * 100))

    def label(self) -> str:
        mode = f"{self.width}x{self.height}"
        if self.refresh_hz:
            mode += f"@{self.refresh_hz:g}"
        bits = [self.name, mode, f"scale={self.scale_percent}%"]
        if self.hdr_capable is True:
            state = "on" if self.hdr_active else "off"
            bits.append(f"HDR=capable/{state}" if self.hdr_active is not None else "HDR=capable")
        if self.primary:
            bits.append("(primary)")
        return "  ".join(bits)


def classify_resolution(width: int, height: int) -> str | None:
    if width >= 5120 or width * height >= 5120 * 2160:
        return "5K-class"
    if width >= 3840 or height >= 2160 or width * height >= 3840 * 2160:
        return "4K-class"
    return None


def _parse_mode(s: str) -> tuple[int, int]:
    m = re.search(r"(\d+)\s*[x×]\s*(\d+)", s)
    if not m:
        return 0, 0
    return int(m.group(1)), int(m.group(2))


def from_drm_sysfs() -> list[DisplayOutput]:
    base = Path("/sys/class/drm")
    if not base.is_dir():
        return []
    outs: list[DisplayOutput] = []
    for card in sorted(base.glob("card*-*")):
        status = card / "status"
        if not status.is_file():
            continue
        try:
            st = status.read_text().strip()
        except OSError:
            continue
        if st != "connected":
            continue
        name = card.name.split("-", 1)[-1] if "-" in card.name else card.name
        modes_file = card / "modes"
        modes: list[tuple[int, int]] = []
        if modes_file.is_file():
            try:
                for line in modes_file.read_text().splitlines():
                    w, h = _parse_mode(line)
                    if w and h:
                        modes.append((w, h))
            except OSError:
                pass
        cur_w = cur_h = 0
        # mode may be in enabled / connector — try first mode as current approx
        if modes:
            cur_w, cur_h = modes[0]
            max_w = max(m[0] for m in modes)
            max_h = max(m[1] for m in modes)
        else:
            max_w = max_h = 0
        outs.append(
            DisplayOutput(
                name=name,
                width=cur_w,
                height=cur_h,
                max_width=max_w,
                max_height=max_h,
                source="drm",
            )
        )
    return outs


def from_xrandr() -> list[DisplayOutput]:
    if not which("xrandr") or not os.environ.get("DISPLAY"):
        return []
    text = run_ok(["xrandr", "--query"])
    if not text:
        return []
    outs: list[DisplayOutput] = []
    current: DisplayOutput | None = None
    for line in text.splitlines():
        m = re.match(
            r"^(\S+)\s+(connected|disconnected)(?:\s+(primary))?.*?(\d+)x(\d+)\+(\d+)\+(\d+)?",
            line,
        )
        if m:
            if current:
                outs.append(current)
            connected = m.group(2) == "connected"
            current = DisplayOutput(
                name=m.group(1),
                width=int(m.group(3)) if connected else 0,
                height=int(m.group(4)) if connected else 0,
                primary=bool(m.group(3) and "primary" in line.split()[:4] or m.group(3)),
                connected=connected,
                source="xrandr",
            )
            # Fix primary detection
            current.primary = " primary " in f" {line} " or line.split()[2:3] == ["primary"]
            continue
        if current and current.connected:
            mm = re.match(r"^\s+(\d+)x(\d+)\s+([\d.]+).*?\*", line)
            if mm:
                current.width = int(mm.group(1))
                current.height = int(mm.group(2))
                try:
                    current.refresh_hz = float(mm.group(3))
                except ValueError:
                    pass
            mm2 = re.match(r"^\s+(\d+)x(\d+)", line)
            if mm2:
                w, h = int(mm2.group(1)), int(mm2.group(2))
                current.max_width = max(current.max_width, w)
                current.max_height = max(current.max_height, h)
    if current and current.connected:
        outs.append(current)
    return [o for o in outs if o.connected]


def from_kscreen() -> list[DisplayOutput]:
    if not which("kscreen-doctor"):
        return []
    text = run_ok(["kscreen-doctor", "-o"])
    if not text:
        return []
    outs: list[DisplayOutput] = []
    # kscreen-doctor -o is somewhat free-form; parse Output: and Geometry / Scale / Modes
    blocks = re.split(r"\n(?=Output:)", text)
    for block in blocks:
        if not block.strip().startswith("Output:"):
            continue
        name_m = re.search(r"Output:\s+(\S+)", block)
        if not name_m:
            continue
        name = name_m.group(1)
        geo = re.search(r"Geometry:\s+(\d+)x(\d+)", block)
        scale_m = re.search(r"Scale:\s*([\d.]+)", block)
        enabled = "enabled" in block.lower() or "connected" in block.lower()
        if "disabled" in block.lower() and "enabled" not in block.lower():
            continue
        w = h = 0
        if geo:
            w, h = int(geo.group(1)), int(geo.group(2))
        scale = float(scale_m.group(1)) if scale_m else 1.0
        hdr_cap = None
        if re.search(r"hdr|HDR", block):
            hdr_cap = True
        outs.append(
            DisplayOutput(
                name=name,
                width=w,
                height=h,
                scale=scale,
                hdr_capable=hdr_cap,
                connected=enabled,
                source="kscreen",
            )
        )
    return outs


def from_wlr_randr() -> list[DisplayOutput]:
    if not which("wlr-randr"):
        return []
    text = run_ok(["wlr-randr"])
    if not text:
        return []
    outs: list[DisplayOutput] = []
    current: DisplayOutput | None = None
    for line in text.splitlines():
        if line and not line.startswith(" ") and not line.startswith("\t"):
            if current:
                outs.append(current)
            name = line.split()[0]
            current = DisplayOutput(name=name, source="wlr-randr")
            continue
        if not current:
            continue
        m = re.search(r"current\s+(\d+)x(\d+)", line) or re.search(
            r"(\d+)x(\d+)\s+px.*?([\d.]+) Hz.*?current", line
        )
        if m:
            current.width = int(m.group(1))
            current.height = int(m.group(2))
            if m.lastindex and m.lastindex >= 3:
                try:
                    current.refresh_hz = float(m.group(3))
                except ValueError:
                    pass
        sm = re.search(r"Scale:\s*([\d.]+)", line)
        if sm:
            current.scale = float(sm.group(1))
    if current:
        outs.append(current)
    return outs


def from_gdctl() -> tuple[list[DisplayOutput], int]:
    """Parse `gdctl show` (GNOME/Mutter's own DisplayConfig CLI) — the authoritative
    source of truth on a GNOME session.

    Xwayland's RandR view (what `from_xrandr` reads) can report a stale or
    entirely wrong resolution/scale/primary for outputs on GNOME Wayland —
    e.g. a genuine 5120x1440 ultrawide showing up as 1920x1080 — because
    Xwayland exposes its own compatibility geometry, not necessarily the real
    Wayland-side Mutter output config. Prefer this whenever it's available.

    Returns (outputs, primary_count) — primary_count > 1 means GNOME's own
    config has more than one logical monitor flagged primary, which is an
    invalid/confusing state worth surfacing on its own.
    """
    if not which("gdctl"):
        return [], 0
    text = run_ok(["gdctl", "show"], timeout=10)
    if not text or "Monitor" not in text:
        return [], 0

    parts = re.split(r"\nLogical monitors:\n", text, maxsplit=1)
    phys_text = parts[0]
    logical_text = parts[1] if len(parts) > 1 else ""

    modes: dict[str, tuple[int, int, float]] = {}
    for m in re.finditer(
        r"Monitor\s+(\S+)\s*\(.*?(?=\n[│├└─ ]*Monitor\s+\S+\s*\(|\Z)", phys_text, re.S
    ):
        connector = m.group(1)
        mode_m = re.search(r"Current mode[│├└─\s]*\n[│├└─\s]*(\d+)x(\d+)@([\d.]+)", m.group(0))
        if mode_m:
            modes[connector] = (int(mode_m.group(1)), int(mode_m.group(2)), float(mode_m.group(3)))

    outs: list[DisplayOutput] = []
    primary_count = 0
    for block in re.split(r"\n[│├└─ ]*Logical monitor #\d+\n", "\n" + logical_text)[1:]:
        scale_m = re.search(r"Scale:\s*([\d.]+)", block)
        primary_m = re.search(r"Primary:\s*(yes|no)", block)
        scale = float(scale_m.group(1)) if scale_m else 1.0
        primary = bool(primary_m and primary_m.group(1) == "yes")
        if primary:
            primary_count += 1
        for connector in re.findall(r"[│├└─\s]([A-Za-z0-9]+-[A-Za-z0-9-]*\d)\s*\(", block):
            if connector not in modes:
                continue
            w, h, refresh = modes[connector]
            outs.append(
                DisplayOutput(
                    name=connector,
                    width=w,
                    height=h,
                    refresh_hz=refresh,
                    max_width=w,
                    max_height=h,
                    scale=scale,
                    primary=primary,
                    source="gdctl",
                )
            )
    return outs, primary_count


def merge_outputs(*groups: list[DisplayOutput]) -> list[DisplayOutput]:
    """Prefer richer sources; merge by name."""
    by_name: dict[str, DisplayOutput] = {}
    priority = {"gdctl": 5, "kscreen": 4, "wlr-randr": 3, "xrandr": 2, "drm": 1}
    for group in groups:
        for o in group:
            if not o.connected or (o.width == 0 and o.height == 0 and o.source == "drm"):
                # keep drm even with modes
                pass
            existing = by_name.get(o.name)
            if not existing:
                by_name[o.name] = o
                continue
            if priority.get(o.source, 0) > priority.get(existing.source, 0):
                # Keep max mode from lower priority if missing
                if o.max_width == 0:
                    o.max_width = existing.max_width
                    o.max_height = existing.max_height
                if o.width == 0:
                    o.width = existing.width
                    o.height = existing.height
                by_name[o.name] = o
            else:
                if existing.width == 0 and o.width:
                    existing.width, existing.height = o.width, o.height
                if existing.max_width == 0 and o.max_width:
                    existing.max_width, existing.max_height = o.max_width, o.max_height
                if existing.scale == 1.0 and o.scale != 1.0:
                    existing.scale = o.scale
                if existing.hdr_capable is None and o.hdr_capable is not None:
                    existing.hdr_capable = o.hdr_capable
    # Drop fully empty disconnected
    result = [o for o in by_name.values() if o.width or o.height or o.max_width]
    if not any(o.primary for o in result) and result:
        # Largest as primary
        result.sort(key=lambda x: x.pixels, reverse=True)
        result[0].primary = True
    return result


def enumerate_displays() -> list[DisplayOutput]:
    gdctl_outs, _ = from_gdctl()
    return merge_outputs(
        gdctl_outs,
        from_kscreen(),
        from_wlr_randr(),
        from_xrandr(),
        from_drm_sysfs(),
    )


def gdctl_primary_count() -> int:
    """Number of logical monitors GNOME's own DisplayConfig marks Primary (should be exactly 1)."""
    _, count = from_gdctl()
    return count


def session_type() -> str:
    return (
        os.environ.get("XDG_SESSION_TYPE")
        or ("wayland" if os.environ.get("WAYLAND_DISPLAY") else "")
        or ("x11" if os.environ.get("DISPLAY") else "unknown")
    ).lower()


def desktop_environment() -> str:
    return (
        os.environ.get("XDG_CURRENT_DESKTOP")
        or os.environ.get("DESKTOP_SESSION")
        or "unknown"
    ).lower()
