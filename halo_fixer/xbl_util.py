"""Xbox Live credential helpers for Halo Infinite Proton prefixes."""

from __future__ import annotations

import re
from pathlib import Path

from halo_fixer.steam_paths import compatdata_dir

_XBL_HEADER = re.compile(
    r"^\[Software\\\\Wine\\\\Credential Manager[^\]]*\]",
    re.IGNORECASE,
)
_XBL_HINT = re.compile(r"xboxlive|xbl[|_]|halowaypoint|playfab\.xbox", re.IGNORECASE)


def find_user_reg(libraries: list[Path]) -> Path | None:
    cd = compatdata_dir(libraries)
    if not cd:
        return None
    path = cd / "pfx" / "user.reg"
    return path if path.is_file() else None


def count_xbl_sections(text: str) -> int:
    count = 0
    for line in text.splitlines():
        if _XBL_HEADER.match(line) and _XBL_HINT.search(line):
            count += 1
    return count


def strip_xbl_credential_sections(text: str) -> tuple[str, int]:
    """Remove Credential Manager sections related to Xbox Live. Returns (new_text, removed)."""
    lines = text.splitlines(keepends=True)
    out: list[str] = []
    i = 0
    removed = 0
    while i < len(lines):
        line = lines[i]
        if _XBL_HEADER.match(line.rstrip("\n")) and _XBL_HINT.search(line):
            removed += 1
            i += 1
            while i < len(lines):
                nxt = lines[i]
                if nxt.startswith("[") and not nxt.startswith("[#"):
                    break
                i += 1
            continue
        out.append(line)
        i += 1
    return "".join(out), removed
