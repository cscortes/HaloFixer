# HaloFixer diagnosis

## Verdicts

- **Gpu:** use NVIDIA GeForce RTX 3060 Laptop GPU (pin with PRIME / DXVK_FILTER_DEVICE_NAME)
- **Display:** 5K-class — cap internal resolution
- **Hdr:** not needed — recommend OFF
- **In Game Settings:** 3840x1080 ultrawide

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
  - Wed Jul 29 13:30:26 2026       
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
  eDP-1  2560x1440@165.003  scale=100%
  DP-2  5120x1440@120  scale=100%  (primary)
  ```
- **`[OK]`** 5K-class display detected — already capped via gamescope
  - gamescope is active with an internal resolution below native; see In-Game Settings/Halo Infinite for the live launch options.
- **`[WARN]`** Mixed DPI/resolution multi-monitor setup — fullscreen/mouse capture issues are common

  ```text
  eDP-1  2560x1440@165.003  scale=100%
  DP-2  5120x1440@120  scale=100%  (primary)
  
  If the risk is coming from fractional scaling on the laptop, setting that panel to 100% scale should reduce the DPI side of the issue. The resolutions will still differ until both displays use the same resolution, so this WARN may remain as informational.
  ```
- **`[INFO]`** Ultrawide-ish primary aspect (~3.56:1)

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
- **`[OK]`** Boot/intro videos already disabled (Halo will skip them on launch)
- **`[OK]`** Forced compatibility tool: proton_9
- **`[OK]`** Launch options: unset SDL_VIDEODRIVER; __NV_PRIME_RENDER_OFFLOAD=1 __VK_LAYER_NV_optimus=NVIDIA_only __GLX_VENDOR_LIBRARY_NAME=nvidia DXVK_FILTER_DEVICE_NAME="RTX 3060" DXVK_HDR=0 gamescope -w 3840 -h 1080 -W 5120 -H 1440 -f -- gamemoderun %command%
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

## Controller

- **`[OK]`** Controller hardware appears present to the OS

  ```text
  USB:
    Bus 001 Device 006: ID 045e:028e Microsoft Corp. Xbox360 Controller
  Input devices:
    Microsoft X-Box 360 pad
  Nodes:
    /dev/input/js0
    /dev/input/by-id/usb-Flydigi_Flydigi_VADER4_Flydigi_VADER4-event-joystick
    /dev/input/by-id/usb-Flydigi_Flydigi_VADER4_Flydigi_VADER4-joystick
    /dev/input/by-id/usb-RDMCTMZT_Alice_98-if02-event-joystick
  xpad module: loaded
  Steam client: not running
  ```
- **`[WARN]`** Recent kernel USB faults (3 lines) — intermittent dongle/RF dropouts can make the pad 'vanish' mid-session

  ```text
  2026-07-29T12:24:48-06:00 fedora kernel: usb 1-1: input irq status -75 received
  2026-07-29T12:24:48-06:00 fedora kernel: usb 1-1: USB disconnect, device number 4
  2026-07-29T12:54:16-06:00 fedora kernel: usb 1-1: USB disconnect, device number 5
  
  This is hardware-link noise (EPROTO/EPIPE), not a Steam launch-option setting. Prefer a different USB port, wired mode, or a replacement dongle if it keeps recurring.
  ```
- **`[INFO]`** Steam is not running — Steam will not 'pick up' a controller until it is
  - OS-level /dev/input nodes can still exist while Steam is closed. Relaunch Steam to bind the pad for Big Picture / in-game Steam Input.
- **`[OK]`** Halo Steam Input is Disabled (recommended for EAC / native XInput)

  ```text
  UseSteamControllerConfig=0 (Disable Steam Input) in /home/lcortes/.local/share/Steam/userdata/151007346/config/localconfig.vdf.
  Halo Infinite + Easy Anti-Cheat generally work best when Steam does not remap the pad — the game talks to the kernel/xpad Xbox 360 device directly. This is the setting that correlated with the pad working again after Forced On (2) / Enable (1) periods.
  ```
- **`[OK]`** Steam controller log: controller.txt

  ```text
  Log shows 'Opted-in Controller Mask Forced Off' (Steam Input global/off path).
  Steam recently opened an Xbox-compatible device.
  
  Recent lines:
  [2026-07-29 13:15:04] SDL Mapping for 45e/28e: 030081b85e0400008e02000004010000,Xbox 360 Controller,a:b0,b:b1,x:b2,y:b3,back:b6,guide:b8,start:b7,leftstick:b9,rightstick:b10,leftshoulder:b4,rightshoulder:b5,dpup:h0.1,dpdown:h0.4,dpleft:h0.8,dpright:h0.2,leftx:a0,lefty:a1,rightx:a3,righty:a4,lefttrigger:a2,righttrigger:a5,platform:Linux,
  [2026-07-29 13:15:04] Controller PollState Changed from 0 to 1
  [2026-07-29 13:15:04] HID: Add to Config Cache - modify disconnected mapping in-place 4294967295 769
  [2026-07-29 13:15:05] Controller PollState Changed from 1 to 2
  [2026-07-29 13:15:06] Opted-in Controller Mask for AppId 0: 100e
  [2026-07-29 13:15:09] Opted-in Controller Mask for AppId 0: 100e
  [2026-07-29 13:15:09] SDL Mapping for 45e/28e: 030081b85e0400008e02000004010000,Xbox 360 Controller,a:b0,b:b1,x:b2,y:b3,back:b6,guide:b8,start:b7,leftstick:b9,rightstick:b10,leftshoulder:b4,rightshoulder:b5,dpup:h0.1,dpdown:h0.4,dpleft:h0.8,dpright:h0.2,leftx:a0,lefty:a1,rightx:a3,righty:a4,lefttrigger:a2,righttrigger:a5,platform:Linux,
  [2026-07-29 13:15:10] ConfigSet - found config set file on-disk: /home/lcortes/.local/share/Steam/steamapps/common/Steam Controller Configs/151007346/config/configset_controller_xbox360.vdf
  [2026-07-29 13:15:10] HID: Add to Config Cache - modify disconnected mapping in-place 4294967295 769
  [2026-07-29 13:15:10] Opted-in Controller Mask for AppId 413080: 100e
  [2026-07-29 13:15:12] Opted-in Controller Mask Forced Off
  [2026-07-29 13:15:16] Add to Config Cache Request 0 1240440
  [2026-07-29 13:15:16] Add to Config Cache Request 0 1240440
  [2026-07-29 13:15:16] HID: Add to Config Cache - full cache hit 0 1240440
  [2026-07-29 13:20:22] UpdateHmdState: timed out waiting for detected headset, app 1240440
  ```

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
  Resolution: 3840x1080
  window_mode: 0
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
- **`[INFO]`** In-game resolution 3840x1080 is ultrawide/native — leaving aspect alone
  - Pixel count is high for Proton, but this is a wide-aspect panel. Do not force 2560×1440 (that breaks 21:9/32:9). Prefer Halo's resolution-scale slider, or a smaller matching-aspect gamescope size, if frames are too heavy.

## Suggested fixes

These fixes are flagged by the current diagnosis. Apply with `halo-fixer --fix <id>` or review `halo-fixer --list-fixes`.

- **[#1 clear_xbl]** Clear Xbox Live credentials (helps multiplayer load hangs) *(Steam/Halo must be closed)*
  - Backs up and strips xboxlive.com credential blocks from Proton user.reg. Common fix when Halo hangs near the end of 'loading other players'.

