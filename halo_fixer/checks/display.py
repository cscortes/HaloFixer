"""Monitor / resolution checks."""

from __future__ import annotations

from halo_fixer.display_util import enumerate_displays, gdctl_primary_count, session_type
from halo_fixer.models import CheckResult, DiagnosisContext, Severity
from halo_fixer.util import home, run_ok

SECTION = "Displays"


def _is_hybrid_gpu(ctx: DiagnosisContext) -> bool:
    vendors = {g.get("vendor") for g in ctx.meta.get("gpus", [])}
    return {"nvidia", "amd"} <= vendors or {"nvidia", "intel"} <= vendors


def _check_hybrid_gpu_journal(ctx: DiagnosisContext) -> None:
    """Scan this boot's journal for the hybrid-GPU black-screen/crash signature.

    Seen pattern: external monitor wired to one GPU, laptop panel to the other;
    cross-GPU framebuffer sharing fails, the compositing GPU runs out of memory
    servicing repeated copy attempts, and gnome-shell crash-loops.
    """
    if not _is_hybrid_gpu(ctx):
        return
    pattern = (
        "Not enough memory for command submission"
        "|Failed to initialize accelerated iGPU/dGPU framebuffer sharing"
        "|No EGL display"
    )
    hits = run_ok(["journalctl", "-b", "-g", pattern, "--no-pager"], timeout=10)
    lines = [ln for ln in hits.splitlines() if ln.strip()]
    if not lines:
        return
    ctx.add(
        CheckResult(
            id="display.hybrid_gpu_crash",
            section=SECTION,
            severity=Severity.WARN,
            message="This boot's journal shows hybrid-GPU display/framebuffer-sharing errors",
            details=(
                "Typically caused by a broken NVIDIA glvnd/EGL install (see GPU section) "
                "combined with a monitor on the discrete GPU and another on the "
                "integrated GPU. Can crash-loop gnome-shell and blank all displays.\n\n"
                + "\n".join(lines[-15:])
            ),
        )
    )


def _check_gnome_monitors_xml(ctx: DiagnosisContext) -> None:
    """Flag a GNOME monitors.xml layout likely to blank all displays on hybrid GPUs."""
    if "gnome" not in ctx.meta.get("desktop", ""):
        return
    path = home() / ".config" / "monitors.xml"
    if not path.is_file():
        return
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return

    import xml.etree.ElementTree as ET

    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        ctx.add(
            CheckResult(
                id="display.monitors_xml_invalid",
                section=SECTION,
                severity=Severity.WARN,
                message="~/.config/monitors.xml is not valid XML — GNOME may fail to apply any saved layout",
            )
        )
        return

    configs = root.findall("configuration")
    scales: set[float] = set()
    suspicious: list[str] = []
    for cfg in configs:
        for lm in cfg.findall("logicalmonitor"):
            scale_el = lm.find("scale")
            x_el = lm.find("x")
            if scale_el is not None and scale_el.text:
                try:
                    scales.add(round(float(scale_el.text), 2))
                except ValueError:
                    pass
            if x_el is not None and x_el.text:
                try:
                    if abs(int(x_el.text)) > 10000:
                        suspicious.append(f"x={x_el.text}")
                except ValueError:
                    pass

    if not configs or (not suspicious and not (_is_hybrid_gpu(ctx) and len(scales) > 1 and len(configs) > 1)):
        return

    ctx.add(
        CheckResult(
            id="display.monitors_xml_risky",
            section=SECTION,
            severity=Severity.WARN,
            message="GNOME monitors.xml layout risks a black screen on hybrid GPU + multi-monitor",
            details=(
                f"{len(configs)} saved layout(s), scales seen: {sorted(scales)}"
                + (f", suspicious offsets: {', '.join(suspicious)}" if suspicious else "")
                + "\nIf plugging in a second monitor blanks all displays: back up "
                "~/.config/monitors.xml, reset it to one simple layout, then "
                "reconfigure via Settings → Displays at 100% scale."
            ),
        )
    )


def _monitors_xml_primary_summary() -> list[dict]:
    """Summarize each saved monitors.xml configuration's primary designation.

    GNOME stores *separate* configurations for different plug states (e.g. one
    for laptop-only, one for laptop+external). Each configuration should mark
    at most one logical monitor as primary — typically the laptop panel in the
    laptop-only config, and the external display in the dual-monitor config.
    Seeing `<primary>yes</primary>` on eDP-1 *and* on DP-2 across two different
    configurations is normal, not a dual-primary bug.
    """
    path = home() / ".config" / "monitors.xml"
    if not path.is_file():
        return []
    import xml.etree.ElementTree as ET

    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return []
    summary: list[dict] = []
    for i, cfg in enumerate(root.findall("configuration")):
        primaries: list[str] = []
        connectors: list[str] = []
        for lm in cfg.findall("logicalmonitor"):
            for m in lm.findall("monitor"):
                conn = (m.findtext("monitorspec/connector") or "").strip()
                if conn:
                    connectors.append(conn)
            if (lm.findtext("primary") or "").strip().lower() in ("yes", "true", "1"):
                for m in lm.findall("monitor"):
                    conn = (m.findtext("monitorspec/connector") or "").strip()
                    if conn:
                        primaries.append(conn)
        summary.append(
            {
                "index": i,
                "connectors": connectors,
                "primaries": primaries,
            }
        )
    return summary


def _check_gnome_primary_ambiguous(ctx: DiagnosisContext) -> None:
    """Reconcile Mutter/`gdctl` primary flags with saved monitors.xml configs.

    GNOME Settings only lets you pick *one* Primary Display for the current
    layout — there is no per-monitor "uncheck primary on the laptop" control.
    `~/.config/monitors.xml` also stores separate configs for different plug
    states, each with its own single primary (laptop-only vs dual is normal).

    Mutter's live DisplayConfig (what `gdctl show` prints) has been observed to
    report `Primary: yes` on *every* logical monitor even when monitors.xml and
    Settings only designate one. When the saved dual-monitor config already has
    exactly one primary, treat that as a reporting quirk (INFO), not a Settings
    misconfiguration the user can "uncheck" away.
    """
    if "gnome" not in ctx.meta.get("desktop", ""):
        return
    count = gdctl_primary_count()
    if count <= 1:
        return

    xml_summary = _monitors_xml_primary_summary()
    # Prefer the saved config that matches currently-connected outputs, if any.
    connected = {d.get("name") for d in (ctx.meta.get("displays") or []) if d.get("name")}
    matching = [
        c
        for c in xml_summary
        if connected and set(c["connectors"]) == connected
    ] or [
        c
        for c in xml_summary
        if connected and connected.issubset(set(c["connectors"]))
    ]
    bad_xml = [c for c in xml_summary if len(c["primaries"]) > 1]
    good_match = next((c for c in matching if len(c["primaries"]) == 1), None)

    if good_match and not bad_xml:
        primary = good_match["primaries"][0]
        ctx.add(
            CheckResult(
                id="display.gnome_multi_primary",
                section=SECTION,
                severity=Severity.INFO,
                message=(
                    f"`gdctl` reports {count} monitors as Primary, but monitors.xml "
                    f"already has a single primary ({primary}) for this layout"
                ),
                details=(
                    "GNOME Settings only exposes one Primary Display control for the "
                    "current layout — you can't independently uncheck primary on the "
                    "laptop panel. `~/.config/monitors.xml` also keeps *separate* "
                    "configurations for different plug states (e.g. laptop-only with "
                    "eDP-1 primary, and dual-monitor with DP-2 primary); that is "
                    "normal, not a dual-primary bug.\n\n"
                    "What you're seeing in `gdctl show` / Mutter's live DisplayConfig "
                    "is a reporting quirk where every logical monitor can show "
                    "`Primary: yes` even though the saved config (and Settings) only "
                    "designate one. If Halo/gamescope already open on the monitor you "
                    "selected as Primary, this is safe to ignore."
                ),
            )
        )
        return

    if bad_xml:
        details = (
            "A single monitors.xml configuration marks more than one logical "
            "monitor as primary (unusual — Settings can't create this). "
            "Details: "
            + "; ".join(
                f"config#{c['index']} primaries={c['primaries']}" for c in bad_xml
            )
            + ". Fix: Settings → Displays → select the monitor you want → enable "
            "'Primary Display' → Apply (or reset ~/.config/monitors.xml and "
            "reconfigure)."
        )
        sev = Severity.WARN
        msg = "monitors.xml has a configuration with multiple Primary monitors"
    else:
        details = (
            f"`gdctl show` reports {count} logical monitors as Primary, and no "
            "matching single-primary monitors.xml layout was found for the "
            "currently-connected outputs. In Settings → Displays, select the "
            "monitor you want as Primary and Apply. Note: GNOME only offers one "
            "Primary Display control — it is not a per-monitor checkbox you can "
            "clear on the other panel."
        )
        sev = Severity.WARN
        msg = (
            f"GNOME/Mutter reports {count} monitors as Primary (should be exactly 1)"
        )

    ctx.add(
        CheckResult(
            id="display.gnome_multi_primary",
            section=SECTION,
            severity=sev,
            message=msg,
            details=details,
        )
    )


def run_checks(ctx: DiagnosisContext) -> None:
    displays = enumerate_displays()
    ctx.meta["displays"] = [
        {
            "name": d.name,
            "width": d.width,
            "height": d.height,
            "scale": d.scale,
            "refresh_hz": d.refresh_hz,
            "primary": d.primary,
            "is_4k": d.is_4k_class,
            "is_5k": d.is_5k_class,
            "hdr_capable": d.hdr_capable,
            "source": d.source,
        }
        for d in displays
    ]

    if not displays:
        ctx.add(
            CheckResult(
                id="display.none",
                section=SECTION,
                severity=Severity.WARN,
                message="Could not enumerate displays (try installing vulkan-tools / use a graphical session)",
            )
        )
        _check_gnome_monitors_xml(ctx)
        _check_hybrid_gpu_journal(ctx)
        _check_gnome_primary_ambiguous(ctx)
        return

    lines = [d.label() for d in displays]
    has_5k = any(d.is_5k_class for d in displays)
    has_4k = any(d.is_4k_class for d in displays)
    fractional = [d for d in displays if abs(d.scale - 1.0) > 0.01]
    primary = next((d for d in displays if d.primary), displays[0])

    ctx.meta["primary_display"] = {
        "name": primary.name,
        "width": primary.width,
        "height": primary.height,
        "scale": primary.scale,
        "refresh_hz": primary.refresh_hz,
    }
    ctx.meta["has_5k"] = has_5k
    ctx.meta["has_4k"] = has_4k

    ctx.add(
        CheckResult(
            id="display.inventory",
            section=SECTION,
            severity=Severity.OK,
            message=f"{len(displays)} connected output(s); session={session_type()}",
            details="\n".join(lines),
        )
    )

    if has_5k:
        ctx.add(
            CheckResult(
                id="display.5k",
                section=SECTION,
                severity=Severity.WARN,
                message="5K-class display detected — native Halo resolution will be very heavy under Proton",
                details=(
                    "Native PRIME at full ultrawide has busy-spin locked on this hybrid "
                    "setup — prefer fix.gamescope_native (Entry 22: full 5120×1440 "
                    "gamescope, no --force-grab-cursor). Optional fix.gamescope_cap "
                    "half-caps internal pixels (e.g. 2560×720) if boot stalls; that path "
                    "regressed look here. In-game resolution scale still helps either way."
                ),
                fix_id="fix.gamescope_native",
            )
        )
        ctx.set_verdict("display", "5K-class — prefer full-native gamescope")
    elif has_4k:
        ctx.add(
            CheckResult(
                id="display.4k",
                section=SECTION,
                severity=Severity.WARN,
                message="4K-class display detected — consider capping Halo below native",
                fix_id="fix.gamescope_cap",
            )
        )
        ctx.set_verdict("display", "4K-class — consider resolution cap")
    else:
        ctx.set_verdict("display", f"{primary.width}x{primary.height} primary")

    if fractional:
        ctx.add(
            CheckResult(
                id="display.scale",
                section=SECTION,
                severity=Severity.WARN,
                message=(
                    "Non-100% display scale (fractional/HiDPI) can break Xwayland/gamescope sizing; "
                    "try setting the laptop panel to 100% scale"
                ),
                details=(
                    "\n".join(f"{d.name}: {d.scale_percent}%" for d in fractional)
                    + "\n\nSuggestion: Settings → Displays → set the laptop monitor Scale to 100% and re-run "
                    "HaloFixer. This removes fractional-scale behavior that can confuse Xwayland/gamescope "
                    "fullscreen sizing and (indirectly) mouse capture."
                ),
                fix_id="fix.gamescope_cap",
            )
        )

    if len(displays) > 1:
        scales = {round(d.scale, 2) for d in displays}
        sizes = {(d.width, d.height) for d in displays}
        if len(scales) > 1 or len(sizes) > 1:
            ctx.add(
                CheckResult(
                    id="display.mixed",
                    section=SECTION,
                    severity=Severity.WARN,
                    message="Mixed DPI/resolution multi-monitor setup — fullscreen/mouse capture issues are common",
                    details=(
                        "\n".join(lines)
                        + "\n\nIf the risk is coming from fractional scaling on the laptop, setting that panel to "
                        "100% scale should reduce the DPI side of the issue. The resolutions will still differ "
                        "until both displays use the same resolution, so this WARN may remain as informational."
                    ),
                )
            )

    # Ultrawide info
    if primary.width and primary.height:
        aspect = primary.width / primary.height
        if aspect > 2.0:
            ctx.add(
                CheckResult(
                    id="display.ultrawide",
                    section=SECTION,
                    severity=Severity.INFO,
                    message=f"Ultrawide-ish primary aspect (~{aspect:.2f}:1)",
                )
            )

    _check_gnome_monitors_xml(ctx)
    _check_hybrid_gpu_journal(ctx)
    _check_gnome_primary_ambiguous(ctx)
