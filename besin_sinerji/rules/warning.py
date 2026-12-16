from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class HealthWarning:
    kind: str
    severity: str
    message: str
    foods: tuple[str, ...] = ()
    code: str | None = None
    source_ids: tuple[int, ...] = ()
