"""Canonical fix IDs and stable global numbers (unique across the whole report).

Numbers come from this catalog — not per report section, and not from
“whichever subset is active today”. ``#5`` always means ``fps_cap``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from halo_fixer.models import Fix

if TYPE_CHECKING:
    from halo_fixer.models import DiagnosisContext

# Permanent order: number = index + 1, sorted by short name (#1-26). Numbers
# must never change once assigned (see README: "new fixes are always appended,
# never renumbered") — so anything added after the initial alphabetical set
# is appended at the end instead of re-sorted in.
CANONICAL_FIX_IDS: tuple[str, ...] = (
    "fix.clear_xbl",
    "fix.env_sdl",
    "fix.flatpak_steam",
    "fix.force_proton",
    "fix.fps_cap",
    "fix.gamemode",
    "fix.gamemode_group",
    "fix.gamemode_stage",
    "fix.gamescope",
    "fix.gamescope_cap",
    "fix.ge_proton",
    "fix.hdr_off",
    "fix.hdr_on_optional",
    "fix.language",
    "fix.launch_options",
    "fix.multilib",
    "fix.nvidia_driver",
    "fix.nvidia_egl_vendor",
    "fix.pin_gpu",
    "fix.pin_proton9",
    "fix.protonplus",
    "fix.rpmfusion",
    "fix.spec_settings",
    "fix.steam",
    "fix.vulkan_tools",
    "fix.window_geometry",
    "fix.disable_boot_videos",
    "fix.disable_steam_input",
    "fix.power_profile_performance",
    "fix.remove_gamescope",
    "fix.native_resolution",
    "fix.nvidia_powermizer_max",
    "fix.gamescope_native",
)

_FIX_NUMBER: dict[str, int] = {fid: i for i, fid in enumerate(CANONICAL_FIX_IDS, 1)}
_NUMBER_TO_FIX: dict[int, str] = {i: fid for fid, i in _FIX_NUMBER.items()}


@dataclass(frozen=True)
class FixCatalogEntry:
    title: str
    description: str
    requires_steam_closed: bool = False
    auto_with_all: bool = True


# Full permanent catalog — used by ``--list-fixes`` (not filtered by current diagnosis).
FIX_CATALOG: dict[str, FixCatalogEntry] = {
    "fix.clear_xbl": FixCatalogEntry(
        title="Clear Xbox Live credentials",
        description="Strip stale xboxlive.com credential sections from Proton user.reg (multiplayer load hangs).",
        requires_steam_closed=True,
    ),
    "fix.env_sdl": FixCatalogEntry(
        title="Remove SDL_VIDEODRIVER=wayland from environment.d",
        description="Edit ~/.config/environment.d so SDL is not forced to wayland globally (re-login).",
    ),
    "fix.flatpak_steam": FixCatalogEntry(
        title="Relax Flatpak Steam GPU overrides",
        description="flatpak override --user com.valvesoftware.Steam --device=dri (+ filesystem).",
    ),
    "fix.force_proton": FixCatalogEntry(
        title="Force Halo to GE-Proton / Experimental",
        description="Write CompatToolMapping for AppID 1240440 in config.vdf.",
        requires_steam_closed=True,
    ),
    "fix.fps_cap": FixCatalogEntry(
        title="Cap FPS to the actual display's refresh rate",
        description="Lower SpecControlSettings FPS cap to match the monitor Halo runs on.",
        requires_steam_closed=True,
    ),
    "fix.gamemode": FixCatalogEntry(
        title="Install GameMode (64+32-bit)",
        description="dnf install gamemode gamemode.i686.",
    ),
    "fix.gamemode_group": FixCatalogEntry(
        title="Add user to the 'gamemode' group",
        description="sudo usermod -aG gamemode $USER (re-login required for polkit helpers).",
    ),
    "fix.gamemode_stage": FixCatalogEntry(
        title="Stage GameMode libs for Steam pressure-vessel",
        description="Copy libgamemode.so into ~/.steam-runtime-libs/gamemode/.",
        auto_with_all=False,
    ),
    "fix.gamescope": FixCatalogEntry(
        title="Install gamescope",
        description="dnf install gamescope.",
    ),
    "fix.gamescope_cap": FixCatalogEntry(
        title="Wrap Halo in gamescope (resolution cap + cursor grab)",
        description=(
            "Set gamescope -w/-h (capped, aspect-preserving) -W/-H (native) "
            "-f --force-grab-cursor — never --prefer-vk-device on hybrid Wayland."
        ),
        requires_steam_closed=True,
    ),
    "fix.ge_proton": FixCatalogEntry(
        title="Install latest GE-Proton",
        description="ProtonPlus CLI or download GloriousEggroll release into compatibilitytools.d.",
    ),
    "fix.hdr_off": FixCatalogEntry(
        title="Disable HDR in launch options",
        description="Strip HDR flags and set DXVK_HDR=0.",
        requires_steam_closed=True,
    ),
    "fix.hdr_on_optional": FixCatalogEntry(
        title="Optional: enable Proton HDR",
        description="Add PROTON_ENABLE_WAYLAND=1 DXVK_HDR=1 (KDE/AMD stacks only; never required).",
        requires_steam_closed=True,
        auto_with_all=False,
    ),
    "fix.language": FixCatalogEntry(
        title="Remove bad language_selection.bin",
        description="Delete non-English language_selection.bin (backed up); set Steam language to English.",
        requires_steam_closed=True,
    ),
    "fix.launch_options": FixCatalogEntry(
        title="Set baseline Halo launch options",
        description="Merge unset SDL_VIDEODRIVER; gamemoderun %command% into localconfig.vdf.",
        requires_steam_closed=True,
    ),
    "fix.multilib": FixCatalogEntry(
        title="Install 32-bit / Mesa gaming libraries",
        description="dnf install glibc.i686 and Mesa i686/vulkan packages.",
    ),
    "fix.nvidia_driver": FixCatalogEntry(
        title="Install NVIDIA proprietary drivers",
        description="dnf install akmod-nvidia xorg-x11-drv-nvidia-cuda (reboot required).",
    ),
    "fix.nvidia_egl_vendor": FixCatalogEntry(
        title="Repair NVIDIA EGL/glvnd vendor files",
        description="dnf reinstall xorg-x11-drv-nvidia-libs to restore 10_nvidia.json.",
    ),
    "fix.pin_gpu": FixCatalogEntry(
        title="Pin Halo to the recommended GPU",
        description="Write clean PRIME / DXVK_FILTER_DEVICE_NAME (or DRI_PRIME) launch options.",
        requires_steam_closed=True,
    ),
    "fix.pin_proton9": FixCatalogEntry(
        title="Force Halo to Proton 9.0 (hybrid-GPU bug workaround)",
        description="CompatToolMapping → Proton 9.0 for PRIME dual-GPU winevulkan/DXVK swapchain bug.",
        requires_steam_closed=True,
    ),
    "fix.protonplus": FixCatalogEntry(
        title="Install ProtonPlus",
        description="flatpak install flathub com.vysp3r.ProtonPlus.",
    ),
    "fix.rpmfusion": FixCatalogEntry(
        title="Enable RPM Fusion free + nonfree",
        description="Install RPM Fusion release packages via dnf.",
    ),
    "fix.spec_settings": FixCatalogEntry(
        title="Patch SpecControlSettings.json",
        description="Back up and patch heavy in-game graphics keys (resolution/HDR/FPS/RT).",
        requires_steam_closed=True,
    ),
    "fix.steam": FixCatalogEntry(
        title="Install Steam",
        description="dnf install steam (requires RPM Fusion nonfree).",
    ),
    "fix.vulkan_tools": FixCatalogEntry(
        title="Install vulkan-tools",
        description="dnf install vulkan-tools (provides vulkaninfo).",
    ),
    "fix.window_geometry": FixCatalogEntry(
        title="Reset stale saved window position/size",
        description="Reset SpecControlSettings cached window geometry to match connected displays.",
        requires_steam_closed=True,
    ),
    "fix.disable_boot_videos": FixCatalogEntry(
        title="Disable Halo's boot/intro videos",
        description=(
            "Move intro.mp4 / Startup_Sequence_Loading.mp4 out of videos/ (backed up) — "
            "works around a Proton/Wine Media Foundation video-decode hang on the splash screen."
        ),
        requires_steam_closed=True,
    ),
    "fix.disable_steam_input": FixCatalogEntry(
        title="Disable Steam Input for Halo Infinite",
        description=(
            "Set UseSteamControllerConfig=0 so Halo/EAC see native xpad XInput instead of "
            "a Steam Input remapped pad (common 'controller not detected' cause)."
        ),
        requires_steam_closed=True,
    ),
    "fix.power_profile_performance": FixCatalogEntry(
        title="Set laptop Power Mode to Performance",
        description=(
            "Write performance to /sys/firmware/acpi/platform_profile (sudo). Balanced/"
            "quiet can cap GPU power and contribute to Halo lockups on hybrid NVIDIA."
        ),
    ),
    "fix.remove_gamescope": FixCatalogEntry(
        title="Remove gamescope wrapper from Halo launch options",
        description=(
            "Strip gamescope … -- so Halo runs under GNOME directly (keeps GPU pin / "
            "gamemoderun). Prefer when gamescope upscale/headless looks worse than native."
        ),
        requires_steam_closed=True,
        auto_with_all=False,
    ),
    "fix.native_resolution": FixCatalogEntry(
        title="Restore Spec to a stable native window (scale-capped on heavy UW)",
        description=(
            "Set Spec to the play display's native borderless window; on heavy "
            "ultrawides cap resolution_scale (~60%) — 70%/100% have locked up under Proton."
        ),
        requires_steam_closed=True,
    ),
    "fix.nvidia_powermizer_max": FixCatalogEntry(
        title="Set NVIDIA PowerMizer to Prefer Maximum Performance",
        description=(
            "Pin Prefer Maximum in /etc/gamemode.ini via sudo (GameMode ignores [gpu] in "
            "~/.config), and try nvidia-settings GPUPowerMizerMode=1 for the session."
        ),
    ),
    "fix.gamescope_native": FixCatalogEntry(
        title="Wrap Halo in full-native gamescope (Entry 22 baseline)",
        description=(
            "gamescope -w/-W and -h/-H at play-display native (e.g. 5120×1440), -f, no "
            "--force-grab-cursor / --prefer-vk-device. Keeps PRIME/DXVK pin + gamemoderun. "
            "Optional — not the half-res #10 cap."
        ),
        requires_steam_closed=True,
        auto_with_all=False,
    ),
}


def short_name(fix_id: str) -> str:
    return fix_id.removeprefix("fix.")


def fix_number(fix_id: str) -> int | None:
    return _FIX_NUMBER.get(fix_id)


def fix_label(fix_id: str) -> str:
    """Warning/menu label, e.g. '#5 fps_cap'."""
    num = fix_number(fix_id)
    name = short_name(fix_id)
    if num is not None:
        return f"#{num} {name}"
    return name


def registerable_fix_ids(ctx: DiagnosisContext) -> set[str]:
    """Fix ids that should be registered for this run.

    Normally only ids referenced by the current diagnosis. When
    ``ctx.meta['force_register_all']`` is set (e.g. ``--fix``), every
    catalog id is registerable so selectors always resolve.
    """
    if ctx.meta.get("force_register_all"):
        return set(CANONICAL_FIX_IDS)
    return {r.fix_id for r in ctx.results if r.fix_id}


def print_all_fixes() -> None:
    """Print the permanent full fix catalog (not filtered by diagnosis)."""
    print(f"HaloFixer fix catalog ({len(CANONICAL_FIX_IDS)} fixes):\n")
    for i, fid in enumerate(CANONICAL_FIX_IDS, 1):
        entry = FIX_CATALOG.get(fid)
        title = entry.title if entry else short_name(fid)
        desc = entry.description if entry else ""
        optional = ""
        closed = ""
        if entry:
            if not entry.auto_with_all:
                optional = " [optional — not in --fix-all]"
            if entry.requires_steam_closed:
                closed = " (Steam/Halo must be closed)"
        print(f"  [#{i} {short_name(fid)}] {title}{optional}{closed}")
        if desc:
            print(f"      {desc}")
    print(
        "\nApply with:\n"
        "  halo-fixer --fix 5\n"
        "  halo-fixer --fix '#5'\n"
        "  halo-fixer --fix gamemode --fix pin_gpu\n"
        "  halo-fixer --fix-all     # non-optional fixes flagged by the check run (asks first)"
    )


def numbered_fixes(fixes: dict[str, Fix]) -> list[tuple[int, Fix]]:
    """Active fixes sorted by permanent global number."""
    items: list[tuple[int, Fix]] = []
    unknown = 0
    for fix in fixes.values():
        num = fix_number(fix.id)
        if num is None:
            unknown += 1
            num = 10_000 + unknown
        items.append((num, fix))
    items.sort(key=lambda t: (t[0], t[1].id))
    return items


def resolve_selector(selector: str, fixes: dict[str, Fix]) -> str | None:
    """Resolve number / #N / name / fix.id to an active fix id."""
    raw = selector.strip()
    if not raw:
        return None

    # Catalog number: 4 or #4
    num_token = raw[1:] if raw.startswith("#") else raw
    if num_token.isdigit():
        num = int(num_token)
        fid = _NUMBER_TO_FIX.get(num)
        if fid and fid in fixes:
            return fid
        return None

    if raw in fixes:
        return raw
    prefixed = raw if raw.startswith("fix.") else f"fix.{raw}"
    if prefixed in fixes:
        return prefixed
    return None
