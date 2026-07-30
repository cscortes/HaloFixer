"""Multi-GPU detection and recommendation checks."""

from __future__ import annotations

from pathlib import Path

from halo_fixer import gpu_util
from halo_fixer.models import CheckResult, DiagnosisContext, Severity
from halo_fixer.util import rpm_missing_files, run_ok, which

SECTION = "GPU"

NVIDIA_EGL_VENDOR_JSON = Path("/usr/share/glvnd/egl_vendor.d/10_nvidia.json")


def _check_nvidia_egl_vendor(ctx: DiagnosisContext) -> None:
    """Detect a broken NVIDIA userspace install: missing glvnd EGL vendor file.

    Without this file, glvnd can't map the NVIDIA PCI id to a driver at all
    (libEGL logs 'driver (null)'), which breaks cross-GPU framebuffer sharing
    on hybrid laptops — an external monitor wired to the NVIDIA GPU can fail
    to come up, or crash-loop gnome-shell/mutter entirely.
    """
    if NVIDIA_EGL_VENDOR_JSON.is_file():
        return

    pkg = "xorg-x11-drv-nvidia-libs"
    installed = run_ok(["rpm", "-q", pkg])
    if not installed or "not installed" in installed.lower():
        return  # driver package not installed at all; nvidia_driver check covers that

    missing = rpm_missing_files(pkg)
    detail_lines = [
        "Missing: /usr/share/glvnd/egl_vendor.d/10_nvidia.json",
        "This causes 'Failed to initialize accelerated iGPU/dGPU framebuffer "
        "sharing: No EGL display' in gnome-shell/mutter logs.",
    ]
    if missing:
        detail_lines.append("Other files rpm reports missing from " + pkg + ":")
        detail_lines.extend(f"  {p}" for p in missing)

    ctx.add(
        CheckResult(
            id="gpu.nvidia_egl_vendor",
            section=SECTION,
            severity=Severity.FAIL,
            message="NVIDIA EGL/glvnd vendor file missing — breaks hybrid-GPU display sharing",
            details="\n".join(detail_lines),
            fix_id="fix.nvidia_egl_vendor",
        )
    )
    ctx.meta["nvidia_egl_vendor_broken"] = True


def _check_nvidia_powermizer(ctx: DiagnosisContext) -> None:
    """Recommend Prefer Maximum Performance for Halo on NVIDIA (esp. hybrid laptops).

    Adaptive PowerMizer can downclock mid-match under light present load, which
    feels like hitching on PRIME + Proton. Prefer Maximum (mode 1) must be pinned
    in ``/etc/gamemode.ini`` — GameMode ignores ``[gpu]`` in ``~/.config``.
    """
    from halo_fixer.nvidia_util import (
        POWERMIZER_PREFER_MAXIMUM,
        gamemode_powermizer_effective,
        powermizer_label,
        query_powermizer_mode,
    )

    if not which("nvidia-settings"):
        ctx.add(
            CheckResult(
                id="gpu.nvidia_powermizer",
                section=SECTION,
                severity=Severity.INFO,
                message="nvidia-settings not found — cannot query/set PowerMizer",
                details="Install nvidia-settings (usually with the proprietary driver package set).",
            )
        )
        return

    mode = query_powermizer_mode()
    ctx.meta["nvidia_powermizer_mode"] = mode
    gm_mode, gm_source = gamemode_powermizer_effective()
    ctx.meta["gamemode_nv_powermizer_mode"] = gm_mode
    ctx.meta["gamemode_nv_powermizer_source"] = gm_source

    details = [
        f"GPUPowerMizerMode: {powermizer_label(mode)} ({mode})"
        if mode is not None
        else "GPUPowerMizerMode: could not query (is a display session available?)",
        f"GameMode effective nv_powermizer_mode: {powermizer_label(gm_mode)} ({gm_mode}) "
        f"via {gm_source}"
        if gm_mode is not None
        else f"GameMode effective nv_powermizer_mode: unset ({gm_source})",
        "Halo on hybrid NVIDIA: Prefer Maximum Performance (1) via /etc/gamemode.ini "
        "(user ~/.config [gpu] is ignored by GameMode as unsafe).",
    ]

    if mode is None:
        ctx.add(
            CheckResult(
                id="gpu.nvidia_powermizer",
                section=SECTION,
                severity=Severity.INFO,
                message="Could not query NVIDIA PowerMizer (nvidia-settings returned nothing)",
                details="\n".join(details),
                fix_id="fix.nvidia_powermizer_max",
            )
        )
        return

    gamemode_ok = gm_mode == POWERMIZER_PREFER_MAXIMUM
    if mode == POWERMIZER_PREFER_MAXIMUM and gamemode_ok:
        ctx.add(
            CheckResult(
                id="gpu.nvidia_powermizer",
                section=SECTION,
                severity=Severity.OK,
                message=(
                    f"NVIDIA PowerMizer: {powermizer_label(mode)} "
                    "(session + GameMode /etc pin for Halo)"
                ),
                details="\n".join(details),
            )
        )
        return

    if mode == POWERMIZER_PREFER_MAXIMUM and not gamemode_ok:
        ctx.add(
            CheckResult(
                id="gpu.nvidia_powermizer",
                section=SECTION,
                severity=Severity.WARN,
                message=(
                    "NVIDIA PowerMizer is Prefer Maximum for this session, but GameMode "
                    "has no effective /etc/gamemode.ini pin for the next Halo launch"
                ),
                details="\n".join(details),
                fix_id="fix.nvidia_powermizer_max",
            )
        )
        return

    if gamemode_ok:
        details.append(
            "Note: nvidia-settings often accepts Prefer Maximum then readback stays "
            "Adaptive on laptop NVIDIA with Dynamic Power Management. GameMode's "
            "/etc pin is what can apply at launch (same NV-CONTROL API — may still "
            "no-op on this GPU). Keep Performance + AC + nvidia-powerd."
        )
        ctx.add(
            CheckResult(
                id="gpu.nvidia_powermizer",
                section=SECTION,
                severity=Severity.INFO,
                message=(
                    f"NVIDIA PowerMizer session is {powermizer_label(mode)}; "
                    "GameMode /etc already requests Prefer Maximum for Halo"
                ),
                details="\n".join(details),
            )
        )
        return

    # Ineffective user-only config is a common false "already fixed" state.
    user_ignored = "ignores [gpu] in user config" in gm_source
    ctx.add(
        CheckResult(
            id="gpu.nvidia_powermizer",
            section=SECTION,
            severity=Severity.WARN,
            message=(
                "NVIDIA PowerMizer pin is only in ~/.config/gamemode.ini — GameMode "
                "ignores [gpu] there; need /etc/gamemode.ini"
                if user_ignored
                else (
                    f"NVIDIA PowerMizer is {powermizer_label(mode)} — pin Prefer Maximum "
                    "in /etc/gamemode.ini for Halo"
                )
            ),
            details="\n".join(details)
            + "\n\nObserved: writing [gpu] to ~/.config/gamemode.ini does nothing — "
            "gamemoded logs 'not configurable from unsafe config files'. "
            "fix.nvidia_powermizer_max writes /etc/gamemode.ini via sudo.",
            fix_id="fix.nvidia_powermizer_max",
        )
    )


def _check_nvidia_powerd(ctx: DiagnosisContext) -> None:
    """Report Dynamic Boost daemon (nvidia-powerd) when present."""
    from halo_fixer.nvidia_util import nvidia_powerd_active

    active = nvidia_powerd_active()
    ctx.meta["nvidia_powerd_active"] = active
    if active is None:
        return
    if active:
        ctx.add(
            CheckResult(
                id="gpu.nvidia_powerd",
                section=SECTION,
                severity=Severity.OK,
                message="nvidia-powerd active (Dynamic Boost available on AC)",
            )
        )
    else:
        ctx.add(
            CheckResult(
                id="gpu.nvidia_powerd",
                section=SECTION,
                severity=Severity.INFO,
                message="nvidia-powerd not active — Dynamic Boost may not raise TGP on AC",
                details=(
                    "On supported NVIDIA laptop GPUs, `systemctl enable --now nvidia-powerd` "
                    "lets the driver temporarily raise power limit under load when plugged in. "
                    "Userspace `nvidia-smi -pl` is often blocked on these GPUs."
                ),
            )
        )


def _check_mutter_primary_gpu_rule(ctx: DiagnosisContext) -> None:
    """Flag a custom udev rule that forces Mutter's primary GPU.

    This is the documented Mutter mechanism (61-mutter-preferred-primary-gpu.rules)
    but if the chosen GPU's EGL/glvnd install is broken, forcing it primary can
    blank *every* display instead of just fixing the external one.
    """
    rules_dir = Path("/etc/udev/rules.d")
    if not rules_dir.is_dir():
        return
    hits = []
    try:
        candidates = sorted(rules_dir.glob("*mutter*primary*.rules"))
    except OSError:
        return
    for f in candidates:
        try:
            hits.append(f"{f.name}: {f.read_text(encoding='utf-8', errors='replace').strip()}")
        except OSError:
            hits.append(f.name)
    if not hits:
        return

    broken = ctx.meta.get("nvidia_egl_vendor_broken")
    ctx.add(
        CheckResult(
            id="gpu.mutter_primary_rule",
            section=SECTION,
            severity=Severity.WARN if broken else Severity.INFO,
            message=(
                "Custom udev rule forces a GPU as Mutter's primary; that GPU's EGL "
                "install looks broken — this can blank all displays"
                if broken
                else "Custom udev rule forces a specific GPU as Mutter's primary compositor"
            ),
            details="\n".join(hits),
        )
    )


def run_checks(ctx: DiagnosisContext) -> None:
    devices, vulkan_order = gpu_util.enumerate_gpus()
    ctx.meta["gpus"] = [
        {
            "name": d.name,
            "vendor": d.vendor,
            "discrete": d.discrete,
            "driver": d.driver,
            "vram_mb": d.vram_mb,
            "score": d.score,
            "filter": d.filter_substring,
            "pci": d.pci,
            "pci_id": d.pci_id,
            "recommended": False,
        }
        for d in devices
    ]
    ctx.meta["vulkan_order"] = vulkan_order

    if not devices:
        ctx.add(
            CheckResult(
                id="gpu.none",
                section=SECTION,
                severity=Severity.FAIL,
                message="No GPUs detected via lspci",
            )
        )
        ctx.set_verdict("gpu", "unknown — no GPUs detected")
        return

    lines = []
    best, reason = gpu_util.recommend_gpu(devices)
    for d in devices:
        mark = "  RECOMMENDED for Halo" if best and d is best else ""
        vram = f"  VRAM≈{d.vram_mb}MB" if d.vram_mb else ""
        lines.append(
            f"[{d.index}] {d.name}  "
            f"{'discrete' if d.discrete else 'integrated'}  "
            f"driver={d.driver or '?'}{vram}{mark}"
        )
        for n in d.notes:
            lines.append(f"     note: {n}")

    if vulkan_order:
        lines.append("Vulkan enumeration order:")
        for i, name in enumerate(vulkan_order):
            lines.append(f"  [{i}] {name}")

    only_llvmpipe = vulkan_order and all("llvmpipe" in n.lower() for n in vulkan_order)
    if only_llvmpipe:
        ctx.add(
            CheckResult(
                id="gpu.vulkan",
                section=SECTION,
                severity=Severity.FAIL,
                message="Vulkan only exposes llvmpipe (no real GPU)",
                details="\n".join(lines),
            )
        )
        ctx.set_verdict("gpu", "FAIL — llvmpipe only")
        return

    if not vulkan_order and not which("vulkaninfo"):
        ctx.add(
            CheckResult(
                id="gpu.vulkaninfo",
                section=SECTION,
                severity=Severity.WARN,
                message="vulkaninfo not installed; install vulkan-tools for fuller GPU checks",
                details="\n".join(lines),
                fix_id="fix.vulkan_tools",
            )
        )
    else:
        ctx.add(
            CheckResult(
                id="gpu.inventory",
                section=SECTION,
                severity=Severity.OK,
                message=f"Detected {len(devices)} GPU(s)",
                details="\n".join(lines),
            )
        )

    # NVIDIA driver health
    nvidia = [d for d in devices if d.vendor == "nvidia"]
    if nvidia:
        smi = run_ok(["nvidia-smi"])
        proc_nv = Path("/proc/driver/nvidia/version")
        driver_ok = bool(smi and "NVIDIA-SMI" in smi) or proc_nv.is_file()
        if not driver_ok:
            # Module loaded?
            mods = run_ok(["lsmod"])
            driver_ok = "nvidia" in mods.split()
        if not driver_ok:
            ctx.add(
                CheckResult(
                    id="gpu.nvidia_driver",
                    section=SECTION,
                    severity=Severity.FAIL,
                    message="NVIDIA GPU present but proprietary driver does not appear loaded",
                    fix_id="fix.nvidia_driver",
                )
            )
        else:
            detail = ""
            if smi and "NVIDIA-SMI" in smi:
                detail = smi.splitlines()[0][:120] if smi.splitlines() else ""
            elif proc_nv.is_file():
                try:
                    detail = proc_nv.read_text(encoding="utf-8", errors="replace").splitlines()[0][:120]
                except OSError:
                    detail = "nvidia proc driver present"
            ctx.add(
                CheckResult(
                    id="gpu.nvidia_driver",
                    section=SECTION,
                    severity=Severity.OK,
                    message="NVIDIA proprietary driver appears loaded",
                    details=detail,
                )
            )
            _check_nvidia_egl_vendor(ctx)
            _check_nvidia_powermizer(ctx)
            _check_nvidia_powerd(ctx)

    if len(devices) > 1:
        _check_mutter_primary_gpu_rule(ctx)

    amd = [d for d in devices if d.vendor == "amd"]
    if amd:
        mesa = run_ok(["rpm", "-q", "mesa-vulkan-drivers"])
        if mesa and "not installed" in mesa.lower():
            ctx.add(
                CheckResult(
                    id="gpu.amd_mesa",
                    section=SECTION,
                    severity=Severity.WARN,
                    message="AMD GPU present but mesa-vulkan-drivers package missing",
                    fix_id="fix.multilib",
                )
            )

    if best:
        for g, d in zip(ctx.meta["gpus"], devices):
            g["recommended"] = d is best
        ctx.meta["recommended_gpu"] = {
            "name": best.name,
            "vendor": best.vendor,
            "filter": best.filter_substring,
            "discrete": best.discrete,
            "pci": best.pci,
            "pci_id": best.pci_id,
        }
        ctx.set_verdict("gpu", f"use {best.name} (pin with PRIME / DXVK_FILTER_DEVICE_NAME)")
        ctx.add(
            CheckResult(
                id="gpu.recommend",
                section=SECTION,
                severity=Severity.INFO,
                message=reason,
            )
        )

        # Wrong Vulkan order (pin status reconciled after Halo launch-options check)
        if (
            len(devices) > 1
            and vulkan_order
            and best.vendor == "nvidia"
            and "nvidia" not in vulkan_order[0].lower()
            and any("nvidia" in n.lower() for n in vulkan_order)
        ):
            ctx.add(
                CheckResult(
                    id="gpu.wrong_order",
                    section=SECTION,
                    severity=Severity.WARN,
                    message="Vulkan enumerates a non-NVIDIA device first; Halo may pick the wrong GPU",
                    details="Pin Halo launch options to the recommended NVIDIA GPU.",
                    fix_id="fix.pin_gpu",
                )
            )
            ctx.meta["vulkan_nvidia_not_first"] = True
        elif len(devices) > 1:
            ctx.meta["suggest_gpu_pin"] = True
    else:
        ctx.set_verdict("gpu", "no recommendation")
