"""Work around a Proton/Wine Media Foundation hang playing Halo's boot videos.

Symptom: the game launches (gamescope/EAC/swapchain all succeed), plays the
studio-logo / "Startup_Sequence_Loading" intro video, then freezes — no more
Vulkan/wine log activity — until force-killed. The Steam log shows repeated:

    (wine:PID): GStreamer-Video-CRITICAL **: gst_video_info_from_caps:
    assertion 'gst_caps_is_fixed (caps)' failed

This is a known upstream issue (e.g. ValveSoftware/Proton#5030): Wine's Media
Foundation → GStreamer bridge can fail to negotiate a fixed video format for
these particular MP4s and the game waits forever for playback to finish
instead of timing out. The documented community workaround is to make the
video files unavailable so Halo skips them and continues straight to the
menu.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from halo_fixer.fix_ids import registerable_fix_ids
from halo_fixer.models import DiagnosisContext, Fix
from halo_fixer.util import steam_or_halo_running

# Videos that play unconditionally at every boot (studio logos + the loading
# background loop). Deliberately narrow — we do NOT touch Credits.mp4,
# Academy_Tutorial_Intro.mp4, or the MP_03_* recap videos, since those only
# play in specific menus/modes and disabling them isn't needed to fix the
# boot hang.
BOOT_VIDEO_NAMES: tuple[str, ...] = (
    "intro.mp4",
    "Startup_Sequence_Loading.mp4",
)

DISABLED_DIRNAME = "_halofixer_disabled"


def _videos_dir(halo_game_path: Path) -> Path:
    return halo_game_path / "videos"


def boot_video_status(halo_game_path: Path) -> tuple[list[Path], list[Path]]:
    """Return (present, already_disabled) lists of boot video paths."""
    videos = _videos_dir(halo_game_path)
    present = [videos / name for name in BOOT_VIDEO_NAMES if (videos / name).is_file()]
    disabled_dir = videos / DISABLED_DIRNAME
    already_disabled = [
        disabled_dir / name for name in BOOT_VIDEO_NAMES if (disabled_dir / name).is_file()
    ]
    return present, already_disabled


def register(ctx: DiagnosisContext) -> None:
    needed = registerable_fix_ids(ctx)
    if "fix.disable_boot_videos" not in needed:
        return
    game_path_str = ctx.meta.get("halo_game_path")
    if not game_path_str:
        return
    game_path = Path(game_path_str)

    def apply_disable_boot_videos() -> tuple[bool, str]:
        running = steam_or_halo_running()
        if running:
            return False, f"Close Steam/Halo first (running: {', '.join(running)})"
        present, already_disabled = boot_video_status(game_path)
        if not present:
            if already_disabled:
                return True, (
                    f"Already disabled: {', '.join(p.name for p in already_disabled)}"
                )
            return True, "No known boot video files found — nothing to do"
        disabled_dir = _videos_dir(game_path) / DISABLED_DIRNAME
        disabled_dir.mkdir(exist_ok=True)
        moved = []
        for src in present:
            dst = disabled_dir / src.name
            shutil.move(str(src), str(dst))
            moved.append(src.name)
        return True, (
            f"Moved {', '.join(moved)} to {disabled_dir} "
            "(restore by moving them back if you want the intro videos again)"
        )

    ctx.register_fix(
        Fix(
            id="fix.disable_boot_videos",
            title="Disable Halo's boot/intro videos",
            description=(
                "Moves intro.mp4 and Startup_Sequence_Loading.mp4 out of the game's "
                "videos/ folder (into videos/_halofixer_disabled/, not deleted) so Halo "
                "can't find and play them. Works around a Proton/Wine Media Foundation "
                "hang on the splash screen (GStreamer-Video-CRITICAL "
                "gst_video_info_from_caps assertion failure) — the game then skips "
                "straight to the main menu instead of freezing on the studio logos."
            ),
            apply=apply_disable_boot_videos,
            requires_steam_closed=True,
        )
    )
