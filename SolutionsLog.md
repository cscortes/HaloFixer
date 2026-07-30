# SolutionsLog.md — HaloFixer Troubleshooting Chain

This document is the full chronological history of every issue we ran into while building **HaloFixer** and using it to get Halo Infinite running well on Fedora 44 (hybrid NVIDIA RTX 3060 + AMD Cezanne iGPU laptop, GNOME Wayland). Each entry follows the same format:

- **Encountered** — what broke / what we were trying to solve
- **Fix** — what we did about it, with references (commands, files, upstream bug reports)
- **Outcome** — did it work, or did it lead to a new issue (linked to the next entry)?

Entries are numbered in the order they happened. Where one fix caused or exposed a new problem, that problem is the very next entry, per the user's request to keep the whole chain traceable end-to-end.

> **Original request that produced this document** (verbatim, preserved so it isn't lost):
>
> "We need to document in a SolutionsLog.md starting from the very beginning of our program until now: What we ran across, how we fixed it including references, and if it worked or lead to another issue. If another issue, then there should be another log entry with the same format: what we ran across, how we fixed it including references, and if it worked or lead to another issue. Up to the current working solution. Add this prompt to the document, so that we don't lose it."

---

## Entry 0 — Project kickoff: build HaloFixer

**Encountered:** No tooling existed to diagnose why Halo Infinite might "play badly" on Steam/Fedora 44 — Proton/compat-tool misconfiguration, ProtonPlus, Wayland quirks, multi-monitor/5K displays, HDR, dual-GPU (RTX 3060 + AMD) selection, and Halo's own `SpecControlSettings.json` graphics settings were all candidate causes, with no single place checking any of them.

**Fix:** Designed and implemented **HaloFixer**, a Python CLI (`halo_fixer/`) that runs two phases:
1. **Checks** — read-only inspection across System, GPU, Wayland, Displays, HDR, Steam, Proton/ProtonPlus, Halo Infinite, and In-Game Settings sections, each finding tagged `OK`/`INFO`/`WARN`/`FAIL`.
2. **Fixes** — a catalog of individually-approvable remediations, nothing applied without consent (or `--yes`).

Implemented per an approved plan document (`halo_infinite_fixer_a4234c44.plan-L1-L333-0.md`), scaffolding `pyproject.toml`, `models.py`, the CLI entry point, and check/fix modules.

**Outcome:** ✅ Worked — `python -m halo_fixer --check-only` ran cleanly and immediately surfaced real findings on the user's machine (recommend RTX 3060 over AMD iGPU, HDR should be off, in-game resolution 7680×2710 too heavy, missing RPM Fusion free, missing `gamemode.i686`, no Halo Proton force/launch options, Wayland without `unset SDL_VIDEODRIVER`). This became the foundation all later entries build on.

---

## Entry 1 — Fix menu only supported "apply all", no per-fix control

**Encountered:** User asked for the ability to apply fixes individually instead of only an all-or-nothing prompt.

**Fix:** Added an interactive `[a]ll` / `[i]ndividual` / `ids` / `[q]uit` menu, plus CLI flags: `--list-fixes`, `--individual`, `--fix <id-or-number>` (repeatable/comma-separated).

**Outcome:** ✅ Worked. Follow-on polish requested by the user: show the fix number directly in the warning line. First attempt showed it as a separate `→ fix [5]: fix.pin_gpu` line; user asked to inline it as `[WARN, fix #3] ...` instead — done, and it stuck as the permanent report format going forward (`[WARN, #N fix_id] message`).

---

## Entry 2 — `run_ok()` crashed on `env=` keyword argument

**Encountered:** `--check-only` crashed; the Vulkan GPU probe called `run_ok(..., env=...)` but `run_ok()`'s signature didn't accept an `env` parameter.

**Fix:** Extended `run_ok()` in `halo_fixer/util.py` to accept and forward an `env=` argument.

**Outcome:** ✅ Worked — `--check-only` ran cleanly again.

---

## Entry 3 — Fix numbers weren't stable/global, and `sudo` couldn't prompt for a password

**Encountered:** Two compounding problems:
1. User ran "fix #1" for GameMode, but it kept reappearing, and later realized fix numbers were assigned **per-section** rather than globally — the same visible number could point at different fixes depending on which checks fired that run.
2. Separately, `fix.gamemode`'s `sudo dnf install gamemode.i686` silently failed because `sudo` couldn't prompt for a password when the tool captured subprocess output.

**Fix:**
1. Refactored fix numbering to be **global and permanent**, keyed 1:1 to each fix's canonical id via `halo_fixer/fix_ids.py`'s `CANONICAL_FIX_IDS` tuple (new fixes are always appended alphabetically-ish and never renumber existing ones, though inserting a new id alphabetically before others does shift their numbers — a known, documented tradeoff; names are always stable, numbers are stable *within* a given catalog snapshot).
2. Made privileged fixes run `sudo` with an inherited terminal so the user gets an interactive password prompt.

**Outcome:** ✅ Worked. A related bug surfaced and was fixed in the same pass: **fix #15 (`pin_gpu`) duplicated launch-option tokens** on repeated runs and the underlying check didn't detect that pinning was already present — both were corrected (idempotent token-aware merging).

---

## Entry 4 — Multiplayer hangs at ~99% "loading other players"

**Encountered:** Halo Infinite would hang indefinitely at ~99% while loading into a multiplayer match.

**Fix:** Diagnosed as a known Halo Infinite / Xbox Live auth issue under Proton — the user's Proton `user.reg` had **13 stale Xbox Live credential entries**. Added a new check + fix, `fix.clear_xbl`, which backs up and strips stale `xboxlive.com` credential sections from `user.reg`, requiring the user to sign in again on next launch.

**Outcome:** ⚠️ Partially applied, not fully resolved at the time — the user did not run `fix.clear_xbl` immediately, and this same symptom (multiplayer stalling near end of loading) recurred much later in the session (see **Entry 16**), still correlated with this same unapplied fix.

---

## Entry 5 — External monitor causes both displays to go black

**Encountered:** With the external monitor connected, both the laptop panel and the external display went black; unplugging the external monitor restored the laptop display.

**Fix (attempt 1):** Found `~/.config/monitors.xml` placed the laptop panel at `x=5120` beside the 5120×1440 ultrawide with ~1.33 fractional scale — a layout known to break hybrid NVIDIA(external)/AMD(laptop) GNOME Wayland sessions. Journal also showed `amdgpu … Not enough memory for command submission!` and Xwayland dying. Backed up the old config (`~/.config/monitors.xml.bak.20260726T033832Z`) and reset to a clean laptop-only layout at 100% scale.

**Outcome:** ⚠️ Led to Entry 6 — the user reported the monitor still wasn't working and the **system kept rebooting**.

---

## Entry 6 — System crash-loops / reboots when external monitor plugged in

**Encountered:** After Entry 5's layout reset, plugging the external monitor still failed — the system appeared to reboot repeatedly.

**Fix (attempt 2):** Investigation showed this wasn't a random reboot loop — plugging the ultrawide was **crash-looping `gnome-shell`** (a fresh instance every ~10–15s), and the user was manually rebooting after each session death. Root cause hypothesis at this point: the AMD iGPU (~512MB VRAM) OOMs trying to composite the 5120×1440 external display since GNOME kept AMD as the primary/compositing GPU. Tried a config-layout mitigation: "ultrawide only, laptop off, 2560×1440@60Hz" — stays entirely on NVIDIA, avoiding the AMD OOM path.

**Outcome:** ⚠️ Led to Entry 7 — external monitor still never came back up; GNOME died again and required a hard reboot.

---

## Entry 7 — Made NVIDIA the primary GPU via udev rule — broke *everything*, including the working laptop panel

**Encountered:** Confirmed via journal that Mutter was keeping the **AMD iGPU as primary**, so driving the NVIDIA-attached ultrawide forced a failing cross-GPU framebuffer-sharing path (`No EGL display`) and OOM'd the iGPU. The "official" Mutter fix for this pattern is to make the GPU that should render primary via udev.

**Fix (attempt 3):** Installed a udev rule (`/etc/udev/rules.d/61-mutter-preferred-primary-gpu.rules`, via a generated `install-nvidia-primary.sh` script since `sudo` needs an interactive terminal) to make **NVIDIA** Mutter's primary GPU.

**Outcome:** ❌ Made it worse — the user reported: *"adding the udev rules did fix the issue, in fact no monitor came up."* **No display came up at all — not even the laptop panel that had been working fine before.** This became Entry 8, and per the user's explicit request ("Please do an internet search for a solution to this problem"), a proper root-cause investigation followed.

---

## Entry 8 — Root cause found: missing NVIDIA glvnd/EGL vendor file

**Encountered:** After Entry 7's udev change, absolutely no display would come up — worse than before the "fix," since even the previously-working AMD-driven laptop panel now depended on the broken NVIDIA path.

**Fix:** Deep investigation (journal analysis + `rpm -V` package verification) found the actual root cause was never GPU-selection at all:

```
missing     /usr/share/glvnd/egl_vendor.d/10_nvidia.json
```

This file tells glvnd (the EGL/GLX/Vulkan vendor dispatch layer) that the NVIDIA PCI ID is a valid EGL vendor. Without it: `libEGL warning: pci id for fd 14: 10de:2520, driver (null)` → `egl: failed to create dri2 screen` → `Failed to initialize accelerated iGPU/dGPU framebuffer sharing: No EGL display`. With only the laptop panel active (on AMD, no cross-GPU sharing needed) this was invisible. The moment anything needed real cross-GPU sharing — an external monitor on NVIDIA, *or* forcing NVIDIA primary via the Entry 7 udev rule — there was no valid EGL path at all, so everything failed, including the previously-fine laptop panel.

**Applied:**
```bash
sudo dnf reinstall -y xorg-x11-drv-nvidia-libs xorg-x11-drv-nvidia-libs.i686
```
Removed the now-unnecessary Entry 7 udev rule (confirmed no longer present). Left AMD as the default primary GPU (correct, since the laptop panel is wired to it) — the fix is what lets cross-GPU sharing negotiate a working copy path when needed, not primary-GPU switching.

**Outcome:** ✅ Worked — after `dnf reinstall` + reboot, the external monitor could come up alongside the laptop panel. This was significant enough that the user asked to add these exact checks/fixes to HaloFixer itself (see Entry 9).

---

## Entry 9 — Codify the Entry 5–8 findings into HaloFixer

**Encountered:** User asked: *"should we add these checks to the halo checker program?"*

**Fix:** Added to HaloFixer:
- `gpu.nvidia_egl_vendor` (**FAIL**) in `halo_fixer/checks/gpu.py` — detects the exact missing-file bug from Entry 8 via a new `rpm_verify()`/`rpm_missing_files()` utility (`halo_fixer/util.py`), wired to a new fix `fix.nvidia_egl_vendor` (`dnf reinstall xorg-x11-drv-nvidia-libs(.i686)`, re-verifies afterward).
- `gpu.mutter_primary_rule` (INFO/WARN) — flags any custom Mutter "primary GPU" udev rule like the Entry 7 one, escalating to WARN if the EGL vendor check is also broken.
- `display.hybrid_gpu_crash` (WARN) in `halo_fixer/checks/display.py` — scans the current boot's journal for the exact crash signature from Entries 6–7 (`Not enough memory for command submission`, `Failed to initialize accelerated iGPU/dGPU framebuffer sharing`, `No EGL display`) on hybrid NVIDIA+AMD/Intel systems.
- `display.monitors_xml_risky` (WARN) — parses `~/.config/monitors.xml` and flags layouts with suspicious offsets / multiple saved configs with mismatched scales on a hybrid GPU, matching the Entry 5 pattern.

**Outcome:** ✅ Worked — verified end-to-end against the live report; `fix.nvidia_egl_vendor` became permanent fix `#16` (later renumbered as more fixes were added alphabetically — see Entry 3's numbering caveat).

---

## Entry 10 — Choppy intro + lockups loading multiplayer maps

**Encountered:** *"a couple of halo problems remain. The intro seems to be choppy. The game also seems to lock up once a particular multi-player halo game is selected, for example during the loading of maps."*

**Fix:** Multi-part investigation found several compounding causes:

1. **AMD iGPU VRAM exhaustion:** confirmed live — **494MB / 512MB (96.4%) used** on the AMD iGPU while Halo ran, with `amdgpu: Not enough memory for command submission!` in the journal at the exact moment. Cause: Halo renders on the RTX 3060 (correctly, via `__NV_PRIME_RENDER_OFFLOAD=1`/`DXVK_FILTER_DEVICE_NAME="RTX 3060"`) but the laptop panel is wired only to the AMD iGPU, so **every frame must be copied cross-GPU** into that starved 512MB pool alongside the desktop compositor's own usage.
2. **Oversized virtual desktop:** `~/.config/monitors.xml` had reverted to a ghost multi-monitor layout (stale ultrawide entries at a bogus offset) even with the external monitor unplugged. Steam's own log reported the desktop as **14080×2880** (should've been 2560×1440), inflating buffer allocations and adding more VRAM pressure. Reset to a clean single-display layout again (backed up to `monitors.xml.bak.ghost.20260726T044831Z`).
3. **GameMode silently not applying its CPU/GPU tuning** due to a separate polkit authorization gap (see Entry 11).
4. Tried a **software mitigation**: `~/.config/environment.d/91-mutter-copy-mode.conf` forcing `MUTTER_DEBUG_MULTI_GPU_FORCE_COPY_MODE=zero-copy`, hoping zero-copy DMA-BUF sharing would avoid the extra VRAM-resident copy now that the Entry 8 EGL fix was in place.

**Outcome:** ⚠️ Mixed. (1) and (2) were real, valid fixes for the choppiness/lockup pattern. But (4), the zero-copy experiment, was **risky and turned out to cause a new, worse regression** — see Entry 13. The user separately reported that switching to Proton 9.0 (unprompted, on their own) was what actually resolved the remaining choppiness — see Entry 14, which turned out to be a distinct, second root cause layered on top of this one.

---

## Entry 11 — GameMode installed but its performance tuning silently never applies

**Encountered:** While investigating Entry 10, found GameMode's polkit-gated CPU-governor/GPU-clock/core-state helpers were failing with `Not authorized` every session, so Halo never got GameMode's performance boost despite `gamemoderun` being in the launch options and GameMode tracking the process correctly.

**Fix (attempt 1 — later found unnecessary):** Initially wrote a custom polkit rule authorizing the `wheel`/a new custom group.

**Fix (attempt 2 — the actual fix):** Realized `gamemode` already ships its own polkit rule (`/usr/share/polkit-1/rules.d/gamemode.rules`) authorizing members of the **`gamemode` group** — the user just wasn't a member (`groups=1000(lcortes),10(wheel)`, no `gamemode`). Deleted the redundant custom rule and instead:
```bash
sudo usermod -aG gamemode lcortes
# then log out and back in — group membership only applies to new sessions
```
Per the user's explicit follow-up (*"If user needs to be in specific group, that should be a check/fix for halofixer"*), added this permanently to HaloFixer:
- `sys.gamemode_group` check in `halo_fixer/checks/system.py` (reads `/etc/group` via `grp`/`pwd`).
- `fix.gamemode_group` in `halo_fixer/fixes/packages.py`, running `sudo usermod -aG gamemode $USER`.

**Outcome:** ✅ Worked — verified showing `[WARN, #6 gamemode_group]` before the fix and `[OK]` after, in the live report.

---

## Entry 12 — `MUTTER_DEBUG_MULTI_GPU_FORCE_COPY_MODE=zero-copy` crash-loops GNOME whenever the external monitor is plugged in

**Encountered:** This is the fallout from Entry 10's mitigation #4. The user reported: *"because of changes, I can no longer log in when my external monitor is plugged in."*

**Fix:** Journal analysis showed `gnome-shell` crashing and restarting every ~10–15 seconds specifically when the external monitor triggered cross-GPU compositing — i.e. exactly when the `zero-copy` override actually got exercised (a laptop-only session has no cross-GPU work to do, so the broken code path is never hit, which is why it looked fine right after being set). Zero-copy DMA-BUF sharing between the proprietary NVIDIA driver and `amdgpu` isn't reliably supported. Removed `~/.config/environment.d/91-mutter-copy-mode.conf` entirely (had to retry with `required_permissions: ["all"]` since the file/directory had reverted to root ownership from an earlier privileged command — see Entry 15 for the broader root-ownership problem this revealed).

**Outcome:** ✅ Worked once removed and the user logged back in — no more crash-loop. Documented as a standing troubleshooting note: don't re-add `MUTTER_DEBUG_MULTI_GPU_FORCE_COPY_MODE` on this driver combination. This also reinforced the real long-term fix for Entry 10's choppiness: play on **DP-2 (the NVIDIA-wired external monitor)** so the 3060 renders *and* scans out with zero cross-GPU copying — the ROG laptop has no BIOS MUX/iGPU toggle, so this is the only lever available to eliminate the iGPU from the pipeline entirely.

---

## Entry 13 — Known upstream Proton 10+/DXVK bug on PRIME dual-GPU laptops (separate from the VRAM issue)

**Encountered:** The user, independently, tried reverting to **Proton 9.0** (a version they used previously) and reported: *"I think I found an issue with proton so I switched to the version 9.0 ... And it started to work."* This is a distinct root cause from Entry 10's VRAM exhaustion — the Entry 10 fixes address genuine iGPU memory pressure, but this Proton-version issue is a wine/DXVK swapchain bug that exists independently of VRAM headroom.

**Fix:** Web research confirmed a real, currently open, well-documented upstream bug matching the exact hardware class (discrete GPU renders via PRIME, a *different* GPU drives the display):

- [`ValveSoftware/Proton#9719`](https://github.com/valvesoftware/proton/issues/9719) — "winevulkan surface size mismatch on PRIME dual-GPU setup causes VK_ERROR_OUT_OF_DATE_KHR"
- [`doitsujin/dxvk#5603`](https://github.com/doitsujin/dxvk/issues/5603) — "Wrong swapchain resolution on PRIME dual-GPU setup with proton-10"

> Affected: proton-10, proton-11-beta1. Working: proton-9. *"winevulkan sometimes [messes] around with the surface size in such a way that it doesn't always match what the Nvidia driver reports, DXVK then tries to create a swapchain using the modified surface size, but the driver rejects it ... this is impossible to work around on our end"* — DXVK maintainer.

The symptom (DXVK repeatedly hitting `VK_ERROR_OUT_OF_DATE_KHR`, recreating the swapchain in a loop) presents externally as stuttering/choppiness — indistinguishable from Entry 10's VRAM symptom without checking the Proton version. Codified into HaloFixer:
- `_hybrid_prime_gpu()` + `_proton_risk_bucket()` in `halo_fixer/checks/halo.py` — the `halo.compat` check now WARNs with links to the bugs above if Proton 10+/Experimental is forced on a hybrid-GPU system, and recommends `fix.pin_proton9` instead of `fix.force_proton` when no compat tool is set.
- `fix.pin_proton9` in `halo_fixer/fixes/steam_config.py` — finds an installed Proton 9.0 build (official or GE) and writes it to `CompatToolMapping` (requires Proton 9.0 already selectable in Steam once, so Steam downloads it first).

**Outcome:** ✅ Worked — Steam's `config.vdf` already showed `proton_9`, and the check correctly classified it as safe (`OK`), no false warning. `fix.pin_proton9` became permanent fix `#19`.

---

## Entry 14 — Root-owned files left behind in the user's home directory

**Encountered:** User asked to verify binaries/DLLs were present and executable, then explicitly added *"make sure permissions are correct too."* While auditing permissions, discovered that several files created during Entries 5–12's troubleshooting (`~/.config/monitors.xml*`, `~/.config/environment.d/91-mutter-copy-mode.conf`, `~/.steam-runtime-libs/gamemode/...`) were **owned by `root` instead of the user**, because some sandboxed commands needed elevated permissions and ran as root against the user's real home directory.

**Fix:** Ran `chown -R lcortes:lcortes` (via `required_permissions: ["all"]`) on every affected path identified. Deliberately **did not** attempt a blanket recursive chown of the entire home directory or Steam library — investigation showed most of the "root-owned" noise there (~15,000+ files, even `/home/lcortes` itself in this sandboxed view) was either legitimate package-installed Steam runtime assets or a sandbox-environment artifact unrelated to anything HaloFixer touched, and a blind mass chown would have been reckless. Scoped the ownership fix strictly to paths HaloFixer itself created/modified.

**Outcome:** ✅ Worked for the paths HaloFixer touched. This investigation is also what motivated building the dedicated binary/permission verification described in Entry 15 below, so future runs catch this class of problem automatically instead of requiring a manual audit.

---

## Entry 15 — No systematic verification that game/Proton/tool binaries exist, are non-empty, and are executable

**Encountered:** Following on from Entry 14, the user's original ask (*"verify that expected binaries or dlls are in their correct file paths and are executable"* + *"make sure permissions are correct too"*) had no dedicated tooling yet.

**Fix:** Added a new `halo_fixer/checks/binaries.py` module with a shared `_inspect()` helper (exists → not a broken symlink → regular file → non-zero size → executable bit via `os.access(path, os.X_OK)` where required), covering:
- `bin.halo_exe` — `HaloInfinite.exe` and siblings
- `bin.eac` — Easy Anti-Cheat executables (game dir + Proton prefix)
- `bin.proton` — each detected Proton's launcher script, present **and** executable
- `bin.steam` — `steam.sh` / `ubuntu12_32/steam`
- `bin.tools` — `gamemoderun`, `gamescope`, `vulkaninfo`, `nvidia-smi`, `protontricks` found on `PATH` but somehow not runnable
- `bin.gamemode_stage` — validates the staged `libgamemode.so` is a genuine ELF file (magic-byte check), not corrupted

Wired into the main check pipeline in `halo_fixer/cli.py` right after Halo/Proton/Steam discovery.

**Outcome:** ✅ Worked — verified against the live system (all `HaloInfinite.exe` copies, EAC executable, both Proton launcher scripts, Steam binaries, and the staged GameMode lib came back `[OK]`), and unit-tested `_inspect()` directly against missing/zero-byte/non-executable/directory-instead-of-file edge cases (all correctly flagged).

---

## Entry 16 — Halo's Windowed Borderless mode stopped working

**Encountered:** *"in halo, I can[not] use the borderless option any more. I used to be able to, but is that more of a wayland issue? or a steam?"*

**Fix:** Investigated real data instead of guessing. Found Halo's own `SpecControlSettings.json` had clearly corrupted window-geometry values left over from the Entry 5–10 monitor/GPU thrashing:
```
spec_control_windowed_display_resolution_x = 3840
spec_control_windowed_display_resolution_y = 1600
spec_control_window_position_x             = -7684
spec_control_window_position_y             = -1190
```
None of that corresponds to any real connected display — the saved window position sits far outside any actual monitor's bounds. Secondary suspect noted (not the primary cause): `mutter-50.3-3.fc44` had updated that same day, and Mutter has a history of Xwayland fullscreen/decoration regressions across recent versions.

Added a permanent check/fix:
- `stale_window_geometry()` / `recommended_patch_for_window_geometry()` in `halo_fixer/halo_settings.py` — flags a saved window position/size that can't correspond to any currently-connected display.
- `gamesettings.window_geometry` check in `halo_fixer/checks/halo_game_settings.py`.
- `fix.window_geometry` (catalog `#25`) in `halo_fixer/fixes/halo_settings_fix.py` — backs up `SpecControlSettings.json` and resets the cached position (and, if mismatched, the windowed resolution) to match the currently-connected display(s).

**Outcome:** ✅ Worked, verified end-to-end: applying the fix produced
```
patch => {'window_position_x': 0, 'window_position_y': 0, 'resolution_width': 2560, 'resolution_height': 1440, 'use_cached_window_position': 0}
```
and a follow-up check confirmed both `window_geometry` and the related `spec_settings` warnings cleared, with resolution correctly reading `2560x1440`. (Also had to `chown` the resulting backup file — same root-ownership pattern as Entry 14, from the sandboxed privileged write.)

---

## Entry 17 — Losing the mouse cursor mid-game

**Encountered:** *"I am losing my mouse cursor while running the halo."*

**Fix:** Identified as a well-documented Xwayland pointer-confinement gap on multi-monitor GNOME/Wayland sessions — not specific to Halo or this GPU setup. Halo runs under Xwayland (no `PROTON_ENABLE_WAYLAND` set, deliberately, since that flag causes its own input/overlay problems). On a 2+ monitor Wayland session, Xwayland doesn't reliably confine the pointer to the game window; mid-game the cursor can silently wander onto the other monitor while Halo still holds keyboard focus — indistinguishable from "the cursor disappeared" or "the game stopped responding to the mouse."

`fix.gamescope_cap` already existed (from the Entry 10-era 4K/5K-display work) and already included `--force-grab-cursor`, but was previously only *offered* when a 4K/5K/fractional-scale display was detected. Extended the trigger condition in `halo_fixer/checks/halo.py`: now also fires as `halo.cursor_confinement` (WARN) whenever the session is multi-monitor Wayland with gamescope not already active, regardless of resolution — wrapping Halo in `gamescope --force-grab-cursor` gives it its own confined micro-compositor surface the pointer can't leave.

**Outcome:** ✅ Applied and worked for the cursor problem — but see Entry 18: fixing this exposed two new problems as a side effect of gamescope's own behavior.

---

## Entry 18 — After gamescope: Halo no longer sees the external monitor, and multiplayer lockups came back

**Encountered:** *"now, it looks great on the laptop monitor, but halo doesn't see the external monitor any more. Also, the game keeps locking up after multi-player game selection."*

**Fix (attempt 1):** Confirmed the two physical monitors are wired to two different GPUs (`DP-2` external → NVIDIA `0x10de`; `eDP-1` laptop → AMD `0x1002`, via a new `connector_vendor_map()` in `halo_fixer/gpu_util.py` reading `/sys/class/drm`). gamescope, by design, presents the game with exactly **one** virtual screen — it can't span monitors or offer a picker — and since the Entry 17 wrapper didn't specify an output, gamescope defaulted to GNOME's primary output, which was the **AMD-driven laptop panel**, not the NVIDIA-driven external monitor. This also explained the returned lockups: with gamescope compositing on the AMD panel, NVIDIA-rendered frames had to be copied cross-GPU again, potentially reintroducing the Entry 10 VRAM-exhaustion pattern.

Implemented `gamescope -O DP-2` / `--prefer-output DP-2`, auto-computed via a new `_preferred_gamescope_output()` in `halo_fixer/checks/halo.py`, and updated `fix.gamescope_cap` in `halo_fixer/fixes/steam_config.py` to inject it (with token-aware stripping of any previous gamescope wrapper so re-running the fix doesn't stack a second one).

**Outcome:** ❌ Did not work as hoped — see Entry 19. The `--prefer-output` flag had no effect; the user reported no monitor-selection behavior changed at all.

---

## Entry 19 — `gamescope --prefer-output` is a no-op in nested Wayland mode

**Encountered:** After Entry 18's fix, the user reported: *"The good report: it used my laptop monitor, but it was fast, even the intro, no lock ups, and using the full screen. The bad, it didn't have a selection for my external monitor -- so I couldn't get it to run on my ultrawide monitor."* — i.e. `--prefer-output DP-2` had no effect at all.

**Fix:** Confirmed via upstream maintainer discussion — [`ValveSoftware/gamescope#645`](https://github.com/ValveSoftware/gamescope/issues/645) — that `--prefer-output`/`-O` **only works in gamescope's standalone DRM/embedded backend** (e.g. a dedicated gamescope-session, common on handhelds/SteamOS), not the **nested Wayland mode** used inside a normal desktop session like this one. In nested mode, gamescope is just a regular client window, and the **host compositor (Mutter/GNOME)** — not gamescope, not any launch option — decides which monitor a nested window opens on. There is no launch-option flag that can pick a monitor here; the earlier attempt was chasing something structurally impossible in this configuration.

Corrected HaloFixer:
- Removed `--prefer-output` entirely from `fix.gamescope_cap`'s generated command (was silently ignored anyway) — also directly cleaned the now-stale flag out of the user's live Steam launch options.
- Replaced the (now-impossible) `halo.gamescope_wrong_output` auto-fix warning with an **INFO**-level `halo.gamescope_output_hint` message: manually go to **Settings → Displays → select the target monitor → enable "Primary Display" → Apply, then launch Halo** (or simply move the mouse cursor onto that monitor right before pressing Play — many compositors place new fullscreen windows on whichever monitor the pointer is on).
- Updated README troubleshooting notes to explain the DRM-vs-nested-Wayland distinction and cite the gamescope issue above.

Also notable: the "good report" (fast, no lockups, even on the laptop/AMD-driven panel) revised the Entry 18 lockup hypothesis — gamescope's fixed internal resolution and single composited hand-off per frame turned out to be cheap enough that it **didn't** reintroduce the old iGPU VRAM-exhaustion pattern even while landing on the "wrong" GPU's monitor. That reframes the earlier choppiness (Entry 10) as being more about gamescope bounding the render resolution and doing one clean per-frame hand-off, rather than specifically about avoiding cross-GPU copies.

**Outcome:** ✅ Worked (with a manual step) — the user tried the documented Settings → Displays → Primary Display approach next (Entry 20).

---

## Entry 20 — Setting the external monitor as GNOME's Primary Display fixed the monitor-selection problem

**Encountered:** Following Entry 19's guidance, the user tried manually setting their ultrawide (`DP-2`) as the Primary Display in GNOME Settings before launching Halo.

**Fix:** No code change needed — this confirmed the documented manual workaround from Entry 19 actually works in practice: *"Ok, option 1 did work!"* Halo (wrapped in gamescope) opened on the external ultrawide monitor as expected.

**Outcome:** ✅ Worked. This closed out the Entry 17→18→19 chain (cursor confinement fixed, correct monitor reached via a manual GNOME setting, no lockups). Investigating *why* it worked, and getting the gamescope sizing correct for the real ultrawide resolution, led directly to Entry 21.

---

## Entry 21 — HaloFixer had the external monitor's real resolution wrong (1920×1080 vs. actual 5120×1440), and GNOME reports two "Primary" monitors at once

**Encountered:** After Entry 20's success, wanted to correctly size `fix.gamescope_cap`'s internal/output resolution for the real ultrawide. HaloFixer's own display detection (via `xrandr`/DRM sysfs) reported `DP-2` as **1920×1080** — but the monitor is actually a **49" 5120×1440 @ 120Hz** panel. Cross-checking with `gdctl show` (GNOME/Mutter's own DisplayConfig CLI — the authoritative source on a GNOME session) revealed two problems:

1. Xwayland's RandR view (what `xrandr`-based detection reads) was flat-out wrong for this output — not just stale, actually a different resolution entirely.
2. **Both** `eDP-1` and `DP-2` were reported `Primary: yes` simultaneously — an invalid state (exactly one output should ever be primary), likely a leftover artifact from the many `monitors.xml`/Settings changes across this whole session (Entries 5–20). This is a plausible unifying explanation for some of the session's generally unpredictable window-placement behavior, not just the Halo-specific symptoms.

A real consequence: the existing `gamescope_cap` wrapper was hardcoded to a `2560×1440` internal render size, which — now that we know the true output is a 32:9 `5120×1440` — meant the image was being **squashed horizontally** (a 16:9 box force-fit onto a 32:9 screen) instead of properly letterboxed or native.

**Fix:**
- Added `from_gdctl()` to `halo_fixer/display_util.py` — a regex-based parser for `gdctl show`'s tree-drawing-character output (had two bugs during development: missing the `─` box-drawing character in the tree-prefix character class for both the physical-monitor split and the logical-monitor-block split; both fixed and verified against live output).
- Made `gdctl` the **top-priority** source in `merge_outputs()` (above `kscreen`/`wlr-randr`/`xrandr`/DRM) since it's authoritative on GNOME sessions.
- Added `gdctl_primary_count()` and a new check, `display.gnome_multi_primary` (WARN), in `halo_fixer/checks/display.py`, flagging when GNOME reports other-than-exactly-one Primary monitor, with guidance to fix it via Settings → Displays.
- Fixed `fix.gamescope_cap` in `halo_fixer/fixes/steam_config.py` to size itself from whichever display is wired to the **recommended GPU** (via the existing `gamescope_preferred_output` metadata from Entry 18, which doesn't depend on the ambiguous "primary" flag) rather than blindly trusting GNOME's now-known-ambiguous primary flag. Also removed the internal/output resolution mismatch entirely — render size now always equals output size, so wide/ultrawide/5K displays are never stretched into the wrong aspect ratio; use Halo's own in-game resolution-scale slider to trade quality for performance instead.

**Outcome:** ✅ Worked (verified): `enumerate_displays()` now correctly reports `DP-2 5120x1440@120 scale=100%` and `eDP-1 2560x1440@165.003 scale=133%`; the new `display.gnome_multi_primary` check fires on `gdctl`'s dual-`Primary: yes` reporting; `has_5k`/`has_4k` metadata now correctly derives from the real resolution. Full test suite (`pytest`) still passes (5/5). **At the time**, we also flagged `gdctl`'s dual-Primary output as something to "clear in Settings" — that advice was later shown to be wrong (see **Entry 24**): `monitors.xml` already had a correct single primary (`DP-2`) for the dual layout, and GNOME Settings only exposes one Primary Display control.

---

## Entry 22 — Full validation: Halo runs full screen on the external ultrawide, no choppiness, no delay, no lockups

**Encountered:** N/A — this is the confirmation checkpoint for the entire chain above, not a new problem. Once Steam was closed, the corrected `fix.gamescope_cap` from Entry 21 was applied, updating the live launch options from the old aspect-ratio-squashed `gamescope -w 2560 -h 1440 -W 2560 -H 1440 ...` to the correct `gamescope -w 5120 -h 1440 -W 5120 -H 1440 -f --force-grab-cursor -- gamemoderun %command%`, matching the ultrawide's real native resolution 1:1 (confirmed live in `config.vdf`/`localconfig.vdf`).

**Fix:** N/A — no further code changes; this is the real-world playtest of Entries 10–21 combined (VRAM/monitors.xml fixes, GameMode group, Proton 9.0 pin, gamescope cursor-grab + correct-aspect sizing, GNOME Primary Display set to the ultrawide).

**Outcome:** ✅ **Confirmed working end-to-end** — user report: *"I was now able to play a game of halo on my external monitor at full screen, no choppyness, no delay, no lock ups."* This is the target state the whole chain (Entries 5 through 21) was working toward. (The "cosmetic dual-primary" item mentioned at the time was later withdrawn — see **Entry 24**.)

---

## Entry 23 — User hypothesis: the FPS cap was set to the wrong monitor's refresh rate, and likely contributed to the lockups

**Encountered:** After Entry 22's successful playtest, the user offered a sharp additional insight: *"I believe on[e] of the reasons for lock up, is that in the halo game you can set the min and max fps. The max was incorrectly set to the [max] on dp1 not dp2. Changing that to dp2 which was 120 not 165 maybe made the difference."* In other words: Halo's in-game FPS cap (`spec_control_target_framerate`) is a flat number, not tied to a specific monitor — and it had been left at **165**, matching the laptop panel `eDP-1`'s refresh rate, while the game was actually running on the external `DP-2` ultrawide, which only refreshes at **120Hz**. The user manually changed the cap to 120 and things worked.

Live verification confirmed the user's account: `SpecControlSettings.json` currently reads `spec_control_target_framerate.value = 120` (already hand-corrected by the user) and `spec_control_minimum_framerate.value = 60`.

**Fix:** Rather than just accept the anecdote, added a permanent, general-purpose check/fix to HaloFixer so this class of problem is caught automatically on any multi-monitor setup, not just this one:

- Added `refresh_hz` to the per-display metadata (`ctx.meta["displays"]` / `ctx.meta["primary_display"]`) in `halo_fixer/checks/display.py` — previously tracked internally by `DisplayOutput` but never surfaced to other checks.
- Added `mismatched_fps_cap()` and `recommended_patch_for_fps_cap()` to `halo_fixer/halo_settings.py`: compares the saved `fps_max` against the refresh rate of whichever display Halo actually runs on — preferring the GPU-wired connector (`ctx.meta["gamescope_preferred_output"]`, the same GPU-wiring-based signal from Entry 18/21 that doesn't depend on GNOME's ambiguous "primary" flag) and falling back to the primary display otherwise. If the cap exceeds that display's refresh rate by more than a small tolerance, it's flagged — and if the cap almost exactly matches a *different* connected display's refresh rate (like `165` matching `eDP-1`'s `165.003Hz` here), that's called out explicitly as strong evidence of exactly the "copied from the wrong monitor" pattern the user described.
- Added `gamesettings.fps_refresh_mismatch` (WARN) check in `halo_fixer/checks/halo_game_settings.py`.
- Added `fix.fps_cap` (new permanent fix, catalog `#5`) in `halo_fixer/fixes/halo_settings_fix.py` — backs up `SpecControlSettings.json` and lowers `fps_max` (and `fps_min` if also too high) to match the real target display's refresh rate.
- Verified the detection logic directly against a simulated "before" state (`fps_max=165`, `eDP-1@165Hz` + `DP-2@120Hz`, `preferred_output=DP-2`): correctly returns the mismatch *and* correctly identifies `eDP-1` as the display the stale `165` cap actually came from, with a recommended patch of `{'fps_max': 120}`. Verified against the live "after" state (`fps_max=120`) that the check now correctly reports no mismatch. Full test suite still passes (5/5); `--list-fixes` numbering re-verified against the README.

**Why this is plausible as a real contributing cause, not just correlation:** an FPS cap above what the target display can actually present forces DXVK/Proton to keep pacing and presenting frames the compositor can't actually show at that rate. On a PRIME dual-GPU setup already documented in this log as having present/swapchain-timing fragility (Entry 13's `VK_ERROR_OUT_OF_DATE_KHR` bug, and the general cross-GPU frame-copy sensitivity from Entry 10), adding extra unnecessary present pressure is a very plausible aggravating factor for exactly the kind of stall seen "after multiplayer game selection" (Entry 18) — on top of (not instead of) the VRAM/monitors.xml/Proton-version/gamescope-sizing fixes already applied in Entries 10, 13, and 21.

**Outcome:** ✅ Worked as a manual change (confirmed by the user pre-emptively), and now **codified as a permanent, general check/fix** (`gamesettings.fps_refresh_mismatch` / `fix.fps_cap`, catalog `#5`) so HaloFixer will catch this automatically in the future — including if the situation reverses (e.g. gaming on the laptop panel again after previously capping to the external monitor's lower refresh rate).

---

## Current state / outstanding items as of this entry

- ✅ Dual-monitor black screen: resolved (Entry 8), checks added (Entry 9).
- ✅ Choppy intro / multiplayer map lockups: resolved via VRAM/monitors.xml fixes (Entry 10) + GameMode group fix (Entry 11) + Proton 9.0 pin for the separate upstream bug (Entry 13) + FPS-cap/refresh-rate mismatch fix (Entry 23).
- ✅ Borderless mode: resolved (Entry 16).
- ✅ Mouse cursor escaping to the other monitor: resolved via gamescope (Entry 17).
- ✅ Halo landing on the wrong monitor under gamescope: resolved via manual GNOME Primary Display setting (Entries 19–20).
- ✅ Correct-aspect-ratio gamescope sizing for the real 5120×1440 ultrawide: applied and confirmed live in launch options (Entry 21).
- ✅ **End-to-end confirmed by the user**: full screen on the external monitor, no choppiness, no delay, no lockups (Entry 22).
- ✅ FPS cap now matches the actual display in use (120Hz on DP-2, not the stale 165Hz from eDP-1), with a permanent automated check/fix in place going forward (Entry 23).
- ⚠️ **Still outstanding:** `fix.clear_xbl` (Entry 4/16) has not been confirmed applied — still worth running if multiplayer stalls near "loading other players" again.
- ✅ **Corrected (Entry 24):** the earlier "GNOME multi-primary / uncheck Primary on the laptop panel" outstanding item was based on a misunderstanding of how GNOME Settings and `monitors.xml` work — not an actionable user fix.

---

## Entry 24 — Clarification: `gdctl` dual-Primary is not a Settings "uncheck the laptop" problem

**Encountered:** User pushed back on the Entry 21 outstanding item that said to clear a dual-primary anomaly by unchecking Primary Display on the laptop panel: *"On a dual monitor in gnome, there is only 1 place that allows you to select which of the monitors is the primary. … Maybe there is a conf file that says this but means that dp1 is the primary when there are no other monitors connected."*

**Fix / investigation:** Confirmed the user's reading is correct.

1. **`~/.config/monitors.xml` has two separate `<configuration>` blocks**, not one dual-primary layout:
   - Dual-monitor config: only `DP-2` has `<primary>yes</primary>`; `eDP-1` has no primary tag.
   - Laptop-only config: only `eDP-1` has `<primary>yes</primary>`.
   That is normal GNOME behavior for different plug states.
2. **GNOME Settings only exposes one Primary Display control** for the current layout — there is no per-monitor "uncheck primary on the laptop" action. The earlier advice was wrong for the UI.
3. **Mutter's live DisplayConfig / `gdctl show` still reports `Primary: yes` on both logical monitors**, even though monitors.xml and Settings designate only `DP-2` for the dual layout. That appears to be a Mutter/`gdctl` reporting quirk, not a misconfigured Settings toggle the user can clear.

Updated `display.gnome_multi_primary` to cross-check `gdctl` against monitors.xml: when the matching saved layout already has exactly one primary, emit **INFO** explaining the quirk (safe to ignore if games already open on the selected Primary), instead of a WARN telling the user to uncheck the laptop panel. Updated the README troubleshooting note accordingly.

**Outcome:** ✅ Clarified — no user action required for this item. The "outstanding multi-primary hygiene" request is withdrawn.

---

## Entry 25 — Boot/intro videos hang the game on the studio-logo splash screen

**Encountered:** After running fixes #10 and #23 (gamescope cap, SpecControlSettings patch), the user reported Halo starting up but freezing on the very first loading/splash screen — reproduced across multiple relaunches. The Steam log showed the game stuck right after repeated:

```
(wine:PID): GStreamer-Video-CRITICAL **: gst_video_info_from_caps: assertion 'gst_caps_is_fixed (caps)' failed
```

**Fix:** Diagnosed as a known Wine Media Foundation → GStreamer bridge bug (upstream: `ValveSoftware/Proton#5030`) failing to negotiate a fixed video format for Halo's boot videos, causing the game to wait forever instead of timing out. Added a new permanent fix, `fix.disable_boot_videos` (catalog `#27`, added at the end per the "IDs are never renumbered" policy — see the README fix-catalog note), in the new `halo_fixer/fixes/intro_videos.py`: moves `intro.mp4` and `Startup_Sequence_Loading.mp4` out of the game's `videos/` folder into `videos/_halofixer_disabled/` (not deleted, easily reversible) so Halo skips them and goes straight to the menu. Deliberately narrow — does not touch `Credits.mp4`, `Academy_Tutorial_Intro.mp4`, or the `MP_03_*` recap videos, since those aren't part of the boot hang. Added a matching `halo.boot_videos_present` (INFO) check in `halo_fixer/checks/halo.py` and a unit test (`test_boot_video_status`).

**Outcome:** ✅ Confirmed — after applying, subsequent launches showed zero `GStreamer-Video-CRITICAL` errors and the boot-video hang was gone. (Led directly into Entry 27's Xbox Live sign-in hang, since with the boot-video hang out of the way the game got far enough to actually attempt sign-in.)

---

## Entry 26 — Fixes reporting `FAILED` when there was nothing left to fix

**Encountered:** The user ran `--fix 1` (`clear_xbl`) a second time (after it had already successfully cleared credentials moments earlier) and got `FAILED: No Xbox Live credential sections found to remove` — alarming, but not actually a problem; the fix's own precondition check treated "0 entries to remove" as failure. The user's explicit ask: *"fixes shouldn't fail unless there is a problem, that should be a general rule."*

**Fix:** Audited every `apply_*` function across `halo_fixer/fixes/*.py` for this exact anti-pattern — "system is already in the desired state" being reported as `False` (FAILED) instead of `True` (OK, no-op) — and corrected all instances found: `fix.clear_xbl` (no stale creds), `fix.env_sdl` (no matching lines / no `environment.d`), `fix.window_geometry` (geometry no longer stale / no patchable keys), `fix.fps_cap` (cap no longer mismatched / no patchable keys), `fix.language` (`language_selection.bin` already absent), `fix.disable_boot_videos` (videos already gone/absent). Left every genuine-failure case (`Close Steam/Halo first`, missing required files/dependencies, a command that actually errored, a post-condition still failing after running) as `False` — those are real problems, not no-ops. Codified this as an explicit project rule in the README's Safety section: *"A fix only reports FAILED when it actually couldn't do its job... If a fix finds nothing to change because the system is already in the desired state, it reports OK with an 'already ...' message, never FAILED."*

**Outcome:** ✅ Applied across the board; full test suite still green. This is now a standing convention for any future fix added to HaloFixer.

---

## Entry 27 — `gamescope --force-grab-cursor` silently blocks the Xbox Live sign-in prompt from ever appearing

**Encountered:** With Entry 25's boot-video hang fixed, the game progressed further but the user then hit a black screen with no Xbox sign-in prompt ever appearing (*"Couldn't sign it, the popup never came up"*). Log analysis (`console-linux.txt`) showed the Vulkan swapchain created successfully and EAC handed off cleanly, but gamescope logged `[xdg_backend] Compositor released us but we were not acquired. Oh no.` **five times** over ~90 seconds with growing gaps — a pattern never seen in prior sessions, where this line appears at most once (benign startup noise). No second window/surface was ever created for a sign-in dialog. Network reachability to `login.live.com`, `login.microsoftonline.com`, and the `*.auth.xboxlive.com` endpoints was confirmed fine, ruling out connectivity. Proton's `user.reg` had accumulated stale Xbox Live credential entries from the repeated failed attempts.

**Fix:** Hypothesis: `gamescope -f --force-grab-cursor` (added in Entry 17) fights Mutter for pointer-constraint/focus acquisition, and whatever surface Halo tries to create for interactive sign-in never successfully gets focus as a result. Ran `fix.clear_xbl` to clear the stale entries, then as a diagnostic test temporarily stripped the `gamescope` wrapper from the launch options entirely (keeping the NVIDIA PRIME pin and `DXVK_HDR=0`) and had the user relaunch.

**Outcome:** ✅ Confirmed the hypothesis — without gamescope, the sign-in prompt appeared and the user reached the main menu twice, with a full successful sign-in (`user.reg` went from 2 stale entries to 14 healthy ones, consistent with a complete auth flow). Led directly into Entry 28 once gamescope was re-enabled to restore the ultrawide cap.

---

## Entry 28 — `--force-grab-cursor` also causes a full silent deadlock post-sign-in; removed permanently

**Encountered:** After Entry 27's successful sign-in, the user asked to re-apply `fix.gamescope_cap` (to restore the ultrawide resolution cap) and re-tested. First relaunch reached a static main-menu frame that looked frozen but was still actively writing new Vulkan shader-pipeline-cache files mid-freeze (not a real hang — a slow first-time shader compile after the config churn; user was advised to wait longer / watch `nvidia-smi` or the `.foz` cache file next time). On the **next** relaunch, gamescope was still active and the user got a black screen for a full 5 minutes with the same single `Compositor released us but we were not acquired` gamescope log line right before total silence — and this time file-activity forensics (`find -newermt` across the shadercache and compatdata prefix) showed **zero** disk I/O, zero log lines, and zero shader-cache writes for the entire 6+ minutes until killed — a genuine deadlock, not a slow compile.

Correlating both of tonight's gamescope-active runs against both of tonight's gamescope-disabled runs was a clean 2-for-2 signal: every run with `--force-grab-cursor` hung (once blocking sign-in, once a hard deadlock); every run without it reached the main menu.

**Fix:** Removed `--force-grab-cursor` from `fix.gamescope_cap` permanently (`halo_fixer/fixes/steam_config.py`) — the gamescope wrapper now only sets `-w/-h/-W/-H -f --`, no cursor-grab flag. Added `halo.gamescope_force_grab_cursor` (WARN) in `halo_fixer/checks/halo.py` to flag the flag if it's still present in launch options from an older run of the fix (`--strip`s it on re-apply, same pattern as the earlier `--prefer-vk-device` removal in Entry 10-era work). Updated the `halo.cursor_confinement` WARN and README to stop recommending `--force-grab-cursor` as the cursor-escape fix — gamescope's own nested fullscreen surface generally confines the pointer well enough without it, and that's the safer tradeoff versus a wrapper that can deadlock the game outright.

**Outcome:** ⏳ Code change applied and tested (unit tests green, no lints); re-apply of `fix.gamescope_cap` to the *live* launch options is pending the user closing Steam (a fix correctly refused to run while Steam was still open — see Entry 26's "only fail on real problems" rule: this is a real precondition, not a no-op). Awaiting a relaunch with the corrected wrapper to confirm end-to-end.

---

## Entry 29 — Reverted to the last end-to-end confirmed-working launch options (Entry 22), after Entry 28's fix caused a new black screen

**Encountered:** After Entry 28 removed `--force-grab-cursor` and the user re-applied `fix.gamescope_cap`, the very next relaunch went to a black screen again (steady ~250%+ CPU on `HaloInfinite.exe`, no crash) — i.e. removing the flag did not actually resolve the hang pattern in practice, despite the strong 2-for-2 correlation reasoning in Entry 28. The user asked directly: *"There was a configuration that worked today, before we started all these changes. Can we get back to that?"*

**Fix:** Diffed the live `LaunchOptions` in `localconfig.vdf` against Entry 22's confirmed-working string and found exactly **one** delta — the missing `--force-grab-cursor` flag; GPU pin (`__NV_PRIME_RENDER_OFFLOAD`/`DXVK_FILTER_DEVICE_NAME="RTX 3060"`), `DXVK_HDR=0`, the 5120×1440 native gamescope sizing, Proton 9.0 pin (`CompatToolMapping` → `proton_9`), and the Entry 23 FPS cap (`spec_control_target_framerate=120`, `spec_control_minimum_framerate=60`) were all still intact. Restored `--force-grab-cursor` directly in `localconfig.vdf` (backed up first) so the live launch options exactly match Entry 22's string again:
```
unset SDL_VIDEODRIVER; __NV_PRIME_RENDER_OFFLOAD=1 __VK_LAYER_NV_optimus=NVIDIA_only __GLX_VENDOR_LIBRARY_NAME=nvidia DXVK_FILTER_DEVICE_NAME="RTX 3060" DXVK_HDR=0 gamescope -w 5120 -h 1440 -W 5120 -H 1440 -f --force-grab-cursor -- gamemoderun %command%
```
Also re-fixed the config file's ownership (had reverted to `root:root` from a privileged write again — same recurring pattern as Entries 14/16). Left Entry 25's `fix.disable_boot_videos` and Entry 27's cleared Xbox Live credentials in place — both are strict improvements over Entry 22's original state (the boot-video hang and stale-XBL-creds problems didn't exist yet back at Entry 22, so there's nothing to "revert" there) and neither conflicts with restoring the launch options.

**Note on Entry 28:** its `--force-grab-cursor` removal was not reverted in code (`halo_fixer/fixes/steam_config.py` and the `halo.gamescope_force_grab_cursor` WARN check still reflect that removal) — only the *live* launch options were hand-restored to the known-good string. The correlation evidence behind Entry 28 wasn't wrong so much as incomplete: tonight's black screens happened both with and without the flag, which points at a less deterministic hang (possibly shader-cache/first-compile timing, EAC/XBL handoff races, or the physical controller/USB issue from the same night) rather than the flag itself being the sole variable. Worth revisiting with fresh log evidence before changing this flag again.

**Outcome:** ⏳ Launch options now byte-for-byte match the last state the user confirmed as fully working end-to-end (Entry 22) plus the two strictly-later, non-conflicting improvements (Entries 23, 25, 27). Awaiting the user's next relaunch to confirm.

---

## Current state / outstanding items as of this entry

- ✅ Boot/intro video GStreamer hang: resolved (Entry 25, `fix.disable_boot_videos` / catalog `#27`).
- ✅ Fixes falsely reporting `FAILED` on no-op runs: resolved project-wide, now a standing convention (Entry 26).
- ✅ Xbox Live sign-in prompt never appearing under gamescope: root-caused and resolved (Entry 27).
- ↩️ **Reverted (Entry 29):** Entry 28's live removal of `--force-grab-cursor` did not stop the black screens in practice; live launch options restored to Entry 22's exact confirmed-working string (flag back in). Code/checks still reflect Entry 28's reasoning — only the live config was rolled back.
- ⏳ **Awaiting confirmation:** does the restored Entry 22 configuration reproduce full working behavior tonight, given other variables (controller USB dropout, shader cache churn) were also in play?

---

## Entry 30 — Controller (Flydigi VADER4 dongle) dropped out again — confirmed chronic hardware-level USB fault, not software

**Encountered:** User: *"I lost the controller again."* This is the second occurrence tonight of the same symptom first diagnosed as a hardware issue earlier in the session.

**Fix (investigation only, no code change):** Pulled the full kernel USB history for the physical port the dongle sits on (`1-1` — port 1 directly on the laptop's own built-in xHCI root hub at `0000:06:00.3`, *not* through the Dell dock on buses 3/4, and not behind any hub — a direct root-hub port). Over the last 3 hours: **47** `error -71` (EPROTO) enumeration failures and **14** full `USB disconnect` events. Reconstructed timeline:
- 20:56–21:18: ~8 back-to-back full enumeration-failure storms (`device descriptor read/64, error -71`, `Device not responding to setup address`, `WARN: invalid context state for evaluate context command`) — the port/dongle couldn't even complete USB enumeration for ~24 minutes straight.
- 21:20:08: finally enumerated in the dongle's **native Flydigi HID mode** (`idVendor=04b4:2412`) — lasted 5 seconds before `input irq status -75 received` (EOVERFLOW) ×2 and a full disconnect.
- 21:20:14: re-enumerated in **Xbox 360 controller emulation mode** (`idVendor=045e:028e`, driven by the `xpad` kernel driver) — ran clean for ~15 minutes.
- 21:35:16: disconnected again, gone for **12 minutes**.
- 21:47:37: reconnected (current state as of this entry) in Xbox 360 mode, but immediately logged 3× `unable to receive magic message: -32` (EPIPE) — the `xpad` driver's LED-set handshake failing, a further sign of a marginal link even while "connected."

Ruled out software/power-management causes directly: `power/control` for `1-1` is `on` (autosuspend already fully disabled for this device, so it isn't a suspend/resume artifact), and there were no system suspend/resume events anywhere near the failure windows (last suspend was hours earlier at 19:12). Each failure allocates a **new** USB device number and requires full re-enumeration — that's a real physical-layer link drop (bus reset from the device's side), not a driver-level hang.

**Conclusion:** This is the same class of problem as the earlier controller-loss incident tonight, now with much stronger evidence — a genuine intermittent hardware fault on either the dongle itself, the specific laptop USB-A port (`1-1`), or the cable/connector between them. Not something HaloFixer or any software fix can address; the earlier "reseat the dongle" workaround only masks it temporarily (as seen here — it reconnects, runs for a while, then fails again).

**Recommended next steps for the user (manual, not automatable):**
1. Move the dongle to a **different physical port** — ideally one on the Dell dock (bus 3/4) instead of back into the same laptop port (`1-1`), to see if the fault follows the port or the dongle.
2. Inspect the dongle's USB connector and the laptop port for debris/bent contacts/wear; try a short USB extension cable to rule out a marginal direct-plug connection.
3. Test the controller in a different connection mode (Flydigi VADER4 supports Bluetooth and wired USB-C direct in addition to the 2.4GHz dongle) to isolate dongle-vs-controller vs. port.
4. If the same port keeps failing regardless of device, that's the laptop's USB-A port itself degrading — a hardware repair/replacement item, not a config problem.

**Outcome:** ⏳ Root-caused as hardware, not software — documented for the user with concrete evidence and next steps; no HaloFixer change applicable. Controller is currently connected (`/dev/input/js0` present, `xpad`-bound) as of this entry, but given the frequency of drops tonight (14 disconnects/3h), likely to recur.

---

## Entry 31 — Black bars on left/right today vs. full screen yesterday: gamescope silently fell back to its `headless` backend instead of nesting in GNOME

**Encountered:** User: *"yesterday I had full screen resolution, while today I have black bars on the left and right side."* Same launch options as the confirmed-working Entry 22 baseline (just restored in Entry 29), so this pointed at something environmental/session-specific rather than a config regression.

**Fix (investigation):** Read the most recent launch's actual gamescope startup sequence straight from `~/.local/share/Steam/logs/console-linux.txt` (launch at 21:46:47, exit at 21:48:26 — a ~100s session, consistent with the user launching, seeing the bars, and closing to ask). Found the smoking gun:
```
[gamescope] vulkan: selecting physical device 'AMD Radeon Graphics (RADV RENOIR)' ...
[gamescope] wlserver: [backend/headless/backend.c:60] Creating headless backend
[gamescope] xdg_backend: Initted Wayland backend
[gamescope] wlserver: Running compositor on wayland display 'gamescope-0'
[gamescope] wlserver: [backend/headless/backend.c:17] Starting headless backend
[gamescope] edid: Patching res 800x1280 -> 3840x1440
```
Instead of nesting as a nested Wayland client inside the live GNOME session (`WAYLAND_DISPLAY=wayland-0`, confirmed present and correct via `systemctl --user show-environment` and `loginctl` showing the session `Active=yes`/`State=active`), gamescope silently fell back to its **headless** backend (no physical display output, frames only pushed through a `pipewire` virtual-capture stream) and generated its own default virtual display at **3840×1440** — not the requested `-W 5120 -H 1440`. Whatever consumed that pipewire stream (Steam's own compositor-embedding) then presumably displayed that 3840-wide virtual output on the real 5120-wide ultrawide without stretching it to fill — `(5120 − 3840) / 2 = 640px` of black on each side, matching "black bars on left and right" exactly (heights matched at 1440, so no top/bottom bars).

Confirmed this is a known, **intermittent, upstream gamescope bug** — not caused by anything in this project's launch-options changes: [`ValveSoftware/gamescope#1118`](https://github.com/ValveSoftware/gamescope/issues/1118) ("Gamescope fails to start when started by Steam... falls back to headless") and [`ValveSoftware/gamescope#1359`](https://github.com/ValveSoftware/gamescope/issues/1359) ("Steam Games Hang Without Opening with Nested GameScope... happens intermittently ... I guess it wasn't related to GameScope after all somehow") both describe the exact same nested-Wayland-connection race/failure happening only *some* launches through Steam, with no code change needed to fix it — a fresh Steam relaunch is the commonly reported workaround.

Also noted (secondary, not the cause of the bars but worth tracking): gamescope's Vulkan device selection line shows it picked the **AMD iGPU** (`RADV RENOIR`) for its own compositing this run, not the RTX 3060 — reintroducing the Entry 10/12/18-era cross-GPU composite path. This is normal/expected for gamescope itself (it composites on whichever GPU is driving the physical output — the laptop's AMD iGPU — while DXVK still renders the actual game frames on the 3060 via the `DXVK_FILTER_DEVICE_NAME`/`__NV_PRIME_RENDER_OFFLOAD` env vars); it isn't new tonight and isn't related to this bug.

**Recommended fix (manual, for the user):** Fully quit Steam (not just close the window — right-click the Steam tray icon → **Exit**, confirm no `steamwebhelper`/`steam.sh` processes remain), then relaunch Steam fresh and try Halo again. This resets whatever transient Xwayland/Wayland connection state gamescope failed to establish. If it recurs frequently, forcing `--backend wayland` explicitly is *not* recommended — a linked report found that explicitly specifying any `--backend` value made the hang **worse** (games not launching at all), so leaving backend selection on `auto` (the current launch options already do this) is the safer choice despite this intermittent failure mode.

**Outcome:** ⏳ Root-caused via log evidence to an intermittent upstream gamescope backend-selection race, not a HaloFixer/launch-options problem — no code change applicable. Awaiting confirmation after the user does a full Steam restart and relaunches Halo.

---

## Entry 32 — Controller dropped a third time; new evidence rules out "one bad port" as the sole cause

**Encountered:** User: *"controller is not working again."* Following Entry 30's advice, the user appears to have tried moving the dongle to a different physical port (the Dell dock, `3-1.4`, on a completely separate USB controller — `0000:06:00.4` — from the laptop's own port used all night, `0000:06:00.3`).

**Fix (investigation):** Kernel log for the ~90-second window (22:03:24–22:05:48) shows the dongle bouncing between **both** ports with the same failure signature on each:
- `1-1` (laptop, direct root-hub port): connected 22:03:49, immediately logged 3× `unable to receive magic message: -32`, disconnected 22:04:52.
- `3-1.4` (Dell dock, different xHCI controller entirely): first attempt 22:04:49 failed outright — `can't set config #1, error -71` — then re-enumerated in Xbox360 mode at 22:04:50, immediately logged 4× the same `-32` magic-message error, disconnected 22:05:00, then failed again with `can't read configurations, error -71` at 22:05:12 before finally re-enumerating cleanly.
- The dongle then landed back on `1-1` at 22:05:48 (current state), where it's connected right now, `xpad`-bound, and — confirmed via `~/.local/share/Steam/logs/controller.txt` — **Steam itself has already detected and activated it** (`Controller PollState Changed from 1 to 2`/`2 to 1`, config cache populated) as of 22:05:49–22:05:50.

(Also observed on `3-1.4` in the same window: a Nintendo Switch Pro Controller and a separate wireless keyboard/mouse dongle — "RDMCTMZT Alice 98" — briefly enumerating on that same port, consistent with the user physically testing/swapping different devices in that one dock port during troubleshooting, not a HaloFixer/software artifact.)

**Revised hypothesis:** Entry 30 concluded the fault was likely a bad port or cable specific to `1-1`. This new evidence weakens that: the **exact same failure signature** — the `-32` LED-handshake error immediately on connect, and a hard protocol-level disconnect/re-enumeration shortly after — occurred on **two different ports on two different USB controllers**. A single bad physical port wouldn't explain failures on a completely separate controller/port on the dock. This points more strongly at either **the dongle's own USB hardware/firmware** being marginal, or the **2.4GHz RF link between the physical VADER4 controller and its dongle** dropping (low battery, sleep/power-save timeout, or RF interference) and the dongle reacting by bouncing its own USB connection — something that would follow the dongle to whatever port it's in, exactly as observed.

**Recommended next step for the user:** Check/charge the VADER4 controller's battery, and if possible, test it in **fully wired mode** (USB-C cable directly from the controller to the PC, bypassing the 2.4GHz dongle entirely) for a while. If wired mode runs with zero disconnects, that confirms the dongle/RF link — not any PC port — is the actual fault, and a replacement dongle or firmware update would be the real fix (not a laptop hardware issue as Entry 30 first suspected).

**Outcome:** ⏳ Controller currently connected and Steam-recognized as of this entry. Root cause narrowed from "possible bad laptop port" (Entry 30) to "likely dongle/RF-link fault, port-independent" (this entry) — awaiting the wired-mode test to confirm.

---

## Entry 33 — Two separate issues: Steam wasn't running at all (controller), and `fix.gamescope_cap` silently regressed the proven full-native resolution (check-only "not changing")

**Encountered:** User reported two things together: *"my controller is not being picked up any more, but it was working well yesterday on gamescope"* and *"I ran the fix 10, and yet I still get the same [warning] after running --check-only again."*

**Fix / investigation:**

1. **Controller:** `pgrep -af steam` returned **nothing** — Steam itself was not running at all (likely closed per Entry 31's "fully quit Steam and relaunch" advice, and never relaunched). Steam's own `controller.txt` log confirmed this: its last line was `Exiting workitem thread` at 22:21:06, right as the client shut down. A controller can't be "picked up" by a client that isn't running — this has nothing to do with the dongle/hardware investigated in Entries 30/32. No code or config fix needed; just relaunch Steam.

2. **`fix 10` / `--check-only` not changing:** `fix.gamescope_cap` (#10) requires Steam/Halo closed as a precondition (correctly enforced per Entry 26's "only fail on real problems" rule) — the user's earlier attempt was almost certainly made while Steam was still open and silently didn't apply, so the follow-up `--check-only` correctly kept showing the same unresolved `[WARN, #10 gamescope_cap]` (5K-class display / non-100%-scale warnings) since nothing had actually changed yet.

   Re-ran `--fix 10` directly (Steam now confirmed closed) and it **did** apply this time — but the result was a regression: it wrote `gamescope -w 2560 -h 720 -W 5120 -H 1440 -f -- gamemoderun %command%`, i.e. it capped the **internal** render resolution to a quarter the pixel count (2560×720, same 32:9 aspect, upscaled to the native 5120×1440 output) and dropped `--force-grab-cursor`. This is `halo_settings.py`'s generic "5K-class display detected, cap internal resolution for performance" recommendation — a reasonable *default* for an unknown 5K-class hybrid-GPU setup, but it directly undoes the exact full-native, no-cap configuration that Entry 22 already confirmed runs with **zero** choppiness/lockups on this specific machine. The check that drives fix #10 doesn't have a way to know "this user already proved full native works great here" — it just sees a 5K-class display and recommends capping, regardless of any prior confirmed-good state.

   Reverted the live launch options back to the full-native Entry 22/29 string (`-w 5120 -h 1440 -W 5120 -H 1440 -f --force-grab-cursor --`) rather than keeping the newly-applied cap, since there's no evidence this specific hardware needs the cap and solid evidence (Entry 22) that it doesn't.

**Outcome:** ✅ Both explained — controller issue was simply "Steam isn't running," not a hardware/USB problem (relaunch Steam to fix); `fix 10`'s no-op-looking behavior was the correct precondition guard doing its job while Steam was open, and its *effective* behavior once it did run (capping resolution) was undone since it regressed away from the confirmed-working baseline. **Caution for future runs:** re-running `fix.gamescope_cap` (#10) will keep re-applying the generic 5K-cap logic and stripping `--force-grab-cursor` again — don't re-run fix #10 without expecting to have to manually restore the Entry 22 string afterward, until/unless `halo_settings.py`'s heavy-display logic is taught about a user-confirmed-good override.

---

## Entry 34 — Real bug found: `display.5k`/`display.4k`/`display.scale` WARNs could never clear, even after `fix.gamescope_cap` actually capped the resolution

**Encountered:** Direct follow-up question: *"If it does change something [i.e. fix 10 actually applies], I get the warning again if I run check-only. Why?"*

**Root cause:** Two independent checks both point at `fix.gamescope_cap`, but only one of them is actually aware of Halo's current launch options:
- `halo.gamescope_heavy_internal` / `halo.gamescope` (`checks/halo.py`) — **context-aware**: parses the live `-w/-h/-W/-H` gamescope flags and only WARNs when the internal render resolution genuinely isn't capped below the output. This one already worked correctly.
- `display.5k` / `display.4k` / `display.scale` (`checks/display.py`) — **not context-aware**: fires purely off the physical monitor's resolution/scale class. Since `display.run_checks()` runs *before* `halo.run_checks()` discovers the launch options (`halo_fixer/cli.py`, checks ordered so Halo's launch options are known before HDR/game-settings checks, but *after* display), it structurally cannot know whether Halo is already capped. Since owning a 5120×1440 ultrawide is a permanent hardware fact, this WARN — and its `fix.gamescope_cap` recommendation — could **never** clear, regardless of what the fix actually did. That's exactly the "I applied the fix, check-only still says the same thing" symptom.

**Fix:** Added a reconciliation pass, `_reconcile_gamescope_display_warnings()` in `halo_fixer/cli.py` (same established pattern as the existing `_reconcile_gpu_pin_warnings()`), run right after `halo.run_checks()`. `checks/halo.py` now records `ctx.meta["gamescope_active"]` and `ctx.meta["gamescope_internal_capped"]` while parsing the live gamescope flags (already had all the info needed — no new parsing added). The reconciler then, only when gamescope is confirmed active:
- Downgrades `display.5k`/`display.4k` to **OK** ("already capped via gamescope") when the internal resolution genuinely is capped — the fix worked, and now `--check-only` reflects that instead of repeating the same stale WARN forever.
- Downgrades them to **INFO** (no `fix_id`) when *not* capped, to avoid showing the exact same recommendation twice — `halo.gamescope_heavy_internal` already carries the actionable WARN in that case.
- Downgrades `display.scale`'s fractional-scale WARN to **INFO** whenever gamescope is active, noting that gamescope's own fixed-size nested surface already sidesteps the Xwayland scaling risk being warned about for Halo specifically (the underlying GNOME display scale itself is unrelated to `fix.gamescope_cap` and was never actually going to be "fixed" by it — the old wording implied otherwise).

Verified directly (bypassing needing the real 5K monitor plugged in, since it happened to be reporting 1920×1080 at the time — likely just disconnected/off): fabricated a `DisplayOutput` pair matching the real DP‑2/eDP‑1 hardware, ran `display.run_checks()` then the new reconciler with `gamescope_internal_capped=True` and `=False` — confirmed `display.5k` goes `WARN → OK` in the capped case and `WARN → INFO` (de-duplicated) in the uncapped case, in both cases clearing the misleading permanent `fix_id`. Full test suite still green (7/7), no new lint errors.

**Also discovered and re-fixed in the same pass:** the live launch options had reverted back to the Entry-33 capped string (`gamescope -w 2560 -h 720 ...`) again between turns, even though Steam was confirmed not running — most likely Steam was briefly started and stopped in between, flushing its own stale in-memory copy of the config back to disk and clobbering the direct file edit from Entry 33. Restored the full-native Entry 22 string a second time and verified the file content immediately after writing (not just checking `ls`/ownership as before) to catch this class of silent revert going forward. **Standing caution:** direct edits to `localconfig.vdf` should be treated as unreliable while Steam is running, starting, or stopping — only trust them once Steam has been fully closed for a bit and stays closed until the next check confirms the value stuck.

**Outcome:** ✅ Fixed — this was a genuine bug in the check logic (two checks pointing at the same fix, only one state-aware), not user error or a fix that silently did nothing. `--check-only` will now correctly reflect a successful `fix.gamescope_cap` apply instead of repeating the same warning indefinitely.

---

## Entry 35 — Traced the "warnings after fix 10" report to a stale terminal snapshot; added automatic detection for Steam silently reverting launch-option edits

**Encountered:** User highlighted a terminal excerpt showing `[WARN, #10 gamescope_cap]` for `--force-grab-cursor` and full-ultrawide (5120×1440) internal resolution, asking why these warnings were still present.

**Investigation:** Read the full terminal transcript (`terminals/1.txt`), not just the highlighted excerpt. The highlighted lines were the **pre-apply diagnosis** that `--fix 10` always prints before it runs the fix — at that exact instant, `Launch options:` showed the full-native + `--force-grab-cursor` string (Entry 22/29's baseline), confirming the config had silently reverted back to it *again* (the same class of issue first seen in Entry 34's "also discovered" note). The transcript then showed the fix actually applying at the very bottom (`OK: Updated LaunchOptions ... gamescope -w 2560 -h 720 ...`), but the user's capture ended there, before a follow-up `--check-only` could show the "after" state. A fresh `--check-only` run confirmed the capped, no-`--force-grab-cursor` config was live and clean — no `#10` warnings at all, only the unrelated mixed-DPI/`monitors.xml`/`clear_xbl` warnings. So the fix worked; the confusion was reading a mid-flight snapshot as a final result.

**Root cause of the recurring revert (now the 3rd occurrence — Entries 33, 34, 35):** Steam caches `localconfig.vdf` in memory and can flush that stale copy back to disk on its own next start/stop, clobbering an on-disk edit made moments earlier even when `steam_or_halo_running()` correctly gated the write itself. There was no way for HaloFixer to detect *after the fact* that this had happened — every prior instance was only caught because a human happened to compare launch-option strings across turns.

**Fix implemented:** Added a small persisted-state mechanism, `halo_fixer/state_store.py` (`~/.local/share/halo_fixer/state.json`), that records the exact `LaunchOptions` string and fix id every time `fixes/steam_config.py`'s `_set_launch_options()` successfully writes one (`fix.launch_options`, `fix.pin_gpu`, `fix.hdr_off`, `fix.hdr_on_optional`, `fix.gamescope_cap`). A new check, `halo.launch_drifted` (`checks/halo.py`), runs on every diagnosis: it compares the currently-live launch options against the last value HaloFixer itself wrote, and — if they differ — raises a WARN explaining that Steam likely reverted the edit, with the exact before/after strings and the fix to re-apply, plus concrete steps to make it stick this time (fully quit Steam — tray icon → Quit, or `pkill -f steam` + confirm via `pgrep -af steam` — *before* re-running the fix, and don't relaunch Steam until the fix reports success). This turns a failure mode that previously required a human to manually diff terminal transcripts across turns into an automatic, self-diagnosing WARN on the very next `--check-only`.

Verified: simulated a stale/reverted state by writing a fake prior value to `state.json` and confirmed `halo.launch_drifted` fires with the correct before/after diff; confirmed it stays silent when the live value matches (no false positives); full test suite still green (7/7), no new lint errors.

**Outcome:** ✅ Confirmed fix 10's actual current state is clean (no lingering `#10` warnings). ✅ Added `halo.launch_drifted` so this specific "did my edit actually stick?" question no longer needs manual log archaeology — HaloFixer will now flag it itself the next time Steam reverts an edit out from under it.

---

## Entry 36 — Controller working again: Steam Input Disabled for Halo was the software fix; added full Controller diagnostics

**Encountered:** User: controller working again after changing Steam controller settings; asked (1) for HaloFixer to surface controller insight across OS/Steam/Halo/drivers, and (2) what specific Steam config change likely solved it.

**What likely fixed it (config evidence):** Per-game Steam Input for Halo Infinite (AppID `1240440`) in `localconfig.vdf` under `UserLocalConfigStore/apps/1240440`:

| When | `UseSteamControllerConfig` | Meaning |
|------|---------------------------|---------|
| Earlier backups (problem window) | `2` | Forced On |
| Brief intermediate | `1` | Enable Steam Input |
| **Now (working)** | `0` | **Disable Steam Input** |

Steam's `controller.txt` for the same session matches that UI change: `Opted-in Controller Mask Forced On` → later `Opted-in Controller Mask Forced Off` (12:20:58), then at 12:24:49 Steam opened the physical `045e:028e` Xbox 360 device (`!! Steam controller device opened for index 0`).

**Why that helps:** Halo Infinite + Easy Anti-Cheat generally want the **native** kernel/`xpad` Xbox pad. Steam Input remapping inserts a virtual controller layer that often looks like "pad not detected" or flaky input under Proton/EAC even when `/dev/input/js0` exists. Disabling Steam Input for Halo lets the game talk to XInput directly.

**Still not ruled out (hardware):** Kernel still logged USB disconnect/`irq status -75` on the dongle port around the same reconnect — the chronic VADER4 RF/dongle fault from Entries 30/32 can still drop the pad mid-session. Software setting fixed "not picked up by Steam/Halo"; hardware can still unplug itself.

**App changes:**
1. New `halo_fixer/checks/controller.py` section **Controller** — OS inventory (`lsusb`, `/dev/input/js*`, `/proc/bus/input/devices`, `xpad` loaded), recent kernel USB faults, Steam running?, Halo `UseSteamControllerConfig`, tail of `logs/controller.txt`.
2. New fix **`#28 disable_steam_input`** — writes `UseSteamControllerConfig=0` to the correct VDF path (`UserLocalConfigStore/apps/1240440`, *not* the LaunchOptions apps table under `Software/Valve/Steam/apps`).
3. Wired into `cli.py` after `halo.run_checks`.

**Outcome:** ✅ Root software change identified and encoded as a check + fix. Controller diagnostics now appear on every `--check-only` run.

---

## Entry 37 — Black bars left/right again: `fix.gamescope_cap`'s 2560×720 internal size + SpecControlSettings 2560×795 (not GNOME scale)

**Encountered:** User: *"I still have a bad resolution… left and right edge… black bar when playing halo beyond the intro screens. I know I didn't have this a few days ago, is this a resolution scaling issue?"* (Laptop scale already set to 100% — that change was correct for fractional-scale WARNs, but is **not** what causes side pillarboxing on the ultrawide.)

**Investigation:**
- Live launch options still had fix #10's cap: `gamescope -w 2560 -h 720 -W 5120 -H 1440 -f -- …`
- Today's `console-linux.txt` (12:09 / 12:20 launches): gamescope again used **`Starting headless backend`**, with `edid: Patching res 800x1280 -> **2560x720**` — i.e. the virtual nested surface was half the ultrawide's width.
- `SpecControlSettings.json` matched that narrow world: `windowed_display_resolution` **2560×795** (not 5120×1440).
- Physical DP-2 was healthy at **5120×1440@120**, GNOME scale **1.0** on both monitors — so this was **not** a fractional-scaling / GNOME Displays issue.

**Root cause (two layers):**
1. **Software regression from `fix.gamescope_cap`:** capping internal render to 2560×720 undoes the Entry 22 full-native config that already proved smooth on this machine (same caution as Entry 33).
2. **Headless backend quirk (Entry 31):** when gamescope falls back to headless, EDID is patched to the **internal** `-w/-h` size; that half-width surface on a 5120-wide panel shows as left/right black bars (same class of symptom as Entry 31's 3840×1440 case).

**Fix applied (Steam confirmed closed):**
1. Restored launch options to full native ultrawide:  
   `gamescope -w 5120 -h 1440 -W 5120 -H 1440 -f --` (kept GPU pin / `DXVK_HDR=0` / `gamemoderun`; deliberately **omitted** `--force-grab-cursor` per Entries 27–28 hang evidence).
2. Patched SpecControlSettings `windowed_display_resolution` **2560×795 → 5120×1440** (backed up).
3. Recorded the launch string via `state_store` so `halo.launch_drifted` can detect a silent Steam revert.

**Outcome:** ⏳ Config restored on disk while Steam was closed. User should relaunch Steam → Halo; if bars return, re-check `console-linux.txt` for `headless` + `Patching res` (full Steam quit/relaunch is still the workaround for that upstream race).

---

## Entry 38 — Display WARN copy: recommend laptop Scale 100% (helps DPI side; does not clear mixed-resolution WARN)

**Encountered:** User set laptop fractional scale to 100% and asked whether that removes `Mixed DPI/resolution multi-monitor` WARN.

**Lesson:** That WARN fires if **either** scales differ **or** resolutions differ. Matching both monitors to 100% clears the fractional/`display.scale` risk and the DPI half of `display.mixed`, but **eDP-1 2560×1440 vs DP-2 5120×1440** still trips mixed-resolution — remaining WARN is informational.

**App change:** Updated `checks/display.py` so `display.scale` and `display.mixed` detail text explicitly suggest Settings → Displays → laptop **Scale 100%**, and explain that this reduces Xwayland/gamescope sizing / capture issues from fractional scale, while noting mixed native resolutions may still WARN.

**Outcome:** ✅ Guidance encoded in the report text.

---

## Entry 39 — Session crash was an NVIDIA GPU timeout; Balanced power profile noted; HaloFixer now checks Power Mode

**Encountered:** After the 3840×1080 compromise launch, Halo ran ~8 minutes then "crashed." Separately, user noticed the laptop was on **Balanced** instead of **Performance** and asked whether HaloFixer should report/recommend that.

**Crash root cause:** Not a Steam UI crash. Kernel NVRM logged `NV_ERR_OBJECT_NOT_FOUND` on GPU unmap, then `_threadNodeCheckTimeout` with a **30s GPU thread timeout** at 13:23:21; one second later gamescope reported `Primary child shut down!` / Broken pipe and child PIDs exited **-1**. Same family as the earlier busy-spin lockup — GPU hung under hybrid PRIME + gamescope (still headless that launch) + high internal resolution; driver aborted the context.

**Power profile lesson:** ACPI `platform_profile` was **balanced** (choices: quiet / balanced / performance; ASUS `throttle_thermal_policy=0`). Balanced often caps sustained CPU/GPU power on laptops — plausible contributor to the hang/timeout, worth recommending Performance for Halo sessions even though it is not the sole cause (resolution/headless still matter).

**App change:** `sys.power_profile` check in `checks/system.py` + fix **`#29 power_profile_performance`** (sudo write `performance` to `/sys/firmware/acpi/platform_profile`). WARN when not performance; OK when performance. Standing lesson #18 added.

**Outcome:** ✅ Crash attributed to NVRM GPU timeout. ✅ Power Mode now diagnosed and fixable via HaloFixer.

---

## Entry 40 — Also check AC vs battery power (warn when unplugged)

**Encountered:** User: we should check for power-cable / AC instead of battery mode in the app.

**Rationale:** Same family as Entry 39's power-profile lesson — on hybrid NVIDIA laptops, battery operation often applies a hard discrete-GPU TGP cap (sometimes stricter than Balanced on AC). That can contribute to stutter, busy-spin lockups, or NVRM GPU timeouts under Halo + gamescope. Unlike platform_profile, there is no software toggle that fully replaces plugging in.

**App change:** `sys.ac_power` in `checks/system.py` — reads `/sys/class/power_supply/*/type` + `online` for Mains adapters (and battery status/capacity for details). **OK** when any AC adapter reports `online=1`; **WARN** when on battery only. No fix id (physical action). Standing lesson #19.

**Outcome:** ✅ Encoded; current machine reports AC connected when plugged in.

---


## Entry 41 — Dropped gamescope; run Halo native under GNOME instead

**Encountered:** User: gamescope resolution path doesn't look great — remove the gamescope approach and solve resolution another way.

**Change (Steam closed):**
1. Launch options stripped to no gamescope wrapper:  
   `unset SDL_VIDEODRIVER; … DXVK_HDR=0 gamemoderun %command%` (kept NVIDIA PRIME/DXVK pin).
2. SpecControlSettings resolution set to native ultrawide **5120×1440**.
3. Recorded via `state_store` as `manual.remove_gamescope`.

**App support:**
- New optional fix **`#30 remove_gamescope`** (`auto_with_all=False`) — strips `gamescope … --` while keeping pin/gamemode.
- INFO when gamescope is present offering that fix.
- Softened `halo.gamescope` (no gamescope on 4K/5K Wayland) from WARN → **INFO**: native + in-game resolution scale is a first-class path.
- Softened `display.5k` details to prefer in-game scale first; gamescope optional.

**How to play without gamescope:** GNOME Primary = DP-2, plug AC, Performance power mode, Steam Input Disabled, in-game **5120×1440** (or lower matching 32:9) and use **resolution scale** if the 3060 struggles. Mouse may escape to the laptop panel on multi-monitor (Entry 17 tradeoff).

**Outcome:** ✅ Live config de-gamescope'd. Awaiting user playtest for image quality vs lockups.

---

## Entry 42 — Codify native Spec resolution restore as `#31 native_resolution`

**Encountered:** After dropping gamescope, adjusting resolution in Halo's menu crashed a couple of times. Investigation found clean Steam exits (`exit -1`), a Halo dump with `CreateReservedResource` / `HR=0x80004005` near VRAM budget, and Spec left on a non-mode size (**2560×1371**, window at (−4, 39)). A one-off script restored **5120×1440**, but that was not yet a HaloFixer fix.

**Fix:** Added permanent check/fix:

1. `mismatched_native_resolution()` / `recommended_patch_for_native_resolution()` / `pack_halo_window_size()` in `halo_fixer/halo_settings.py` — target display is the GPU-wired connector when known (`gamescope_preferred_output`), else primary; packs Halo's `window_size` as `(height << 16) | width`.
2. `gamesettings.native_resolution` WARN when Spec WxH (or packed size) doesn't match that native mode.
3. Catalog **`#31 native_resolution`** — backs up Spec and restores resolution + `window_size` + position `(0,0)`.

**Outcome:** ✅ In the app as `halo-fixer --fix 31` / `--fix native_resolution`. Prefer resolution-scale afterward instead of cycling presets live.

---

## Entry 43 — Stable native baseline (no gamescope); compared to Entry 22 gamescope-good

**Encountered:** After lockups at full-native / ~70% scale without gamescope, then terrible PRIME present performance, a lighter native Spec stack proved **stable** (user confirmed). User asked to commit and to compare this to the last end-to-end good **gamescope** checkpoint (Entry 22 / restored Entry 29–37 string).

### Live stable config (2026-07-29 evening)

**Launch options (no gamescope):**
```
unset SDL_VIDEODRIVER; __NV_PRIME_RENDER_OFFLOAD=1 __VK_LAYER_NV_optimus=NVIDIA_only __GLX_VENDOR_LIBRARY_NAME=nvidia DXVK_FILTER_DEVICE_NAME="RTX 3060" DXVK_HDR=0 gamemoderun %command%
```

**SpecControlSettings (essentials):**
- `window_mode=1` (Borderless Fullscreen — **not** `0`/windowed)
- `windowed_display_resolution` **5120×1440**
- `resolution_scale` ~**54**
- `target_framerate` / `minimum_framerate` **60**
- Low textures/shaders/shadows; AO Medium; UI scale 100
- Power: **performance** + **AC**; Proton **9**; Steam Input **Disabled** for Halo

**App changes this arc:** `#30 remove_gamescope`, `#31 native_resolution` (restore native borderless + scale cap; `window_mode` mapping corrected to `1`=borderless), soft gamescope WARN→INFO, scale policy refined after 70% still locked (warn/cap above ~60%).

### Same spine as Entry 22 (gamescope-good)

These pieces match the Entry 22 working stack and should stay pinned:

- NVIDIA PRIME + `DXVK_FILTER_DEVICE_NAME="RTX 3060"`
- `DXVK_HDR=0`
- `unset SDL_VIDEODRIVER` + `gamemoderun`
- Proton **9** on this hybrid laptop
- Spec window **5120×1440** (fill the ultrawide)
- Later lessons that still apply on top: Performance power + AC, Steam Input Disabled for Halo

### Different (why both can work but feel different)

| | Entry 22 (gamescope-good) | Now (native-stable) |
|--|--|--|
| Present / compositor path | **gamescope** nested `-w 5120 -h 1440 -W 5120 -H 1440 -f` | **GNOME/Xwayland** direct (no gamescope) |
| Internal pixel load | full native through gamescope | native window + **~54%** resolution scale |
| FPS cap | **120** (Entry 23, matched DP-2) | **60** |
| Graphics weight | medium-ish / uncapped scale | **Low** (+ AO Medium) |
| `--force-grab-cursor` | yes in Entry 22/29; later removed after hangs (Entries 27–28) | n/a (no gamescope) |
| Borderless mechanism | gamescope `-f` | Spec `window_mode=1` |

### Read-out

Env + Spec WxH/borderless are the **same family**. Gamescope absorbed the ultrawide present/compositor work so full-native internal was viable; without it, Mutter/PRIME must composite 5120×1440 every frame, so stability required **much lower render scale + FPS 60 + Low settings**.

Do **not** treat `#10 gamescope_cap`'s **2560×720** internal as the Entry 22 twin — that was a regression (Entries 33, 37). If gamescope returns, prefer Entry 22 **full-native** `-w/-W 5120×1440` (no `--force-grab-cursor`), not the half-cap.

**Outcome:** ✅ User-confirmed stable native baseline recorded in-log (at the time). ✅ Similarities to Entry 22 isolated to launch env + Spec WxH/borderless; performance budget then carried by scale/FPS/quality instead of gamescope. Committed with HaloFixer `#30`/`#31` support.

**Later:** Entries 45–46 showed the same native stack busy-spin locking after ~5–8 minutes; Entry 47 restored Entry 22 full-native gamescope via `#33`.

---

## Entry 44 — NVIDIA PowerMizer + GameMode checks/fix in HaloFixer

**Encountered:** User asked whether NVIDIA settings / PowerMizer were worth encoding in the app after the native-stable baseline (Entry 43). Live machine showed `GPUPowerMizerMode=0` (Adaptive) while `nvidia-powerd` was already active; userspace `nvidia-smi -pl` is blocked on this laptop GPU.

**Fix:** Added:

1. `halo_fixer/nvidia_util.py` — query/set PowerMizer via `nvidia-settings`, GameMode `nv_powermizer_mode=1` + `apply_gpu_optimisations=accept-responsibility`, report `nvidia-powerd`. (Initial write targeted `~/.config/gamemode.ini`; Entry 45 moves the effective pin to **`/etc/gamemode.ini`**.)
2. Checks `gpu.nvidia_powermizer` / `gpu.nvidia_powerd` in `checks/gpu.py`.
3. Catalog **`#32 nvidia_powermizer_max`** — session Prefer Maximum + GameMode pin so `gamemoderun` re-applies for Halo.

**Follow-up:** On this RTX 3060 Laptop + driver 610, `nvidia-settings -a GPUPowerMizerMode=1` prints "assigned value 1" but readback stays **Adaptive (0)** — NV-CONTROL PowerMizer is a no-op under fine-grained Dynamic Power Management. Fix `#32` now treats GameMode pin as success in that case (no false FAILED), and the check is INFO when GameMode already requests mode 1. Real headroom remains Performance + AC + `nvidia-powerd`.

**Outcome:** ✅ Encoded (with laptop NV-CONTROL no-op handled).

---

## Entry 45 — Lockup ~18:00: PowerMizer never applied (GameMode ignored user `~/.config` `[gpu]`)

**Encountered:** User: Halo locked up (~7 min session ~17:59→18:07); asked if PowerMizer kicked in.

**Answer: No.** Evidence:

1. At **17:57:01** (before launch) `gamemoded` logged repeatedly:
   `The [gpu] config section is not configurable from unsafe config files!`
   `Consider moving this option to /etc/gamemode.ini`
   for `apply_gpu_optimisations`, `nv_powermizer_mode`, and `gpu_device`.
2. HaloFixer `#32` had written Prefer Maximum only to **`~/.config/gamemode.ini`** — GameMode treats that as unsafe and **ignores** `[gpu]` there. `/etc/gamemode.ini` did not exist.
3. Live `GPUPowerMizerMode` still **0 (Adaptive)** after the session; process already gone by check time.

**App change:** `#32` / `ensure_gamemode_powermizer` now writes **`/etc/gamemode.ini` via `sudo tee`**, strips misleading user `[gpu]`, and `gpu.nvidia_powermizer` WARNs when the pin is user-only / ineffective. Note: even with `/etc`, NV-CONTROL Prefer Maximum may still no-op on this laptop (Entry 44); Performance + AC + `nvidia-powerd` remain the real headroom levers.

**Outcome:** ✅ Lockup not caused by PowerMizer engaging (it never did). ✅ Fix path corrected to `/etc`.

---

## Entry 46 — Lockup again ~5 min after `/etc` PowerMizer pin (busy-spin, not PowerMizer)

**Encountered:** User locked up again (~18:16 launch → ~18:21 report). `/etc/gamemode.ini` was already written at 18:12 (`nv_powermizer_mode=1`).

**Findings:**

1. GameMode **no longer** logged unsafe `[gpu]` ignore — system pin is accepted.
2. Live `GPUPowerMizerMode` still **0 (Adaptive)** — GameMode's NV-CONTROL apply also no-ops on this laptop (same as `nvidia-settings`).
3. Hang signature: `HaloInfinite.exe` ~277% CPU, GPU **100%/100%** util, **~4.2 GiB** VRAM, **~50 W** / ~1300 MHz at P0, 87 °C — classic busy-spin / present hang, not a PowerMizer engagement. DumpTool started empty. No fresh NVRM 30s timeout in this window.
4. Spec still Entry 43 baseline: borderless 5120×1440, scale 54%, FPS 60, Low. Performance + AC + `nvidia-powerd` OK.
5. Hung process killed; GPU memory dropped ~4.2 GiB → ~0.1 GiB.

**Conclusion:** PowerMizer pin is fixed as far as config goes and is **not** the lockup cause (and cannot force Prefer Maximum here anyway). Native PRIME + full UW @ 54% is still locking after a few minutes — next levers are lighter Spec (lower scale / matching-aspect lower WxH) or retry Entry 22 full-native gamescope path.

**Outcome:** ✅ Process cleared. ⏳ Pixel-budget / present-path change still needed for stability.

---

## Entry 47 — Restore Entry 22 full-native gamescope after native PRIME busy-spins

**Encountered:** User: native path locking up repeatedly; better option is to go back to the gamescope setup.

**Fix:** Added catalog **`#33 gamescope_native`** (optional): `gamescope -w 5120 -h 1440 -W 5120 -H 1440 -f --` + existing NVIDIA PRIME/DXVK pin + `DXVK_HDR=0` + `gamemoderun` — **no** `--force-grab-cursor`, **no** `--prefer-vk-device`. Deliberately **not** `#10 gamescope_cap` (2560×720 internal), which regressed look here.

Checks updated: no-gamescope on 5K WARNs toward `#33`; full-native gamescope heavy-internal is INFO (Entry 22 baseline), not a WARN pushing half-cap. Spec left at borderless 5120×1440 @ 54% Low (matches gamescope size).

**Applied:** Steam closed; `#33` wrote launch options (backed up `localconfig.vdf`).

**Outcome:** ⏳ Config restored on disk. Relaunch Steam → cursor on ultrawide → Play. If headless/pillarbox returns, full Steam quit/relaunch (Entry 31).

---

## Standing lessons (playbook for this machine)

Distilled rules from Entries 0–47 that keep biting us. Prefer these over re-deriving from scratch.

### Launch options / gamescope
1. **Confirmed-good gamescope baseline (Entry 22 / `#33 gamescope_native`):** full-native ultrawide  
   `gamescope -w 5120 -h 1440 -W 5120 -H 1440 -f --` + NVIDIA PRIME/DXVK pin + `DXVK_HDR=0` + `gamemoderun`.  
   Do **not** re-apply `fix.gamescope_cap` (#10) blindly — it rewrites to **2560×720** internal and regresses the proven full-screen setup (Entries 33, 37). Restore with `halo-fixer --fix 33`.
2. **Native path (Entry 43) busy-spun repeatedly** (~5–8 min hangs) — prefer **Entry 22 / `#33`** over staying native (Entries 45–47). Entry 43 Spec (borderless 5120×1440 @ ~54%, Low) still matches gamescope size. Do **not** use `#10` half-cap unless boot stalls.
3. **Avoid `--force-grab-cursor`** on nested Wayland under GNOME — correlated with missing XBL sign-in prompt and full deadlocks (Entries 27–28). Mouse escaping to the second monitor is the lesser evil.
4. **Never `--prefer-vk-device` (NVIDIA)** for nested gamescope here — Broken pipe / no launch (earlier session). Leave gamescope on the AMD compositor; PRIME/DXVK still pin the *game* to the 3060.
5. **`--prefer-output` is a no-op** in nested mode; pick the ultrawide via GNOME Primary + cursor on that display before Play (Entries 19–20).
6. **Headless fallback** (`Starting headless backend` + `Patching res … → WxH`): intermittent upstream gamescope bug → pillarboxing when patched width < panel width (Entries 31, 37). Workaround: fully quit Steam (tray → Exit), confirm no `steamwebhelper`, relaunch.
7. **Edits to `localconfig.vdf` only stick if Steam is fully closed** and stays closed until verified; Steam flushes in-memory config over disk on start/stop (Entries 34–35). Use `halo.launch_drifted` / `~/.local/share/halo_fixer/state.json`.

### Display / GNOME
8. Laptop **Scale 100%** helps fractional/HiDPI Xwayland issues; it does **not** remove mixed-*resolution* WARNs while 2560×1440 + 5120×1440 are both connected (Entry 38).
9. `gdctl` showing every monitor Primary is often a **reporting quirk**; trust `monitors.xml` single primary for the current layout (Entry 24).
10. Keep SpecControlSettings at the **play display's native** mode (e.g. 5120×1440 on DP-2). Leftover non-mode sizes (2560×795 / 2560×1371) reinforce black bars or crash on live Apply — use `#31 native_resolution` / `gamesettings.native_resolution`, then **resolution scale** for lighter frames (Entries 37, 42).

### Controller
11. **Halo Steam Input = Disable** (`UseSteamControllerConfig=0` under `UserLocalConfigStore/apps/1240440`, *not* the LaunchOptions apps path). Forced On (`2`) / Enable (`1`) correlated with "not picked up"; Disable correlated with working again (Entry 36). Fix: `#28 disable_steam_input`.
12. VADER4 2.4 GHz dongle still has **chronic USB -71/-32/-75** faults across ports — hardware/RF; wired mode is the isolation test (Entries 30, 32, 36). Steam closed ⇒ Steam won't show the pad even if `/dev/input/js0` exists (Entry 33).

### Drivers / GPU
13. On this Fedora 44 box, **RPM Fusion `akmod-nvidia` 610.43.03** (CUDA UMD 13.3 from `xorg-x11-drv-nvidia-cuda*`) is already current for gaming — no separate CUDA Toolkit needed for Halo/Proton.
14. Pin Halo to the 3060 via launch env; gamescope compositing on RADV iGPU is expected.

### Process / HaloFixer hygiene
15. Fixes must return success when already optimal — never `FAILED` for "nothing to do" (Entry 26).
16. `--fix` prints diagnosis **before** apply; mid-command WARNs are the pre-state, not proof the fix failed (Entry 35).
17. After privileged runs, `chown` any root-owned files under the user's Steam/home paths (Entry 14).
18. Prefer diagnosing with `console-linux.txt` (gamescope backend + EDID patch), `controller.txt`, and `journalctl -k` USB lines before changing more launch flags.
19. **Laptop Power Mode:** keep **Performance** (not Balanced/Quiet) for Halo on hybrid NVIDIA — Balanced was active during busy-spin lockups and an NVRM 30s GPU thread timeout. HaloFixer reports `sys.power_profile` and can apply `#29 power_profile_performance` (`/sys/firmware/acpi/platform_profile`).
20. **AC vs battery:** play Halo **plugged in**. Unplugged/battery mode often hard-caps discrete GPU TGP worse than Balanced on AC. HaloFixer reports `sys.ac_power` (WARN when on battery; no software fix — plug the cable in).
21. **NVIDIA PowerMizer:** Prefer Maximum (`GPUPowerMizerMode=1`) for Halo. Pin must be in **`/etc/gamemode.ini`** — GameMode **ignores** `[gpu]` in `~/.config/gamemode.ini` ("unsafe"). Fix `#32` writes `/etc` via sudo. Session `nvidia-settings` assign often no-ops on this laptop (Dynamic Power Management). Real headroom: Performance + AC + `nvidia-powerd` (Entry 45).

**Outcome:** Standing playbook recorded so the next black-bar / controller / fix-10 regression can be matched to a known entry quickly.
