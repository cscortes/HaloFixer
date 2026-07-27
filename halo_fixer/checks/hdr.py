"""HDR needed-or-not verdict."""

from __future__ import annotations

from halo_fixer.models import CheckResult, DiagnosisContext, Severity

SECTION = "HDR"


def run_checks(ctx: DiagnosisContext) -> None:
    displays = ctx.meta.get("displays") or []
    hdr_capable = any(d.get("hdr_capable") for d in displays)
    session = (ctx.meta.get("session_type") or "").lower()
    desktop = (ctx.meta.get("desktop") or "").lower()
    gpus = ctx.meta.get("gpus") or []
    has_nvidia = any(g.get("vendor") == "nvidia" for g in gpus)
    has_5k = bool(ctx.meta.get("has_5k") or ctx.meta.get("has_4k"))

    launch = ctx.meta.get("halo_launch_options") or ""
    hdr_env_on = any(
        x in launch
        for x in ("DXVK_HDR=1", "PROTON_ENABLE_HDR=1", "ENABLE_HDR_WSI=1", "--hdr-enabled")
    )
    hdr_env_off = "DXVK_HDR=0" in launch

    # Default verdict: not needed
    reason_bits = ["not required for Halo Infinite on Linux"]
    if has_5k:
        reason_bits.append("high-res display")
    if has_nvidia and session == "wayland":
        reason_bits.append("NVIDIA+Wayland HDR is fragile")
    if "gnome" in desktop or "mutter" in desktop:
        reason_bits.append("GNOME/Mutter HDR support is limited")

    recommend_off = True
    optional_enable = False

    # Only optionally suggest enable on KDE + AMD + capable monitor
    if (
        hdr_capable
        and ("kde" in desktop or "plasma" in desktop)
        and not has_nvidia
        and session == "wayland"
    ):
        optional_enable = True

    if hdr_env_on and recommend_off:
        ctx.add(
            CheckResult(
                id="hdr.launch_on",
                section=SECTION,
                severity=Severity.WARN,
                message="HDR-related launch options enabled — not required; may cause black screens",
                details=f"Launch options mention HDR. Recommend DXVK_HDR=0. ({'; '.join(reason_bits)})",
                fix_id="fix.hdr_off",
            )
        )
    elif hdr_env_off:
        ctx.add(
            CheckResult(
                id="hdr.launch_off",
                section=SECTION,
                severity=Severity.OK,
                message="DXVK_HDR=0 present in launch options (stable default)",
            )
        )
    else:
        ctx.add(
            CheckResult(
                id="hdr.default",
                section=SECTION,
                severity=Severity.INFO,
                message="HDR is optional — recommend OFF for stability",
                details="; ".join(reason_bits),
                fix_id="fix.hdr_off",
            )
        )

    if optional_enable:
        ctx.add(
            CheckResult(
                id="hdr.optional_enable",
                section=SECTION,
                severity=Severity.INFO,
                message="Optional: KDE+AMD+HDR-capable monitor looks viable for polish (not required)",
                fix_id="fix.hdr_on_optional",
            )
        )
        ctx.meta["hdr_optional_enable"] = True

    ctx.meta["hdr_recommend_off"] = recommend_off
    ctx.set_verdict("hdr", "not needed — recommend OFF")

    if hdr_capable:
        ctx.add(
            CheckResult(
                id="hdr.monitor",
                section=SECTION,
                severity=Severity.INFO,
                message="At least one monitor reports HDR capability (still not required for Halo)",
            )
        )
