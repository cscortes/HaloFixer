"""Report formatting (Markdown for human output; JSON optional)."""

from __future__ import annotations

import json
import sys
from typing import TextIO

from halo_fixer.fix_ids import fix_label, fix_number, numbered_fixes
from halo_fixer.models import CheckResult, DiagnosisContext, Severity


COLORS = {
    Severity.OK: "\033[32m",
    Severity.INFO: "\033[36m",
    Severity.WARN: "\033[33m",
    Severity.FAIL: "\033[31m",
}
RESET = "\033[0m"
BOLD = "\033[1m"


def _use_color(no_color: bool, stream: TextIO) -> bool:
    if no_color:
        return False
    return hasattr(stream, "isatty") and stream.isatty()


def print_report(
    ctx: DiagnosisContext,
    *,
    no_color: bool = False,
    as_json: bool = False,
    stream: TextIO | None = None,
) -> None:
    stream = stream or sys.stdout

    if as_json:
        results = []
        for r in ctx.results:
            d = r.to_dict()
            if r.fix_id:
                d["fix_number"] = fix_number(r.fix_id)
                d["fix_label"] = fix_label(r.fix_id)
            results.append(d)
        payload = {
            "verdicts": ctx.verdicts,
            "meta": {k: v for k, v in ctx.meta.items() if _jsonable(v)},
            "results": results,
            "fixes": [
                {**f.to_dict(), "number": num, "label": fix_label(f.id)}
                for num, f in numbered_fixes(ctx.fixes)
            ],
        }
        print(json.dumps(payload, indent=2, default=str), file=stream)
        return

    color = _use_color(no_color, stream)
    _print_markdown_report(ctx, color=color, stream=stream)


def _print_markdown_report(
    ctx: DiagnosisContext,
    *,
    color: bool,
    stream: TextIO,
) -> None:
    """Emit a well-formed Markdown diagnosis suitable for piping to a file."""
    print("# HaloFixer diagnosis", file=stream)
    print(file=stream)

    if ctx.verdicts:
        print("## Verdicts", file=stream)
        print(file=stream)
        for key, val in ctx.verdicts.items():
            label = key.replace("_", " ").title()
            print(f"- **{label}:** {val}", file=stream)
        print(file=stream)

    sections: list[str] = []
    for r in ctx.results:
        if r.section not in sections:
            sections.append(r.section)

    for section in sections:
        print(f"## {section}", file=stream)
        print(file=stream)
        for r in ctx.results:
            if r.section != section:
                continue
            _print_result_md(r, color=color, stream=stream)
        print(file=stream)

    ordered = numbered_fixes(ctx.fixes) if ctx.fixes else []
    # With --fix, the full catalog is force-registered so selectors resolve;
    # still only *suggest* fixes that diagnosis actually flagged.
    flagged = {r.fix_id for r in ctx.results if r.fix_id}
    if flagged:
        ordered = [(n, f) for n, f in ordered if f.id in flagged]
    if ordered:
        print("## Suggested fixes", file=stream)
        print(file=stream)
        print(
            "These fixes are flagged by the current diagnosis. "
            "Apply with `halo-fixer --fix <id>` or review `halo-fixer --list-fixes`.",
            file=stream,
        )
        print(file=stream)
        for num, fix in ordered:
            optional = " *(optional — not in `--fix-all`)*" if not fix.auto_with_all else ""
            closed = " *(Steam/Halo must be closed)*" if fix.requires_steam_closed else ""
            print(
                f"- **[{fix_label(fix.id)}]** {fix.title}{optional}{closed}",
                file=stream,
            )
            if fix.description:
                print(f"  - {fix.description}", file=stream)
        print(file=stream)


def _severity_tag(r: CheckResult, *, color: bool) -> str:
    sev = r.severity.value
    if r.fix_id:
        plain = f"{sev}, {fix_label(r.fix_id)}"
    else:
        plain = sev
    if color:
        return f"{COLORS.get(r.severity, '')}{plain}{RESET}"
    return plain


def _print_result_md(
    r: CheckResult,
    *,
    color: bool,
    stream: TextIO,
) -> None:
    tag = _severity_tag(r, color=color)
    # Prefer literal brackets in Markdown; wrap the whole tag in backticks when
    # uncolored so pipes to .md stay readable. With color, keep ANSI inside the
    # same visual shape for interactive terminals.
    if color:
        print(f"- **[{tag}]** {r.message}", file=stream)
    else:
        print(f"- **`[{tag}]`** {r.message}", file=stream)
    if r.details:
        lines = list(r.details.splitlines())
        if len(lines) == 1:
            print(f"  - {lines[0]}", file=stream)
        else:
            # Indented fence nests under the list item (GFM)
            print(file=stream)
            print("  ```text", file=stream)
            for line in lines:
                print(f"  {line}", file=stream)
            print("  ```", file=stream)


def _jsonable(v: object) -> bool:
    return isinstance(v, (str, int, float, bool, type(None), list, dict))
