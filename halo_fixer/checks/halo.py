"""Halo Infinite install / Proton force / launch options / EAC checks."""

from __future__ import annotations

import re
from pathlib import Path

from halo_fixer import gpu_util, state_store, vdf_util
from halo_fixer.models import CheckResult, DiagnosisContext, Severity
from halo_fixer.steam_paths import (
    HALO_APPID,
    compatdata_dir,
    find_halo_install,
    preferred_steam,
)

SECTION = "Halo Infinite"

PROTON10_PRIME_BUG_NOTE = (
    "Known upstream Proton/DXVK bug on PRIME dual-GPU laptops (a discrete GPU renders "
    "while a different GPU drives the display): winevulkan reports a wrong swapchain "
    "surface size to DXVK on Proton 10+ / Proton 11-beta, causing repeated "
    "VK_ERROR_OUT_OF_DATE_KHR swapchain recreation — this presents as stuttering/"
    "choppiness, not a hard crash. Proton 9.0 predates the regression and is unaffected. "
    "See github.com/ValveSoftware/Proton/issues/9719 and github.com/doitsujin/dxvk/issues/5603."
)


def _hybrid_prime_gpu(ctx: DiagnosisContext) -> bool:
    vendors = {g.get("vendor") for g in ctx.meta.get("gpus", [])}
    return "nvidia" in vendors and ("amd" in vendors or "intel" in vendors)


def _gamescope_flag_int(launch: str, flag: str) -> int | None:
    """Parse ``gamescope -w N`` / ``-W N`` style ints from a launch-options string."""
    m = re.search(rf"(?:^|\s){re.escape(flag)}\s+(\d+)\b", launch)
    if not m:
        return None
    try:
        return int(m.group(1))
    except ValueError:
        return None


def _check_boot_videos(ctx: DiagnosisContext, game_path: Path) -> None:
    """Flag Halo's boot/intro videos as a known Proton hang cause.

    Not something we can detect "will hang" from static state — the underlying
    Wine Media Foundation / GStreamer video-decode negotiation bug is
    intermittent. Surfaced as INFO (present, playable) unless the game has
    already been made to skip them, so the fix is easy to find if the game
    hangs on the splash/logo screen with no further log activity.
    """
    from halo_fixer.fixes.intro_videos import boot_video_status

    present, disabled = boot_video_status(game_path)
    if disabled and not present:
        ctx.add(
            CheckResult(
                id="halo.boot_videos_disabled",
                section=SECTION,
                severity=Severity.OK,
                message="Boot/intro videos already disabled (Halo will skip them on launch)",
            )
        )
        return
    if present:
        ctx.add(
            CheckResult(
                id="halo.boot_videos",
                section=SECTION,
                severity=Severity.INFO,
                message="Boot/intro videos present — known Proton hang cause if launch freezes on the splash/logo screen",
                details=(
                    "If Halo launches (gamescope/EAC/swapchain all succeed) but then freezes "
                    "with no further wine/gamescope log activity — often alongside repeated "
                    "'GStreamer-Video-CRITICAL: gst_video_info_from_caps: assertion "
                    "gst_caps_is_fixed (caps) failed' in ~/.local/share/Steam/logs/"
                    "console-linux.txt — this is a known Wine Media Foundation video-decode "
                    "bug (see ValveSoftware/Proton#5030). fix.disable_boot_videos moves "
                    f"{', '.join(p.name for p in present)} out of videos/ (backed up, not "
                    "deleted) so Halo skips straight to the menu instead of hanging."
                ),
                fix_id="fix.disable_boot_videos",
            )
        )


def _preferred_gamescope_output(ctx: DiagnosisContext) -> str | None:
    """Which connected display connector is actually wired to the recommended GPU.

    On a hybrid-GPU laptop, gamescope's nested window opens on whichever output
    the desktop treats as default/primary — which may be wired to the *other*
    GPU than the one Halo is pinned to. Returns the connector name to pass to
    gamescope's --prefer-output, or None if it can't be determined (single-GPU
    system, no vendor→connector match, etc).
    """
    rec_vendor = (ctx.meta.get("recommended_gpu") or {}).get("vendor")
    if not rec_vendor:
        return None
    connector_vendors = gpu_util.connector_vendor_map()
    if not connector_vendors:
        return None
    displays = ctx.meta.get("displays") or []
    connected_names = {d.get("name") for d in displays if d.get("name")}
    for name, vendor in connector_vendors.items():
        if vendor == rec_vendor and (not connected_names or name in connected_names):
            return name
    return None


def _proton_risk_bucket(tool: str) -> str:
    """Classify a compat-tool name as 'safe' (Proton/GE 9.x), 'risky' (Proton/GE
    10+, Experimental — carries the PRIME swapchain bug above), or 'unknown'
    (can't tell the underlying wine/Proton version from the name alone, e.g. a
    generic 'Proton-GE Latest' symlink some managers create).
    """
    low = tool.lower()
    if "experimental" in low:
        return "risky"
    m = re.search(r"(\d+)", low)
    if m:
        try:
            major = int(m.group(1))
        except ValueError:
            return "unknown"
        return "risky" if major >= 10 else "safe"
    return "unknown"


def _read_compat_tool(steam_root: Path) -> str | None:
    cfg = steam_root / "config" / "config.vdf"
    if not cfg.is_file():
        return None
    try:
        data = vdf_util.load(str(cfg))
    except OSError:
        return None
    mapping = vdf_util.dig(data, "InstallConfigStore", "Software", "Valve", "Steam", "CompatToolMapping", HALO_APPID)
    if isinstance(mapping, dict):
        return mapping.get("name") or mapping.get("Name")
    # Sometimes nested differently
    steam = vdf_util.dig(data, "InstallConfigStore", "Software", "Valve", "Steam")
    if isinstance(steam, dict):
        ctm = steam.get("CompatToolMapping")
        if isinstance(ctm, dict) and HALO_APPID in ctm:
            entry = ctm[HALO_APPID]
            if isinstance(entry, dict):
                return entry.get("name")
    return None


def _read_launch_options(steam_root: Path) -> tuple[str, Path | None]:
    userdata = steam_root / "userdata"
    if not userdata.is_dir():
        return "", None
    for user in sorted(userdata.iterdir()):
        if not user.is_dir() or not user.name.isdigit():
            continue
        local = user / "config" / "localconfig.vdf"
        if not local.is_file():
            continue
        try:
            data = vdf_util.load(str(local))
        except OSError:
            continue
        # UserLocalConfigStore → Software → Valve → Steam → apps → appid → LaunchOptions
        apps = None
        for path in (
            ("UserLocalConfigStore", "Software", "Valve", "Steam", "apps"),
            ("UserLocalConfigStore", "Software", "valve", "Steam", "apps"),
        ):
            apps = vdf_util.dig(data, *path)
            if isinstance(apps, dict):
                break
        if not isinstance(apps, dict):
            continue
        app = apps.get(HALO_APPID)
        if isinstance(app, dict):
            lo = app.get("LaunchOptions") or app.get("launchoptions") or ""
            return str(lo), local
    return "", None


def _steam_play_enabled(steam_root: Path) -> bool | None:
    cfg = steam_root / "config" / "config.vdf"
    if not cfg.is_file():
        return None
    try:
        data = vdf_util.load(str(cfg))
    except OSError:
        return None
    steam = vdf_util.dig(data, "InstallConfigStore", "Software", "Valve", "Steam")
    if not isinstance(steam, dict):
        return None
    # SteamPlay tools / Proton enabled globally often via "SteamPlay" or CompatTools
    if steam.get("SteamPlayToolsEnabled") in ("1", 1, "true"):
        return True
    return None


def run_checks(ctx: DiagnosisContext) -> None:
    installs = ctx.meta.get("_steam_installs") or []
    steam = preferred_steam(installs) if installs else preferred_steam()
    if not steam:
        ctx.add(
            CheckResult(
                id="halo.no_steam",
                section=SECTION,
                severity=Severity.FAIL,
                message="Steam required to diagnose Halo Infinite",
            )
        )
        return

    game = find_halo_install(steam.libraries)
    ctx.meta["halo_game_path"] = str(game) if game else None
    if not game:
        ctx.add(
            CheckResult(
                id="halo.not_installed",
                section=SECTION,
                severity=Severity.FAIL,
                message=f"Halo Infinite (AppID {HALO_APPID}) not found in Steam libraries",
                details="\n".join(str(p) for p in steam.libraries),
            )
        )
        return

    ctx.add(
        CheckResult(
            id="halo.installed",
            section=SECTION,
            severity=Severity.OK,
            message=f"Installed at {game}",
        )
    )

    _check_boot_videos(ctx, game)

    tool = _read_compat_tool(steam.root)
    ctx.meta["halo_compat_tool"] = tool
    ge_list = ctx.meta.get("ge_proton") or []
    hybrid = _hybrid_prime_gpu(ctx)
    ctx.meta["hybrid_prime_gpu"] = hybrid

    if tool:
        sev = Severity.OK
        msg = f"Forced compatibility tool: {tool}"
        fix = None
        details = ""
        bucket = _proton_risk_bucket(tool)
        if hybrid and bucket == "risky":
            sev = Severity.WARN
            msg = f"Compat tool {tool} is Proton 10+/Experimental — known bug on your hybrid-GPU setup"
            details = PROTON10_PRIME_BUG_NOTE
            fix = "fix.pin_proton9"
        elif hybrid and bucket == "unknown":
            sev = Severity.INFO
            msg = f"Forced compatibility tool: {tool} (hybrid GPU — verify this isn't Proton 10+ under the hood)"
            details = (
                "Couldn't tell the underlying wine/Proton version from this tool's name alone. "
                + PROTON10_PRIME_BUG_NOTE
            )
        elif ge_list and not any(g in tool for g in ge_list) and "GE" not in tool and "Experimental" not in tool:
            # Using something else — OK if Proton 9+ (unless flagged risky above)
            if "Proton 7" in tool or "Proton 8" in tool:
                sev = Severity.WARN
                msg = f"Compat tool {tool} may be too old; prefer GE-Proton or Experimental"
                fix = "fix.force_proton"
        ctx.add(
            CheckResult(
                id="halo.compat",
                section=SECTION,
                severity=sev,
                message=msg,
                details=details,
                fix_id=fix,
            )
        )
    elif hybrid:
        ctx.add(
            CheckResult(
                id="halo.compat",
                section=SECTION,
                severity=Severity.WARN,
                message="No per-game Proton force for Halo Infinite (hybrid GPU system)",
                details=(
                    "On hybrid NVIDIA+AMD/Intel laptops, force Proton 9.0 rather than "
                    "GE-Proton/Experimental. " + PROTON10_PRIME_BUG_NOTE
                ),
                fix_id="fix.pin_proton9",
            )
        )
    else:
        ctx.add(
            CheckResult(
                id="halo.compat",
                section=SECTION,
                severity=Severity.WARN,
                message="No per-game Proton force for Halo Infinite",
                details="Force GE-Proton (or Proton Experimental) in Steam Compatibility.",
                fix_id="fix.force_proton",
            )
        )

    launch, local_path = _read_launch_options(steam.root)
    ctx.meta["halo_launch_options"] = launch
    ctx.meta["halo_localconfig"] = str(local_path) if local_path else None

    last_applied = state_store.last_launch_options()
    if last_applied and last_applied.get("value") and last_applied["value"] != launch:
        ctx.add(
            CheckResult(
                id="halo.launch_drifted",
                section=SECTION,
                severity=Severity.WARN,
                message="Launch options changed since HaloFixer last set them — a previous fix may have been silently reverted",
                details=(
                    f"HaloFixer wrote this via {last_applied.get('fix_id', 'a fix')} at "
                    f"{last_applied.get('written_at', 'an earlier run')}:\n"
                    f"  {last_applied['value']}\n"
                    "Current on-disk value:\n"
                    f"  {launch or '(empty)'}\n\n"
                    "This almost always means Steam was still running (or got started/stopped "
                    "again) around the time of the edit, and flushed its own in-memory copy of "
                    "localconfig.vdf back over the change on exit — the fix itself did work, it "
                    "just didn't stick. To make an edit stick: fully quit Steam first (right-click "
                    "the tray icon → Quit, or `pkill -f steam` and confirm with `pgrep -af steam` "
                    "that nothing is left), *then* re-run the fix, and don't relaunch Steam until "
                    "it reports success."
                ),
            )
        )

    if launch:
        ctx.add(
            CheckResult(
                id="halo.launch",
                section=SECTION,
                severity=Severity.OK,
                message=f"Launch options: {launch}",
            )
        )
    else:
        ctx.add(
            CheckResult(
                id="halo.launch",
                section=SECTION,
                severity=Severity.WARN,
                message="No launch options set",
                details="Recommended base: unset SDL_VIDEODRIVER; gamemoderun %command%",
                fix_id="fix.launch_options",
            )
        )

    # Problematic launch bits
    if "SDL_VIDEODRIVER=wayland" in launch and "unset SDL_VIDEODRIVER" not in launch:
        ctx.add(
            CheckResult(
                id="halo.sdl_wayland",
                section=SECTION,
                severity=Severity.FAIL,
                message="Launch options force SDL_VIDEODRIVER=wayland without unset",
                fix_id="fix.launch_options",
            )
        )
    elif ctx.meta.get("session_type") == "wayland" and "unset SDL_VIDEODRIVER" not in launch:
        ctx.add(
            CheckResult(
                id="halo.sdl_unset",
                section=SECTION,
                severity=Severity.WARN,
                message="On Wayland but launch options lack 'unset SDL_VIDEODRIVER'",
                fix_id="fix.launch_options",
            )
        )

    if "mangohud" in launch.lower():
        ctx.add(
            CheckResult(
                id="halo.mangohud",
                section=SECTION,
                severity=Severity.WARN,
                message="MangoHud in launch options — has interfered with EAC/login for some players",
                details="Consider removing mangohud for Halo Infinite.",
                fix_id="fix.launch_options",
            )
        )

    # GPU pin
    rec = ctx.meta.get("recommended_gpu")
    pinned = False
    if rec and len(ctx.meta.get("gpus") or []) > 1:
        if rec["vendor"] == "nvidia" and (
            "NV_PRIME_RENDER_OFFLOAD" in launch or "VK_LAYER_NV_optimus" in launch
        ):
            pinned = True
        if "DXVK_FILTER_DEVICE_NAME" in launch and rec["filter"].lower() in launch.lower():
            pinned = True
        if rec["vendor"] == "amd" and "DRI_PRIME" in launch:
            pinned = True
        if pinned:
            ctx.meta["halo_gpu_pinned"] = True
            # Deduped / messy launch options still OK for pinning
            if launch.count("NV_PRIME_RENDER_OFFLOAD") > 1 or launch.count("gamemoderun") > 1:
                ctx.add(
                    CheckResult(
                        id="halo.gpu_pin_dupes",
                        section=SECTION,
                        severity=Severity.WARN,
                        message="GPU pin is present but launch options look duplicated — re-apply pin_gpu to clean them",
                        fix_id="fix.pin_gpu",
                    )
                )
            else:
                ctx.add(
                    CheckResult(
                        id="halo.gpu_pin",
                        section=SECTION,
                        severity=Severity.OK,
                        message=f"Halo launch options pin recommended GPU ({rec['name']})",
                    )
                )
        else:
            ctx.add(
                CheckResult(
                    id="halo.gpu_pin",
                    section=SECTION,
                    severity=Severity.WARN,
                    message=f"Dual-GPU system: Halo not pinned to recommended {rec['name']}",
                    fix_id="fix.pin_gpu",
                )
            )

    # Which physical output is actually wired to the recommended GPU (hybrid laptops
    # can have the external monitor on one GPU, the internal panel on the other).
    # NOTE: gamescope's --prefer-output/-O only works in its standalone DRM/embedded
    # backend, not the nested Wayland mode used inside a normal desktop session — the
    # gamescope maintainers confirmed there's no way for a nested client to pick its
    # own output; that's the host compositor's job (github.com/ValveSoftware/gamescope/
    # issues/645). So this is surfaced as guidance, not something a launch-option fix
    # can force.
    preferred_output = _preferred_gamescope_output(ctx)
    ctx.meta["gamescope_preferred_output"] = preferred_output
    multi_monitor = len(ctx.meta.get("displays") or []) > 1
    output_hint = (
        f"Settings → Displays → select {preferred_output} → enable 'Primary Display' → "
        f"Apply, then launch Halo. (Or just move your mouse cursor onto {preferred_output} "
        "right before pressing Play — many compositors place new fullscreen windows on "
        "the monitor under the pointer.) gamescope's own --prefer-output/-O flag can't do "
        "this for you here: it only works in gamescope's standalone DRM/embedded mode, "
        "not the nested Wayland mode used inside a normal GNOME session — the desktop "
        "compositor, not gamescope or Halo, decides which monitor a nested game window "
        "opens on (see github.com/ValveSoftware/gamescope/issues/645)."
    )

    if "gamescope" in launch:
        ctx.meta["gamescope_active"] = True
        ctx.meta.setdefault("gamescope_internal_capped", True)
        ctx.add(
            CheckResult(
                id="halo.gamescope_optional_remove",
                section=SECTION,
                severity=Severity.INFO,
                message=(
                    "gamescope wrapper is active — optional: remove it if upscale/headless "
                    "looks worse than native GNOME borderless"
                ),
                details=(
                    "On this hybrid setup gamescope has also fallen back to its headless "
                    "backend (pillarboxing / wrong EDID size) and contributed to heavy "
                    "GPU load. If the image quality isn't worth it, apply "
                    "fix.remove_gamescope and set Halo's in-game resolution to the "
                    "ultrawide native (e.g. 5120×1440), using resolution scale to tame "
                    "GPU load instead of an external compositor."
                ),
                fix_id="fix.remove_gamescope",
            )
        )
        if multi_monitor and preferred_output:
            ctx.add(
                CheckResult(
                    id="halo.gamescope_output_hint",
                    section=SECTION,
                    severity=Severity.INFO,
                    message=(
                        f"gamescope is active — to make Halo appear on {preferred_output} "
                        "(wired to your recommended GPU) instead of wherever it lands by "
                        "default, see details"
                    ),
                    details=output_hint,
                )
            )

        # Nested Wayland + --prefer-vk-device on discrete NVIDIA dies immediately
        # (Broken pipe) under GNOME/Mutter on hybrid laptops — Halo never starts.
        if "--prefer-vk-device" in launch and ctx.meta.get("session_type") == "wayland":
            vendors = {g.get("vendor") for g in (ctx.meta.get("gpus") or [])}
            if "nvidia" in vendors and len(vendors) > 1:
                ctx.add(
                    CheckResult(
                        id="halo.gamescope_prefer_vk_device",
                        section=SECTION,
                        severity=Severity.FAIL,
                        message=(
                            "gamescope launch options include --prefer-vk-device on a "
                            "hybrid NVIDIA+iGPU Wayland session — this prevents Halo from starting"
                        ),
                        details=(
                            "Nested gamescope under GNOME must stay on the iGPU compositor. "
                            "Forcing it onto the discrete NVIDIA GPU with --prefer-vk-device "
                            "makes gamescope exit within ~1s ('failed to read Wayland events: "
                            "Broken pipe'). Re-apply fix.gamescope_native (or "
                            "fix.gamescope_cap) to rewrite the wrapper without that flag "
                            "(PRIME/DXVK still pin the *game* to NVIDIA)."
                        ),
                        fix_id="fix.gamescope_native",
                    )
                )

        # --force-grab-cursor correlated 1:1 with hard hangs on this nested-Wayland-
        # under-GNOME setup: repeated "Compositor released us but we were not
        # acquired" pointer-constraint grab failures, once blocking the Xbox Live
        # sign-in prompt from ever appearing, once causing a full silent deadlock.
        # Removing it let both runs reach the main menu — flag it if still present.
        if "--force-grab-cursor" in launch:
            ctx.add(
                CheckResult(
                    id="halo.gamescope_force_grab_cursor",
                    section=SECTION,
                    severity=Severity.WARN,
                    message=(
                        "gamescope launch options include --force-grab-cursor — this has "
                        "correlated with hard hangs on nested-Wayland-under-GNOME setups"
                    ),
                    details=(
                        "Observed twice: repeated gamescope 'Compositor released us but we "
                        "were not acquired' pointer-constraint grab errors, once preventing "
                        "the Xbox Live sign-in prompt from ever appearing (silent hang at "
                        "the main-screen stage), once causing a full deadlock with zero "
                        "disk/GPU/log activity for 6+ minutes. Re-apply fix.gamescope_native "
                        "(or fix.gamescope_cap) to rewrite the wrapper without this flag — "
                        "gamescope's own nested fullscreen surface still generally keeps the "
                        "pointer confined during normal play without it."
                    ),
                    fix_id="fix.gamescope_native",
                )
            )

        # Full-native ultrawide internal is the Entry 22 proven path on this machine.
        # Half-cap (#10) is optional if boot/load stalls — do not WARN users off native.
        gw = _gamescope_flag_int(launch, "-w")
        gh = _gamescope_flag_int(launch, "-h")
        gW = _gamescope_flag_int(launch, "-W")
        gH = _gamescope_flag_int(launch, "-H")
        if gw and gh and gw * gh >= 3840 * 1440 and (gw / gh) >= 2.3:
            internal_heavy = True
            if gW and gH and gw * gh < gW * gH:
                internal_heavy = False
            if internal_heavy:
                # Still "capped" in the sense that we chose this deliberately — do not
                # treat as missing gamescope_cap for display.5k reconciliation.
                ctx.meta["gamescope_internal_capped"] = True
                ctx.meta["gamescope_full_native"] = True
                half_w, half_h = max(1, gw // 2), max(1, gh // 2)
                out_note = f"{gW}x{gH}" if gW and gH else f"{gw}x{gh}"
                ctx.add(
                    CheckResult(
                        id="halo.gamescope_heavy_internal",
                        section=SECTION,
                        severity=Severity.INFO,
                        message=(
                            f"gamescope internal size {gw}x{gh} is full-native ultrawide "
                            "(Entry 22 baseline)"
                        ),
                        details=(
                            "This matched the confirmed-good launch on this hybrid laptop. "
                            f"If boot/load stalls, optional lighter path: internal "
                            f"~{half_w}x{half_h} / output {out_note} via fix.gamescope_cap. "
                            "Do not treat full-native as a regression by itself."
                        ),
                        fix_id="fix.gamescope_cap",
                    )
                )
    # High-res without gamescope — native busy-spun; prefer Entry 22 gamescope restore.
    elif ctx.meta.get("has_5k") or ctx.meta.get("has_4k"):
        if ctx.meta.get("session_type") == "wayland":
            ctx.add(
                CheckResult(
                    id="halo.gamescope",
                    section=SECTION,
                    severity=Severity.WARN,
                    message=(
                        "High-res Wayland without gamescope — native PRIME path has "
                        "busy-spin locked; restore full-native gamescope (Entry 22)"
                    ),
                    details=(
                        "Native GNOME borderless at 5120×1440 (even @ ~54% scale) repeatedly "
                        "hung this hybrid 3060 after a few minutes (100% GPU util, low wattage "
                        "busy-spin). Prefer fix.gamescope_native: "
                        "gamescope -w/-W 5120 -h/-H 1440 -f -- (no --force-grab-cursor). "
                        "Keep Spec at matching native WxH. Optional fix.gamescope_cap half-caps "
                        "internal pixels (2560×720) — that looked worse / pillarboxed here."
                    ),
                    fix_id="fix.gamescope_native",
                )
            )
    elif multi_monitor and ctx.meta.get("session_type") == "wayland":
        ctx.add(
            CheckResult(
                id="halo.cursor_confinement",
                section=SECTION,
                severity=Severity.WARN,
                message="Multi-monitor Wayland session without gamescope — mouse cursor can escape to the other monitor mid-game",
                details=(
                    "Halo runs under Xwayland (no PROTON_ENABLE_WAYLAND set), and Xwayland "
                    "doesn't reliably confine the pointer to the game window on multi-monitor "
                    "GNOME/Wayland sessions. This is a well-documented issue across many "
                    "Proton games, not specific to Halo: mid-game, the cursor can silently "
                    "wander onto your other display while the game keeps keyboard focus, "
                    "which looks like the cursor 'disappearing' or the game losing mouse "
                    "input. Wrapping Halo with gamescope gives it its own nested fullscreen "
                    "micro-compositor surface, which generally keeps the pointer confined "
                    "without needing --force-grab-cursor — that flag has separately "
                    "correlated with hard hangs on this kind of setup (see "
                    "gamescope_force_grab_cursor) and fix.gamescope_cap no longer sets it. "
                    "Note: gamescope will open on whichever monitor the desktop treats as "
                    "default, not necessarily " + (preferred_output or "your preferred one") + " — "
                    "see the gamescope_output_hint note after applying if you need it on a "
                    "specific display."
                ),
                fix_id="fix.gamescope_cap",
            )
        )

    # Compatdata / EAC
    cd = compatdata_dir(steam.libraries)
    ctx.meta["halo_compatdata"] = str(cd) if cd else None
    if not cd:
        ctx.add(
            CheckResult(
                id="halo.prefix",
                section=SECTION,
                severity=Severity.WARN,
                message="No compatdata prefix yet — launch Halo once to create it",
            )
        )
    else:
        ctx.add(
            CheckResult(
                id="halo.prefix",
                section=SECTION,
                severity=Severity.OK,
                message=f"Compatdata prefix: {cd}",
            )
        )
        eac_hits = list(cd.rglob("*EasyAntiCheat*"))[:5]
        game_eac = list(game.glob("*EasyAntiCheat*"))[:5]
        if eac_hits or game_eac:
            ctx.add(
                CheckResult(
                    id="halo.eac",
                    section=SECTION,
                    severity=Severity.OK,
                    message="Easy Anti-Cheat files present",
                    details="\n".join(str(p) for p in (eac_hits or game_eac)),
                )
            )
        else:
            ctx.add(
                CheckResult(
                    id="halo.eac",
                    section=SECTION,
                    severity=Severity.INFO,
                    message="EAC files not found by name search (may still be embedded)",
                )
            )

        # Multiplayer hang: stale Xbox Live credentials in user.reg
        from halo_fixer.xbl_util import count_xbl_sections, find_user_reg

        user_reg = find_user_reg(steam.libraries)
        if user_reg and user_reg.is_file():
            try:
                reg_text = user_reg.read_text(encoding="utf-8", errors="replace")
            except OSError:
                reg_text = ""
            n_xbl = count_xbl_sections(reg_text) if reg_text else 0
            ctx.meta["xbl_cred_sections"] = n_xbl
            if n_xbl:
                ctx.add(
                    CheckResult(
                        id="halo.mp_xbl",
                        section=SECTION,
                        severity=Severity.WARN,
                        message=(
                            f"Found {n_xbl} Xbox Live credential entries in Proton user.reg "
                            "(common cause of hanging at ~99% 'loading other players')"
                        ),
                        details=(
                            "If multiplayer stalls near the end of loading, clear these credentials "
                            "and sign in again. Also try Proton Experimental if GE hangs in matchmaking."
                        ),
                        fix_id="fix.clear_xbl",
                    )
                )
            else:
                ctx.add(
                    CheckResult(
                        id="halo.mp_xbl",
                        section=SECTION,
                        severity=Severity.INFO,
                        message="No Xbox Live credential blocks detected in user.reg",
                        details=(
                            "If you still hang at 'loading other players', try Proton Experimental, "
                            "wait through first-time shader compile, and check firewall/UPnP."
                        ),
                    )
                )
