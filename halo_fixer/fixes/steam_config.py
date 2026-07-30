"""Steam config.vdf / localconfig.vdf launch option and Proton force fixes."""

from __future__ import annotations

import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

from halo_fixer import gpu_util, state_store, vdf_util
from halo_fixer.fix_ids import registerable_fix_ids
from halo_fixer.models import DiagnosisContext, Fix
from halo_fixer.steam_paths import HALO_APPID, preferred_steam
from halo_fixer.util import steam_or_halo_running


def _backup(path: Path) -> Path:
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    bak = path.with_suffix(path.suffix + f".bak.{ts}")
    shutil.copy2(path, bak)
    print(f"  backup: {bak}")
    return bak


def _require_closed() -> tuple[bool, str]:
    running = steam_or_halo_running()
    if running:
        return False, f"Close Steam/Halo first (running: {', '.join(running)})"
    return True, ""


def _merge_launch_options(existing: str, additions: str, *, remove_tokens: list[str] | None = None) -> str:
    """Build a clean launch string ending with %command%, without duplicating tokens."""
    remove_tokens = list(remove_tokens or [])

    def _strip_command(s: str) -> str:
        return " ".join(s.replace("%command%", " ").split()).strip()

    # Tokens we never want duplicated
    env_keys = (
        "__NV_PRIME_RENDER_OFFLOAD",
        "__VK_LAYER_NV_optimus",
        "__GLX_VENDOR_LIBRARY_NAME",
        "DXVK_FILTER_DEVICE_NAME",
        "DRI_PRIME",
        "MESA_VK_DEVICE_SELECT",
        "DXVK_HDR",
        "PROTON_ENABLE_HDR",
        "PROTON_ENABLE_WAYLAND",
        "ENABLE_HDR_WSI",
        "MANGOHUD",
    )

    core = _strip_command(existing)
    add = _strip_command(additions)

    for tok in remove_tokens:
        core = core.replace(tok, " ")
        add = add.replace(tok, " ")

    # If additions set an env key, strip that key from the existing core first
    for key in env_keys:
        if key in add:
            core = _remove_env_assignments(core, key)

    # Drop wrappers we'll re-add from additions if present there
    for wrap in ("gamemoderun", "mangohud"):
        if wrap in add.split() or add.startswith(wrap) or f" {wrap} " in f" {add} ":
            core = _remove_bare_token(core, wrap)
        # also dedupe within add later

    want_unset = "unset SDL_VIDEODRIVER" in core or "unset SDL_VIDEODRIVER" in add
    core = core.replace("unset SDL_VIDEODRIVER;", " ").replace("unset SDL_VIDEODRIVER", " ")
    add = add.replace("unset SDL_VIDEODRIVER;", " ").replace("unset SDL_VIDEODRIVER", " ")
    core = " ".join(core.split())
    add = " ".join(add.split())

    # Deduplicate space-separated tokens while preserving order (keep first)
    def dedupe_tokens(s: str) -> str:
        out: list[str] = []
        seen_env: set[str] = set()
        for tok in s.split():
            key = tok.split("=", 1)[0]
            if key in env_keys:
                if key in seen_env:
                    continue
                seen_env.add(key)
            elif tok in ("gamemoderun", "mangohud") and tok in out:
                continue
            out.append(tok)
        return " ".join(out)

    merged = dedupe_tokens(" ".join(x for x in (core, add) if x))
    chunks: list[str] = []
    if want_unset:
        chunks.append("unset SDL_VIDEODRIVER;")
    if merged:
        chunks.append(merged)
    chunks.append("%command%")
    return " ".join(chunks)


def _remove_env_assignments(s: str, key: str) -> str:
    tokens = s.split()
    kept = [t for t in tokens if not (t == key or t.startswith(key + "="))]
    return " ".join(kept)


def _remove_bare_token(s: str, token: str) -> str:
    return " ".join(t for t in s.split() if t != token)


def _strip_gamescope_wrapper(s: str) -> str:
    """Remove a previously-applied 'gamescope ... -- ' wrapper, token-aware.

    Can't use a naive '--' substring match: gamescope flags like
    --force-grab-cursor also contain '--', so we look for the exact '--'
    *token* (gamescope's own separator) rather than any substring.
    """
    tokens = s.split()
    if "gamescope" not in tokens:
        return s
    start = tokens.index("gamescope")
    end = next((i for i in range(start + 1, len(tokens)) if tokens[i] == "--"), None)
    if end is None:
        return s
    return " ".join(tokens[:start] + tokens[end + 1 :])


def _set_launch_options(steam_root: Path, new_opts: str, *, fix_id: str = "") -> tuple[bool, str]:
    ok, msg = _require_closed()
    if not ok:
        return False, msg
    userdata = steam_root / "userdata"
    updated = 0
    for user in sorted(userdata.iterdir()) if userdata.is_dir() else []:
        if not user.is_dir() or not user.name.isdigit():
            continue
        local = user / "config" / "localconfig.vdf"
        if not local.is_file():
            continue
        data = vdf_util.load(str(local))
        store = None
        for path in (
            ("UserLocalConfigStore", "Software", "Valve", "Steam"),
            ("UserLocalConfigStore", "Software", "valve", "Steam"),
        ):
            store = vdf_util.dig(data, *path)
            if isinstance(store, dict):
                break
        if not isinstance(store, dict):
            store = vdf_util.ensure_path(
                data, "UserLocalConfigStore", "Software", "Valve", "Steam"
            )
        apps = store.get("apps")
        if not isinstance(apps, dict):
            apps = {}
            store["apps"] = apps
        app = apps.get(HALO_APPID)
        if not isinstance(app, dict):
            app = {}
            apps[HALO_APPID] = app
        _backup(local)
        app["LaunchOptions"] = new_opts
        vdf_util.dump(str(local), data)
        updated += 1
    if not updated:
        return False, "No userdata localconfig.vdf found — open Steam once while logged in"
    # Remember what we just wrote so a later run can tell whether Steam silently
    # reverted it (see SolutionsLog.md Entry 35 and halo.launch_drifted).
    state_store.record_launch_options(new_opts, fix_id or "unknown")
    return True, f"Updated LaunchOptions in {updated} userdata profile(s): {new_opts}"


def _set_halo_steam_input(steam_root: Path, value: str = "0") -> tuple[bool, str]:
    """Set per-game UseSteamControllerConfig for Halo (0=Disable Steam Input).

    Writes ``UserLocalConfigStore/apps/<appid>`` — the table Steam's Controller
    Properties UI uses (distinct from ``Software/Valve/Steam/apps`` LaunchOptions).
    """
    ok, msg = _require_closed()
    if not ok:
        return False, msg
    userdata = steam_root / "userdata"
    updated = 0
    already = 0
    for user in sorted(userdata.iterdir()) if userdata.is_dir() else []:
        if not user.is_dir() or not user.name.isdigit():
            continue
        local = user / "config" / "localconfig.vdf"
        if not local.is_file():
            continue
        data = vdf_util.load(str(local))
        apps = vdf_util.dig(data, "UserLocalConfigStore", "apps")
        if not isinstance(apps, dict):
            apps = vdf_util.ensure_path(data, "UserLocalConfigStore", "apps")
        app = apps.get(HALO_APPID)
        if not isinstance(app, dict):
            app = {}
            apps[HALO_APPID] = app
        if str(app.get("UseSteamControllerConfig", "")) == str(value):
            already += 1
            continue
        _backup(local)
        app["UseSteamControllerConfig"] = str(value)
        vdf_util.dump(str(local), data)
        updated += 1
    if updated:
        return (
            True,
            f"Set UseSteamControllerConfig={value} (Disable Steam Input) for Halo "
            f"in {updated} userdata profile(s)",
        )
    if already:
        return True, f"Already set UseSteamControllerConfig={value} for Halo"
    return False, "No userdata localconfig.vdf found — open Steam once while logged in"


def _set_compat_tool(steam_root: Path, tool_name: str) -> tuple[bool, str]:
    ok, msg = _require_closed()
    if not ok:
        return False, msg
    cfg = steam_root / "config" / "config.vdf"
    if not cfg.is_file():
        return False, f"Missing {cfg}"
    data = vdf_util.load(str(cfg))
    steam = vdf_util.ensure_path(
        data, "InstallConfigStore", "Software", "Valve", "Steam"
    )
    ctm = steam.get("CompatToolMapping")
    if not isinstance(ctm, dict):
        ctm = {}
        steam["CompatToolMapping"] = ctm
    entry = ctm.get(HALO_APPID)
    if not isinstance(entry, dict):
        entry = {}
        ctm[HALO_APPID] = entry
    _backup(cfg)
    entry["name"] = tool_name
    entry["config"] = ""
    entry["priority"] = "250"
    vdf_util.dump(str(cfg), data)
    return True, f"Forced compat tool for {HALO_APPID} → {tool_name}"


def _pick_proton9_tool(ctx: DiagnosisContext) -> str | None:
    """Find an installed Proton 9.x tool — official Valve build preferred,
    falling back to a GE-Proton build if its folder name embeds a 9.x version.
    """
    official = ctx.meta.get("proton_official") or []
    for name in official:
        if re.search(r"proton\s*9\.0", name, re.I):
            return name
    ge = ctx.meta.get("ge_proton") or []
    for name in ge:
        if re.search(r"(?:^|[^0-9])9[.\-]", name):
            return name
    return None


def _pick_ge_tool(ctx: DiagnosisContext) -> str | None:
    ge = ctx.meta.get("ge_proton") or []
    if ge:
        # Prefer lexicographically latest GE-Proton*
        return sorted(ge)[-1]
    official = ctx.meta.get("proton_official") or []
    for name in official:
        if "Experimental" in name:
            return "Proton Experimental"
    for name in official:
        if name.startswith("Proton 9") or name.startswith("Proton 10"):
            return name
    return None


def _base_launch(ctx: DiagnosisContext) -> str:
    bits = ["unset SDL_VIDEODRIVER;"]
    if ctx.meta.get("gamemode"):
        bits.append("gamemoderun")
    bits.append("%command%")
    return " ".join(bits)


def register(ctx: DiagnosisContext) -> None:
    needed = registerable_fix_ids(ctx)
    installs = ctx.meta.get("_steam_installs") or []
    steam = preferred_steam(installs) if installs else preferred_steam()
    if not steam:
        return

    current = ctx.meta.get("halo_launch_options") or ""

    if "fix.launch_options" in needed:

        def apply_launch() -> tuple[bool, str]:
            opts = _merge_launch_options(
                current,
                _base_launch(ctx),
                remove_tokens=["SDL_VIDEODRIVER=wayland", "mangohud", "MANGOHUD=1"],
            )
            print(f"  LaunchOptions => {opts}")
            return _set_launch_options(steam.root, opts, fix_id="fix.launch_options")

        ctx.register_fix(
            Fix(
                id="fix.launch_options",
                title="Set Halo launch options (unset SDL_VIDEODRIVER + gamemoderun)",
                description="Updates localconfig.vdf; Steam must be closed.",
                apply=apply_launch,
                requires_steam_closed=True,
            )
        )

    if "fix.force_proton" in needed:

        def apply_force() -> tuple[bool, str]:
            tool = _pick_ge_tool(ctx)
            if not tool:
                return False, "No GE-Proton or Proton Experimental found — install GE first"
            print(f"  CompatTool => {tool}")
            return _set_compat_tool(steam.root, tool)

        ctx.register_fix(
            Fix(
                id="fix.force_proton",
                title="Force Halo Infinite to GE-Proton / Experimental",
                description="Writes CompatToolMapping in config.vdf; Steam must be closed.",
                apply=apply_force,
                requires_steam_closed=True,
            )
        )

    if "fix.pin_proton9" in needed:

        def apply_pin_proton9() -> tuple[bool, str]:
            tool = _pick_proton9_tool(ctx)
            if not tool:
                return (
                    False,
                    "Proton 9.0 isn't installed. In Steam: Halo Infinite → Properties → "
                    "Compatibility → enable 'Force the use of a specific Steam Play "
                    "compatibility tool' → select 'Proton 9.0' (Steam downloads it on "
                    "first selection), then re-run this fix.",
                )
            print(f"  CompatTool => {tool}")
            return _set_compat_tool(steam.root, tool)

        ctx.register_fix(
            Fix(
                id="fix.pin_proton9",
                title="Force Halo Infinite to Proton 9.0 (avoids Proton 10+ hybrid-GPU bug)",
                description=(
                    "Proton 10+/Experimental mis-report the swapchain surface size on "
                    "PRIME dual-GPU laptops (ValveSoftware/Proton#9719), causing "
                    "stuttering. Pins Halo to Proton 9.0 instead; Steam must be closed."
                ),
                apply=apply_pin_proton9,
                requires_steam_closed=True,
            )
        )

    if "fix.pin_gpu" in needed:
        rec = ctx.meta.get("recommended_gpu") or {}

        def apply_pin() -> tuple[bool, str]:
            if not rec:
                return False, "No recommended GPU"
            if rec.get("vendor") == "nvidia":
                pin = gpu_util.nvidia_prime_env(rec.get("filter") or "NVIDIA")
            else:
                pin = gpu_util.amd_prime_env(rec.get("filter") or "AMD")
            # Always write a clean pin line (clears prior duplicates)
            parts = ["unset SDL_VIDEODRIVER;", pin]
            if "DXVK_HDR=0" in current:
                parts.append("DXVK_HDR=0")
            if ctx.meta.get("gamemode"):
                parts.append("gamemoderun")
            parts.append("%command%")
            opts = " ".join(parts)
            print(f"  LaunchOptions => {opts}")
            return _set_launch_options(steam.root, opts, fix_id="fix.pin_gpu")

        ctx.register_fix(
            Fix(
                id="fix.pin_gpu",
                title=f"Pin Halo to {rec.get('name', 'recommended GPU')}",
                description="Sets clean PRIME / DXVK_FILTER_DEVICE_NAME launch options (replaces duplicates).",
                apply=apply_pin,
                requires_steam_closed=True,
            )
        )

    if "fix.hdr_off" in needed:

        def apply_hdr_off() -> tuple[bool, str]:
            opts = current
            for bad in (
                "DXVK_HDR=1",
                "PROTON_ENABLE_HDR=1",
                "ENABLE_HDR_WSI=1",
                "--hdr-enabled",
            ):
                opts = opts.replace(bad, "")
            opts = _merge_launch_options(opts, "DXVK_HDR=0 " + _base_launch(ctx))
            if "DXVK_HDR=0" not in opts:
                opts = "DXVK_HDR=0 " + opts
            print(f"  LaunchOptions => {opts}")
            return _set_launch_options(steam.root, opts, fix_id="fix.hdr_off")

        ctx.register_fix(
            Fix(
                id="fix.hdr_off",
                title="Disable HDR in launch options (DXVK_HDR=0)",
                description="HDR is not required; this improves stability on Wayland.",
                apply=apply_hdr_off,
                requires_steam_closed=True,
            )
        )

    if "fix.hdr_on_optional" in needed and (
        ctx.meta.get("hdr_optional_enable") or ctx.meta.get("force_register_all")
    ):

        def apply_hdr_on() -> tuple[bool, str]:
            opts = _merge_launch_options(
                current,
                "PROTON_ENABLE_WAYLAND=1 DXVK_HDR=1 " + _base_launch(ctx),
            )
            print(f"  LaunchOptions => {opts}")
            return _set_launch_options(steam.root, opts, fix_id="fix.hdr_on_optional")

        ctx.register_fix(
            Fix(
                id="fix.hdr_on_optional",
                title="Optional: enable Proton HDR (KDE/AMD stacks)",
                description="Not required. Only use if you want HDR polish.",
                apply=apply_hdr_on,
                requires_steam_closed=True,
                auto_with_all=False,
            )
        )

    if "fix.gamescope_cap" in needed:
        # Size for whichever display is actually wired to the recommended GPU (the
        # one Halo is pinned to render on) when known — GNOME's own "primary"
        # designation can be stale/ambiguous (see display.gnome_multi_primary) and
        # isn't necessarily the monitor you game on. Falls back to primary_display.
        displays = ctx.meta.get("displays") or []
        preferred_conn = ctx.meta.get("gamescope_preferred_output")
        target = next((d for d in displays if d.get("name") == preferred_conn), None)
        target = target or ctx.meta.get("primary_display") or {}
        native_w = int(target.get("width") or 2560)
        native_h = int(target.get("height") or 1440)
        scale = float(target.get("scale") or 1.0)
        out_w, out_h = native_w, native_h
        if abs(scale - 1.0) > 0.01:
            # Gamescope on scaled compositors sometimes needs logical size
            out_w = max(1, int(native_w / scale))
            out_h = max(1, int(native_h / scale))

        # Internal render size: keep aspect, but don't feed a 7M-pixel buffer through
        # nested gamescope on a hybrid laptop (boot splash / first load often stalls).
        # Output (-W/-H) stays native so the window still fills the ultrawide.
        #
        # Do NOT add --prefer-vk-device for the discrete NVIDIA here: nested Wayland
        # gamescope under GNOME/Mutter (AMD-composited) dies immediately when forced
        # onto NVIDIA ("failed to read Wayland events: Broken pipe"). Leave gamescope
        # on the default iGPU compositor; PRIME/DXVK still pin the *game* to NVIDIA.
        #
        # Do NOT add --force-grab-cursor either: on this nested-Wayland-under-GNOME
        # setup it caused repeated "Compositor released us but we were not acquired"
        # pointer-constraint grab failures that correlated 1:1 with hard hangs — once
        # blocking the Xbox Live sign-in prompt from ever appearing, once causing a
        # full silent deadlock (zero disk/GPU/log activity) minutes into a session
        # that had already signed in. Removing it let both runs reach the main menu.
        # The mouse-escaping-to-a-second-monitor annoyance it was meant to fix is the
        # lesser evil versus a wrapper that can deadlock the game outright.
        aspect = (native_w / native_h) if native_h else 1.0
        heavy = native_w * native_h >= 3840 * 1440 or native_w >= 5120
        if heavy and aspect >= 2.3:
            # Half ultrawide, e.g. 5120×1440 → 2560×720 (still 32:9)
            in_w, in_h = max(1, native_w // 2), max(1, native_h // 2)
        elif heavy:
            in_w, in_h = 2560, 1440
        else:
            in_w, in_h = out_w, out_h

        def apply_gamescope_cap() -> tuple[bool, str]:
            # NOTE: gamescope's --prefer-output/-O only affects its standalone DRM/
            # embedded backend, not the nested Wayland mode used inside a normal
            # desktop session — there's no launch-option flag that can pick which
            # monitor a nested gamescope window opens on (that's the host
            # compositor's job; see github.com/ValveSoftware/gamescope/issues/645).
            gs = f"gamescope -w {in_w} -h {in_h} -W {out_w} -H {out_h} -f --"
            # Replace any previously-applied gamescope wrapper rather than stacking a
            # second one if this fix is re-run.
            cleaned = _strip_gamescope_wrapper(current)
            opts = _merge_launch_options(
                cleaned,
                f"unset SDL_VIDEODRIVER; {gs} gamemoderun %command%",
            )
            print(f"  LaunchOptions => {opts}")
            return _set_launch_options(steam.root, opts, fix_id="fix.gamescope_cap")

        size_note = f"{in_w}x{in_h}"
        if (in_w, in_h) != (out_w, out_h):
            size_note = f"{in_w}x{in_h}→{out_w}x{out_h}"
        ctx.register_fix(
            Fix(
                id="fix.gamescope_cap",
                title=f"Wrap Halo in gamescope ({size_note})",
                description=(
                    "Sets a gamescope nested-compositor wrapper sized to "
                    f"internal {in_w}x{in_h} / output {out_w}x{out_h}"
                    + (f" (matching {preferred_conn})" if preferred_conn else "")
                    + ". Keeps ultrawide aspect while capping internal pixels so "
                    "boot/load doesn't stall on hybrid GPUs. Deliberately does NOT pass "
                    "--force-grab-cursor: on nested-Wayland-under-GNOME setups that flag "
                    "caused repeated pointer-constraint grab failures "
                    "('Compositor released us but we were not acquired') that correlated "
                    "with hard hangs — a never-appearing Xbox Live sign-in prompt once, "
                    "a full silent deadlock another time. If your mouse escapes to a "
                    "second monitor, that's the safer tradeoff versus a wrapper that can "
                    "deadlock the game outright. Which physical monitor the nested window "
                    "opens on is controlled by the desktop, not this launch option — see "
                    "the gamescope_output_hint check for how to point it at a specific "
                    "display."
                ),
                apply=apply_gamescope_cap,
                requires_steam_closed=True,
            )
        )

    if "fix.gamescope_native" in needed:
        # Entry 22 proven path: full-native internal AND output (no half-cap).
        displays = ctx.meta.get("displays") or []
        preferred_conn = ctx.meta.get("gamescope_preferred_output")
        target = next((d for d in displays if d.get("name") == preferred_conn), None)
        target = target or ctx.meta.get("primary_display") or {}
        native_w = int(target.get("width") or 2560)
        native_h = int(target.get("height") or 1440)
        scale = float(target.get("scale") or 1.0)
        out_w, out_h = native_w, native_h
        if abs(scale - 1.0) > 0.01:
            out_w = max(1, int(native_w / scale))
            out_h = max(1, int(native_h / scale))
        in_w, in_h = out_w, out_h

        def apply_gamescope_native() -> tuple[bool, str]:
            gs = f"gamescope -w {in_w} -h {in_h} -W {out_w} -H {out_h} -f --"
            cleaned = _strip_gamescope_wrapper(current)
            opts = _merge_launch_options(
                cleaned,
                f"unset SDL_VIDEODRIVER; {gs} gamemoderun %command%",
            )
            if "DXVK_HDR" not in opts:
                opts = _merge_launch_options(opts, "DXVK_HDR=0")
            print(f"  LaunchOptions => {opts}")
            return _set_launch_options(steam.root, opts, fix_id="fix.gamescope_native")

        size_note = f"{in_w}x{in_h}"
        ctx.register_fix(
            Fix(
                id="fix.gamescope_native",
                title=f"Wrap Halo in full-native gamescope ({size_note})",
                description=(
                    "Restores the Entry 22 confirmed-good wrapper: "
                    f"gamescope -w {in_w} -h {in_h} -W {out_w} -H {out_h} -f -- "
                    "(no --force-grab-cursor, no --prefer-vk-device). Keeps PRIME/DXVK pin "
                    "+ DXVK_HDR=0 + gamemoderun. This is NOT fix.gamescope_cap's half-res "
                    "internal (2560×720) — that path regressed full-screen look on this "
                    "machine. Put the cursor on the ultrawide before Play (nested "
                    "--prefer-output is a no-op under GNOME)."
                ),
                apply=apply_gamescope_native,
                requires_steam_closed=True,
                auto_with_all=False,
            )
        )

    if "fix.env_sdl" in needed:

        def apply_env_sdl() -> tuple[bool, str]:
            envd = Path.home() / ".config/environment.d"
            changed = []
            if not envd.is_dir():
                return True, "No ~/.config/environment.d — nothing to remove"
            for conf in envd.glob("*.conf"):
                text = conf.read_text(encoding="utf-8", errors="replace")
                if "SDL_VIDEODRIVER=wayland" not in text:
                    continue
                _backup(conf)
                new = "\n".join(
                    ln
                    for ln in text.splitlines()
                    if "SDL_VIDEODRIVER=wayland" not in ln
                ) + "\n"
                conf.write_text(new, encoding="utf-8")
                changed.append(str(conf))
            if not changed:
                return True, "Already clean — no SDL_VIDEODRIVER=wayland lines found"
            return True, "Removed SDL_VIDEODRIVER=wayland from: " + ", ".join(changed) + " (re-login required)"

        ctx.register_fix(
            Fix(
                id="fix.env_sdl",
                title="Remove SDL_VIDEODRIVER=wayland from environment.d",
                description="Edits ~/.config/environment.d; re-login after applying.",
                apply=apply_env_sdl,
            )
        )

    if "fix.disable_steam_input" in needed:

        def apply_disable_steam_input() -> tuple[bool, str]:
            print("  Halo UseSteamControllerConfig => 0 (Disable Steam Input)")
            return _set_halo_steam_input(steam.root, "0")

        ctx.register_fix(
            Fix(
                id="fix.disable_steam_input",
                title="Disable Steam Input for Halo Infinite",
                description=(
                    "Sets UseSteamControllerConfig=0 in localconfig.vdf for AppID 1240440. "
                    "Lets Halo/EAC see the native xpad Xbox 360 device instead of a Steam "
                    "Input remapped virtual pad — the change that correlated with the "
                    "controller working again after Forced On/Enable periods."
                ),
                apply=apply_disable_steam_input,
                requires_steam_closed=True,
            )
        )

    if "fix.remove_gamescope" in needed:

        def apply_remove_gamescope() -> tuple[bool, str]:
            if "gamescope" not in current:
                return True, "Already no gamescope wrapper in Halo launch options"
            cleaned = _strip_gamescope_wrapper(current)
            # Rebuild a clean pin + gamemode line without stacking leftovers.
            opts = _merge_launch_options(
                cleaned,
                "unset SDL_VIDEODRIVER; " + _base_launch(ctx),
            )
            # Prefer keeping an existing GPU pin / DXVK_HDR from cleaned rather than
            # wiping them — _merge_launch_options already preserves unrelated env.
            print(f"  LaunchOptions => {opts}")
            return _set_launch_options(steam.root, opts, fix_id="fix.remove_gamescope")

        ctx.register_fix(
            Fix(
                id="fix.remove_gamescope",
                title="Remove gamescope wrapper from Halo launch options",
                description=(
                    "Strips the gamescope … -- wrapper so Halo runs as a normal nested "
                    "window under GNOME (keeps PRIME/DXVK pin, DXVK_HDR, gamemoderun). "
                    "Use when gamescope headless/upscale looks worse than native "
                    "borderless on the ultrawide."
                ),
                apply=apply_remove_gamescope,
                requires_steam_closed=True,
                auto_with_all=False,
            )
        )

    if "fix.gamemode_stage" in needed or (
        ctx.meta.get("gamemode") and "fix.gamemode" not in needed
    ):
        # Offer staging if gamemode installed — only register if explicitly needed
        pass
