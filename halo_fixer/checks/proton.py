"""Proton compatibility tool inventory."""

from __future__ import annotations

from pathlib import Path

from halo_fixer.models import CheckResult, DiagnosisContext, Severity
from halo_fixer.steam_paths import compatibilitytools_dirs, preferred_steam

SECTION = "Proton"


def _list_tools(dirs: list[Path]) -> list[str]:
    names: list[str] = []
    for d in dirs:
        if not d.is_dir():
            continue
        for child in sorted(d.iterdir()):
            if child.is_dir() and (child / "compatibilitytool.vdf").is_file() or (
                child.is_dir() and (child / "proton").exists()
            ):
                names.append(child.name)
            elif child.is_dir():
                names.append(child.name)
    # Also Valve Proton under steamapps/common
    return names


def run_checks(ctx: DiagnosisContext) -> None:
    installs = ctx.meta.get("_steam_installs") or []
    steam = preferred_steam(installs) if installs else preferred_steam()
    if not steam:
        ctx.add(
            CheckResult(
                id="proton.no_steam",
                section=SECTION,
                severity=Severity.FAIL,
                message="Cannot check Proton tools without Steam",
            )
        )
        return

    dirs = compatibilitytools_dirs(steam)
    ctx.meta["compatibilitytools_dirs"] = [str(d) for d in dirs]
    custom = []
    for d in dirs:
        if d.is_dir():
            for child in sorted(d.iterdir()):
                if child.is_dir():
                    custom.append(child.name)

    # Official Proton versions
    official: list[str] = []
    for lib in steam.libraries:
        common = lib / "steamapps" / "common"
        if not common.is_dir():
            continue
        for child in sorted(common.iterdir()):
            if child.name.startswith("Proton"):
                official.append(child.name)

    ctx.meta["proton_custom"] = custom
    ctx.meta["proton_official"] = official
    ge = [n for n in custom if "GE-Proton" in n or "Proton-GE" in n or n.startswith("GE-")]
    ctx.meta["ge_proton"] = ge

    details = []
    if custom:
        details.append("compatibilitytools.d: " + ", ".join(custom))
    if official:
        details.append("official: " + ", ".join(official[:12]) + ("…" if len(official) > 12 else ""))

    if ge:
        ctx.add(
            CheckResult(
                id="proton.ge",
                section=SECTION,
                severity=Severity.OK,
                message=f"GE-Proton installed: {', '.join(ge)}",
                details="\n".join(details),
            )
        )
    else:
        ctx.add(
            CheckResult(
                id="proton.ge_missing",
                section=SECTION,
                severity=Severity.WARN,
                message="GE-Proton not found in compatibilitytools.d",
                details="\n".join(details) or "No custom Proton tools found",
                fix_id="fix.ge_proton",
            )
        )

    experimental = any("Experimental" in n for n in official)
    if experimental:
        ctx.add(
            CheckResult(
                id="proton.experimental",
                section=SECTION,
                severity=Severity.OK,
                message="Proton Experimental present",
            )
        )
