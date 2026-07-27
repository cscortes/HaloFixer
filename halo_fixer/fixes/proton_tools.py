"""Install GE-Proton via ProtonPlus CLI or GitHub tarball."""

from __future__ import annotations

import io
import json
import tarfile
import urllib.request
from pathlib import Path

from halo_fixer.fix_ids import registerable_fix_ids
from halo_fixer.models import DiagnosisContext, Fix
from halo_fixer.steam_paths import compatibilitytools_dirs, preferred_steam
from halo_fixer.util import run, which


GE_API = "https://api.github.com/repos/GloriousEggroll/proton-ge-custom/releases/latest"


def _download_ge(dest_parent: Path) -> tuple[bool, str]:
    dest_parent.mkdir(parents=True, exist_ok=True)
    print(f"  GET {GE_API}")
    try:
        with urllib.request.urlopen(GE_API, timeout=60) as resp:
            meta = json.loads(resp.read().decode("utf-8"))
    except Exception as e:  # noqa: BLE001
        return False, f"Failed to query GitHub releases: {e}"

    asset = None
    for a in meta.get("assets") or []:
        name = a.get("name") or ""
        if name.endswith(".tar.gz") and "GE-Proton" in name:
            asset = a
            break
    if not asset:
        return False, "No GE-Proton tar.gz asset found on latest release"

    url = asset["browser_download_url"]
    name = asset["name"]
    print(f"  GET {url}")
    try:
        with urllib.request.urlopen(url, timeout=600) as resp:
            data = resp.read()
    except Exception as e:  # noqa: BLE001
        return False, f"Download failed: {e}"

    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            tar.extractall(path=dest_parent)
    except Exception as e:  # noqa: BLE001
        return False, f"Extract failed: {e}"

    folder = name.replace(".tar.gz", "")
    installed = dest_parent / folder
    if not installed.is_dir():
        # tarball may extract with different top name
        kids = [p for p in dest_parent.iterdir() if p.is_dir() and "GE-Proton" in p.name]
        if kids:
            installed = sorted(kids)[-1]
    return True, f"Installed {installed}"


def register(ctx: DiagnosisContext) -> None:
    needed = registerable_fix_ids(ctx)
    if "fix.ge_proton" not in needed:
        return

    installs = ctx.meta.get("_steam_installs") or []
    steam = preferred_steam(installs) if installs else preferred_steam()
    if not steam:
        return

    def apply_ge() -> tuple[bool, str]:
        cli = ctx.meta.get("protonplus_cli")
        if cli and which("protonplus"):
            # Best-effort CLI; flags vary by version
            for args in (
                ["protonplus", "install", "proton-ge", "latest"],
                ["protonplus", "install", "GE-Proton"],
            ):
                print(f"  $ {' '.join(args)}")
                proc = run(args, timeout=600)
                if proc.returncode == 0:
                    return True, (proc.stdout or "")[-1000:] or "ProtonPlus install ok"
            print("  ProtonPlus CLI install failed; falling back to GitHub tarball")
        elif cli and str(cli).startswith("flatpak"):
            print("  ProtonPlus Flatpak CLI not used automatically; downloading GE-Proton tarball")

        dirs = compatibilitytools_dirs(steam)
        dest = dirs[0]
        return _download_ge(dest)

    ctx.register_fix(
        Fix(
            id="fix.ge_proton",
            title="Install latest GE-Proton",
            description="Uses ProtonPlus CLI if available, else downloads GloriousEggroll release tarball.",
            apply=apply_ge,
        )
    )
