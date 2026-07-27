"""Resolve Steam installation roots (native RPM and Flatpak)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from halo_fixer import vdf_util
from halo_fixer.util import expand, home, run_ok, which


HALO_APPID = "1240440"
HALO_DIR_NAME = "Halo Infinite"


@dataclass
class SteamInstall:
    kind: str  # "native" | "flatpak"
    root: Path  # steam data root (contains steamapps, config, ...)
    binary: str | None = None
    libraries: list[Path] = field(default_factory=list)


def _candidate_native_roots() -> list[Path]:
    h = home()
    return [
        h / ".local/share/Steam",
        h / ".steam/steam",
        h / ".steam/root",
        h / ".var/app/com.valvesoftware.Steam/data/Steam",  # sometimes mirrored
    ]


def _flatpak_root() -> Path:
    return home() / ".var/app/com.valvesoftware.Steam/data/Steam"


def flatpak_steam_installed() -> bool:
    out = run_ok(["flatpak", "list", "--app", "--columns=application"])
    return "com.valvesoftware.Steam" in out


def native_steam_installed() -> bool:
    if which("steam"):
        return True
    for root in _candidate_native_roots():
        if (root / "steam.sh").exists() or (root / "ubuntu12_32/steam").exists():
            return True
    return False


def resolve_root(path: Path) -> Path | None:
    path = expand(path)
    if not path.exists():
        return None
    # Follow .steam/steam symlink style
    if path.is_symlink():
        try:
            path = path.resolve()
        except OSError:
            pass
    if (path / "steamapps").is_dir() or (path / "config").is_dir():
        return path
    return None


def parse_library_folders(steam_root: Path) -> list[Path]:
    libs: list[Path] = [steam_root]
    vdf_path = steam_root / "steamapps" / "libraryfolders.vdf"
    if not vdf_path.is_file():
        # Older layout
        alt = steam_root / "config" / "libraryfolders.vdf"
        vdf_path = alt if alt.is_file() else vdf_path
    if not vdf_path.is_file():
        return libs
    try:
        data = vdf_util.load(str(vdf_path))
    except OSError:
        return libs
    # Structure: LibraryFolders { "0" { path "..." } } or "1" "path"
    root = data.get("libraryfolders") or data.get("LibraryFolders") or data
    if not isinstance(root, dict):
        return libs
    seen = {steam_root.resolve()}
    for key, val in root.items():
        path_str: str | None = None
        if isinstance(val, dict):
            path_str = val.get("path") or val.get("Path")
        elif isinstance(val, str) and key.isdigit():
            path_str = val
        if not path_str:
            continue
        p = expand(path_str)
        if p.resolve() in seen:
            continue
        if (p / "steamapps").is_dir() or p.is_dir():
            libs.append(p)
            seen.add(p.resolve())
    return libs


def discover_steam_installs() -> list[SteamInstall]:
    installs: list[SteamInstall] = []

    if native_steam_installed() or any(resolve_root(p) for p in _candidate_native_roots()):
        root = None
        for cand in _candidate_native_roots():
            # Prefer non-flatpak paths for native
            if "com.valvesoftware.Steam" in str(cand):
                continue
            root = resolve_root(cand)
            if root:
                break
        if root:
            installs.append(
                SteamInstall(
                    kind="native",
                    root=root,
                    binary=which("steam"),
                    libraries=parse_library_folders(root),
                )
            )

    if flatpak_steam_installed() or resolve_root(_flatpak_root()):
        root = resolve_root(_flatpak_root())
        if root:
            # Avoid duplicate if only flatpak path was found as native
            if not any(i.root.resolve() == root.resolve() for i in installs):
                installs.append(
                    SteamInstall(
                        kind="flatpak",
                        root=root,
                        binary="flatpak run com.valvesoftware.Steam",
                        libraries=parse_library_folders(root),
                    )
                )

    return installs


def preferred_steam(installs: list[SteamInstall] | None = None) -> SteamInstall | None:
    installs = installs if installs is not None else discover_steam_installs()
    if not installs:
        return None
    for i in installs:
        if i.kind == "native":
            return i
    return installs[0]


def find_halo_install(libraries: list[Path]) -> Path | None:
    for lib in libraries:
        game = lib / "steamapps" / "common" / HALO_DIR_NAME
        if game.is_dir():
            return game
    return None


def compatdata_dir(libraries: list[Path], appid: str = HALO_APPID) -> Path | None:
    for lib in libraries:
        d = lib / "steamapps" / "compatdata" / appid
        if d.is_dir():
            return d
    return None


def halo_settings_dir(libraries: list[Path]) -> Path | None:
    cd = compatdata_dir(libraries)
    if not cd:
        return None
    settings = (
        cd
        / "pfx"
        / "drive_c"
        / "users"
        / "steamuser"
        / "AppData"
        / "Local"
        / "HaloInfinite"
        / "Settings"
    )
    return settings if settings.is_dir() else settings  # return path even if missing for checks


def compatibilitytools_dirs(steam: SteamInstall) -> list[Path]:
    dirs = [
        steam.root / "compatibilitytools.d",
        home() / ".steam/root/compatibilitytools.d",
        home() / ".local/share/Steam/compatibilitytools.d",
    ]
    if steam.kind == "flatpak":
        dirs.insert(
            0,
            home()
            / ".var/app/com.valvesoftware.Steam/data/Steam/compatibilitytools.d",
        )
    out: list[Path] = []
    seen: set[Path] = set()
    for d in dirs:
        try:
            r = d.resolve()
        except OSError:
            continue
        if r in seen:
            continue
        seen.add(r)
        out.append(d)
    return out
