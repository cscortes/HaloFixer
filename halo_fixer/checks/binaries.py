"""Verify expected Halo/Steam/Proton binaries and support libraries exist
at their expected paths, are regular non-empty files, and (where it
matters — native ELF binaries/scripts) carry the executable permission
bit. Catches partial installs, interrupted downloads/updates, and file
permission mistakes that would otherwise surface as confusing runtime
failures ("command not found", instant crash, EAC handshake failure).
"""

from __future__ import annotations

import os
from pathlib import Path

from halo_fixer.models import CheckResult, DiagnosisContext, Severity
from halo_fixer.util import home

SECTION = "Binaries"


def _inspect(path: Path, *, executable: bool = False) -> tuple[bool, str]:
    """Return (ok, reason) for a single expected file."""
    try:
        path.lstat()
    except OSError:
        return False, "missing"
    if not path.exists():
        return False, "broken symlink"
    if not path.is_file():
        return False, "not a regular file"
    try:
        size = path.stat().st_size
    except OSError:
        return False, "unreadable"
    if size == 0:
        return False, "zero-byte file (likely truncated/corrupted)"
    if executable and not os.access(path, os.X_OK):
        return False, "missing executable permission (chmod +x needed)"
    return True, "ok"


def _check_halo_exe(ctx: DiagnosisContext) -> None:
    game_path = ctx.meta.get("halo_game_path")
    if not game_path:
        return
    game = Path(game_path)
    if not game.is_dir():
        return

    # Bounded to top two levels — Halo Infinite's tree is large, avoid a
    # full recursive walk just to find the launcher executable.
    exes = list(game.glob("*.exe")) + list(game.glob("*/*.exe"))
    named = [p for p in exes if "halo" in p.name.lower()]
    candidates = named or exes
    if not candidates:
        ctx.add(
            CheckResult(
                id="bin.halo_exe",
                section=SECTION,
                severity=Severity.FAIL,
                message="No .exe found under the Halo Infinite install — install may be corrupted",
                details=f"Searched: {game}",
            )
        )
        return

    problems: list[str] = []
    verified: list[str] = []
    for exe in candidates[:5]:
        ok, reason = _inspect(exe)
        (verified if ok else problems).append(f"{exe}" + ("" if ok else f": {reason}"))

    if problems:
        ctx.add(
            CheckResult(
                id="bin.halo_exe",
                section=SECTION,
                severity=Severity.FAIL,
                message="Halo Infinite executable(s) missing or corrupted — verify game files in Steam",
                details="\n".join(problems),
            )
        )
    else:
        ctx.add(
            CheckResult(
                id="bin.halo_exe",
                section=SECTION,
                severity=Severity.OK,
                message=f"Verified {len(verified)} Halo Infinite executable(s)",
                details="\n".join(verified),
            )
        )


def _check_eac(ctx: DiagnosisContext) -> None:
    game_path = ctx.meta.get("halo_game_path")
    compatdata = ctx.meta.get("halo_compatdata")
    candidates: list[Path] = []
    if game_path:
        candidates.extend(Path(game_path).glob("*EasyAntiCheat*"))
    if compatdata:
        candidates.extend(list(Path(compatdata).rglob("*EasyAntiCheat*"))[:20])
    files = [p for p in candidates if p.is_file()][:10]
    if not files:
        return  # halo.eac already reports total absence

    problems: list[str] = []
    verified: list[str] = []
    for f in files:
        ok, reason = _inspect(f)
        (verified if ok else problems).append(f"{f}" + ("" if ok else f": {reason}"))

    if problems:
        ctx.add(
            CheckResult(
                id="bin.eac",
                section=SECTION,
                severity=Severity.FAIL,
                message="Easy Anti-Cheat file(s) missing or zero-byte — verify game files in Steam",
                details="\n".join(problems),
            )
        )
    else:
        ctx.add(
            CheckResult(
                id="bin.eac",
                section=SECTION,
                severity=Severity.OK,
                message=f"Verified {len(verified)} Easy Anti-Cheat file(s)",
                details="\n".join(verified[:5]),
            )
        )


def _check_proton_binaries(ctx: DiagnosisContext) -> None:
    custom = ctx.meta.get("proton_custom") or []
    official = ctx.meta.get("proton_official") or []
    if not custom and not official:
        return

    tool_dirs = [Path(p) for p in ctx.meta.get("compatibilitytools_dirs") or []]
    lib_dirs = [Path(p) for p in ctx.meta.get("steam_libraries") or []]

    checked = 0
    problems: list[str] = []

    for name in custom:
        launcher = next(
            (d / name / "proton" for d in tool_dirs if (d / name / "proton").exists()),
            None,
        )
        if launcher is None:
            problems.append(f"{name}: proton launcher script not found under compatibilitytools.d")
            continue
        checked += 1
        ok, reason = _inspect(launcher, executable=True)
        if not ok:
            problems.append(f"{launcher}: {reason}")

    for name in official:
        launcher = next(
            (
                lib / "steamapps" / "common" / name / "proton"
                for lib in lib_dirs
                if (lib / "steamapps" / "common" / name / "proton").exists()
            ),
            None,
        )
        if launcher is None:
            problems.append(f"{name}: proton launcher script not found under steamapps/common")
            continue
        checked += 1
        ok, reason = _inspect(launcher, executable=True)
        if not ok:
            problems.append(f"{launcher}: {reason}")

    if problems:
        ctx.add(
            CheckResult(
                id="bin.proton",
                section=SECTION,
                severity=Severity.FAIL,
                message=f"{len(problems)} Proton launcher script(s) missing or not executable",
                details="\n".join(problems),
            )
        )
    elif checked:
        ctx.add(
            CheckResult(
                id="bin.proton",
                section=SECTION,
                severity=Severity.OK,
                message=f"Verified {checked} Proton launcher script(s) present and executable",
            )
        )


def _check_steam_binaries(ctx: DiagnosisContext) -> None:
    pref = ctx.meta.get("steam_preferred")
    if not pref or pref.get("kind") != "native":
        return
    root = Path(pref["root"])
    candidates = [root / "steam.sh", root / "ubuntu12_32" / "steam"]
    present = [c for c in candidates if c.exists()]
    if not present:
        return  # steam.py already flags a fully missing install

    problems: list[str] = []
    for c in present:
        ok, reason = _inspect(c, executable=True)
        if not ok:
            problems.append(f"{c}: {reason}")

    if problems:
        ctx.add(
            CheckResult(
                id="bin.steam",
                section=SECTION,
                severity=Severity.FAIL,
                message="Steam binary present but not runnable",
                details="\n".join(problems),
            )
        )
    else:
        ctx.add(
            CheckResult(
                id="bin.steam",
                section=SECTION,
                severity=Severity.OK,
                message="Steam binaries present and executable",
            )
        )


def _check_host_tools(ctx: DiagnosisContext) -> None:
    import shutil

    tools = ["gamemoderun", "gamescope", "vulkaninfo", "nvidia-smi", "protontricks"]
    problems: list[str] = []
    found: list[str] = []
    for t in tools:
        p = shutil.which(t)
        if not p:
            continue
        ok, reason = _inspect(Path(p), executable=True)
        if ok:
            found.append(t)
        else:
            problems.append(f"{t} ({p}): {reason}")

    if problems:
        ctx.add(
            CheckResult(
                id="bin.tools",
                section=SECTION,
                severity=Severity.WARN,
                message=f"{len(problems)} host tool binary(ies) found on PATH but not runnable",
                details="\n".join(problems),
            )
        )


def _check_staged_gamemode(ctx: DiagnosisContext) -> None:
    base = home() / ".steam-runtime-libs" / "gamemode"
    if not base.is_dir():
        return

    problems: list[str] = []
    verified: list[str] = []
    for sub in ("Lib64", "Lib"):
        so = base / sub / "libgamemode.so"
        if not so.exists():
            continue
        ok, reason = _inspect(so)
        if not ok:
            problems.append(f"{so}: {reason}")
            continue
        try:
            magic = so.open("rb").read(4)
        except OSError:
            magic = b""
        if magic != b"\x7fELF":
            problems.append(f"{so}: does not look like a valid ELF shared object")
        else:
            verified.append(str(so))

    if problems:
        ctx.add(
            CheckResult(
                id="bin.gamemode_stage",
                section=SECTION,
                severity=Severity.WARN,
                message="Staged GameMode library looks corrupted",
                details="\n".join(problems),
                fix_id="fix.gamemode_stage",
            )
        )
    elif verified:
        ctx.add(
            CheckResult(
                id="bin.gamemode_stage",
                section=SECTION,
                severity=Severity.OK,
                message="Staged libgamemode.so verified (valid ELF)",
                details="\n".join(verified),
            )
        )


def run_checks(ctx: DiagnosisContext) -> None:
    _check_halo_exe(ctx)
    _check_eac(ctx)
    _check_proton_binaries(ctx)
    _check_steam_binaries(ctx)
    _check_host_tools(ctx)
    _check_staged_gamemode(ctx)
