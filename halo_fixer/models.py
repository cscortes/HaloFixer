"""Shared data models for HaloFixer checks and fixes."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable


class Severity(str, Enum):
    OK = "OK"
    INFO = "INFO"
    WARN = "WARN"
    FAIL = "FAIL"


@dataclass
class CheckResult:
    id: str
    section: str
    severity: Severity
    message: str
    details: str = ""
    fix_id: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "section": self.section,
            "severity": self.severity.value,
            "message": self.message,
            "details": self.details,
            "fix_id": self.fix_id,
            "meta": self.meta,
        }


@dataclass
class Fix:
    id: str
    title: str
    description: str
    apply: Callable[[], tuple[bool, str]]
    requires_steam_closed: bool = False
    auto_with_all: bool = True
    packages: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "requires_steam_closed": self.requires_steam_closed,
            "auto_with_all": self.auto_with_all,
            "packages": self.packages,
        }


@dataclass
class DiagnosisContext:
    """Shared state collected while running checks; used by later checks and fixes."""

    results: list[CheckResult] = field(default_factory=list)
    fixes: dict[str, Fix] = field(default_factory=dict)
    verdicts: dict[str, str] = field(default_factory=dict)
    meta: dict[str, Any] = field(default_factory=dict)

    def add(self, result: CheckResult) -> CheckResult:
        self.results.append(result)
        return result

    def register_fix(self, fix: Fix) -> None:
        self.fixes[fix.id] = fix

    def set_verdict(self, key: str, value: str) -> None:
        self.verdicts[key] = value
