from __future__ import annotations

import difflib
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, field

from besin_sinerji.data import food_repository as repo
from besin_sinerji.text.normalize import fold, normalize_term
from besin_sinerji.text.portion import GRAM_UNITS, UNIT_SYNONYMS, VOLUME_UNITS

MAX_TERM_TOKENS = 5
MAX_UNIT_TOKENS = 2
FUZZY_CUTOFF = 0.85
FUZZY_MIN_LENGTH = 4
CONFIDENCE = {"exact": 1.0, "folded": 0.95, "stem": 0.9}
SUFFIXES = tuple(
    sorted(
        {
            "lerden", "lardan", "leri", "lari", "ler", "lar", "yla", "yle", "la", "le",
            "nin", "nun", "ni", "nu", "yi", "yu", "si", "su", "in", "un", "i", "u",
            "den", "dan", "ten", "tan", "de", "da", "te", "ta", "ye", "ya", "e", "a",
        },
        key=len,
        reverse=True,
    )
)


@dataclass(frozen=True)
class FoodMatch:
    start: int
    length: int
    food_ids: tuple[int, ...]
    method: str
    confidence: float

    @property
    def is_ambiguous(self) -> bool:
        return len(self.food_ids) > 1


@dataclass
class FoodIndex:
    names: dict[int, str]
    portions: dict[int, dict[str, float]]
    exact: dict[str, set[int]] = field(default_factory=dict)
    folded: dict[str, set[int]] = field(default_factory=dict)
    units: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_connection(cls, conn: sqlite3.Connection) -> FoodIndex:
        names = {f.food_id: f.name for f in repo.list_foods(conn)}
        index = cls(names, repo.all_portions(conn))
        for term, food_ids in repo.all_food_terms(conn).items():
            index.add_term(term, food_ids)
        unit_names = {u for p in index.portions.values() for u in p}
        for unit in unit_names:
            index.units[fold(normalize_term(unit))] = unit
        for key, canonical in UNIT_SYNONYMS.items():
            index.units.setdefault(key, canonical)
        for key in (*GRAM_UNITS, *VOLUME_UNITS):
            index.units[key] = key
        return index

    def add_term(self, term: str, food_ids: Sequence[int]) -> None:
        key = normalize_term(term)
        if not key:
            return
        self.exact.setdefault(key, set()).update(food_ids)
        self.folded.setdefault(fold(key), set()).update(food_ids)

    def match_unit(self, tokens: Sequence[str], start: int) -> tuple[str, int] | None:
        for length in range(min(MAX_UNIT_TOKENS, len(tokens) - start), 0, -1):
            key = fold(" ".join(tokens[start : start + length]))
            if key in self.units:
                return self.units[key], length
        return None

    def match_food(self, tokens: Sequence[str], start: int) -> FoodMatch | None:
        for length in range(min(MAX_TERM_TOKENS, len(tokens) - start), 0, -1):
            words = list(tokens[start : start + length])
            found = self._lookup(words)
            if found is not None:
                ids, method = found
                return FoodMatch(start, length, tuple(sorted(ids)), method, CONFIDENCE[method])
        return None

    def fuzzy_food(self, tokens: Sequence[str], start: int) -> FoodMatch | None:
        for length in (2, 1):
            if start + length > len(tokens):
                continue
            key = fold(" ".join(tokens[start : start + length]))
            if len(key) < FUZZY_MIN_LENGTH:
                continue
            close = difflib.get_close_matches(key, self.folded, n=1, cutoff=FUZZY_CUTOFF)
            if close:
                ratio = difflib.SequenceMatcher(None, key, close[0]).ratio()
                return FoodMatch(start, length, tuple(sorted(self.folded[close[0]])), "fuzzy", round(ratio * 0.9, 2))
        return None

    def _lookup(self, words: list[str]) -> tuple[set[int], str] | None:
        phrase = " ".join(words)
        if phrase in self.exact:
            return self.exact[phrase], "exact"
        if fold(phrase) in self.folded:
            return self.folded[fold(phrase)], "folded"
        head = fold(" ".join(words[:-1]))
        for stem in stems(fold(words[-1])):
            key = f"{head} {stem}".strip()
            if key in self.folded:
                return self.folded[key], "stem"
        return None


def stems(word: str) -> list[str]:
    found: list[str] = []
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            stem = word[: -len(suffix)]
            found.append(stem)
            if stem.endswith("g"):
                found.append(stem[:-1] + "k")
    return found
