"""Unit tests for VDF, resolution classifiers, GPU heuristics, SpecControlSettings."""

from __future__ import annotations

import json
from pathlib import Path

from halo_fixer import vdf_util
from halo_fixer.display_util import classify_resolution
from halo_fixer.fixes.intro_videos import BOOT_VIDEO_NAMES, boot_video_status
from halo_fixer.gpu_util import GpuDevice, recommend_gpu
from halo_fixer.halo_settings import (
    apply_patch,
    load_settings,
    mismatched_native_resolution,
    pack_halo_window_size,
    recommended_patch_for_heavy_display,
    recommended_patch_for_native_resolution,
)


FIXTURES = Path(__file__).parent / "fixtures"


def test_vdf_roundtrip(tmp_path: Path) -> None:
    sample = {
        "InstallConfigStore": {
            "Software": {
                "Valve": {
                    "Steam": {
                        "CompatToolMapping": {
                            "1240440": {
                                "name": "GE-Proton9-27",
                                "config": "",
                                "priority": "250",
                            }
                        }
                    }
                }
            }
        }
    }
    path = tmp_path / "config.vdf"
    vdf_util.dump(str(path), sample)
    loaded = vdf_util.load(str(path))
    name = vdf_util.dig(
        loaded,
        "InstallConfigStore",
        "Software",
        "Valve",
        "Steam",
        "CompatToolMapping",
        "1240440",
        "name",
    )
    assert name == "GE-Proton9-27"


def test_classify_resolution() -> None:
    assert classify_resolution(1920, 1080) is None
    assert classify_resolution(3840, 2160) == "4K-class"
    assert classify_resolution(5120, 2880) == "5K-class"
    assert classify_resolution(5120, 2160) == "5K-class"


def test_recommend_gpu_prefers_3060_over_amd_igpu() -> None:
    devices = [
        GpuDevice(0, "NVIDIA GeForce RTX 3060", "nvidia", True, score=58, vram_mb=12288),
        GpuDevice(1, "AMD Radeon Graphics", "amd", False, score=15),
    ]
    best, reason = recommend_gpu(devices)
    assert best is not None
    assert best.vendor == "nvidia"
    assert "3060" in best.name or "NVIDIA" in reason


def test_recommend_gpu_prefers_strong_amd() -> None:
    devices = [
        GpuDevice(0, "NVIDIA GeForce RTX 3060", "nvidia", True, score=58, vram_mb=12288),
        GpuDevice(1, "AMD Radeon RX 7900 XTX", "amd", True, score=95, vram_mb=24576),
    ]
    best, _ = recommend_gpu(devices)
    assert best is not None
    assert best.vendor == "amd"


def test_spec_control_settings(tmp_path: Path) -> None:
    settings_dir = tmp_path / "Settings"
    settings_dir.mkdir()
    data = {
        "spec_control_windowed_display_resolution_x": {"version": 0, "value": 5120},
        "spec_control_windowed_display_resolution_y": {"version": 0, "value": 2880},
        "spec_control_hdr_wcg": {"version": 1, "value": 1},
        "spec_control_target_framerate": {"version": 0, "value": 0},
        "spec_control_raytraced_sun_shadows": {"version": 0, "value": "On"},
    }
    path = settings_dir / "SpecControlSettings.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    (settings_dir / "language_selection.bin").write_text("chs", encoding="utf-8")

    settings = load_settings(settings_dir)
    assert settings.width == 5120
    assert settings.height == 2880
    assert settings.hdr_on is True
    assert settings.language == "chs"

    patch = recommended_patch_for_heavy_display(settings)
    assert patch.get("resolution_width") == 2560
    assert patch.get("hdr") == 0

    ok, msg, applied = apply_patch(path, patch)
    assert ok, msg
    assert "resolution_width" in applied
    reloaded = json.loads(path.read_text(encoding="utf-8"))
    assert reloaded["spec_control_windowed_display_resolution_x"]["value"] == 2560
    assert reloaded["spec_control_hdr_wcg"]["value"] == 0


def test_boot_video_status(tmp_path: Path) -> None:
    game = tmp_path / "Halo Infinite"
    videos = game / "videos"
    videos.mkdir(parents=True)
    for name in BOOT_VIDEO_NAMES:
        (videos / name).write_bytes(b"fake")
    (videos / "Credits.mp4").write_bytes(b"fake")

    present, disabled = boot_video_status(game)
    assert {p.name for p in present} == set(BOOT_VIDEO_NAMES)
    assert disabled == []

    disabled_dir = videos / "_halofixer_disabled"
    disabled_dir.mkdir()
    for name in BOOT_VIDEO_NAMES:
        (videos / name).rename(disabled_dir / name)

    present, disabled = boot_video_status(game)
    assert present == []
    assert {p.name for p in disabled} == set(BOOT_VIDEO_NAMES)


def test_ultrawide_resolution_not_crushed_to_16x9(tmp_path: Path) -> None:
    """5120×1440 must keep aspect — do not patch to 2560×1440."""
    settings_dir = tmp_path / "Settings"
    settings_dir.mkdir()
    path = settings_dir / "SpecControlSettings.json"
    path.write_text(
        json.dumps(
            {
                "spec_control_windowed_display_resolution_x": {"version": 0, "value": 5120},
                "spec_control_windowed_display_resolution_y": {"version": 0, "value": 1440},
                "spec_control_hdr_wcg": {"version": 1, "value": 0},
            }
        ),
        encoding="utf-8",
    )
    settings = load_settings(settings_dir)
    assert settings.width == 5120
    assert settings.height == 1440
    patch = recommended_patch_for_heavy_display(settings)
    assert "resolution_width" not in patch
    assert "resolution_height" not in patch


def test_pack_halo_window_size() -> None:
    assert pack_halo_window_size(5120, 1440) == (1440 << 16) | 5120
    assert pack_halo_window_size(2560, 1371) == 89852416


def test_native_resolution_restore(tmp_path: Path) -> None:
    """Bogus leftover Spec size must restore to the play display's native mode."""
    settings_dir = tmp_path / "Settings"
    settings_dir.mkdir()
    path = settings_dir / "SpecControlSettings.json"
    path.write_text(
        json.dumps(
            {
                "spec_control_windowed_display_resolution_x": {"version": 0, "value": 2560},
                "spec_control_windowed_display_resolution_y": {"version": 0, "value": 1371},
                "spec_control_window_size": {"version": 0, "value": 89852416},
                "spec_control_window_position_x": {"version": 0, "value": -4},
                "spec_control_window_position_y": {"version": 0, "value": 39},
                "spec_control_use_cached_window_position": {"version": 0, "value": 0},
                "spec_control_resolution_scale": {"version": 0, "value": 100},
            }
        ),
        encoding="utf-8",
    )
    settings = load_settings(settings_dir)
    displays = [
        {"name": "eDP-1", "width": 2560, "height": 1440, "primary": False, "refresh_hz": 165},
        {"name": "DP-2", "width": 5120, "height": 1440, "primary": True, "refresh_hz": 120},
    ]
    mismatch = mismatched_native_resolution(settings, displays)
    assert mismatch is not None
    assert mismatch[0:2] == (2560, 1371)
    assert mismatch[2]["name"] == "DP-2"

    patch = recommended_patch_for_native_resolution(settings, displays)
    assert patch["resolution_width"] == 5120
    assert patch["resolution_height"] == 1440
    assert patch["window_size"] == pack_halo_window_size(5120, 1440)
    assert patch["window_position_x"] == 0
    assert patch["window_position_y"] == 0
    assert patch["resolution_scale"] == 60

    ok, msg, applied = apply_patch(path, patch)
    assert ok, msg
    reloaded = json.loads(path.read_text(encoding="utf-8"))
    assert reloaded["spec_control_windowed_display_resolution_x"]["value"] == 5120
    assert reloaded["spec_control_windowed_display_resolution_y"]["value"] == 1440
    assert reloaded["spec_control_window_size"]["value"] == pack_halo_window_size(5120, 1440)
    assert reloaded["spec_control_window_position_x"]["value"] == 0
    assert reloaded["spec_control_resolution_scale"]["value"] == 60
    assert mismatched_native_resolution(load_settings(settings_dir), displays) is None


def test_native_resolution_caps_scale_on_heavy_ultrawide(tmp_path: Path) -> None:
    settings_dir = tmp_path / "Settings"
    settings_dir.mkdir()
    (settings_dir / "SpecControlSettings.json").write_text(
        json.dumps(
            {
                "spec_control_windowed_display_resolution_x": {"version": 0, "value": 5120},
                "spec_control_windowed_display_resolution_y": {"version": 0, "value": 1440},
                "spec_control_window_size": {
                    "version": 0,
                    "value": pack_halo_window_size(5120, 1440),
                },
                "spec_control_resolution_scale": {"version": 0, "value": 100},
                "spec_control_window_mode": {"version": 0, "value": 1},
            }
        ),
        encoding="utf-8",
    )
    settings = load_settings(settings_dir)
    displays = [
        {"name": "DP-2", "width": 5120, "height": 1440, "primary": True, "refresh_hz": 120},
    ]
    assert mismatched_native_resolution(settings, displays) is not None
    patch = recommended_patch_for_native_resolution(settings, displays)
    assert patch == {"resolution_scale": 60}


def test_native_resolution_enables_borderless(tmp_path: Path) -> None:
    """Halo window_mode 0 = windowed; 1 = Borderless Fullscreen."""
    settings_dir = tmp_path / "Settings"
    settings_dir.mkdir()
    (settings_dir / "SpecControlSettings.json").write_text(
        json.dumps(
            {
                "spec_control_windowed_display_resolution_x": {"version": 0, "value": 5120},
                "spec_control_windowed_display_resolution_y": {"version": 0, "value": 1440},
                "spec_control_window_size": {
                    "version": 0,
                    "value": pack_halo_window_size(5120, 1440),
                },
                "spec_control_resolution_scale": {"version": 0, "value": 50},
                "spec_control_window_mode": {"version": 0, "value": 0},
            }
        ),
        encoding="utf-8",
    )
    settings = load_settings(settings_dir)
    displays = [
        {"name": "DP-2", "width": 5120, "height": 1440, "primary": True, "refresh_hz": 120},
    ]
    assert mismatched_native_resolution(settings, displays) is not None
    patch = recommended_patch_for_native_resolution(settings, displays)
    assert patch == {"window_mode": 1}


def test_native_resolution_honors_preferred_output(tmp_path: Path) -> None:
    settings_dir = tmp_path / "Settings"
    settings_dir.mkdir()
    (settings_dir / "SpecControlSettings.json").write_text(
        json.dumps(
            {
                "spec_control_windowed_display_resolution_x": {"version": 0, "value": 5120},
                "spec_control_windowed_display_resolution_y": {"version": 0, "value": 1440},
                "spec_control_window_size": {
                    "version": 0,
                    "value": pack_halo_window_size(5120, 1440),
                },
            }
        ),
        encoding="utf-8",
    )
    settings = load_settings(settings_dir)
    displays = [
        {"name": "eDP-1", "width": 2560, "height": 1440, "primary": True, "refresh_hz": 165},
        {"name": "DP-2", "width": 5120, "height": 1440, "primary": False, "refresh_hz": 120},
    ]
    # Primary is laptop, but GPU-wired preferred output is the ultrawide — already match.
    assert (
        mismatched_native_resolution(settings, displays, preferred_output="DP-2") is None
    )
    # Against primary alone this would look fine too only if we used primary; force
    # preferred laptop to prove selector works.
    mismatch = mismatched_native_resolution(settings, displays, preferred_output="eDP-1")
    assert mismatch is not None
    assert mismatch[2]["name"] == "eDP-1"
    patch = recommended_patch_for_native_resolution(
        settings, displays, preferred_output="eDP-1"
    )
    assert patch["resolution_width"] == 2560
    assert patch["resolution_height"] == 1440


def test_gamemode_powermizer_ini(tmp_path: Path) -> None:
    from halo_fixer.nvidia_util import (
        POWERMIZER_PREFER_MAXIMUM,
        ensure_gamemode_powermizer,
        powermizer_label,
        read_gamemode_powermizer,
    )

    assert "Maximum" in powermizer_label(POWERMIZER_PREFER_MAXIMUM)
    ini = tmp_path / "gamemode.ini"
    ok, msg, applied = ensure_gamemode_powermizer(POWERMIZER_PREFER_MAXIMUM, path=ini)
    assert ok, msg
    assert applied.get("nv_powermizer_mode") == POWERMIZER_PREFER_MAXIMUM
    assert read_gamemode_powermizer(ini) == POWERMIZER_PREFER_MAXIMUM
    ok2, msg2, applied2 = ensure_gamemode_powermizer(POWERMIZER_PREFER_MAXIMUM, path=ini)
    assert ok2, msg2
    assert applied2 == {}
    assert "Already" in msg2


def test_gamemode_powermizer_effective_ignores_user_only(
    tmp_path: Path, monkeypatch
) -> None:
    from halo_fixer import nvidia_util as nu

    system = tmp_path / "etc" / "gamemode.ini"
    user = tmp_path / "home" / "gamemode.ini"
    user.parent.mkdir(parents=True)
    user.write_text(
        "[gpu]\napply_gpu_optimisations=accept-responsibility\n"
        "nv_powermizer_mode=1\ngpu_device=0\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(nu, "GAMEMODE_INI_SYSTEM", system)
    monkeypatch.setattr(nu, "GAMEMODE_INI_USER", user)
    mode, src = nu.gamemode_powermizer_effective()
    assert mode is None
    assert "ignores" in src
    assert "unsafe" in src
