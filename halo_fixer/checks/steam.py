"""Steam install detection checks."""

from __future__ import annotations

from halo_fixer.models import CheckResult, DiagnosisContext, Severity
from halo_fixer.steam_paths import discover_steam_installs, preferred_steam
from halo_fixer.util import run_ok

SECTION = "Steam"


def run_checks(ctx: DiagnosisContext) -> None:
    installs = discover_steam_installs()
    ctx.meta["steam_roots"] = [{"kind": i.kind, "root": str(i.root)} for i in installs]
    # Keep objects for later checks in-process only
    ctx.meta["_steam_installs"] = installs

    if not installs:
        ctx.add(
            CheckResult(
                id="steam.missing",
                section=SECTION,
                severity=Severity.FAIL,
                message="Steam not found (neither RPM/native data dir nor Flatpak)",
                fix_id="fix.steam",
            )
        )
        return

    kinds = {i.kind for i in installs}
    if len(kinds) > 1:
        ctx.add(
            CheckResult(
                id="steam.dual",
                section=SECTION,
                severity=Severity.WARN,
                message="Both native and Flatpak Steam detected — prefer native RPM on Fedora",
                details="\n".join(f"{i.kind}: {i.root}" for i in installs),
            )
        )

    pref = preferred_steam(installs)
    assert pref is not None
    ctx.meta["steam_preferred"] = {"kind": pref.kind, "root": str(pref.root)}
    ctx.meta["steam_libraries"] = [str(p) for p in pref.libraries]

    details = [
        f"kind={pref.kind}",
        f"root={pref.root}",
        f"binary={pref.binary or 'n/a'}",
        "libraries:",
        *[f"  {p}" for p in pref.libraries],
    ]

    # Binary / runtime sanity
    steam_sh = pref.root / "steam.sh"
    ubuntu = pref.root / "ubuntu12_32" / "steam"
    sniper = list(pref.root.glob("steamapps/common/SteamLinuxRuntime_sniper"))
    if not steam_sh.exists() and not ubuntu.exists() and pref.kind == "native":
        ctx.add(
            CheckResult(
                id="steam.binaries",
                section=SECTION,
                severity=Severity.WARN,
                message="Steam data root found but steam.sh / ubuntu12_32 binary missing",
                details="\n".join(details),
            )
        )
    else:
        ctx.add(
            CheckResult(
                id="steam.ok",
                section=SECTION,
                severity=Severity.OK,
                message=f"Steam ({pref.kind}) at {pref.root}",
                details="\n".join(details),
            )
        )

    if sniper:
        ctx.add(
            CheckResult(
                id="steam.sniper",
                section=SECTION,
                severity=Severity.OK,
                message="SteamLinuxRuntime_sniper present",
            )
        )

    if pref.kind == "flatpak":
        overrides = run_ok(["flatpak", "override", "--show", "com.valvesoftware.Steam"])
        ctx.add(
            CheckResult(
                id="steam.flatpak",
                section=SECTION,
                severity=Severity.INFO,
                message="Using Flatpak Steam — ensure GPU and library filesystem permissions",
                details=overrides.strip()[:500] or "No user overrides shown",
                fix_id="fix.flatpak_steam",
            )
        )
