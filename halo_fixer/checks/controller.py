"""Controller / Steam Input / USB diagnostics for Halo Infinite."""

from __future__ import annotations

import re
from pathlib import Path

from halo_fixer import vdf_util
from halo_fixer.models import CheckResult, DiagnosisContext, Severity
from halo_fixer.steam_paths import HALO_APPID, preferred_steam
from halo_fixer.util import home, process_running, read_text, run, run_ok, which

SECTION = "Controller"

# Steam's per-game Steam Input toggle in localconfig.vdf apps/<appid>.
# Observed on this machine: 0=Disable, 1=Enable, 2=Forced On.
_STEAM_INPUT_LABELS = {
    "0": "Disable Steam Input",
    "1": "Enable Steam Input",
    "2": "Forced On",
}

# USB vendor:product patterns commonly seen for Xbox-compatible pads (incl.
# Flydigi VADER4 in Xbox 360 mode) and related HID game controllers.
_USB_XBOXISH = re.compile(
    r"(045e:028e|045e:02[ef][0-9a-f]|045e:0b[0-9a-f]{2}|2dc8:|"
    r"Xbox|Flydigi|VADER|xpad|Controller)",
    re.I,
)


def _lsusb_lines() -> list[str]:
    out = run_ok(["lsusb"], timeout=10)
    return [ln for ln in out.splitlines() if ln.strip()]


def _joystick_nodes() -> list[str]:
    dev = Path("/dev/input")
    if not dev.is_dir():
        return []
    nodes = sorted(str(p) for p in dev.glob("js*"))
    by_id = dev / "by-id"
    if by_id.is_dir():
        for p in sorted(by_id.iterdir()):
            name = p.name.lower()
            if any(k in name for k in ("joystick", "gamepad", "xbox", "flydig", "vader")):
                nodes.append(str(p))
    return nodes


def _input_device_names() -> list[str]:
    text = read_text(Path("/proc/bus/input/devices"))
    names: list[str] = []
    for m in re.finditer(r'^N: Name="([^"]+)"', text, re.M):
        n = m.group(1)
        if re.search(r"Xbox|X-Box|xpad|Gamepad|Joystick|Flydigi|VADER|Controller", n, re.I):
            names.append(n)
    return names


def _xpad_loaded() -> bool:
    text = read_text(Path("/proc/modules"))
    return bool(re.search(r"^xpad\s", text, re.M))


def _recent_usb_faults(hours: int = 6) -> list[str]:
    """Best-effort kernel USB fault lines for the current boot / recent window."""
    if not which("journalctl"):
        return []
    # Prefer kernel ring since boot; fall back to since=<hours>.
    proc = run(
        [
            "journalctl",
            "-k",
            "--no-pager",
            "-b",
            "-o",
            "short-iso",
            "--grep",
            r"usb .*(error|disconnect|unable|magic|can't (set|read)|-71|-32|-75)",
        ],
        timeout=15,
    )
    lines = [ln for ln in (proc.stdout or "").splitlines() if ln.strip()]
    if not lines:
        proc = run(
            [
                "journalctl",
                "-k",
                "--no-pager",
                f"--since=-{hours}h",
                "-o",
                "short-iso",
                "--grep",
                r"usb .*(error|disconnect|unable|magic|can't (set|read)|-71|-32|-75)",
            ],
            timeout=15,
        )
        lines = [ln for ln in (proc.stdout or "").splitlines() if ln.strip()]
    # Keep the last handful — enough to show a chronic pattern without flooding.
    return lines[-12:]


def _steam_controller_log(steam_root: Path) -> Path | None:
    for cand in (
        steam_root / "logs" / "controller.txt",
        home() / ".steam" / "steam" / "logs" / "controller.txt",
        home() / ".local/share/Steam/logs/controller.txt",
    ):
        if cand.is_file():
            return cand
    return None


def _tail_interesting_controller_log(path: Path, max_lines: int = 40) -> list[str]:
    text = read_text(path)
    if not text:
        return []
    lines = text.splitlines()
    interesting = [
        ln
        for ln in lines
        if re.search(
            r"Local Device Found|Steam controller device opened|"
            r"Controller PollState|Opted-in Controller Mask|"
            r"Forced (On|Off)|UseSteamController|error|fail|disconnect|"
            r"1240440|045e|Xbox",
            ln,
            re.I,
        )
    ]
    return (interesting or lines)[-max_lines:]


def _read_halo_steam_input(steam_root: Path) -> tuple[str | None, Path | None]:
    """Return (UseSteamControllerConfig value, localconfig path) for Halo.

    Steam stores this under ``UserLocalConfigStore/apps/<appid>`` (not under
    ``Software/Valve/Steam/apps``, which holds LaunchOptions / playtime).
    """
    userdata = steam_root / "userdata"
    if not userdata.is_dir():
        return None, None
    for user in sorted(userdata.iterdir()):
        if not user.is_dir() or not user.name.isdigit():
            continue
        local = user / "config" / "localconfig.vdf"
        if not local.is_file():
            continue
        try:
            data = vdf_util.load(str(local))
        except (OSError, ValueError):
            continue
        apps = vdf_util.dig(data, "UserLocalConfigStore", "apps")
        if not isinstance(apps, dict):
            continue
        app = apps.get(HALO_APPID)
        if not isinstance(app, dict):
            # File exists and has an apps table, but Halo has no override yet.
            return None, local
        val = app.get("UseSteamControllerConfig")
        if val is None:
            return None, local
        return str(val), local
    return None, None


def run_checks(ctx: DiagnosisContext) -> None:
    steam_running = bool(
        process_running(["steam$", "steamwebhelper", "com.valvesoftware.Steam"])
    )
    ctx.meta["steam_running"] = steam_running

    usb = [ln for ln in _lsusb_lines() if _USB_XBOXISH.search(ln)]
    js = _joystick_nodes()
    names = _input_device_names()
    xpad = _xpad_loaded()
    ctx.meta["controller_usb"] = usb
    ctx.meta["controller_js"] = js
    ctx.meta["controller_xpad"] = xpad

    inventory_bits = []
    if usb:
        inventory_bits.append("USB:\n" + "\n".join(f"  {u}" for u in usb))
    if names:
        inventory_bits.append("Input devices:\n" + "\n".join(f"  {n}" for n in names))
    if js:
        inventory_bits.append("Nodes:\n" + "\n".join(f"  {n}" for n in js[:12]))
    inventory_bits.append(f"xpad module: {'loaded' if xpad else 'not loaded'}")
    inventory_bits.append(f"Steam client: {'running' if steam_running else 'not running'}")

    if usb or js or names:
        ctx.add(
            CheckResult(
                id="controller.present",
                section=SECTION,
                severity=Severity.OK,
                message="Controller hardware appears present to the OS",
                details="\n".join(inventory_bits),
            )
        )
    else:
        ctx.add(
            CheckResult(
                id="controller.missing",
                section=SECTION,
                severity=Severity.WARN,
                message="No Xbox-compatible / joystick controller visible to the OS",
                details=(
                    "Checked lsusb, /dev/input/js*, and /proc/bus/input/devices.\n"
                    "If the pad is a Flydigi VADER4 (or similar), try: reseat the 2.4GHz "
                    "dongle, charge the controller, or connect via USB-C wired mode to "
                    "bypass the RF link. Chronic USB -71/-32 errors usually mean dongle/"
                    "RF hardware, not a HaloFixer/launch-options problem."
                ),
            )
        )

    if (usb or names) and not xpad and which("modprobe"):
        # Xbox 360 emulation (045e:028e) needs xpad; warn if absent while device is present.
        if any("045e:028e" in u or "Xbox 360" in u for u in usb + names):
            ctx.add(
                CheckResult(
                    id="controller.xpad",
                    section=SECTION,
                    severity=Severity.WARN,
                    message="Xbox 360-compatible pad present but xpad kernel module is not loaded",
                    details="Try: sudo modprobe xpad — then re-check /dev/input/js0.",
                )
            )

    faults = _recent_usb_faults()
    ctx.meta["controller_usb_faults"] = faults
    if faults and (usb or names or True):
        # Only elevate when we have controller-ish traffic or many faults.
        ctrlish = [
            ln
            for ln in faults
            if re.search(r"045e|xpad|1-[0-9]|magic message|error -71|error -32", ln, re.I)
        ]
        if ctrlish:
            ctx.add(
                CheckResult(
                    id="controller.usb_faults",
                    section=SECTION,
                    severity=Severity.WARN,
                    message=(
                        f"Recent kernel USB faults ({len(ctrlish)} lines) — intermittent "
                        "dongle/RF dropouts can make the pad 'vanish' mid-session"
                    ),
                    details=(
                        "\n".join(ctrlish[-8:])
                        + "\n\nThis is hardware-link noise (EPROTO/EPIPE), not a Steam launch-option "
                        "setting. Prefer a different USB port, wired mode, or a replacement dongle "
                        "if it keeps recurring."
                    ),
                )
            )

    if not steam_running:
        ctx.add(
            CheckResult(
                id="controller.steam_closed",
                section=SECTION,
                severity=Severity.INFO,
                message="Steam is not running — Steam will not 'pick up' a controller until it is",
                details=(
                    "OS-level /dev/input nodes can still exist while Steam is closed. "
                    "Relaunch Steam to bind the pad for Big Picture / in-game Steam Input."
                ),
            )
        )

    installs = ctx.meta.get("_steam_installs") or []
    steam = preferred_steam(installs) if installs else preferred_steam()
    if not steam:
        return

    steam_input, local_path = _read_halo_steam_input(steam.root)
    ctx.meta["halo_steam_input"] = steam_input
    label = _STEAM_INPUT_LABELS.get(steam_input or "", f"unknown ({steam_input})")
    where = str(local_path) if local_path else "localconfig.vdf"

    if steam_input in (None,):
        ctx.add(
            CheckResult(
                id="controller.steam_input_unset",
                section=SECTION,
                severity=Severity.INFO,
                message="No per-game Steam Input override stored for Halo Infinite yet",
                details=(
                    f"Checked {where}. Steam will use its default. For Halo Infinite "
                    "(EAC), the reliable setting is: Halo → Properties → Controller → "
                    "Disable Steam Input — so the game sees native XInput from xpad."
                ),
                fix_id="fix.disable_steam_input",
            )
        )
    elif steam_input == "0":
        ctx.add(
            CheckResult(
                id="controller.steam_input",
                section=SECTION,
                severity=Severity.OK,
                message="Halo Steam Input is Disabled (recommended for EAC / native XInput)",
                details=(
                    f"UseSteamControllerConfig=0 ({label}) in {where}.\n"
                    "Halo Infinite + Easy Anti-Cheat generally work best when Steam does "
                    "not remap the pad — the game talks to the kernel/xpad Xbox 360 device "
                    "directly. This is the setting that correlated with the pad working again "
                    "after Forced On (2) / Enable (1) periods."
                ),
            )
        )
    else:
        ctx.add(
            CheckResult(
                id="controller.steam_input",
                section=SECTION,
                severity=Severity.WARN,
                message=(
                    f"Halo Steam Input is '{label}' — can block or confuse EAC/native "
                    "controller access"
                ),
                details=(
                    f"UseSteamControllerConfig={steam_input} ({label}) in {where}.\n"
                    "Steam Input remapping layers a virtual pad on top of the physical one. "
                    "On Proton + Easy Anti-Cheat titles like Halo Infinite, that often looks "
                    "like 'controller not detected' or flaky input even when /dev/input/js0 "
                    "exists. Recommendation: set Steam Input to Disable for Halo "
                    "(Properties → Controller → Disable Steam Input), or apply "
                    "fix.disable_steam_input."
                ),
                fix_id="fix.disable_steam_input",
            )
        )

    log_path = _steam_controller_log(steam.root)
    if log_path:
        tail = _tail_interesting_controller_log(log_path)
        ctx.meta["controller_log"] = str(log_path)
        opened = any("device opened" in ln.lower() for ln in tail)
        forced_off = any("Forced Off" in ln for ln in tail)
        forced_on = any("Forced On" in ln for ln in tail)
        sev = Severity.OK if opened or steam_input == "0" else Severity.INFO
        note = []
        if forced_off:
            note.append("Log shows 'Opted-in Controller Mask Forced Off' (Steam Input global/off path).")
        if forced_on:
            note.append("Log shows 'Opted-in Controller Mask Forced On'.")
        if opened:
            note.append("Steam recently opened an Xbox-compatible device.")
        ctx.add(
            CheckResult(
                id="controller.steam_log",
                section=SECTION,
                severity=sev,
                message=f"Steam controller log: {log_path.name}",
                details=(
                    ("\n".join(note) + "\n\n" if note else "")
                    + "Recent lines:\n"
                    + "\n".join(tail[-15:])
                ),
            )
        )
