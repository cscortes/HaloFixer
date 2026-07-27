"""Clear Xbox Live / Halo credentials from the Proton wine registry (user.reg)."""

from __future__ import annotations

import shutil
from datetime import datetime, timezone

from halo_fixer.fix_ids import registerable_fix_ids
from halo_fixer.models import DiagnosisContext, Fix
from halo_fixer.steam_paths import preferred_steam
from halo_fixer.util import steam_or_halo_running
from halo_fixer.xbl_util import find_user_reg, strip_xbl_credential_sections


def register(ctx: DiagnosisContext) -> None:
    needed = registerable_fix_ids(ctx)
    if "fix.clear_xbl" not in needed:
        return

    installs = ctx.meta.get("_steam_installs") or []
    steam = preferred_steam(installs) if installs else preferred_steam()
    if not steam:
        return

    def apply_clear() -> tuple[bool, str]:
        running = steam_or_halo_running()
        if running:
            return False, f"Close Steam/Halo first (running: {', '.join(running)})"
        path = find_user_reg(steam.libraries)
        if not path:
            return False, "user.reg not found in Halo compatdata prefix"
        try:
            original = path.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            return False, str(e)
        cleaned, removed = strip_xbl_credential_sections(original)
        if removed == 0:
            return True, "Already clean — no Xbox Live credential sections found"
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        bak = path.with_suffix(path.suffix + f".bak.{ts}")
        shutil.copy2(path, bak)
        print(f"  backup: {bak}")
        path.write_text(cleaned, encoding="utf-8")
        return (
            True,
            f"Removed {removed} Xbox Live credential section(s). "
            "Relaunch Halo and sign in again when prompted.",
        )

    ctx.register_fix(
        Fix(
            id="fix.clear_xbl",
            title="Clear Xbox Live credentials (helps multiplayer load hangs)",
            description=(
                "Backs up and strips xboxlive.com credential blocks from Proton user.reg. "
                "Common fix when Halo hangs near the end of 'loading other players'."
            ),
            apply=apply_clear,
            requires_steam_closed=True,
        )
    )
