"""HaloFixer CLI: diagnose Halo Infinite on Fedora, then apply approved fixes."""

from __future__ import annotations

import argparse
import sys

from halo_fixer.models import DiagnosisContext, Fix
from halo_fixer.report import print_report
from halo_fixer.util import steam_or_halo_running


def _run_all_checks(ctx: DiagnosisContext) -> None:
    from halo_fixer.checks import (
        binaries,
        controller,
        display,
        gpu,
        halo,
        halo_game_settings,
        hdr,
        proton,
        protonplus,
        steam,
        system,
        wayland,
    )

    # Order matters: Steam/Halo before HDR so launch options are known;
    # Controller after Steam/Halo so preferred steam root + AppID meta exist.
    system.run_checks(ctx)
    gpu.run_checks(ctx)
    wayland.run_checks(ctx)
    display.run_checks(ctx)
    steam.run_checks(ctx)
    proton.run_checks(ctx)
    protonplus.run_checks(ctx)
    halo.run_checks(ctx)
    controller.run_checks(ctx)
    binaries.run_checks(ctx)
    _reconcile_gpu_pin_warnings(ctx)
    _reconcile_gamescope_display_warnings(ctx)
    hdr.run_checks(ctx)
    halo_game_settings.run_checks(ctx)


def _reconcile_gpu_pin_warnings(ctx: DiagnosisContext) -> None:
    """Downgrade Vulkan-order pin warning when launch options already pin the GPU."""
    from halo_fixer.models import Severity

    if not ctx.meta.get("halo_gpu_pinned"):
        return
    for r in ctx.results:
        if r.id == "gpu.wrong_order" and r.fix_id == "fix.pin_gpu":
            # Keep informational note; only keep pin_gpu fix if duplicates need cleanup
            if any(x.id == "halo.gpu_pin_dupes" for x in ctx.results):
                r.message = (
                    "Vulkan lists another GPU first; pin is set but launch options need cleanup"
                )
                r.severity = Severity.WARN
            else:
                r.severity = Severity.INFO
                r.fix_id = None
                r.message = (
                    "Vulkan lists another GPU first, but Halo launch options already pin NVIDIA"
                )
                r.details = "Safe to ignore default Vulkan order while PRIME/DXVK filter is set."


def _reconcile_gamescope_display_warnings(ctx: DiagnosisContext) -> None:
    """Downgrade the static 'heavy display' warnings once gamescope is already
    active and appropriately capped for it.

    ``display.5k``/``display.4k``/``display.scale`` (checks/display.py) run before
    Halo's launch options are known, so they can only ever check "is this display
    class heavy" — a fact that never changes and never clears, even after
    ``fix.gamescope_cap`` is applied and actually caps the internal render
    resolution. The real, launch-options-aware verdict is computed later by
    ``halo.gamescope_heavy_internal``/``halo.gamescope`` (checks/halo.py). Without
    this reconciliation, re-running ``--check-only`` after a successful
    ``fix.gamescope_cap`` apply would misleadingly keep showing the exact same
    WARN forever, which looks like the fix silently did nothing.
    """
    from halo_fixer.models import Severity

    if not ctx.meta.get("gamescope_active"):
        return
    capped = ctx.meta.get("gamescope_internal_capped", True)
    for r in ctx.results:
        if r.id in ("display.5k", "display.4k") and r.severity == Severity.WARN:
            if capped:
                r.severity = Severity.OK
                r.fix_id = None
                r.message = r.message.split(" — ")[0] + " — already capped via gamescope"
                r.details = "gamescope is active with an internal resolution below native; see In-Game Settings/Halo Infinite for the live launch options."
            else:
                # Already covered by the more specific halo.gamescope_heavy_internal
                # WARN below; avoid showing the same recommendation twice.
                r.severity = Severity.INFO
                r.fix_id = None
        if r.id == "display.scale" and r.severity == Severity.WARN:
            r.severity = Severity.INFO
            r.fix_id = None
            r.details = (r.details + "\n" if r.details else "") + (
                "gamescope is already active, which gives Halo its own fixed-size nested "
                "surface — this largely sidesteps Xwayland's fractional-scale sizing issues "
                "for the game itself, even though the underlying display scale is unchanged."
            )


def _register_all_fixes(ctx: DiagnosisContext) -> None:
    from halo_fixer.fixes import (
        halo_settings_fix,
        intro_videos,
        packages,
        proton_tools,
        steam_config,
        xbl_credentials,
    )

    packages.register(ctx)
    proton_tools.register(ctx)
    steam_config.register(ctx)
    halo_settings_fix.register(ctx)
    xbl_credentials.register(ctx)
    intro_videos.register(ctx)
    _register_gamemode_stage(ctx)


def _register_gamemode_stage(ctx: DiagnosisContext) -> None:
    """Stage libgamemode into a Steam-visible path when GameMode is installed."""
    from pathlib import Path
    import shutil

    from halo_fixer.fix_ids import registerable_fix_ids

    needed = registerable_fix_ids(ctx)
    launch = ctx.meta.get("halo_launch_options") or ""
    force = bool(ctx.meta.get("force_register_all"))
    if "fix.gamemode_stage" not in needed:
        return
    # When not force-registering, only offer staging if GameMode is present and
    # relevant to Halo's launch options (or about to be).
    if not force:
        if not ctx.meta.get("gamemode"):
            return
        if "fix.gamemode" in needed:
            return
        if "gamemoderun" not in launch and "fix.launch_options" not in needed:
            return

    def apply() -> tuple[bool, str]:
        lib64 = Path("/usr/lib64/libgamemode.so")
        lib32 = Path("/usr/lib/libgamemode.so")
        if not lib64.exists():
            cands = list(Path("/usr/lib64").glob("libgamemode.so*"))
            lib64 = cands[0] if cands else lib64
        dest = Path.home() / ".steam-runtime-libs" / "gamemode"
        dest64 = dest / "Lib64"
        dest32 = dest / "Lib"
        dest64.mkdir(parents=True, exist_ok=True)
        dest32.mkdir(parents=True, exist_ok=True)
        copied = []
        if lib64.exists():
            target = dest64 / "libgamemode.so"
            shutil.copy2(lib64, target)
            copied.append(str(target))
        if lib32.exists():
            target = dest32 / "libgamemode.so"
            shutil.copy2(lib32, target)
            copied.append(str(target))
        if not copied:
            return False, "Could not find host libgamemode.so"
        hint = (
            f'LD_LIBRARY_PATH="$HOME/.steam-runtime-libs/gamemode/Lib:'
            f'$HOME/.steam-runtime-libs/gamemode/Lib64:$LD_LIBRARY_PATH" '
            f"gamemoderun %command%"
        )
        return True, "Staged: " + ", ".join(copied) + f"\nAdd to launch options if needed:\n{hint}"

    ctx.register_fix(
        Fix(
            id="fix.gamemode_stage",
            title="Stage GameMode libs for Steam pressure-vessel",
            description="Copies libgamemode.so into ~/.steam-runtime-libs/gamemode/",
            apply=apply,
            auto_with_all=False,
        )
    )


def _print_fix_menu(fixes: dict | list) -> None:
    from halo_fixer.fix_ids import fix_label, numbered_fixes
    from halo_fixer.models import Fix

    if isinstance(fixes, list):
        fix_map = {f.id: f for f in fixes}
    else:
        fix_map = fixes
    ordered = numbered_fixes(fix_map)
    print(f"\nFound {len(ordered)} fixable issue(s) (global fix ids):")
    for num, fix in ordered:
        extra = " [optional — not in --fix-all]" if not fix.auto_with_all else ""
        closed = " (Steam/Halo must be closed)" if fix.requires_steam_closed else ""
        print(f"  [{fix_label(fix.id)}] {fix.title}{extra}{closed}")
        print(f"      {fix.description}")


def _parse_fix_selection(choice: str, fixes: dict | list) -> list[str]:
    """Parse comma-separated global numbers and/or fix ids."""
    from halo_fixer.fix_ids import resolve_selector

    if isinstance(fixes, list):
        fix_map = {f.id: f for f in fixes}
    else:
        fix_map = fixes

    selected: list[str] = []
    for part in choice.replace(" ", "").split(","):
        if not part:
            continue
        fid = resolve_selector(part, fix_map)
        if fid:
            selected.append(fid)
        else:
            print(f"Unknown fix selector: {part!r} (use #N, number, or name like gamemode)")
    seen: set[str] = set()
    out: list[str] = []
    for fid in selected:
        if fid not in seen:
            seen.add(fid)
            out.append(fid)
    return out


def _resolve_cli_fixes(ctx: DiagnosisContext, selectors: list[str]) -> list[str]:
    from halo_fixer.fix_ids import fix_label, numbered_fixes

    if not selectors:
        return []
    joined = ",".join(selectors)
    selected = _parse_fix_selection(joined, ctx.fixes)
    if not selected:
        print("No matching fixes for --fix selectors.", file=sys.stderr)
        print("Available:", file=sys.stderr)
        for num, f in numbered_fixes(ctx.fixes):
            print(f"  [{fix_label(f.id)}] {f.title}", file=sys.stderr)
    return selected


def _apply_fixes(ctx: DiagnosisContext, fix_ids: list[str]) -> int:
    if not fix_ids:
        return 0
    running = steam_or_halo_running()
    needs_closed = [
        ctx.fixes[fid]
        for fid in fix_ids
        if fid in ctx.fixes and ctx.fixes[fid].requires_steam_closed
    ]
    if needs_closed and running:
        print(
            f"\nWarning: Steam/Halo appear running ({', '.join(running)}). "
            "Fixes that edit configs will fail until you close them."
        )

    failures = 0
    for fid in fix_ids:
        fix = ctx.fixes.get(fid)
        if not fix:
            continue
        print(f"\n=== Applying: {fix.title} ({fix.id}) ===")
        try:
            ok, msg = fix.apply()
        except Exception as e:  # noqa: BLE001
            ok, msg = False, str(e)
        if ok:
            print(f"OK: {msg}")
        else:
            print(f"FAILED: {msg}")
            failures += 1
    return failures


def _confirm_fix_all(ctx: DiagnosisContext, fix_ids: list[str]) -> bool:
    """Warn and ask before applying the bulk --fix-all set."""
    from halo_fixer.fix_ids import fix_label

    print("\nAbout to apply these non-optional fixes flagged by this check run:")
    for fid in fix_ids:
        fix = ctx.fixes.get(fid)
        if not fix:
            continue
        closed = " (Steam/Halo must be closed)" if fix.requires_steam_closed else ""
        print(f"  [{fix_label(fix.id)}] {fix.title}{closed}")
    print(
        "\nAre you sure? Some of these may:\n"
        "  - edit Steam/Proton/Halo config files (VDF, user.reg, SpecControlSettings.json)\n"
        "  - install or reinstall system packages via sudo/dnf\n"
        "  - change group membership or Flatpak overrides\n"
        "  - alter display-related launch options (gamescope, GPU pin, HDR)\n"
        "On hybrid-GPU / Wayland systems, bad display or driver changes have previously\n"
        "caused blank monitors, gnome-shell crash-loops, or login failures until rolled back.\n"
        "Backups are taken where possible, but recovery may still be manual.\n"
        "See README.md Disclaimer and SolutionsLog.md.\n"
    )
    print("Type 'yes' to continue, anything else to abort:", end=" ", flush=True)
    try:
        ans = input().strip().lower()
    except EOFError:
        print("\nAborted (no TTY).")
        return False
    if ans != "yes":
        print("Aborted — no fixes applied.")
        return False
    return True


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="halo-fixer",
        description=(
            "Diagnose Halo Infinite (Steam) issues on Fedora and apply approved fixes. "
            "Command-line only — pass a flag to run checks and/or apply fixes. "
            "Running with no arguments prints this help."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  halo-fixer --check-only\n"
            "  halo-fixer --list-fixes\n"
            "  halo-fixer --fix clear_xbl --fix fps_cap\n"
            "  halo-fixer --fix 1 --fix 5\n"
            "  halo-fixer --fix-all\n"
            "  halo-fixer --check-only --json\n"
        ),
    )
    p.add_argument(
        "--check-only",
        action="store_true",
        help="Run checks and print the report without applying fixes",
    )
    p.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON report (use with --check-only)",
    )
    p.add_argument(
        "--no-color",
        action="store_true",
        help="Disable ANSI colors",
    )
    p.add_argument(
        "--fix-all",
        action="store_true",
        help=(
            "After the report, apply every non-optional fix flagged by this check run "
            "(prompts for confirmation first; still prints each action)"
        ),
    )
    p.add_argument(
        "--fix",
        action="append",
        default=[],
        metavar="ID_OR_NUM",
        help=(
            "Apply a specific fix by permanent #N or name (repeatable). "
            "Examples: --fix 5 --fix gamemode --fix pin_gpu"
        ),
    )
    p.add_argument(
        "--list-fixes",
        action="store_true",
        help="List every fix in the permanent catalog (does not run checks or apply anything)",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    argv_list = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    if not argv_list:
        parser.print_help()
        return 0

    args = parser.parse_args(argv_list)

    # Require an explicit action flag — bare unknown shouldn't happen after parse,
    # but guard against a future flag that doesn't imply an action.
    if not (
        args.check_only or args.list_fixes or args.fix or args.fix_all or args.json
    ):
        parser.print_help()
        return 0

    # Full catalog only — no diagnosis required.
    if args.list_fixes and not (
        args.check_only or args.fix or args.fix_all or args.json
    ):
        from halo_fixer.fix_ids import print_all_fixes

        print_all_fixes()
        return 0

    ctx = DiagnosisContext()
    if args.fix:
        # Register every catalog fix so --fix N / --fix name always resolves,
        # even when the current diagnosis did not flag that issue.
        ctx.meta["force_register_all"] = True

    print("Running HaloFixer checks…", file=sys.stderr)
    try:
        _run_all_checks(ctx)
    except Exception as e:  # noqa: BLE001
        print(f"Check run failed: {e}", file=sys.stderr)
        return 2

    # Keep steam installs for fix registration, then strip non-JSON-safe refs for report meta copy
    from halo_fixer.steam_paths import discover_steam_installs

    if "_steam_installs" not in ctx.meta or not ctx.meta.get("_steam_installs"):
        ctx.meta["_steam_installs"] = discover_steam_installs()
    _register_all_fixes(ctx)

    # Avoid dumping internal objects into JSON meta
    steam_installs = ctx.meta.pop("_steam_installs", None)
    print_report(ctx, no_color=args.no_color, as_json=args.json)
    if steam_installs is not None:
        ctx.meta["_steam_installs"] = steam_installs
    else:
        ctx.meta["_steam_installs"] = discover_steam_installs()

    if args.json and not args.fix and not args.fix_all:
        fails = sum(1 for r in ctx.results if r.severity.value == "FAIL")
        return 1 if fails else 0

    if args.check_only and not args.fix and not args.fix_all:
        fails = sum(1 for r in ctx.results if r.severity.value == "FAIL")
        return 1 if fails else 0

    if args.fix:
        ids = _resolve_cli_fixes(ctx, args.fix)
    elif args.fix_all:
        ids = [f.id for f in ctx.fixes.values() if f.auto_with_all]
        if not ids:
            print("\nNo non-optional fixes flagged by this check run.")
            return 0
        if not _confirm_fix_all(ctx, ids):
            return 0
    else:
        ids = []

    if not ids:
        return 0

    failures = _apply_fixes(ctx, ids)
    if failures:
        print(f"\nCompleted with {failures} failure(s).")
        return 1
    print("\nAll selected fixes completed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
