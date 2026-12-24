from __future__ import annotations

import difflib
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from statistics import median

from besin_sinerji.data import family_repository
from besin_sinerji.data import food_repository as repo
from besin_sinerji.data.models import FoodFamily
from besin_sinerji.text.estimate import (
    COMPOSED,
    DEFAULT,
    DESCRIPTORS,
    GENERIC,
    MAX_MODIFIERS,
    MEASURED,
    SIMILAR,
    UNRESOLVED,
    VALUE_BASIS,
    FoodEstimate,
    is_modifier,
    modifier_root,
    without_root,
)
from besin_sinerji.text.normalize import fold, normalize_term
from besin_sinerji.text.portion import GRAM_UNITS, PIECE_UNITS, UNIT_SYNONYMS, VOLUME_UNITS, derived_measures

MAX_TERM_TOKENS = 5
MAX_UNIT_TOKENS = 3
TYPICAL_UNITS = {"kase", "porsiyon", "tabak", "yemek kaşığı", "su bardağı", "çay bardağı", "kupa", "avuç"}
TYPICAL_MIN_FOODS = 5
TYPICAL_MAX_SPREAD = 2.0
POSSESSIVE_ENDINGS = ("i", "u")
NOT_A_BASE = {"su"}
HIDDEN_INGREDIENTS = {"su", "tuz"}
MAIN_INGREDIENTS = 4
NOT_A_FILLING = {"süt", "toz şeker", "su", "çiğ yumurta", "tuz"}
FUZZY_CUTOFF = 0.85
FUZZY_MIN_LENGTH = 4
WORD_CUTOFF = 0.8
CONFIDENCE = {"exact": 1.0, "folded": 0.95, "stem": 0.9}
SUFFIXES = tuple(
    sorted(
        {
            "ndan", "nden", "indan", "inden", "undan", "unden", "lerden", "lardan", "leri", "lari", "ler", "lar", "yla", "yle", "la", "le",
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
    estimate: FoodEstimate | None = None

    @property
    def is_ambiguous(self) -> bool:
        return self.estimate is None and len(self.food_ids) > 1


@dataclass
class FoodIndex:
    names: dict[int, str]
    portions: dict[int, dict[str, float]]
    exact: dict[str, set[int]] = field(default_factory=dict)
    folded: dict[str, set[int]] = field(default_factory=dict)
    units: dict[str, str] = field(default_factory=dict)
    categories: dict[int, str] = field(default_factory=dict)
    basis: dict[int, str] = field(default_factory=dict)
    typical: dict[str, dict[str, float]] = field(default_factory=dict)
    families: dict[str, FoodFamily] = field(default_factory=dict)
    defaults: dict[str, int] = field(default_factory=dict)
    unordered: dict[tuple[str, ...], set[int]] = field(default_factory=dict)
    contents: dict[int, tuple[int, ...]] = field(default_factory=dict)

    @classmethod
    def from_connection(cls, conn: sqlite3.Connection) -> FoodIndex:
        foods = repo.list_foods(conn)
        index = cls({f.food_id: f.name for f in foods}, repo.all_portions(conn))
        index.categories = {f.food_id: f.category for f in foods}
        index.basis = {f.food_id: VALUE_BASIS.get(f.source, MEASURED) for f in foods}
        index.contents = family_repository.recipe_contents(conn)
        index.typical = typical_portions(index.categories, index.portions)
        for family in family_repository.list_families(conn):
            for term in family.terms:
                index.families[fold(normalize_term(term))] = family
        for term, food_id in family_repository.term_defaults(conn).items():
            index.defaults[fold(normalize_term(term))] = food_id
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
        words = tuple(sorted(fold(key).split()))
        if len(words) > 1:
            self.unordered.setdefault(words, set()).update(food_ids)

    def measures(self, food_id: int) -> dict[str, tuple[float, str]]:
        portions = self.portions.get(food_id, {})
        category = self.categories.get(food_id, "")
        typical = {} if any(p in portions for p in PIECE_UNITS) else self.typical.get(category, {})
        return derived_measures(portions, category, typical)

    def main_ingredients(self, food_id: int) -> tuple[str, ...]:
        names = [self.names[i] for i in self.contents.get(food_id, ())]
        return tuple(n for n in names if n not in HIDDEN_INGREDIENTS)[:MAIN_INGREDIENTS]

    def ingredient(self, food_id: int, root: str) -> str | None:
        names = (self.names[i] for i in self.contents.get(food_id, ()))
        return next((n for n in names if root in fold(n).split()), None)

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

    def match_estimate(self, tokens: Sequence[str], start: int) -> FoodMatch | None:
        modifiers: list[str] = []
        position = start
        while position < len(tokens) and len(modifiers) < MAX_MODIFIERS:
            word = fold(tokens[position])
            if is_modifier(word):
                modifiers.append(tokens[position])
            elif not (modifiers and word in DESCRIPTORS):
                break
            position += 1
        if modifiers:
            return self._modified_dish(tokens, start, position, modifiers)
        return self.match_compound(tokens, start) or self._generic_dish(tokens, start)

    def with_unknown_words(self, match: FoodMatch, unknown: Sequence[str], words: Sequence[str]) -> FoodMatch:
        family = self._family(words)
        phrase = " ".join([*unknown, *words])
        if family is not None and family.filling_categories and family.filling_share is None:
            return FoodMatch(match.start, match.length, (), UNRESOLVED, 0.0)
        base = family.portion_food_id if family is not None else match.food_ids[0]
        estimate = FoodEstimate(SIMILAR, phrase, base, base, ignored=tuple(unknown))
        return self._estimated(match.start, match.length, estimate)

    def with_default(self, match: FoodMatch, words: Sequence[str]) -> FoodMatch:
        if not match.is_ambiguous:
            return match
        key = fold(normalize_term(" ".join(words)))
        chosen = next((self.defaults[k] for k in (key, *stems(key)) if k in self.defaults), None)
        if chosen not in match.food_ids:
            return match
        others = tuple(i for i in match.food_ids if i != chosen)
        estimate = FoodEstimate(DEFAULT, " ".join(words), chosen, chosen, alternatives=others)
        return self._estimated(match.start, match.length, estimate)

    def match_phrase(self, words: Sequence[str]) -> FoodMatch | None:
        kept = [w for w in words if fold(w) not in DESCRIPTORS] or list(words)
        match = self.match_food(kept, 0)
        if match is not None and match.length == len(kept):
            return self.with_default(match, kept)
        match = self.match_estimate(kept, 0)
        return match if match is not None and match.food_ids and match.length == len(kept) else None

    @staticmethod
    def _estimated(start: int, length: int, estimate: FoodEstimate) -> FoodMatch:
        return FoodMatch(start, length, (estimate.base_id,), estimate.kind, estimate.confidence, estimate)

    def _family(self, words: Sequence[str]) -> FoodFamily | None:
        key = fold(" ".join(words))
        if key in self.families:
            return self.families[key]
        head = fold(" ".join(words[:-1]))
        return next(
            (self.families[k] for k in (f"{head} {s}".strip() for s in stems(fold(words[-1]))) if k in self.families),
            None,
        )

    def _head(self, tokens: Sequence[str], start: int) -> tuple[int, FoodFamily | None, FoodMatch | None] | None:
        if start >= len(tokens):
            return None
        match = self.match_food(tokens, start)
        for length in (2, 1):
            if start + length <= len(tokens) and (match is None or length >= match.length):
                family = self._family(tokens[start : start + length])
                if family is not None:
                    return length, family, match if match is not None and match.length == length else None
        if match is None:
            close = difflib.get_close_matches(fold(tokens[start]), self.families, n=1, cutoff=FUZZY_CUTOFF)
            if close:
                return 1, self.families[close[0]], None
            match = self.fuzzy_food(tokens, start)
        return None if match is None else (match.length, None, match)

    def _filling(self, word: str, fuzzy: bool) -> int | None:
        match = self.fuzzy_food([word], 0) if fuzzy else self.match_food([word], 0)
        if match is None:
            return None
        return self.with_default(match, [word]).food_ids[0] if len(match.food_ids) == 1 or fold(word) in self.defaults else None

    def _modified_dish(
        self, tokens: Sequence[str], start: int, head_start: int, modifiers: list[str]
    ) -> FoodMatch | None:
        head = self._head(tokens, head_start)
        if head is None:
            return None
        length, family, match = head
        end = head_start + length
        head_words = list(tokens[head_start:end])
        known = self._same_words([*modifiers, *head_words])
        if known is not None:
            return FoodMatch(start, end - start, tuple(sorted(known)), "folded", CONFIDENCE["folded"])
        for extra in modifiers:
            root = modifier_root(fold(extra))
            dish = self._same_words([*(m for m in modifiers if m != extra), *head_words]) if root else None
            if dish and len(dish) == 1 and self.ingredient(next(iter(dish)), root):
                return FoodMatch(start, end - start, tuple(dish), "folded", CONFIDENCE["folded"])
        roots = [modifier_root(fold(m)) for m in modifiers]
        fillings = {m: self._filling(r, False) if r else None for m, r in zip(modifiers, roots)}
        removes = match is not None and any(
            self.ingredient(match.food_ids[0], r) for m in modifiers if (r := without_root(fold(m)))
        )
        if not removes and any(f is None for f in fillings.values()) or (match is None and self._family(head_words) is None):
            typo = self._close_phrase([*modifiers, *head_words])
            if typo is not None:
                return FoodMatch(start, end - start, *typo)
        for modifier, root in zip(modifiers, roots):
            if fillings[modifier] is None and root:
                fillings[modifier] = self._filling(root, True)
        phrase = " ".join([*modifiers, *head_words])
        return self._estimate_dish(start, end - start, phrase, family, match, head_words, fillings)

    def match_compound(self, tokens: Sequence[str], start: int) -> FoodMatch | None:
        first = self.match_food(tokens, start)
        if first is None or start + first.length >= len(tokens):
            return None
        head_start = start + first.length
        if not fold(tokens[head_start]).endswith(POSSESSIVE_ENDINGS) or self.match_unit(tokens, head_start):
            return None
        head = self._head(tokens, head_start)
        if head is None:
            return None
        length, family, match = head
        if match is not None and match.method != "stem" and family is None:
            return None
        end = head_start + length
        if match is not None and self._both_drinks(first, match):
            return FoodMatch(start, end - start, first.food_ids, first.method, first.confidence)
        words = list(tokens[start:end])
        head_words = list(tokens[head_start:end])
        name = " ".join(tokens[start:head_start])
        filling = self.with_default(first, name.split()).food_ids[0]
        return self._estimate_dish(start, end - start, " ".join(words), family, match, head_words, {name: filling})

    def _both_drinks(self, first: FoodMatch, second: FoodMatch) -> bool:
        return all(self.categories[i] == "icecek" for i in (*first.food_ids, *second.food_ids))

    def _generic_dish(self, tokens: Sequence[str], start: int) -> FoodMatch | None:
        for length in (2, 1):
            if start + length > len(tokens):
                continue
            family = self._family(tokens[start : start + length])
            if family is not None:
                phrase = " ".join(tokens[start : start + length])
                estimate = FoodEstimate(GENERIC, phrase, family.portion_food_id, family.portion_food_id)
                return self._estimated(start, length, estimate)
        return None

    def _estimate_dish(
        self,
        start: int,
        length: int,
        phrase: str,
        family: FoodFamily | None,
        match: FoodMatch | None,
        head_words: Sequence[str],
        fillings: dict[str, int | None],
    ) -> FoodMatch | None:
        if family is None:
            if match is None:
                return None
            match = self.with_default(match, head_words)
            if match.is_ambiguous or self.names[match.food_ids[0]] in NOT_A_BASE:
                return None
            base = match.food_ids[0]
            ignored, kept = self._not_in_recipe(base, fillings)
            if not ignored and not kept:
                return FoodMatch(start, length, (base,), "folded", CONFIDENCE["folded"], match.estimate)
            return self._estimated(start, length, FoodEstimate(SIMILAR, phrase, base, base, ignored=ignored, kept=kept))
        usable = {
            name: food_id
            for name, food_id in fillings.items()
            if food_id is not None
            and self.categories[food_id] in family.filling_categories
            and self.names[food_id] not in NOT_A_FILLING
        }
        if family.filling_share is None:
            if family.filling_categories and not usable:
                return FoodMatch(start, length, (), UNRESOLVED, 0.0)
            base = family.portion_food_id
            ignored, kept = self._not_in_recipe(base, fillings)
            estimate = FoodEstimate(SIMILAR, phrase, base, base, ignored=ignored, kept=kept)
            return self._estimated(start, length, estimate)
        ignored = tuple(name for name in fillings if name not in usable)
        shares: dict[int, float] = defaultdict(float)
        for food_id in usable.values():
            shares[food_id] += family.filling_share / len(usable)
        estimate = FoodEstimate(
            COMPOSED if shares else SIMILAR,
            phrase,
            family.base_food_id if shares else family.portion_food_id,
            family.portion_food_id,
            tuple(shares.items()),
            ignored,
            family.share_source if shares else None,
        )
        return self._estimated(start, length, estimate)

    def _not_in_recipe(self, base: int, words: Iterable[str]) -> tuple[tuple[str, ...], tuple[str, ...]]:
        ignored: list[str] = []
        kept: list[str] = []
        for word in words:
            removed = without_root(fold(word))
            found = self.ingredient(base, removed or modifier_root(fold(word)) or fold(word))
            if found is None:
                ignored.append(word)
            elif removed:
                kept.append(found)
        return tuple(ignored), tuple(kept)

    def _same_words(self, words: Sequence[str]) -> set[int] | None:
        folded = [fold(w) for w in words]
        for last in (folded[-1], *stems(folded[-1])):
            found = self.unordered.get(tuple(sorted([*folded[:-1], last])))
            if found:
                return found
        return None

    def _close_phrase(self, words: Sequence[str]) -> tuple[tuple[int, ...], str, float] | None:
        key = fold(" ".join(words))
        close = difflib.get_close_matches(key, [t for t in self.folded if " " in t], n=1, cutoff=FUZZY_CUTOFF)
        if not close:
            return None
        pairs = list(zip(key.split(), close[0].split()))
        if len(key.split()) != len(close[0].split()) or any(
            difflib.SequenceMatcher(None, a, b).ratio() < WORD_CUTOFF or bool(without_root(a)) != bool(without_root(b))
            for a, b in pairs
        ):
            return None
        ratio = difflib.SequenceMatcher(None, key, close[0]).ratio()
        return tuple(sorted(self.folded[close[0]])), "fuzzy", round(ratio * 0.9, 2)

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


def typical_portions(
    categories: dict[int, str], portions: dict[int, dict[str, float]]
) -> dict[str, dict[str, float]]:
    found: dict[tuple[str, str], list[float]] = defaultdict(list)
    for food_id, measures in portions.items():
        for unit, grams in measures.items():
            if unit in TYPICAL_UNITS and not any(p in measures for p in PIECE_UNITS):
                found[categories[food_id], unit].append(grams)
    typical: dict[str, dict[str, float]] = defaultdict(dict)
    for (category, unit), grams in found.items():
        if len(grams) >= TYPICAL_MIN_FOODS and max(grams) / min(grams) <= TYPICAL_MAX_SPREAD:
            typical[category][unit] = float(median(grams))
    return dict(typical)


def stems(word: str) -> list[str]:
    found: list[str] = []
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            stem = word[: -len(suffix)]
            found.append(stem)
            if stem.endswith("g"):
                found.append(stem[:-1] + "k")
    return found
