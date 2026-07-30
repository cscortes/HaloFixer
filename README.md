# HaloFixer

Diagnose and fix common **Halo Infinite** (Steam AppID `1240440`) issues on **Fedora 44**: Steam/Proton/ProtonPlus, Wayland, multi-monitor HiDPI/5K, dual-GPU (hybrid NVIDIA/AMD) selection, HDR, GameMode, and in-game `SpecControlSettings.json`.

It works in two phases:

1. **Checks** — read-only inspection of your system, Steam config, and the game's own settings. Every finding is `OK` / `INFO` / `WARN` / `FAIL`, and problems that have an automated remedy carry a **fix id**.
2. **Fixes** — a catalog of small, targeted actions (edit a config file, install a package, flip a launch option, …). Nothing is applied unless you pass `--fix …` or `--fix-all` on the command line.

## Disclaimer — use at your own risk

**HaloFixer is not production / tried-and-tested software.** It was built and iterated on a single hybrid-GPU Fedora laptop while chasing real Halo Infinite breakage. Treat it as experimental tooling: read what each fix does, prefer `--check-only` / `--list-fixes` first, and only apply fixes you understand.

Things we actually hit while developing and using it (see also `SolutionsLog.md`) include:

- **Display / login instability** — hybrid NVIDIA+AMD Wayland sessions that blanked both monitors, `gnome-shell` crash-loops when an external display was plugged in, and recovery that required unplugging a monitor or rebooting.
- **Broken or risky experiments** — e.g. Mutter env overrides and custom “primary GPU” udev rules that made the desktop *worse* (including no monitors at all) until rolled back.
- **Config mutation** — edits to Steam VDF files, Proton `user.reg`, Halo’s `SpecControlSettings.json`, and `~/.config/monitors.xml` (with backups, but restores are still on you).
- **System packages / privileges** — `dnf` install/reinstall and `usermod` group changes via `sudo`; wrong or incomplete driver/package state can leave graphics or gaming setup half-broken until you repair it manually.
- **Ownership / permission surprises** — files created under elevated or sandboxed contexts ending up root-owned under the user’s home directory.

**There is no warranty.** We are not responsible for data loss, a broken desktop session, a machine that won’t log in with an external monitor attached, Steam/Proton prefix corruption, or any other damage. Back up important configs (or the whole home directory / Steam library) before running `--fix-all` or any fix that needs Steam closed or `sudo`. If something goes wrong, you may need to undo changes by hand (backups named `*.bak.<timestamp>`, removing env drop-ins, reinstalling NVIDIA userspace packages, resetting Displays in GNOME, etc.).

## Requirements

- Python 3.11+
- Fedora (tuned for 44; other distros may still run most checks, but package-manager fixes assume `dnf`/RPM Fusion)
- Optional tools improve coverage/fixes: `vulkan-tools`, `lspci`, `nvidia-smi`, `gamescope`, `flatpak`, `protontricks`
- `sudo` access for fixes that touch system packages, udev/polkit config, or group membership

## Install

```bash
cd HaloFixer
pip install -e .
# or run without installing:
python -m halo_fixer --check-only
```

Once installed, the `halo-fixer` command is also available on your `PATH` (equivalent to `python -m halo_fixer`).

## Usage

Command-line only. Running with **no arguments** prints help and exits:

```bash
halo-fixer
halo-fixer --help
```

```bash
# Checks only — Markdown report on stdout (no mutations; exits 1 if any FAIL)
halo-fixer --check-only

# Save a clean Markdown report (progress messages go to stderr)
halo-fixer --check-only > halo-report.md

# Machine-readable JSON (for scripting/CI); exits 1 if any FAIL
halo-fixer --check-only --json

# List every permanent fix id (does not run checks or apply anything)
halo-fixer --list-fixes

# Apply specific fixes by permanent global id / number / name (repeatable)
halo-fixer --fix 5
halo-fixer --fix clear_xbl --fix fps_cap
halo-fixer --fix gamemode --fix pin_gpu
halo-fixer --fix fix.spec_settings

# Apply every non-optional fix flagged by this check run (prompts "are you sure?" first)
halo-fixer --fix-all

# Force plain Markdown (no ANSI) even on a TTY
halo-fixer --check-only --no-color
```

### Fix selection

- **`--list-fixes` prints the full permanent catalog** (all numbered fixes), not only issues detected on this machine.
- **Fix numbers are global and permanent** — e.g. `#5` is always `fps_cap` (see the numbered catalog below). Safe to script/remember `--fix 5` across runs.
- You can mix numbers and names across repeated `--fix` flags: `--fix 5 --fix gamemode --fix '#19'`.
- **`--fix-all`** applies every non-optional fix that this check run flagged. It lists them, warns that some may edit configs / install packages / change launch options (and that hybrid-GPU display experiments have caused blank screens or crash-loops before), and requires you to type `yes` to continue.
- Fixes marked `[optional — not in --fix-all]` (currently `hdr_on_optional` and `gamemode_stage`) are never applied by `--fix-all`; select them explicitly with `--fix`.
- Fixes marked `(Steam/Halo must be closed)` will refuse to run (and tell you) if Steam or Halo Infinite is still running — HaloFixer checks this with `pgrep` before editing any VDF/registry file.

**Close Steam and Halo Infinite** before applying config/launch-option/SpecControlSettings/registry edits — Valve's client rewrites those files on exit and can clobber your changes, or your changes can conflict with a running process.

## What it checks

| Section | Checks |
|---|---|
| **System** | Fedora version/kernel (flags custom/hardened kernels — higher EAC false-positive risk), RPM Fusion free+nonfree enabled, 32-bit (`glibc.i686`, Mesa i686) libraries, GameMode installed (64+32-bit) **and** `gamemode` group membership, known-bad Mesa builds |
| **GPU** | Enumerates all GPUs (`lspci` + Vulkan), recommends which one Halo should use, NVIDIA proprietary driver loaded, NVIDIA glvnd/EGL vendor file integrity (`10_nvidia.json`), NVIDIA PowerMizer (Adaptive vs Prefer Maximum) + GameMode persistence, `nvidia-powerd` Dynamic Boost, custom Mutter "primary GPU" udev rules that can blank all displays, AMD `mesa-vulkan-drivers` presence, Vulkan enumeration order vs. the recommended GPU, which physical display connector is actually wired to each GPU (hybrid laptops can have the external monitor and internal panel on different GPUs — used to tell you which monitor to make Primary for gamescope, see below) |
| **Wayland** | Session type (Wayland/X11) and desktop environment, `gamescope` availability, globally-set `SDL_VIDEODRIVER=wayland` (breaks Halo login for many players), `PROTON_ENABLE_WAYLAND`, `~/.config/environment.d/*.conf` / `/etc/environment` drop-ins that force display backends |
| **Displays** | Resolutions, 4K/5K-class detection, fractional/HiDPI scale, mixed multi-monitor DPI/resolution, ultrawide aspect, GNOME `monitors.xml` layouts that risk a black screen on hybrid GPUs, this-boot journal scan for hybrid-GPU framebuffer-sharing crash signatures, `gdctl` reporting every monitor as Primary even when Settings/`monitors.xml` only designate one (cross-checked against saved plug-state configs — usually a Mutter reporting quirk, not a Settings misconfiguration) — reads `gdctl show` (GNOME's own DisplayConfig CLI) as the authoritative source for resolution/scale on GNOME sessions, since Xwayland's RandR view can report a stale or flat-out wrong resolution/scale for an output |
| **HDR** | Verdict on whether HDR is worth enabling (almost always **not required**); flags risky HDR launch options; only suggests enabling it on a narrow KDE+AMD+HDR-monitor combination |
| **Steam** | Native (RPM) vs. Flatpak install detection, both-installed conflicts, Steam binary sanity, library folders, Flatpak filesystem/GPU overrides |
| **Proton / ProtonPlus** | GE-Proton / official Proton inventory in `compatibilitytools.d` and `steamapps/common`, ProtonPlus installed (Flatpak or RPM), Proton Experimental presence |
| **Halo Infinite** | Install path, forced compatibility tool (Proton version) — including a hybrid-GPU-specific warning if Proton 10+/Experimental is forced on a PRIME dual-GPU laptop (known upstream swapchain bug, see below), launch options (SDL/Wayland correctness, MangoHud interference, GPU pin), missing gamescope cursor confinement on multi-monitor Wayland sessions (mouse "escapes" to the other monitor mid-game), compatdata prefix, Easy Anti-Cheat file presence, stale Xbox Live credentials in the Proton registry (a common multiplayer-hang cause) |
| **Binaries** | Halo `.exe`, EAC executable(s), Proton launcher scripts (custom + official), Steam binaries, host tools (`gamemoderun`, `gamescope`, `vulkaninfo`, `nvidia-smi`, `protontricks`), staged GameMode library — verifies each exists, is non-empty, is a valid file (ELF magic check for the staged lib), and carries the executable permission bit where required |
| **In-Game Settings** | `SpecControlSettings.json` (resolution, HDR, FPS cap, ray tracing), Spec resolution that doesn't match the play display's native mode (leftover from in-menu resolution cycling — can crash/lock under Proton), an FPS cap set higher than the refresh rate of the display Halo actually runs on (common on multi-monitor laptops when the cap was set while gaming on a different, higher-refresh monitor — can cause frame-pacing issues or contribute to lockups), stale cached window position/size that no longer matches your connected display(s) (breaks Windowed/Borderless mode), `language_selection.bin` (non-English selections have crashed the game on load for some players) |

## Fix catalog

Every fix below has a **permanent global number** (stable across runs — new fixes are always appended, never renumbered) and a short name you can use interchangeably: `--fix 4`, `--fix force_proton`, and `--fix fix.force_proton` all select the same fix.

| # | Fix id | Title | What it does | Steam closed? | In `--fix-all`? |
|---|---|---|---|:---:|:---:|
| 1 | `clear_xbl` | Clear Xbox Live credentials | Backs up and strips stale `xboxlive.com` credential sections from the Proton `user.reg`. Fixes the common "hangs near the end of loading other players" multiplayer stall — you'll be asked to sign in again on next launch. | ✅ | ✅ |
| 2 | `env_sdl` | Remove `SDL_VIDEODRIVER=wayland` from `environment.d` | Backs up and edits `~/.config/environment.d/*.conf`, stripping any line forcing `SDL_VIDEODRIVER=wayland` globally (this breaks Halo's login screen for many players). Requires re-login to take effect. | — | ✅ |
| 3 | `flatpak_steam` | Relax Flatpak Steam GPU overrides | Runs `flatpak override --user com.valvesoftware.Steam --device=dri` and grants `--filesystem=xdg-data/Steam:create`, for Flatpak Steam installs with restricted GPU/filesystem access. | — | ✅ |
| 4 | `force_proton` | Force Halo to GE-Proton / Experimental | Writes `CompatToolMapping` for AppID 1240440 in `config.vdf`, pointing at the newest installed GE-Proton (or Proton Experimental if no GE build is found). | ✅ | ✅ |
| 5 | `fps_cap` | Cap FPS to the actual display's refresh rate | Backs up `SpecControlSettings.json` and lowers the in-game max (and min, if needed) FPS cap to match the refresh rate of the display Halo actually runs on (the one wired to the recommended GPU when known). Fixes a cap left over from a *different*, higher-refresh monitor — e.g. a 165Hz laptop panel's rate still applied while actually gaming on a 120Hz external display — which can cause frame-pacing/present-timing issues and has been observed to contribute to lockups under sustained load (e.g. loading into multiplayer) on PRIME dual-GPU setups. | ✅ | ✅ |
| 6 | `gamemode` | Install GameMode (64+32-bit) | `dnf install gamemode gamemode.i686`. Needed for Proton games to load GameMode's 32-bit shim. | — | ✅ |
| 7 | `gamemode_group` | Add user to the `gamemode` group | `sudo usermod -aG gamemode $USER`. GameMode ships a polkit rule that only authorizes its CPU-governor/GPU-clock/core-state helpers to members of this group — without it, `gamemoded` silently logs "Not authorized" every session and you lose the performance boost entirely. **Requires logging out and back in (or rebooting)** — group membership only applies to new sessions. | — | ✅ |
| 8 | `gamemode_stage` | Stage GameMode libs for Steam's pressure-vessel container | Copies the host's `libgamemode.so` (64 and 32-bit) into `~/.steam-runtime-libs/gamemode/{Lib64,Lib}/`, which is visible from inside Steam's sandboxed runtime. Only offered when GameMode is installed and `gamemoderun` is (or will be) in the launch options. Prints an `LD_LIBRARY_PATH` snippet to add to launch options if `dlopen` still can't find the lib. | — | **optional** |
| 9 | `gamescope` | Install gamescope | `dnf install gamescope`. The nested Wayland compositor used to cap Halo's internal render resolution below a 4K/5K/HiDPI display. | — | ✅ |
| 10 | `gamescope_cap` | Wrap Halo in gamescope (resolution cap) | Adds a `gamescope -w … -h … -W … -H … -f -- gamemoderun %command%` wrapper. Sized to the display wired to the recommended GPU when known. On heavy ultrawides (e.g. 5120×1440), **internal** size is halved (e.g. 2560×720) while **output** stays native — same aspect, fewer pixels — so boot/load is less likely to stall on hybrid GPUs. Does **not** add `--prefer-vk-device` (forcing nested gamescope onto discrete NVIDIA under GNOME/Wayland exits immediately with a Broken pipe). Does **not** add `--force-grab-cursor` either — on nested-Wayland-under-GNOME setups that flag caused repeated gamescope pointer-constraint grab failures that correlated with hard hangs (once blocking the Xbox Live sign-in prompt from ever appearing, once a full silent deadlock). Also strips a prior bad `--prefer-vk-device` / `--force-grab-cursor` / full-native internal wrapper when re-run. Does **not** choose which physical monitor opens — see `halo.gamescope_output_hint`. | ✅ | ✅ |
| 11 | `ge_proton` | Install latest GE-Proton | Uses the ProtonPlus CLI if available; otherwise downloads the latest [GloriousEggroll/proton-ge-custom](https://github.com/GloriousEggroll/proton-ge-custom) release tarball straight into `compatibilitytools.d`. | — | ✅ |
| 12 | `hdr_off` | Disable HDR in launch options | Strips `DXVK_HDR=1` / `PROTON_ENABLE_HDR=1` / `ENABLE_HDR_WSI=1` / `--hdr-enabled` and sets `DXVK_HDR=0`. HDR isn't required for Halo Infinite on Linux and is a common source of black screens. | ✅ | ✅ |
| 13 | `hdr_on_optional` | Optional: enable Proton HDR | Adds `PROTON_ENABLE_WAYLAND=1 DXVK_HDR=1`. Only offered on a KDE + AMD + HDR-capable-monitor + Wayland combination, and never required. | ✅ | **optional** |
| 14 | `language` | Remove bad `language_selection.bin` | Backs up and deletes the file when a non-English selection is detected (some non-English language selections have crashed Halo on load). Set Steam's game language to English afterward. | ✅ | ✅ |
| 15 | `launch_options` | Set baseline Halo launch options | Merges in `unset SDL_VIDEODRIVER; gamemoderun %command%` (deduplicating tokens, preserving any GPU pin/HDR flags already present) into `localconfig.vdf`. | ✅ | ✅ |
| 16 | `multilib` | Install 32-bit / Mesa gaming libraries | `dnf install glibc.i686 mesa-dri-drivers.i686 mesa-vulkan-drivers.i686 mesa-vulkan-drivers`. Required for Steam's 32-bit runtime and Proton. | — | ✅ |
| 17 | `nvidia_driver` | Install NVIDIA proprietary drivers | `dnf install akmod-nvidia xorg-x11-drv-nvidia-cuda` (RPM Fusion). **Reboot required afterward.** | — | ✅ |
| 18 | `nvidia_egl_vendor` | Repair NVIDIA EGL/glvnd vendor files | `dnf reinstall xorg-x11-drv-nvidia-libs` (+ `.i686` if installed) to restore a missing `/usr/share/glvnd/egl_vendor.d/10_nvidia.json`. Without this file, glvnd can't map the NVIDIA PCI id to a driver at all, which breaks cross-GPU framebuffer sharing on hybrid laptops — this is the root cause behind "plugging in an external monitor blanks both displays" on some NVIDIA+AMD/Intel hybrid systems. Reboot recommended afterward. | — | ✅ |
| 19 | `pin_gpu` | Pin Halo to the recommended GPU | Writes a clean `PRIME`/`DXVK_FILTER_DEVICE_NAME` (or `DRI_PRIME` for AMD) launch-option pin to the GPU HaloFixer recommends, replacing any duplicated/stale pin tokens. | ✅ | ✅ |
| 20 | `pin_proton9` | Force Halo to Proton 9.0 (hybrid-GPU bug workaround) | On PRIME dual-GPU laptops (discrete GPU renders, a different GPU drives the display), Proton 10+ and Experimental mis-report the swapchain surface size to DXVK, causing repeated `VK_ERROR_OUT_OF_DATE_KHR` swapchain recreation that looks like stuttering ([ValveSoftware/Proton#9719](https://github.com/ValveSoftware/Proton/issues/9719), [doitsujin/dxvk#5603](https://github.com/doitsujin/dxvk/issues/5603)). Proton 9.0 predates the regression. Requires Proton 9.0 to already be selectable in Steam (select it once via Properties → Compatibility so Steam downloads it, then re-run). | ✅ | ✅ |
| 21 | `protonplus` | Install ProtonPlus | `flatpak install flathub com.vysp3r.ProtonPlus` — a GUI/CLI tool for managing GE-Proton installs. | — | ✅ |
| 22 | `rpmfusion` | Enable RPM Fusion free + nonfree | Installs the RPM Fusion free and nonfree release packages via `dnf`. Needed for Steam and the proprietary NVIDIA driver. | — | ✅ |
| 23 | `spec_settings` | Patch `SpecControlSettings.json` | Backs up and edits only recognized in-game graphics keys (resolution → ~1440p, HDR off, FPS cap, ray tracing off) when the current settings look too heavy for Proton on a mid-range GPU. | ✅ | ✅ |
| 24 | `steam` | Install Steam | `dnf install steam` (requires RPM Fusion nonfree). | — | ✅ |
| 25 | `vulkan_tools` | Install vulkan-tools | `dnf install vulkan-tools`, providing `vulkaninfo` for fuller GPU diagnostics. | — | ✅ |
| 26 | `window_geometry` | Reset stale saved window position/size | Backs up `SpecControlSettings.json` and resets the cached window position (and, if mismatched, the windowed resolution) to values that match your currently-connected display(s). Fixes Windowed/Borderless mode that appears to silently do nothing — the game is actually placing/sizing the window using leftover coordinates from a monitor/resolution that no longer applies. | ✅ | ✅ |
| 27 | `disable_boot_videos` | Disable Halo's boot/intro videos | Moves `intro.mp4` and `Startup_Sequence_Loading.mp4` out of the game's `videos/` folder into `videos/_halofixer_disabled/` (backed up, not deleted) so Halo can't find and play them. Works around a known Proton/Wine Media Foundation video-decode hang on the splash/logo screen — Halo launches (gamescope/EAC/swapchain all succeed) then freezes with no further log activity, often alongside repeated `GStreamer-Video-CRITICAL: gst_video_info_from_caps` assertion failures in `console-linux.txt` (see [ValveSoftware/Proton#5030](https://github.com/ValveSoftware/Proton/issues/5030)). Halo skips straight to the menu instead of hanging on the studio logos. | ✅ | ✅ |
| 28 | `disable_steam_input` | Disable Steam Input for Halo Infinite | Sets `UseSteamControllerConfig=0` under Halo's `UserLocalConfigStore` app block so EAC/Halo see native xpad XInput instead of a Steam Input remapped pad. | ✅ | ✅ |
| 29 | `power_profile_performance` | Set laptop Power Mode to Performance | Writes `performance` to `/sys/firmware/acpi/platform_profile` (sudo). Balanced/quiet can cap GPU power on hybrid NVIDIA. | — | ✅ |
| 30 | `remove_gamescope` | Remove gamescope wrapper from Halo launch options | Strips `gamescope … --` so Halo runs under GNOME directly (keeps GPU pin / gamemoderun). Optional — not in `--fix-all`. | ✅ | **optional** |
| 31 | `native_resolution` | Restore Spec to a stable native window (scale-capped on heavy UW) | Backs up `SpecControlSettings.json` and sets windowed resolution, packed `window_size`, and position to the play display's native mode, enables Borderless Fullscreen (`window_mode=1`; `0` is windowed). On heavy ultrawides (e.g. 5120×1440) caps `resolution_scale` to ~60% — full-native and even ~70% have busy-spin locked hybrid NVIDIA + Proton without gamescope. | ✅ | ✅ |
| 32 | `nvidia_powermizer_max` | Set NVIDIA PowerMizer to Prefer Maximum Performance | Writes Prefer Maximum to **`/etc/gamemode.ini`** via sudo (`[gpu]` in `~/.config/gamemode.ini` is ignored by GameMode as "unsafe"), and tries `nvidia-settings GPUPowerMizerMode=1` for the session. Session assign often no-ops on laptop NVIDIA (Dynamic Power Management). Real headroom: Performance profile + AC + `nvidia-powerd`. | — | ✅ |
| 33 | `gamescope_native` | Wrap Halo in full-native gamescope (Entry 22) | `gamescope -w/-W -h/-H` at play-display native (e.g. 5120×1440) `-f --` — **no** `--force-grab-cursor`, **no** `--prefer-vk-device`. Keeps PRIME/DXVK pin + `DXVK_HDR=0` + `gamemoderun`. Prefer this over `#10 gamescope_cap` (half-res internal) when restoring the confirmed-good path after native PRIME busy-spins. Optional — not in `--fix-all`. | ✅ | **optional** |

Fixes that need a password run `sudo` with an inherited terminal, so you'll be prompted interactively — this includes `gamemode_group`, `nvidia_driver`, `nvidia_egl_vendor`, `rpmfusion`, `multilib`, `gamemode`, `vulkan_tools`, `gamescope`, and `steam`.

## Safety

- **No fixes run unless you pass `--fix` or `--fix-all`** (and even then every action is printed as it runs; `--fix-all` also requires typing `yes` at a confirmation prompt).
- VDF (`config.vdf`, `localconfig.vdf`), `SpecControlSettings.json`, `language_selection.bin`, and Proton `user.reg` are all **timestamp-backed up** (`*.bak.<UTC-ISO8601>`) immediately before any edit.
- Only recognized `SpecControlSettings.json` keys are patched — unrecognized keys are left untouched.
- Fixes that mutate Steam/Halo config **refuse to run** while Steam or Halo Infinite is detected as running (`requires_steam_closed`), rather than risk a corrupted or overwritten file.
- Optional/cosmetic fixes (`hdr_on_optional`, `gamemode_stage`, `remove_gamescope`, `gamescope_native`) are excluded from `--fix-all` and must be selected explicitly with `--fix`.
- Launch-option merging is idempotent and deduplicates tokens — re-running the same fix repeatedly won't pile up duplicate `gamemoderun`/PRIME/env assignments.
- **A fix only reports `FAILED` when it actually couldn't do its job** (blocked by a precondition, a command errored, a post-condition check still fails afterward, etc). If a fix finds nothing to change because the system is already in the desired state — e.g. re-running `clear_xbl` with no stale credentials left, or `spec_settings`/`fps_cap`/`window_geometry`/`native_resolution` when the setting already matches — it reports `OK` with an "already ..." message, never `FAILED`. This makes fixes safe to re-run after a previous run (or another fix) already resolved the issue.

## Troubleshooting notes baked into these checks

A few of these checks encode fixes for issues that are easy to lose hours to — worth knowing about even if you never hit them:

- **Plugging in an external monitor blanks both displays (hybrid NVIDIA/AMD or NVIDIA/Intel laptops):** almost always a missing `/usr/share/glvnd/egl_vendor.d/10_nvidia.json` (see `gpu.nvidia_egl_vendor` / `fix.nvidia_egl_vendor` above), sometimes combined with a custom Mutter "primary GPU" udev rule and/or a risky multi-scale `~/.config/monitors.xml` layout.
- **GameMode "installed" but games don't feel any faster:** check `sys.gamemode_group` — if you're not in the `gamemode` group, its polkit-gated CPU/GPU tuning helpers silently no-op every session.
- **Multiplayer hangs at ~99% "loading other players":** try `fix.clear_xbl` first, then Proton Experimental if it persists.
- **Choppy intro / lockups loading multiplayer maps on hybrid-GPU laptops:** usually iGPU VRAM exhaustion from PRIME-offloaded frames being copied across GPUs combined with an oversized virtual desktop from a bad `monitors.xml` — check the `display.hybrid_gpu_crash` / `display.monitors_xml_risky` findings and consider pinning Halo to the GPU actually driving your display (`fix.pin_gpu`).
- **Choppy/stuttering gameplay on a PRIME dual-GPU laptop that doesn't match the VRAM-exhaustion pattern above:** check `halo.compat` for a Proton-10+/Experimental warning. This is a separate, known upstream Proton/DXVK bug (not GPU/VRAM related) — `winevulkan` reports the wrong swapchain surface size on these systems, causing constant swapchain recreation. Proton 9.0 is unaffected; use `fix.pin_proton9`.
- **Mutter/GNOME env-var tuning (e.g. `MUTTER_DEBUG_MULTI_GPU_FORCE_COPY_MODE=zero-copy`) causes gnome-shell to crash-loop the moment an external monitor is plugged in:** zero-copy cross-GPU DMA-BUF sharing isn't reliably supported between the proprietary NVIDIA driver and `amdgpu`. If you experiment with `~/.config/environment.d` Mutter overrides and login/session stability regresses specifically when an external display is attached, remove the override and re-login rather than debugging further — it's not a supported configuration on this driver combo.
- **Mouse cursor disappears / input stops responding mid-game on a multi-monitor Wayland session:** the pointer hasn't vanished — it's wandered onto your other monitor while Halo (running under Xwayland, without native Wayland input) keeps keyboard focus. This is a well-known Xwayland pointer-confinement gap on GNOME/Wayland with more than one display, not Halo-specific. Check `halo.cursor_confinement` / `fix.gamescope_cap` — wrapping the game in `gamescope` gives it its own nested fullscreen surface, which generally keeps the pointer confined without needing `--force-grab-cursor` (see next item for why that flag is deliberately avoided).
- **Game hangs with no error, no video output activity, sometimes right after a "Compositor released us but we were not acquired" gamescope log line:** this was traced to `--force-grab-cursor` on a nested-Wayland-under-GNOME setup — it caused repeated failed attempts by gamescope to (re-)acquire its pointer-constraint grab from Mutter, which correlated 1:1 with hard hangs (once a never-appearing Xbox Live sign-in prompt, once a full deadlock with zero disk/GPU/log activity for 6+ minutes). `fix.gamescope_cap` no longer sets this flag; `halo.gamescope_force_grab_cursor` (WARN) flags it if still present in your launch options from an older run of the fix — re-apply `fix.gamescope_cap` to strip it.
- **After wrapping Halo in gamescope, it only shows up on one monitor / you can't get it onto your external (e.g. ultrawide) display:** expected in part — gamescope presents the game with exactly one virtual screen by design, so it can never span or offer a monitor picker. Which *physical* monitor that one screen lands on is decided entirely by the desktop compositor, not by gamescope or any launch option: gamescope's own `--prefer-output`/`-O` flag only works in its standalone DRM/embedded backend (e.g. a dedicated gamescope-session), not the nested Wayland mode used inside a normal GNOME session — there's no way for a nested client to request a specific output (confirmed by the gamescope maintainers: [ValveSoftware/gamescope#645](https://github.com/ValveSoftware/gamescope/issues/645)). Check `halo.gamescope_output_hint` for the connector wired to your recommended GPU, then either **(a)** Settings → Displays → select that monitor → enable "Primary Display" → Apply, then launch Halo, or **(b)** move your mouse cursor onto that monitor right before pressing Play — many compositors place new fullscreen windows on whichever monitor the pointer is on. Note that on this hybrid-GPU setup, performance (no choppiness/lockups) held up fine even while gamescope happened to land on the *other* GPU's monitor — gamescope's fixed internal resolution and single composited hand-off per frame is apparently cheap enough not to reintroduce the old iGPU-VRAM-exhaustion pattern, unlike raw un-gamescoped PRIME offload.
- **Xwayland reports the wrong resolution for a display (e.g. a real 5120x1440 ultrawide showing up as 1920x1080), or GNOME Settings → Displays and what an app sees disagree:** on GNOME, `xrandr`'s view (what most Linux tools use, including Xwayland-based games) is a compatibility layer and isn't guaranteed to track the real Wayland-side output config, especially after runtime monitor-layout changes. HaloFixer's own display detection now prefers `gdctl show` (GNOME/Mutter's own DisplayConfig CLI) as the source of truth whenever it's available — if you see a mismatch elsewhere, trust `gdctl show` (or Settings → Displays) over `xrandr`/`wlr-randr` output on a GNOME Wayland session.
- **`gdctl show` lists every monitor as `Primary: yes`, but Settings only has one Primary Display control:** that is usually *not* something you can "uncheck" on the laptop panel. GNOME Settings exposes a single Primary Display designation for the current layout. Separately, `~/.config/monitors.xml` stores *different* configurations for different plug states (laptop-only with eDP-1 primary, dual-monitor with the external as primary) — seeing primary on both connectors across those saved configs is normal. HaloFixer's `display.gnome_multi_primary` check cross-checks `gdctl` against monitors.xml: if the saved dual-monitor layout already has exactly one primary, the dual-`Primary: yes` in `gdctl` is treated as a Mutter reporting quirk (INFO) and is safe to ignore when games already open on the monitor you selected in Settings.
- **Stutter or hard lockups on a multi-monitor laptop, even after fixing VRAM/GPU-pinning/Proton-version issues:** check `gamesettings.fps_refresh_mismatch` / `fix.fps_cap`. Halo's in-game FPS cap is a flat number (e.g. `165`), not tied to a specific monitor — if it was set (or left over) while a *different* connected display was active, you can end up gaming on a 120Hz external monitor while the game keeps trying to pace/present frames at 165Hz. On an already present/swapchain-sensitive PRIME dual-GPU setup (see the Proton 10+ note above), that mismatch has been observed to contribute to stutter or outright lockups under sustained load (e.g. loading into multiplayer), not just wasted/dropped frames. Match the FPS cap to the refresh rate of the display you actually play on.
- **"Windowed Borderless" used to work but now silently does nothing (or the window looks wrong):** Halo caches its last window position/size in `SpecControlSettings.json`. If that cache is stale — left over from a monitor that's since been unplugged, a resolution that no longer exists, or one of the bad `monitors.xml` layouts covered above — re-selecting Borderless can place/size the window using the bogus cached coordinates instead of covering your real screen, which looks exactly like the option being broken. Check `gamesettings.window_geometry` / `fix.window_geometry` first. If resetting the cached geometry doesn't help, isolate the layer by logging into a **GNOME on Xorg** session (gear icon on the GDM login screen) and testing Borderless there — GNOME/Mutter's Xwayland fullscreen/decoration handling has had several real regressions across recent release cycles, so if it works fine under Xorg but not Wayland, that points at Mutter rather than Steam/Proton/the game.
- **Crashes or lockups while only changing resolution in the Halo menu:** under Proton/DXVK on a multi-monitor hybrid laptop, live resolution Apply can fail mid-resource recreate (`CreateReservedResource` / `HR=0x80004005`) or leave a non-mode Spec size (e.g. 2560×1371). Check `gamesettings.native_resolution` / `fix.native_resolution` (#31) — restore native once with the game closed, then use **resolution scale** for lighter frames instead of cycling presets live.

## Tests

```bash
pip install -e ".[dev]"
pytest
```
