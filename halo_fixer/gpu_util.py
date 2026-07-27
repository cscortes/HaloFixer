"""GPU enumeration and recommendation for Halo Infinite."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from halo_fixer.util import run_ok, which

_PCI_VENDOR_MAP = {
    "0x10de": "nvidia",
    "0x1002": "amd",
    "0x1022": "amd",  # some AMD APU dies report the CPU vendor id here
    "0x8086": "intel",
}


@dataclass
class GpuDevice:
    index: int
    name: str
    vendor: str  # nvidia | amd | intel | other
    discrete: bool
    driver: str = ""
    vram_mb: int | None = None
    pci: str = ""
    pci_id: str = ""  # vendor:device e.g. 10de:2520 (gamescope --prefer-vk-device)
    vulkan_name: str = ""
    score: float = 0.0
    notes: list[str] = field(default_factory=list)

    @property
    def filter_substring(self) -> str:
        # Prefer distinctive model token for DXVK_FILTER_DEVICE_NAME
        for token in re.findall(r"(RTX\s*\d{3,4}|RX\s*\d{3,4}\s*\w*|GTX\s*\d{3,4}|3060|4060|4070|4080|4090|6700|6800|6900|7600|7700|7800|7900)", self.name, re.I):
            return re.sub(r"\s+", " ", token).strip()
        parts = self.name.replace("(TM)", "").replace("(R)", "").split()
        for p in parts:
            if any(c.isdigit() for c in p) and len(p) >= 3:
                return p
        return self.name[:32]


# Rough relative performance tiers for Halo recommendation (higher = better)
_NVIDIA_TIER = {
    "4090": 100,
    "4080": 90,
    "4070": 75,
    "4060": 55,
    "3090": 85,
    "3080": 80,
    "3070": 70,
    "3060": 58,
    "3050": 40,
    "2080": 60,
    "2070": 50,
    "2060": 42,
    "1660": 35,
}
_AMD_TIER = {
    "7900": 95,
    "7800": 82,
    "7700": 72,
    "7600": 58,
    "6950": 88,
    "6900": 85,
    "6800": 78,
    "6700": 62,
    "6600": 50,
    "6500": 35,
    "5700": 45,
    "5600": 38,
}


def _tier_score(name: str, vendor: str) -> float:
    upper = name.upper()
    table = _NVIDIA_TIER if vendor == "nvidia" else _AMD_TIER if vendor == "amd" else {}
    for key, score in table.items():
        if key in upper.replace(" ", ""):
            return float(score)
    # Integrated heuristics
    if any(x in upper for x in ("GRAPHICS", "VEGA", "RAPHAEL", "RENOIR", "APU", "IGPU", "UHD", "IRIS")):
        return 15.0
    if vendor == "nvidia":
        return 45.0
    if vendor == "amd":
        return 40.0
    return 20.0


def _clean_lspci_name(name: str) -> str:
    # Drop trailing [10de:2520] (rev a1) style suffixes for readability
    name = re.sub(r"\s*\[[0-9a-fA-F]{4}:[0-9a-fA-F]{4}\].*$", "", name)
    name = re.sub(r"\s*\(rev\s+\w+\)\s*$", "", name)
    if ":" in name and name.split(":", 1)[0].strip() in (
        "NVIDIA Corporation",
        "Advanced Micro Devices, Inc. [AMD/ATI]",
        "Intel Corporation",
    ):
        # Prefer the product portion after first colon when present
        pass
    # "NVIDIA Corporation GA106M [GeForce RTX 3060 Mobile / Max-Q]" → extract bracket product
    m = re.search(r"\[(GeForce.+?)\]", name)
    if m:
        return "NVIDIA " + m.group(1)
    m = re.search(r"\[(Radeon.+?)\]", name)
    if m:
        return "AMD " + m.group(1)
    return name.strip()


def _parse_lspci() -> list[GpuDevice]:
    text = run_ok(["lspci", "-nn"])
    if not text:
        text = run_ok(["lspci"])
    devices: list[GpuDevice] = []
    idx = 0
    for line in text.splitlines():
        if not re.search(r"VGA|3D|Display", line, re.I):
            continue
        vendor = "other"
        discrete = True
        low = line.lower()
        if "nvidia" in low:
            vendor = "nvidia"
        elif "amd" in low or "ati" in low or "advanced micro devices" in low:
            vendor = "amd"
        elif "intel" in low:
            vendor = "intel"
            discrete = False
        if vendor == "amd" and any(
            x in low for x in ("radeon graphics", "vega", "raphael", "renoir", "cezanne", "phoenix", "igpu")
        ):
            if not re.search(r"rx\s*\d{3,4}", low):
                discrete = False
        name = line.split(": ", 1)[-1].strip() if ": " in line else line.strip()
        name = _clean_lspci_name(name)
        pci = line.split()[0] if line.split() else ""
        id_match = re.search(r"\[([0-9a-fA-F]{4}):([0-9a-fA-F]{4})\]", line)
        pci_id = f"{id_match.group(1).lower()}:{id_match.group(2).lower()}" if id_match else ""
        score = _tier_score(name, vendor)
        if not discrete:
            score = min(score, 20.0)
        devices.append(
            GpuDevice(
                index=idx,
                name=name,
                vendor=vendor,
                discrete=discrete,
                pci=pci,
                pci_id=pci_id,
                score=score,
            )
        )
        idx += 1
    return devices


def _enrich_nvidia(devices: list[GpuDevice]) -> None:
    if not which("nvidia-smi"):
        for d in devices:
            if d.vendor == "nvidia":
                d.notes.append("nvidia-smi not found (proprietary driver may be missing)")
        return
    text = run_ok(
        [
            "nvidia-smi",
            "--query-gpu=name,driver_version,memory.total",
            "--format=csv,noheader,nounits",
        ]
    )
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    nvidia = [d for d in devices if d.vendor == "nvidia"]
    for d, line in zip(nvidia, lines):
        parts = [p.strip() for p in line.split(",")]
        if parts:
            d.vulkan_name = parts[0]
            d.name = parts[0]
            d.driver = "nvidia"
        if len(parts) >= 2:
            d.notes.append(f"driver={parts[1]}")
        if len(parts) >= 3:
            try:
                d.vram_mb = int(float(parts[2]))
            except ValueError:
                pass
            d.score += min((d.vram_mb or 0) / 1024.0, 16.0)


def _enrich_vulkan(devices: list[GpuDevice]) -> list[str]:
    """Return vulkan device name list in enumeration order."""
    names: list[str] = []
    if not which("vulkaninfo"):
        return names
    text = run_ok(["vulkaninfo", "--summary"])
    if not text:
        text = run_ok(["vulkaninfo"], timeout=45)
    for m in re.finditer(r"deviceName\s*=\s*(.+)", text):
        names.append(m.group(1).strip())
    # Also try MESA_VK_DEVICE_SELECT=list
    listed = run_ok(["vulkaninfo"], env={"MESA_VK_DEVICE_SELECT": "list"}, timeout=20)
    if "GPU" in listed and not names:
        for m in re.finditer(r'"(.*?)"', listed):
            names.append(m.group(1))

    for d in devices:
        for vn in names:
            low = vn.lower()
            if d.vendor == "nvidia" and "nvidia" in low:
                d.vulkan_name = vn
                if "llvmpipe" in low:
                    continue
                d.driver = d.driver or "nvidia"
            elif d.vendor == "amd" and ("amd" in low or "radeon" in low or "radv" in low):
                d.vulkan_name = vn
                d.driver = "radv" if "radv" in low else (d.driver or "amdgpu")
            elif d.vendor == "intel" and "intel" in low:
                d.vulkan_name = vn
                d.driver = "anv"
    return names


def enumerate_gpus() -> tuple[list[GpuDevice], list[str]]:
    devices = _parse_lspci()
    _enrich_nvidia(devices)
    vulkan_order = _enrich_vulkan(devices)
    # Mark llvmpipe-only failure separately by caller
    return devices, vulkan_order


def recommend_gpu(devices: list[GpuDevice]) -> tuple[GpuDevice | None, str]:
    if not devices:
        return None, "No GPUs detected via lspci."
    # Prefer discrete with highest score
    discrete = [d for d in devices if d.discrete]
    pool = discrete or devices
    best = max(pool, key=lambda d: d.score)
    why_parts = [
        f"{'discrete' if best.discrete else 'integrated'}",
        f"tier≈{best.score:.0f}",
    ]
    if best.vram_mb:
        why_parts.append(f"VRAM≈{best.vram_mb}MB")
    why_parts.append(f"vendor={best.vendor}")
    reason = (
        f"Recommend {best.name} for Halo Infinite "
        f"({', '.join(why_parts)})."
    )
    # Explicit dual-GPU note
    vendors = {d.vendor for d in devices}
    if "nvidia" in vendors and "amd" in vendors:
        amd = next((d for d in devices if d.vendor == "amd"), None)
        nvidia = next((d for d in devices if d.vendor == "nvidia"), None)
        if best.vendor == "nvidia" and amd and not amd.discrete:
            reason += f" AMD looks integrated/weaker ({amd.name}); pin to NVIDIA."
        elif best.vendor == "amd" and nvidia:
            reason += f" AMD discrete outranks {nvidia.name} on heuristics."
    return best, reason


def nvidia_prime_env(filter_substring: str) -> str:
    return (
        "__NV_PRIME_RENDER_OFFLOAD=1 "
        "__VK_LAYER_NV_optimus=NVIDIA_only "
        "__GLX_VENDOR_LIBRARY_NAME=nvidia "
        f'DXVK_FILTER_DEVICE_NAME="{filter_substring}"'
    )


def amd_prime_env(filter_substring: str) -> str:
    return f'DRI_PRIME=1 DXVK_FILTER_DEVICE_NAME="{filter_substring}"'


def connector_vendor_map() -> dict[str, str]:
    """Map connected DRM connector names (e.g. 'DP-2', 'eDP-1') to the GPU vendor
    ('nvidia'/'amd'/'intel') that actually drives them.

    On hybrid-GPU laptops this can differ per output — e.g. an external monitor
    wired straight to the discrete GPU while the internal panel is wired to the
    integrated GPU. Used to pin gamescope's nested window to the output that's
    actually driven by the recommended GPU (--prefer-output), rather than
    whichever output the desktop happens to treat as primary.
    """
    base = Path("/sys/class/drm")
    result: dict[str, str] = {}
    if not base.is_dir():
        return result
    for card_dir in sorted(base.glob("card*-*")):
        status = card_dir / "status"
        try:
            if not status.is_file() or status.read_text().strip() != "connected":
                continue
        except OSError:
            continue
        name = card_dir.name.split("-", 1)[-1] if "-" in card_dir.name else card_dir.name
        card = card_dir.name.split("-", 1)[0]
        vendor_file = base / card / "device" / "vendor"
        try:
            vendor_id = vendor_file.read_text().strip().lower()
        except OSError:
            continue
        vendor = _PCI_VENDOR_MAP.get(vendor_id)
        if vendor:
            result[name] = vendor
    return result


def pinning_present(launch_options: str, gpu: GpuDevice) -> bool:
    lo = launch_options or ""
    if gpu.vendor == "nvidia":
        if "NV_PRIME_RENDER_OFFLOAD" in lo or "VK_LAYER_NV_optimus" in lo:
            return True
    if "DXVK_FILTER_DEVICE_NAME" in lo and gpu.filter_substring.lower() in lo.lower():
        return True
    if gpu.vendor == "amd" and "DRI_PRIME" in lo:
        return True
    return False
