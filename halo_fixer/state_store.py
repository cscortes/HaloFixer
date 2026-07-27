"""Small persisted state for HaloFixer itself (not Steam/Halo's own config).

Used to detect when Steam has silently reverted a launch-options edit we made
in a previous run — see SolutionsLog.md Entry 35. Steam keeps its own config
cached in memory; if it isn't *fully* quit before/while we edit
``localconfig.vdf`` on disk, it can flush that stale in-memory copy back over
our change the next time it starts or stops, making a successfully-applied
fix look like it "didn't take" on a later ``--check-only`` run.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STATE_DIR = Path.home() / ".local/share/halo_fixer"
STATE_FILE = STATE_DIR / "state.json"


def _load() -> dict[str, Any]:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(data: dict[str, Any]) -> None:
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        pass


def record_launch_options(opts: str, fix_id: str) -> None:
    data = _load()
    data["last_launch_options"] = {
        "value": opts,
        "fix_id": fix_id,
        "written_at": datetime.now(timezone.utc).isoformat(),
    }
    _save(data)


def last_launch_options() -> dict[str, Any] | None:
    entry = _load().get("last_launch_options")
    return entry if isinstance(entry, dict) else None
