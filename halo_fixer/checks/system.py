"""Fedora / system-level checks."""

from __future__ import annotations

import platform
import re
from pathlib import Path

from halo_fixer.models import CheckResult, DiagnosisContext, Severity
from halo_fixer.util import run_ok, which


SECTION = "System"


def run_checks(ctx: DiagnosisContext) -> None:
    _os_release(ctx)
    _kernel(ctx)
    _rpm_fusion(ctx)
    _multilib(ctx)
    _gamemode(ctx)
    _power_profile(ctx)
    _ac_power(ctx)
    _mesa(ctx)


def _os_release(ctx: DiagnosisContext) -> None:
    data: dict[str, str] = {}
    path = Path("/etc/os-release")
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                data[k] = v.strip().strip('"')
    name = data.get("NAME", platform.system())
    version = data.get("VERSION_ID", "")
    pretty = data.get("PRETTY_NAME", f"{name} {version}")
    ctx.meta["os"] = pretty
    if "fedora" not in name.lower() and "fedora" not in pretty.lower():
        ctx.add(
            CheckResult(
                id="sys.os",
                section=SECTION,
                severity=Severity.WARN,
                message=f"Not Fedora ({pretty}); some package fixes assume dnf/RPM Fusion",
            )
        )
        return
    if version and version != "44":
        ctx.add(
            CheckResult(
                id="sys.os",
                section=SECTION,
                severity=Severity.WARN,
                message=f"Fedora {version} detected (tool tuned for Fedora 44): {pretty}",
            )
        )
    else:
        ctx.add(
            CheckResult(
                id="sys.os",
                section=SECTION,
                severity=Severity.OK,
                message=f"OS: {pretty}",
            )
        )


def _kernel(ctx: DiagnosisContext) -> None:
    release = platform.release()
    ctx.meta["kernel"] = release
    low = release.lower()
    risky = any(x in low for x in ("zen", "hardened", "lqx", "xanmod", "ck-", "liquorix"))
    if risky:
        ctx.add(
            CheckResult(
                id="sys.kernel",
                section=SECTION,
                severity=Severity.WARN,
                message=f"Custom/hardened-style kernel ({release}) may increase EAC false-positive risk",
                details="Prefer stock Fedora kernel for ranked Halo Infinite multiplayer.",
            )
        )
    else:
        ctx.add(
            CheckResult(
                id="sys.kernel",
                section=SECTION,
                severity=Severity.OK,
                message=f"Kernel: {release}",
            )
        )


def _rpm_fusion(ctx: DiagnosisContext) -> None:
    if not which("dnf"):
        ctx.add(
            CheckResult(
                id="sys.rpmfusion",
                section=SECTION,
                severity=Severity.INFO,
                message="dnf not found; skipping RPM Fusion check",
            )
        )
        return
    reps = run_ok(["dnf", "repolist", "--enabled"])
    free_ok = "rpmfusion-free" in reps
    nonfree_ok = "rpmfusion-nonfree" in reps
    ctx.meta["rpmfusion_free"] = free_ok
    ctx.meta["rpmfusion_nonfree"] = nonfree_ok
    if free_ok and nonfree_ok:
        ctx.add(
            CheckResult(
                id="sys.rpmfusion",
                section=SECTION,
                severity=Severity.OK,
                message="RPM Fusion free + nonfree enabled",
            )
        )
        return
    missing = []
    if not free_ok:
        missing.append("free")
    if not nonfree_ok:
        missing.append("nonfree")
    ctx.add(
        CheckResult(
            id="sys.rpmfusion",
            section=SECTION,
            severity=Severity.WARN,
            message=f"RPM Fusion missing: {', '.join(missing)}",
            details="Needed for Steam (RPM) and proprietary NVIDIA drivers.",
            fix_id="fix.rpmfusion",
        )
    )


def _pkg_installed(name: str) -> bool:
    out = run_ok(["rpm", "-q", name])
    return bool(out) and "not installed" not in out.lower()


def _multilib(ctx: DiagnosisContext) -> None:
    needed = ["glibc.i686"]
    optional = ["mesa-dri-drivers.i686", "mesa-vulkan-drivers.i686"]
    missing = [p for p in needed if not _pkg_installed(p)]
    missing_opt = [p for p in optional if not _pkg_installed(p)]
    if missing:
        ctx.add(
            CheckResult(
                id="sys.multilib",
                section=SECTION,
                severity=Severity.FAIL,
                message=f"Missing 32-bit libs: {', '.join(missing)}",
                fix_id="fix.multilib",
            )
        )
    elif missing_opt:
        ctx.add(
            CheckResult(
                id="sys.multilib",
                section=SECTION,
                severity=Severity.WARN,
                message=f"Optional 32-bit Mesa packages missing: {', '.join(missing_opt)}",
                fix_id="fix.multilib",
            )
        )
    else:
        ctx.add(
            CheckResult(
                id="sys.multilib",
                section=SECTION,
                severity=Severity.OK,
                message="32-bit gaming libraries present",
            )
        )


def _gamemode_group(ctx: DiagnosisContext) -> None:
    """GameMode's own polkit rule only grants its privileged helpers
    (CPU governor, GPU clocks, core states, /proc/sys tuning) to members
    of the 'gamemode' system group. Without membership, every session
    logs 'Not authorized' / 'Failed to update cpu governor policy' and
    you silently lose GameMode's performance boost.
    """
    import grp
    import os
    import pwd

    try:
        group = grp.getgrnam("gamemode")
    except KeyError:
        return  # older/different gamemode packaging without this group

    user = pwd.getpwuid(os.getuid()).pw_name
    try:
        primary_gid = pwd.getpwnam(user).pw_gid
    except KeyError:
        primary_gid = None
    is_member = user in group.gr_mem or primary_gid == group.gr_gid

    if is_member:
        ctx.add(
            CheckResult(
                id="sys.gamemode_group",
                section=SECTION,
                severity=Severity.OK,
                message="User is in the 'gamemode' group (CPU/GPU tuning helpers authorized)",
            )
        )
        return

    ctx.add(
        CheckResult(
            id="sys.gamemode_group",
            section=SECTION,
            severity=Severity.WARN,
            message=f"User '{user}' is not in the 'gamemode' group — GameMode helpers silently fail",
            details=(
                "gamemode ships /usr/share/polkit-1/rules.d/gamemode.rules, which only "
                "authorizes the 'gamemode' group for its CPU governor / GPU clock / core "
                "state helpers. Without membership, gamemoded logs 'Not authorized' and "
                "'Failed to update cpu governor policy' every session — GameMode still "
                "tracks the game but skips its actual performance tuning."
            ),
            fix_id="fix.gamemode_group",
        )
    )


def _gamemode(ctx: DiagnosisContext) -> None:
    has64 = _pkg_installed("gamemode") or which("gamemoderun")
    has32 = _pkg_installed("gamemode.i686")
    ctx.meta["gamemode"] = bool(has64)
    ctx.meta["gamemode_i686"] = bool(has32)
    if not has64:
        ctx.add(
            CheckResult(
                id="sys.gamemode",
                section=SECTION,
                severity=Severity.WARN,
                message="GameMode not installed",
                fix_id="fix.gamemode",
            )
        )
        return
    _gamemode_group(ctx)
    if not has32:
        ctx.add(
            CheckResult(
                id="sys.gamemode",
                section=SECTION,
                severity=Severity.WARN,
                message="GameMode installed but gamemode.i686 missing (Proton may not register)",
                details="Install with: sudo dnf install gamemode.i686",
                fix_id="fix.gamemode",
            )
        )
        return
    # "gamemode is inactive" from gamemoded --status is normal when no game is running
    ctx.add(
        CheckResult(
            id="sys.gamemode",
            section=SECTION,
            severity=Severity.OK,
            message="GameMode installed (64+32-bit)",
        )
    )


def _power_profile(ctx: DiagnosisContext) -> None:
    """Report ACPI/GNOME platform power profile (quiet / balanced / performance).

    On hybrid NVIDIA laptops, ``balanced`` (and especially ``quiet``) often caps
    CPU/GPU power limits. That correlated with Halo Infinite busy-spin lockups
    and an NVRM 30s GPU thread timeout on this machine while the profile was
    balanced — recommend ``performance`` for gaming sessions.
    """
    profile_path = Path("/sys/firmware/acpi/platform_profile")
    choices_path = Path("/sys/firmware/acpi/platform_profile_choices")
    profile = ""
    choices: list[str] = []
    if profile_path.is_file():
        try:
            profile = profile_path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            profile = ""
    if choices_path.is_file():
        try:
            choices = choices_path.read_text(encoding="utf-8", errors="replace").split()
        except OSError:
            choices = []

    # Optional: power-profiles-daemon / ASUS thermal policy as extra detail.
    ppd = ""
    if which("powerprofilesctl"):
        ppd = run_ok(["powerprofilesctl", "get"], timeout=5).strip()
    asus_path = Path("/sys/devices/platform/asus-nb-wmi/throttle_thermal_policy")
    asus = ""
    if asus_path.is_file():
        try:
            asus = asus_path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            asus = ""
    # ASUS: 0=balanced, 1=performance, 2=quiet (common mapping).
    asus_label = {"0": "balanced", "1": "performance", "2": "quiet"}.get(asus, asus)

    ctx.meta["power_profile"] = profile or ppd or None
    ctx.meta["power_profile_choices"] = choices

    if not profile and not ppd:
        ctx.add(
            CheckResult(
                id="sys.power_profile",
                section=SECTION,
                severity=Severity.INFO,
                message="No ACPI platform_profile exposed — cannot auto-detect Power Mode",
                details=(
                    "If your laptop has a Performance / Balanced toggle (GNOME Settings → "
                    "Power, or a vendor Fn-key), set it to Performance before long Halo "
                    "sessions on hybrid NVIDIA."
                ),
            )
        )
        return

    active = (profile or ppd).lower()
    detail_lines = []
    if profile:
        detail_lines.append(f"platform_profile: {profile}")
    if choices:
        detail_lines.append(f"choices: {' '.join(choices)}")
    if ppd:
        detail_lines.append(f"powerprofilesctl: {ppd}")
    if asus:
        detail_lines.append(f"asus throttle_thermal_policy: {asus} ({asus_label})")
    detail_lines.append(
        "For Halo on hybrid NVIDIA, prefer Performance: GNOME Settings → Power → "
        "Power Mode → Performance, or: echo performance | sudo tee "
        "/sys/firmware/acpi/platform_profile"
    )

    if active in ("performance", "high-performance"):
        ctx.add(
            CheckResult(
                id="sys.power_profile",
                section=SECTION,
                severity=Severity.OK,
                message=f"Power profile: {profile or ppd} (good for Halo / discrete GPU)",
                details="\n".join(detail_lines),
            )
        )
        return

    if active in ("quiet", "power-saver", "powersaver", "low-power"):
        sev = Severity.WARN
        msg = (
            f"Power profile is '{profile or ppd}' — too aggressive a power save for "
            "Halo on hybrid NVIDIA (expect throttling / GPU hangs)"
        )
    else:
        # balanced / unknown mid tiers
        sev = Severity.WARN
        msg = (
            f"Power profile is '{profile or ppd}' — recommend Performance for Halo "
            "sessions (balanced can cap GPU power and contribute to lockups)"
        )

    ctx.add(
        CheckResult(
            id="sys.power_profile",
            section=SECTION,
            severity=sev,
            message=msg,
            details="\n".join(detail_lines)
            + "\n\nObserved here: Halo busy-spin + NVRM 30s GPU thread timeout while "
            "the laptop was on balanced — switching to performance raises sustained "
            "CPU/GPU power limits for the session.",
            fix_id="fix.power_profile_performance",
        )
    )


def _ac_power(ctx: DiagnosisContext) -> None:
    """Warn when the laptop is on battery — discrete GPUs often get hard power caps.

    On hybrid NVIDIA laptops, unplugged/battery mode commonly forces lower TGP,
    reduced boost clocks, and more aggressive thermal limits than even Balanced
    on AC. That can look like Halo lockups, stutter, or NVRM GPU timeouts under
    gamescope + high internal resolution. There is no software fix — plug in.
    """
    supply = Path("/sys/class/power_supply")
    if not supply.is_dir():
        return

    mains_online: bool | None = None
    mains_names: list[str] = []
    batteries: list[str] = []
    for entry in sorted(supply.iterdir()):
        if not entry.is_dir():
            continue
        try:
            stype = (entry / "type").read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if stype == "Mains":
            online_path = entry / "online"
            if online_path.is_file():
                try:
                    online = online_path.read_text(encoding="utf-8", errors="replace").strip() == "1"
                except OSError:
                    continue
                mains_names.append(f"{entry.name} online={int(online)}")
                mains_online = online if mains_online is None else (mains_online or online)
        elif stype == "Battery":
            bits = [entry.name]
            for key in ("status", "capacity"):
                p = entry / key
                if p.is_file():
                    try:
                        bits.append(f"{key}={p.read_text(encoding='utf-8', errors='replace').strip()}")
                    except OSError:
                        pass
            batteries.append(" ".join(bits))

    ctx.meta["ac_online"] = mains_online
    if mains_online is None:
        # Desktop / no AC node — nothing useful to say.
        return

    details = []
    if mains_names:
        details.append("Mains: " + ", ".join(mains_names))
    if batteries:
        details.append("Battery: " + "; ".join(batteries))
    details.append(
        "For Halo on hybrid NVIDIA: plug into AC before long sessions. Battery "
        "power limits often cut discrete-GPU TGP far below what Performance mode "
        "on AC allows — same failure class as underpowered Balanced profiles "
        "(busy-spin / NVRM GPU timeouts)."
    )

    if mains_online:
        ctx.add(
            CheckResult(
                id="sys.ac_power",
                section=SECTION,
                severity=Severity.OK,
                message="AC power connected (good for Halo / discrete GPU)",
                details="\n".join(details),
            )
        )
    else:
        ctx.add(
            CheckResult(
                id="sys.ac_power",
                section=SECTION,
                severity=Severity.WARN,
                message=(
                    "Running on battery — plug into AC for Halo; discrete GPU power "
                    "is often hard-capped unplugged"
                ),
                details="\n".join(details),
            )
        )


def _mesa(ctx: DiagnosisContext) -> None:
    out = run_ok(["rpm", "-q", "mesa-vulkan-drivers"])
    if not out or "not installed" in out.lower():
        ctx.add(
            CheckResult(
                id="sys.mesa",
                section=SECTION,
                severity=Severity.INFO,
                message="mesa-vulkan-drivers package not queried (may still be present via other paths)",
            )
        )
        return
    ver = out.strip().splitlines()[0]
    ctx.meta["mesa"] = ver
    # Known bad pattern from Fedora 43 incident: 25.2.7-2
    if re.search(r"25\.2\.7-2\b", ver):
        ctx.add(
            CheckResult(
                id="sys.mesa",
                section=SECTION,
                severity=Severity.FAIL,
                message=f"Known-bad Mesa build may break Proton: {ver}",
                details="Upgrade/downgrade mesa packages (25.2.7-3+ fixed the Fedora packaging bug).",
            )
        )
    else:
        ctx.add(
            CheckResult(
                id="sys.mesa",
                section=SECTION,
                severity=Severity.OK,
                message=f"Mesa: {ver}",
            )
        )
