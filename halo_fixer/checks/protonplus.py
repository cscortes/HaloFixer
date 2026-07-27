"""ProtonPlus detection."""

from __future__ import annotations

from halo_fixer.models import CheckResult, DiagnosisContext, Severity
from halo_fixer.util import run_ok, which

SECTION = "ProtonPlus"


def run_checks(ctx: DiagnosisContext) -> None:
    flatpak = "com.vysp3r.ProtonPlus" in run_ok(
        ["flatpak", "list", "--app", "--columns=application"]
    )
    rpm = "protonplus-" in run_ok(["rpm", "-q", "protonplus"]) or which("protonplus")
    cli = which("protonplus")
    if not cli and flatpak:
        # flatpak run may work
        help_out = run_ok(["flatpak", "run", "com.vysp3r.ProtonPlus", "--help"])
        if help_out:
            cli = "flatpak run com.vysp3r.ProtonPlus"

    ctx.meta["protonplus_flatpak"] = flatpak
    ctx.meta["protonplus_rpm"] = bool(rpm)
    ctx.meta["protonplus_cli"] = cli

    if flatpak or rpm:
        ctx.add(
            CheckResult(
                id="protonplus.installed",
                section=SECTION,
                severity=Severity.OK,
                message="ProtonPlus installed "
                + ("(Flatpak)" if flatpak else "(RPM)")
                + (f"; CLI: {cli}" if cli else ""),
            )
        )
    else:
        ctx.add(
            CheckResult(
                id="protonplus.missing",
                section=SECTION,
                severity=Severity.WARN,
                message="ProtonPlus not installed — useful for installing/updating GE-Proton",
                fix_id="fix.protonplus",
            )
        )
