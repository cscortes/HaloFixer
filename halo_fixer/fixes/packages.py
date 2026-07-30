"""Package install fixes via dnf/flatpak."""

from __future__ import annotations

import subprocess

from halo_fixer.fix_ids import registerable_fix_ids
from halo_fixer.models import DiagnosisContext, Fix
from halo_fixer.util import run, run_ok, which


def _sudo_dnf(args: list[str]) -> tuple[bool, str]:
    """Run sudo dnf with a live terminal so the password prompt works."""
    cmd = ["sudo", "dnf", "-y", *args]
    print(f"  $ {' '.join(cmd)}")
    try:
        # Must inherit stdio — capturing breaks `sudo` password prompts.
        proc = subprocess.run(cmd, timeout=600)
    except Exception as e:  # noqa: BLE001
        return False, str(e)
    if proc.returncode != 0:
        return False, f"dnf exited with code {proc.returncode}"
    return True, "ok"


def _pkg_installed(name: str) -> bool:
    out = run_ok(["rpm", "-q", name])
    return bool(out) and "not installed" not in out.lower()


def register(ctx: DiagnosisContext) -> None:
    # Collect which package fixes are referenced
    needed_fix_ids = registerable_fix_ids(ctx)

    if "fix.rpmfusion" in needed_fix_ids:

        def apply_rpmfusion() -> tuple[bool, str]:
            script = (
                "dnf install -y "
                "https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-$(rpm -E %fedora).noarch.rpm "
                "https://mirrors.rpmfusion.org/nonfree/fedora/rpmfusion-nonfree-release-$(rpm -E %fedora).noarch.rpm"
            )
            print(f"  $ sudo bash -lc {script!r}")
            proc = subprocess.run(["sudo", "bash", "-lc", script], timeout=600)
            if proc.returncode != 0:
                return False, f"exit {proc.returncode}"
            return True, "RPM Fusion release packages installed"

        ctx.register_fix(
            Fix(
                id="fix.rpmfusion",
                title="Enable RPM Fusion free + nonfree",
                description="Installs RPM Fusion release packages via dnf (requires sudo).",
                apply=apply_rpmfusion,
            )
        )

    if "fix.multilib" in needed_fix_ids:

        def apply_multilib() -> tuple[bool, str]:
            pkgs = [
                "glibc.i686",
                "mesa-dri-drivers.i686",
                "mesa-vulkan-drivers.i686",
                "mesa-vulkan-drivers",
            ]
            ok, msg = _sudo_dnf(["install", *pkgs])
            if not ok:
                return ok, msg
            missing = [p for p in pkgs if not _pkg_installed(p)]
            if missing:
                return False, f"Still missing after dnf: {', '.join(missing)}"
            return True, "Installed: " + ", ".join(pkgs)

        ctx.register_fix(
            Fix(
                id="fix.multilib",
                title="Install 32-bit / Mesa gaming libraries",
                description="dnf install glibc.i686 and Mesa i686/vulkan packages",
                apply=apply_multilib,
                packages=["glibc.i686", "mesa-dri-drivers.i686", "mesa-vulkan-drivers.i686"],
            )
        )

    if "fix.gamemode" in needed_fix_ids:

        def apply_gamemode() -> tuple[bool, str]:
            ok, msg = _sudo_dnf(["install", "gamemode", "gamemode.i686"])
            if not ok:
                return ok, msg
            if not _pkg_installed("gamemode.i686"):
                return (
                    False,
                    "dnf finished but gamemode.i686 is still not installed — "
                    "try manually: sudo dnf install gamemode.i686",
                )
            return True, "Installed gamemode + gamemode.i686"

        ctx.register_fix(
            Fix(
                id="fix.gamemode",
                title="Install GameMode (64+32-bit)",
                description="dnf install gamemode gamemode.i686 (needs sudo password)",
                apply=apply_gamemode,
                packages=["gamemode", "gamemode.i686"],
            )
        )

    if "fix.gamemode_group" in needed_fix_ids:

        def apply_gamemode_group() -> tuple[bool, str]:
            import getpass

            user = getpass.getuser()
            cmd = ["sudo", "usermod", "-aG", "gamemode", user]
            print(f"  $ {' '.join(cmd)}")
            try:
                proc = subprocess.run(cmd, timeout=30)
            except Exception as e:  # noqa: BLE001
                return False, str(e)
            if proc.returncode != 0:
                return False, f"usermod exited with code {proc.returncode}"
            return (
                True,
                f"Added {user} to the 'gamemode' group. "
                "Log out and back in (or reboot) for it to take effect — "
                "group membership only applies to new login sessions.",
            )

        ctx.register_fix(
            Fix(
                id="fix.gamemode_group",
                title="Add user to the 'gamemode' group",
                description=(
                    "sudo usermod -aG gamemode $USER — required for GameMode's polkit "
                    "rule to authorize CPU governor/GPU clock helpers (needs re-login)"
                ),
                apply=apply_gamemode_group,
            )
        )

    if "fix.vulkan_tools" in needed_fix_ids:

        def apply_vulkan() -> tuple[bool, str]:
            return _sudo_dnf(["install", "vulkan-tools"])

        ctx.register_fix(
            Fix(
                id="fix.vulkan_tools",
                title="Install vulkan-tools",
                description="Provides vulkaninfo for GPU diagnostics",
                apply=apply_vulkan,
                packages=["vulkan-tools"],
            )
        )

    if "fix.gamescope" in needed_fix_ids or "fix.gamescope_cap" in needed_fix_ids:
        if not which("gamescope") or "fix.gamescope" in needed_fix_ids:

            def apply_gamescope() -> tuple[bool, str]:
                return _sudo_dnf(["install", "gamescope"])

            ctx.register_fix(
                Fix(
                    id="fix.gamescope",
                    title="Install gamescope",
                    description="Nested compositor used to cap Halo resolution on 4K/5K Wayland",
                    apply=apply_gamescope,
                    packages=["gamescope"],
                )
            )

    if "fix.nvidia_driver" in needed_fix_ids:

        def apply_nvidia() -> tuple[bool, str]:
            return _sudo_dnf(["install", "akmod-nvidia", "xorg-x11-drv-nvidia-cuda"])

        ctx.register_fix(
            Fix(
                id="fix.nvidia_driver",
                title="Install NVIDIA proprietary drivers (RPM Fusion)",
                description="dnf install akmod-nvidia (reboot required afterward)",
                apply=apply_nvidia,
                packages=["akmod-nvidia"],
            )
        )

    if "fix.nvidia_egl_vendor" in needed_fix_ids:

        def apply_nvidia_egl_vendor() -> tuple[bool, str]:
            from pathlib import Path

            pkgs = ["xorg-x11-drv-nvidia-libs"]
            if _pkg_installed("xorg-x11-drv-nvidia-libs.i686"):
                pkgs.append("xorg-x11-drv-nvidia-libs.i686")
            ok, msg = _sudo_dnf(["reinstall", *pkgs])
            if not ok:
                return ok, msg
            vendor_json = Path("/usr/share/glvnd/egl_vendor.d/10_nvidia.json")
            if not vendor_json.is_file():
                return (
                    False,
                    "Reinstalled but 10_nvidia.json is still missing — reboot and re-run checks",
                )
            return (
                True,
                "Reinstalled " + ", ".join(pkgs) + "; 10_nvidia.json restored. "
                "Reboot recommended before testing external monitors.",
            )

        ctx.register_fix(
            Fix(
                id="fix.nvidia_egl_vendor",
                title="Repair NVIDIA EGL/glvnd vendor files",
                description=(
                    "dnf reinstall xorg-x11-drv-nvidia-libs (+i686) to restore missing "
                    "glvnd EGL vendor config (fixes hybrid-GPU display/crash issues)"
                ),
                apply=apply_nvidia_egl_vendor,
                packages=["xorg-x11-drv-nvidia-libs"],
            )
        )

    if "fix.steam" in needed_fix_ids:

        def apply_steam() -> tuple[bool, str]:
            return _sudo_dnf(["install", "steam"])

        ctx.register_fix(
            Fix(
                id="fix.steam",
                title="Install Steam (RPM Fusion)",
                description="Requires RPM Fusion nonfree; installs steam package",
                apply=apply_steam,
                packages=["steam"],
            )
        )

    if "fix.protonplus" in needed_fix_ids:

        def apply_protonplus() -> tuple[bool, str]:
            if not which("flatpak"):
                return False, "flatpak not installed"
            cmd = [
                "flatpak",
                "install",
                "-y",
                "flathub",
                "com.vysp3r.ProtonPlus",
            ]
            print(f"  $ {' '.join(cmd)}")
            proc = run(cmd, timeout=600)
            out = (proc.stdout or "") + (proc.stderr or "")
            return proc.returncode == 0, out[-2000:] or "ok"

        ctx.register_fix(
            Fix(
                id="fix.protonplus",
                title="Install ProtonPlus (Flathub)",
                description="flatpak install flathub com.vysp3r.ProtonPlus",
                apply=apply_protonplus,
            )
        )

    if "fix.flatpak_steam" in needed_fix_ids:

        def apply_flatpak_override() -> tuple[bool, str]:
            cmds = [
                ["flatpak", "override", "--user", "com.valvesoftware.Steam", "--device=dri"],
                [
                    "flatpak",
                    "override",
                    "--user",
                    "com.valvesoftware.Steam",
                    "--filesystem=xdg-data/Steam:create",
                ],
            ]
            msgs = []
            for cmd in cmds:
                print(f"  $ {' '.join(cmd)}")
                proc = run(cmd, timeout=60)
                msgs.append((proc.stdout or "") + (proc.stderr or ""))
                if proc.returncode != 0:
                    return False, "\n".join(msgs)
            return True, "Applied Flatpak Steam device=dri overrides"

        ctx.register_fix(
            Fix(
                id="fix.flatpak_steam",
                title="Relax Flatpak Steam GPU overrides",
                description="flatpak override --user com.valvesoftware.Steam --device=dri",
                apply=apply_flatpak_override,
            )
        )

    if "fix.power_profile_performance" in needed_fix_ids:

        def apply_power_profile() -> tuple[bool, str]:
            from pathlib import Path

            path = Path("/sys/firmware/acpi/platform_profile")
            if not path.is_file():
                return (
                    False,
                    "No /sys/firmware/acpi/platform_profile — set Performance in "
                    "GNOME Settings → Power instead",
                )
            try:
                current = path.read_text(encoding="utf-8", errors="replace").strip()
            except OSError as e:
                return False, str(e)
            if current.lower() == "performance":
                return True, "Already on performance"
            # Writing platform_profile requires root on most kernels.
            cmd = ["sudo", "tee", str(path)]
            print(f"  $ echo performance | {' '.join(cmd)}")
            try:
                proc = subprocess.run(
                    cmd,
                    input="performance\n",
                    text=True,
                    timeout=60,
                )
            except Exception as e:  # noqa: BLE001
                return False, str(e)
            if proc.returncode != 0:
                return False, f"tee exited with code {proc.returncode}"
            try:
                new = path.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                new = "?"
            if new.lower() != "performance":
                return False, f"Write reported ok but profile is now '{new}'"
            return True, "Set platform_profile=performance"

        ctx.register_fix(
            Fix(
                id="fix.power_profile_performance",
                title="Set laptop Power Mode to Performance",
                description=(
                    "Writes 'performance' to /sys/firmware/acpi/platform_profile (sudo). "
                    "Raises CPU/GPU power limits vs balanced/quiet — recommended for Halo "
                    "on hybrid NVIDIA laptops."
                ),
                apply=apply_power_profile,
            )
        )

    if "fix.nvidia_powermizer_max" in needed_fix_ids:

        def apply_nvidia_powermizer() -> tuple[bool, str]:
            from halo_fixer.nvidia_util import (
                POWERMIZER_PREFER_MAXIMUM,
                ensure_gamemode_powermizer,
                powermizer_label,
                query_powermizer_mode,
                set_powermizer_mode,
            )

            notes: list[str] = []
            mode_before = query_powermizer_mode()
            session_ok, session_msg = set_powermizer_mode(POWERMIZER_PREFER_MAXIMUM)
            notes.append(session_msg)

            gm_ok, gm_msg, applied = ensure_gamemode_powermizer(POWERMIZER_PREFER_MAXIMUM)
            notes.append(gm_msg)
            if not gm_ok:
                return False, "; ".join(notes)

            mode_after = query_powermizer_mode()
            if session_ok and mode_after == POWERMIZER_PREFER_MAXIMUM:
                if mode_before == POWERMIZER_PREFER_MAXIMUM and not applied:
                    return (
                        True,
                        "Already optimal — session PowerMizer + GameMode already Prefer Maximum",
                    )
                return True, "; ".join(notes)

            # Session NV-CONTROL no-op (typical laptop DPM) but GameMode is pinned.
            return (
                True,
                "GameMode pinned to Prefer Maximum Performance. "
                "Session PowerMizer stayed "
                f"{powermizer_label(mode_after)} — nvidia-settings assign does not stick "
                "on this laptop NVIDIA (Dynamic Power Management / NV-CONTROL no-op). "
                "That is expected; keep Performance power profile, AC, and nvidia-powerd "
                "for real headroom. "
                + ("GameMode config was already correct." if not applied else gm_msg),
            )

        ctx.register_fix(
            Fix(
                id="fix.nvidia_powermizer_max",
                title="Set NVIDIA PowerMizer to Prefer Maximum Performance",
                description=(
                    "Writes Prefer Maximum to /etc/gamemode.ini via sudo (required — "
                    "GameMode ignores [gpu] in ~/.config), and tries nvidia-settings "
                    "GPUPowerMizerMode=1 for the session. Session assign often no-ops on "
                    "laptop NVIDIA; /etc pin + Performance/AC/powerd are the real levers."
                ),
                apply=apply_nvidia_powermizer,
            )
        )
