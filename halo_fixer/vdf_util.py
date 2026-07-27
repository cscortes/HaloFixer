"""Minimal Valve VDF (KeyValues) reader/writer for Steam configs.

Supports the common nested brace form used by config.vdf / localconfig.vdf.
Not a full VDF implementation — enough for CompatToolMapping and LaunchOptions.
"""

from __future__ import annotations

import re
from typing import Any


Token = tuple[str, str]  # (kind, value) kind in string, brace_open, brace_close


def _tokenize(text: str) -> list[Token]:
    tokens: list[Token] = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c in " \t\r\n":
            i += 1
            continue
        if c == "{":
            tokens.append(("brace_open", "{"))
            i += 1
            continue
        if c == "}":
            tokens.append(("brace_close", "}"))
            i += 1
            continue
        if c == '"':
            i += 1
            buf: list[str] = []
            while i < n:
                if text[i] == "\\" and i + 1 < n:
                    buf.append(text[i + 1])
                    i += 2
                    continue
                if text[i] == '"':
                    i += 1
                    break
                buf.append(text[i])
                i += 1
            tokens.append(("string", "".join(buf)))
            continue
        # bare word
        m = re.match(r"[^\s{}\"]+", text[i:])
        if m:
            tokens.append(("string", m.group(0)))
            i += len(m.group(0))
            continue
        i += 1
    return tokens


def loads(text: str) -> dict[str, Any]:
    tokens = _tokenize(text)
    idx = 0

    def parse_object() -> dict[str, Any]:
        nonlocal idx
        obj: dict[str, Any] = {}
        while idx < len(tokens):
            kind, val = tokens[idx]
            if kind == "brace_close":
                idx += 1
                return obj
            if kind != "string":
                idx += 1
                continue
            key = val
            idx += 1
            if idx >= len(tokens):
                break
            nkind, nval = tokens[idx]
            if nkind == "brace_open":
                idx += 1
                obj[key] = parse_object()
            elif nkind == "string":
                obj[key] = nval
                idx += 1
            else:
                idx += 1
        return obj

    # Optional root key wrapping
    root: dict[str, Any] = {}
    while idx < len(tokens):
        kind, val = tokens[idx]
        if kind != "string":
            idx += 1
            continue
        key = val
        idx += 1
        if idx < len(tokens) and tokens[idx][0] == "brace_open":
            idx += 1
            root[key] = parse_object()
        elif idx < len(tokens) and tokens[idx][0] == "string":
            root[key] = tokens[idx][1]
            idx += 1
    return root


def dumps(obj: dict[str, Any], indent: int = 0) -> str:
    lines: list[str] = []
    pad = "\t" * indent

    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace('"', '\\"')

    for key, value in obj.items():
        if isinstance(value, dict):
            lines.append(f'{pad}"{esc(str(key))}"')
            lines.append(f"{pad}{{")
            nested = dumps(value, indent + 1)
            if nested:
                lines.append(nested)
            lines.append(f"{pad}}}")
        else:
            lines.append(f'{pad}"{esc(str(key))}"\t\t"{esc(str(value))}"')
    return "\n".join(lines)


def load(path: str) -> dict[str, Any]:
    with open(path, encoding="utf-8", errors="replace") as f:
        return loads(f.read())


def dump(path: str, obj: dict[str, Any]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write(dumps(obj))
        f.write("\n")


def dig(obj: dict[str, Any], *keys: str) -> Any:
    cur: Any = obj
    for k in keys:
        if not isinstance(cur, dict) or k not in cur:
            return None
        cur = cur[k]
    return cur


def ensure_path(obj: dict[str, Any], *keys: str) -> dict[str, Any]:
    cur = obj
    for k in keys:
        nxt = cur.get(k)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[k] = nxt
        cur = nxt
    return cur
