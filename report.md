# HaloFixer diagnosis

## Verdicts

- **Gpu:** use NVIDIA GeForce RTX 3060 Laptop GPU (pin with PRIME / DXVK_FILTER_DEVICE_NAME)
- **Display:** 5K-class — cap internal resolution
- **Hdr:** not needed — recommend OFF
- **In Game Settings:** 2560x1440

## System

- **`[OK]`** OS: Fedora Linux 44 (Workstation Edition)
- **`[OK]`** Kernel: 7.1.4-204.fc44.x86_64
- **`[OK]`** RPM Fusion free + nonfree enabled
- **`[OK]`** 32-bit gaming libraries present
- **`[OK]`** User is in the 'gamemode' group (CPU/GPU tuning helpers authorized)
- **`[OK]`** GameMode installed (64+32-bit)
- **`[OK]`** Mesa: mesa-vulkan-drivers-26.1.5-1.fc44.x86_64

## GPU

- **`[OK]`** Detected 2 GPU(s)

  ```text
  [0] NVIDIA GeForce RTX 3060 Laptop GPU  discrete  driver=nvidia  VRAM≈6144MB  RECOMMENDED for Halo
       note: driver=610.43.03
  [1] AMD Radeon Vega Series / Radeon Vega Mobile Series  integrated  driver=radv
  Vulkan enumeration order:
    [0] AMD Radeon Graphics (RADV RENOIR)
    [1] NVIDIA GeForce RTX 3060 Laptop GPU
    [2] llvmpipe (LLVM 22.1.8, 256 bits)
  ```
- **`[OK]`** NVIDIA proprietary driver appears loaded
  - Sun Jul 26 19:15:18 2026       
- **`[INFO]`** Recommend NVIDIA GeForce RTX 3060 Laptop GPU for Halo Infinite (discrete, tier≈64, VRAM≈6144MB, vendor=nvidia). AMD looks integrated/weaker (AMD Radeon Vega Series / Radeon Vega Mobile Series); pin to NVIDIA.
- **`[INFO]`** Vulkan lists another GPU first, but Halo launch options already pin NVIDIA
  - Safe to ignore default Vulkan order while PRIME/DXVK filter is set.

## Wayland

- **`[OK]`** Session: wayland (gnome)
  - WAYLAND_DISPLAY='wayland-0' DISPLAY=':0'
- **`[OK]`** gamescope available: /usr/bin/gamescope
- **`[INFO]`** NVIDIA + Wayland: prefer unset SDL_VIDEODRIVER for Halo; HDR path is fragile

## Displays

- **`[OK]`** 2 connected output(s); session=wayland

  ```text
  eDP-1  2560x1440@165.003  scale=133%  (primary)
  DP-2  5120x1440@120  scale=100%  (primary)
  ```
- **`[WARN, #10 gamescope_cap]`** 5K-class display detected — native Halo resolution will be very heavy under Proton
  - Cap internal resolution (gamescope 1440p→native or lower in-game settings).
- **`[WARN, #10 gamescope_cap]`** Non-100% display scale (fractional/HiDPI) can break Xwayland/gamescope sizing
  - eDP-1: 133%
- **`[WARN]`** Mixed DPI/resolution multi-monitor setup — fullscreen/mouse capture issues are common

  ```text
  eDP-1  2560x1440@165.003  scale=133%  (primary)
  DP-2  5120x1440@120  scale=100%  (primary)
  ```
- **`[WARN]`** GNOME monitors.xml layout risks a black screen on hybrid GPU + multi-monitor

  ```text
  2 saved layout(s), scales seen: [1.0, 1.33]
  If plugging in a second monitor blanks all displays: back up ~/.config/monitors.xml, reset it to one simple layout, then reconfigure via Settings → Displays at 100% scale.
  ```
- **`[INFO]`** `gdctl` reports 2 monitors as Primary, but monitors.xml already has a single primary (DP-2) for this layout

  ```text
  GNOME Settings only exposes one Primary Display control for the current layout — you can't independently uncheck primary on the laptop panel. `~/.config/monitors.xml` also keeps *separate* configurations for different plug states (e.g. laptop-only with eDP-1 primary, and dual-monitor with DP-2 primary); that is normal, not a dual-primary bug.
  
  What you're seeing in `gdctl show` / Mutter's live DisplayConfig is a reporting quirk where every logical monitor can show `Primary: yes` even though the saved config (and Settings) only designate one. If Halo/gamescope already open on the monitor you selected as Primary, this is safe to ignore.
  ```

## Steam

- **`[OK]`** Steam (native) at /home/lcortes/.local/share/Steam

  ```text
  kind=native
  root=/home/lcortes/.local/share/Steam
  binary=/usr/bin/steam
  libraries:
    /home/lcortes/.local/share/Steam
  ```
- **`[OK]`** SteamLinuxRuntime_sniper present

## Proton

- **`[OK]`** GE-Proton installed: Proton-GE Latest

  ```text
  compatibilitytools.d: Proton-GE Latest
  official: Proton - Experimental, Proton 9.0 (Beta)
  ```
- **`[OK]`** Proton Experimental present

## ProtonPlus

- **`[OK]`** ProtonPlus installed (RPM); CLI: /usr/bin/protonplus

## Halo Infinite

- **`[OK]`** Installed at /home/lcortes/.local/share/Steam/steamapps/common/Halo Infinite
- **`[OK]`** Forced compatibility tool: proton_9
- **`[OK]`** Launch options: unset SDL_VIDEODRIVER; __NV_PRIME_RENDER_OFFLOAD=1 __VK_LAYER_NV_optimus=NVIDIA_only __GLX_VENDOR_LIBRARY_NAME=nvidia DXVK_FILTER_DEVICE_NAME="RTX 3060" DXVK_HDR=0 gamescope -w 5120 -h 1440 -W 5120 -H 1440 -f --force-grab-cursor -- gamemoderun %command%
- **`[OK]`** Halo launch options pin recommended GPU (NVIDIA GeForce RTX 3060 Laptop GPU)
- **`[INFO]`** gamescope is active — to make Halo appear on DP-2 (wired to your recommended GPU) instead of wherever it lands by default, see details
  - Settings → Displays → select DP-2 → enable 'Primary Display' → Apply, then launch Halo. (Or just move your mouse cursor onto DP-2 right before pressing Play — many compositors place new fullscreen windows on the monitor under the pointer.) gamescope's own --prefer-output/-O flag can't do this for you here: it only works in gamescope's standalone DRM/embedded mode, not the nested Wayland mode used inside a normal GNOME session — the desktop compositor, not gamescope or Halo, decides which monitor a nested game window opens on (see github.com/ValveSoftware/gamescope/issues/645).
- **`[OK]`** Compatdata prefix: /home/lcortes/.local/share/Steam/steamapps/compatdata/1240440
- **`[OK]`** Easy Anti-Cheat files present

  ```text
  /home/lcortes/.local/share/Steam/steamapps/compatdata/1240440/pfx/drive_c/Program Files (x86)/EasyAntiCheat_EOS
  /home/lcortes/.local/share/Steam/steamapps/compatdata/1240440/pfx/drive_c/users/steamuser/AppData/Roaming/EasyAntiCheat
  /home/lcortes/.local/share/Steam/steamapps/compatdata/1240440/pfx/drive_c/Program Files (x86)/EasyAntiCheat_EOS/EasyAntiCheat_EOS.exe
  ```
- **`[WARN, #1 clear_xbl]`** Found 13 Xbox Live credential entries in Proton user.reg (common cause of hanging at ~99% 'loading other players')
  - If multiplayer stalls near the end of loading, clear these credentials and sign in again. Also try Proton Experimental if GE hangs in matchmaking.

## Binaries

- **`[OK]`** Verified 2 Halo Infinite executable(s)

  ```text
  /home/lcortes/.local/share/Steam/steamapps/common/Halo Infinite/HaloInfinite.exe
  /home/lcortes/.local/share/Steam/steamapps/common/Halo Infinite/game/HaloInfinite.exe
  ```
- **`[OK]`** Verified 1 Easy Anti-Cheat file(s)
  - /home/lcortes/.local/share/Steam/steamapps/compatdata/1240440/pfx/drive_c/Program Files (x86)/EasyAntiCheat_EOS/EasyAntiCheat_EOS.exe
- **`[OK]`** Verified 3 Proton launcher script(s) present and executable
- **`[OK]`** Steam binaries present and executable
- **`[OK]`** Staged libgamemode.so verified (valid ELF)
  - /home/lcortes/.steam-runtime-libs/gamemode/Lib64/libgamemode.so

## HDR

- **`[OK]`** DXVK_HDR=0 present in launch options (stable default)

## In-Game Settings

- **`[OK]`** Loaded SpecControlSettings.json

  ```text
  Settings file: /home/lcortes/.local/share/Steam/steamapps/compatdata/1240440/pfx/drive_c/users/steamuser/AppData/Local/HaloInfinite/Settings/SpecControlSettings.json
  Resolution: 2560x1440
  window_mode: 1
  fps_min: 60
  fps_max: 120
  vsync: 0
  hdr: 0
  async_compute: 1
  raytracing: Off
  resolution_scale: 100
  texture_quality: Medium
  shader_quality: Low
  ```

## Suggested fixes

These fixes are flagged by the current diagnosis. Apply with `halo-fixer --fix <id>` or review `halo-fixer --list-fixes`.

- **[#1 clear_xbl]** Clear Xbox Live credentials (helps multiplayer load hangs) *(Steam/Halo must be closed)*
  - Backs up and strips xboxlive.com credential blocks from Proton user.reg. Common fix when Halo hangs near the end of 'loading other players'.
- **[#10 gamescope_cap]** Wrap Halo in gamescope (5120x1440, cursor grab) *(Steam/Halo must be closed)*
  - Sets a gamescope nested-compositor wrapper sized to 5120x1440 (matching DP-2's native resolution), with --force-grab-cursor. Confines the mouse pointer to the game (fixing cursor 'escape' to a second monitor) and avoids native-resolution rendering on 4K/5K/ultrawide/fractional-scale displays stretching to the wrong aspect ratio. Which physical monitor the nested window opens on is controlled by the desktop, not this launch option — see the gamescope_output_hint check for how to point it at a specific display.

