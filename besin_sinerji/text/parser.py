from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field

from besin_sinerji.data.models import MealItem
from besin_sinerji.data.schema import MEAL_TEXT_MAX_LENGTH
from besin_sinerji.text.estimate import (
    DESCRIPTORS,
    MEASURED,
    FoodEstimate,
    estimate_label,
    estimate_note,
    modifier_root,
    split_portion,
)
from besin_sinerji.text.matching import POSSESSIVE_ENDINGS, FoodIndex, FoodMatch
from besin_sinerji.text.normalize import fold, normalize, split_segments, turkish_lower
from besin_sinerji.text.portion import DERIVED_REASON, VAGUE_WORDS, Portion, parse_quantity, resolve_portion

CLARIFY_BELOW = 0.9
EXAMPLE_UNITS = ("porsiyon", "kase", "çay bardağı", "su bardağı", "dilim", "adet")
MEAL_TIME_PREFIXES = (
    ("kahvalti", "breakfast"),
    ("sabah", "breakfast"),
    ("ogle", "lunch"),
    ("aksam", "dinner"),
    ("ara ogun", "snack"),
    ("atistir", "snack"),
)
STOPWORDS = {
    "yedim", "yedik", "yiyorum", "yiyecegim", "ictim", "ictik", "iciyorum", "aldim", "tukettim",
    "de", "da", "ayrica", "sonra", "once", "bugun", "dun", "ben", "olarak", "kadar", "yaklasik",
    "civari", "civarinda", "tahminen", "ogun", "ogunde", "ogunu", "yemek", "yemegi", "yemeginde",
    "yemekte", "icin", "bir", "tane", "yaninda", "yanina", "ustune", "uzerine", "icine", "icinde",
} | DESCRIPTORS
RANGE = re.compile(r"\b(\d{1,2})\s*[-–]\s*(\d{1,2})\b(?![.,/]\d)")
JOINED_MODIFIERS = re.compile(r"(\w+l[ıiuü]) ve (?=\w+l[ıiuü]\b)")

ADD_REQUEST = re.compile(r"\b(?:ekler(?=\s+mi)|ekle(?!r(?!m))\w*)(?:\s+mi\w*)?")


@dataclass(frozen=True)
class ParsedItem:
    text: str
    food_id: int | None
    food_name: str | None
    candidates: tuple[tuple[int, str], ...]
    match_method: str
    match_confidence: float
    quantity: float | None
    unit: str | None
    amount_g: float | None
    portion_status: str
    portion_note: str | None
    portion_reason: str | None = None
    written: str = ""
    known_units: tuple[str, ...] = ()
    label: str = ""
    value_basis: str = MEASURED
    estimate: FoodEstimate | None = None
    estimate_text: str | None = None
    leads: bool = True
    ingredients: tuple[str, ...] = ()

    @property
    def display_name(self) -> str | None:
        return self.label or self.food_name

    @property
    def needs_clarification(self) -> bool:
        return self.food_id is None or self.portion_status == "unknown" or self.match_confidence < CLARIFY_BELOW

    @property
    def warnings(self) -> tuple[str, ...]:
        messages: list[str] = []
        if self.food_id is None:
            names = ", ".join(n for _, n in self.candidates)
            messages.append(f"'{self.written}' birden fazla gıdaya uyuyor: {names}. Hangisini kastettin? Netleşene kadar hesaba katılmadı.")
            return tuple(messages)
        if self.match_method == "fuzzy":
            messages.append(f"'{self.written}' yazdın, '{self.food_name}' olarak anladım. Doğru mu?")
        message = _portion_warning(self) if self.leads else None
        if message:
            messages.append(message)
        return tuple(messages)

    @property
    def estimates(self) -> tuple[str, ...]:
        if not self.leads or self.amount_g is None:
            return ()
        messages = [self.estimate_text] if self.estimate_text else []
        if self.portion_reason == DERIVED_REASON:
            messages.append(f"{_capitalize(self.estimate.phrase if self.estimate else self.food_name)}: {self.portion_note}")
        return tuple(messages)

    def to_meal_item(self) -> MealItem:
        if self.food_id is None:
            raise ValueError(f"'{self.text}' için gıda netleşmedi")
        return MealItem(
            food_id=self.food_id,
            matched_text=self.text,
            portion_status=self.portion_status,
            match_confidence=self.match_confidence,
            amount_g=self.amount_g,
            portion_note=" ".join(t for t in (self.portion_note, self.estimate_text) if t) or None,
            food_name=self.display_name,
        )


@dataclass(frozen=True)
class MealParse:
    raw_text: str
    meal_time: str
    items: tuple[ParsedItem, ...]
    unrecognized: tuple[str, ...] = ()

    @property
    def needs_clarification(self) -> bool:
        return bool(self.unrecognized) or any(i.needs_clarification for i in self.items)

    @property
    def warnings(self) -> tuple[str, ...]:
        messages = [w for item in self.items for w in item.warnings]
        messages.extend(f"'{word}' ifadesini tanıyamadım; hesaba katılmadı." for word in self.unrecognized)
        return tuple(messages)

    @property
    def estimates(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(e for item in self.items for e in item.estimates))


@dataclass
class _Pending:
    tokens: list[str] = field(default_factory=list)
    quantity: float | None = None
    unit: str | None = None
    vague: str | None = None

    @property
    def empty(self) -> bool:
        return self.quantity is None and self.unit is None and self.vague is None


@dataclass
class _Draft:
    match: FoodMatch
    words: list[str]
    pending: _Pending
    trailing: bool = False


def detect_meal_time(text: str) -> str:
    folded = fold(normalize(text))
    words = folded.split()
    for prefix, meal_time in MEAL_TIME_PREFIXES:
        found = prefix in folded if " " in prefix else any(w.startswith(prefix) for w in words)
        if found:
            return meal_time
    return "unknown"


def _simplify(text: str) -> str:
    averaged = RANGE.sub(lambda m: f"{(int(m.group(1)) + int(m.group(2))) / 2:g}", turkish_lower(text))
    return JOINED_MODIFIERS.sub(r"\1 ", averaged)


def _is_meal_time_word(word: str) -> bool:
    return any(word.startswith(prefix) for prefix, _ in MEAL_TIME_PREFIXES if " " not in prefix)


def parse_meal(source: sqlite3.Connection | FoodIndex, text: str) -> MealParse:
    if not text or not text.strip():
        raise ValueError("Öğün metni boş olamaz")
    if len(text.strip()) > MEAL_TEXT_MAX_LENGTH:
        raise ValueError(f"Öğün metni en fazla {MEAL_TEXT_MAX_LENGTH} karakter olabilir")
    index = source if isinstance(source, FoodIndex) else FoodIndex.from_connection(source)
    items: list[ParsedItem] = []
    unrecognized: list[str] = []
    for segment in split_segments(ADD_REQUEST.sub(" ", _simplify(text))):
        drafts, unknown = _scan(index, _reorder_modifiers(index, segment.split()))
        items.extend(part for d in drafts for part in _build(index, d))
        unrecognized.extend(unknown)
    return MealParse(text.strip(), detect_meal_time(text), tuple(items), tuple(dict.fromkeys(unrecognized)))


def _reorder_modifiers(index: FoodIndex, tokens: list[str]) -> list[str]:
    for i, token in enumerate(tokens):
        if not modifier_root(fold(token)) or index.match_food(tokens, i) is not None:
            continue
        quantity = parse_quantity(tokens, i + 1) if i + 1 < len(tokens) else None
        if quantity is None:
            continue
        end = i + 1 + quantity[1]
        unit = index.match_unit(tokens, end)
        end += unit[1] if unit else 0
        if end < len(tokens) and index.match_food(tokens, end) is not None:
            return [*tokens[:i], *tokens[i + 1 : end], token, *tokens[end:]]
    return tokens


def _scan(index: FoodIndex, tokens: list[str]) -> tuple[list[_Draft], list[str]]:
    drafts: list[_Draft] = []
    unknown: list[str] = []
    pending = _Pending()
    lead: list[str] = []
    previous_was_quantity = False
    i = 0
    while i < len(tokens):
        word = fold(tokens[i])
        if _is_meal_time_word(word) or (word == "ara" and i + 1 < len(tokens) and fold(tokens[i + 1]).startswith("ogun")):
            i += 2 if word == "ara" else 1
            previous_was_quantity = False
            continue
        if word == "bir" and i + 1 < len(tokens) and fold(tokens[i + 1]) in {"de", "da"}:
            i += 2
            continue
        quantity = parse_quantity(tokens, i)
        unit = index.match_unit(tokens, i)
        food = index.match_food(tokens, i)
        if food is not None:
            food = index.match_compound(tokens, i) or food
        elif quantity is None and word not in STOPWORDS:
            food = index.match_estimate(tokens, i)
        food_len = food.length if food else 0
        unit_len = unit[1] if unit else 0
        quantity_len = quantity[1] if quantity else 0
        if quantity and pending.quantity is not None and drafts and drafts[-1].pending.empty:
            drafts[-1].pending = pending
            drafts[-1].trailing = True
            pending = _Pending()
        if quantity and quantity_len >= max(food_len, unit_len) and pending.quantity is None:
            pending.quantity = quantity[0]
            pending.tokens.extend(tokens[i : i + quantity_len])
            i += quantity_len
            previous_was_quantity = True
            continue
        if unit and (unit_len > food_len or (unit_len == food_len and previous_was_quantity)) and pending.unit is None:
            pending.unit = unit[0]
            pending.tokens.extend(tokens[i : i + unit_len])
            i += unit_len
            previous_was_quantity = False
            continue
        if food is None and word in VAGUE_WORDS:
            pending.vague = tokens[i]
            pending.tokens.append(tokens[i])
            i += 1
            continue
        if food is None and word not in STOPWORDS:
            food = index.fuzzy_food(tokens, i)
        if food is not None and not food.food_ids:
            unknown.append(" ".join(tokens[i : i + food.length]))
            i += food.length
            previous_was_quantity = False
            continue
        if food is not None:
            words = list(tokens[food.start : food.start + food.length])
            food = index.with_default(food, words)
            if lead and _names_a_kind(food, words):
                food = index.with_unknown_words(food, lead, words)
                del unknown[-len(lead) :]
                words = [*lead, *words]
                if not food.food_ids:
                    unknown.append(" ".join(words))
                    i += food.length
                    lead = []
                    previous_was_quantity = False
                    continue
            drafts.append(_Draft(food, words, pending))
            pending = _Pending()
            lead = []
            i += food.length
            previous_was_quantity = False
            continue
        if word not in STOPWORDS:
            unknown.append(tokens[i])
            if not pending.empty:
                lead.append(tokens[i])
        i += 1
        previous_was_quantity = False
    if not pending.empty and drafts and drafts[-1].pending.empty:
        drafts[-1].pending = pending
        drafts[-1].trailing = True
    elif not pending.empty and pending.tokens and not unknown:
        unknown.append(" ".join(pending.tokens))
    return drafts, unknown


def _names_a_kind(match: FoodMatch, words: list[str]) -> bool:
    if match.is_ambiguous or not fold(words[-1]).endswith(POSSESSIVE_ENDINGS):
        return False
    return match.method == "stem" or match.estimate is not None and not match.estimate.fillings


def _build(index: FoodIndex, draft: _Draft) -> list[ParsedItem]:
    match = draft.match
    pending = draft.pending
    food_id = None if match.is_ambiguous else match.food_ids[0]
    portion_food = match.estimate.portion_food_id if match.estimate else food_id
    portions = None if portion_food is None else index.portions.get(portion_food, {})
    derived = None if portion_food is None else index.measures(portion_food)
    portion = resolve_portion(pending.quantity, pending.unit, portions, pending.vague, derived)
    parts = draft.words + pending.tokens if draft.trailing else pending.tokens + draft.words
    text = " ".join(parts)
    return build_items(
        index,
        match,
        portion,
        text=text,
        written=" ".join(draft.words),
        quantity=pending.quantity,
        unit=pending.unit,
        known_units=tuple(sorted(portions or {})),
    )


def build_items(
    index: FoodIndex,
    match: FoodMatch,
    portion: Portion,
    text: str,
    written: str,
    quantity: float | None,
    unit: str | None,
    known_units: tuple[str, ...],
) -> list[ParsedItem]:
    estimate = match.estimate
    if match.is_ambiguous:
        parts: tuple[tuple[int | None, float], ...] = ((None, 1.0),)
    else:
        parts = estimate.parts if estimate else ((match.food_ids[0], 1.0),)
    items = []
    for position, (food_id, share) in enumerate(parts):
        amount = split_portion(portion, share)
        name = None if food_id is None else index.names[food_id]
        candidate_ids = match.food_ids if food_id is None else (food_id,)
        items.append(
            ParsedItem(
                text=text,
                food_id=food_id,
                food_name=name,
                candidates=tuple((i, index.names[i]) for i in candidate_ids),
                match_method="ambiguous" if food_id is None else match.method,
                match_confidence=match.confidence,
                quantity=quantity,
                unit=unit,
                amount_g=amount.amount_g,
                portion_status=amount.status,
                portion_note=amount.note,
                portion_reason=amount.reason,
                written=written,
                known_units=known_units,
                label="" if name is None else estimate_label(estimate, name),
                value_basis=index.basis.get(food_id, MEASURED),
                estimate=estimate,
                estimate_text=estimate_note(estimate, index.names) if estimate else None,
                leads=position == 0,
                ingredients=() if food_id is None else index.main_ingredients(food_id),
            )
        )
    return items


def _capitalize(text: str) -> str:
    if not text:
        return text
    head = "İ" if text[0] == "i" else "I" if text[0] == "ı" else text[0].upper()
    return head + text[1:]


def _units_hint(item: ParsedItem) -> str:
    if not item.known_units:
        return "gram olarak yazabilirsin (ör. 100 g)"
    return f"şu ölçülerden biriyle ya da gram olarak yazabilirsin: {', '.join(item.known_units)}"


def _portion_warning(item: ParsedItem) -> str | None:
    name = item.estimate.phrase if item.estimate else item.food_name
    if item.portion_reason == "no_amount":
        unit = next((u for u in EXAMPLE_UNITS if u in item.known_units), item.known_units[0] if item.known_units else None)
        example = f"1 {unit} {name}" if unit else f"100 g {name}"
        return f"{_capitalize(name)} için miktar yazmadın, bu yüzden hesaba katılmadı. Ne kadar olduğunu eklersen hesaplarım (ör. '{example}')."
    if item.portion_reason == "vague":
        return f"'{item.text}' ifadesindeki miktar belirsiz, bu yüzden {name} hesaba katılmadı. Yaklaşık miktarı {_units_hint(item)}."
    if item.portion_reason == "unknown_unit":
        return f"{_capitalize(name)} için '{item.unit}' ölçüsünü grama çeviremedim, bu yüzden hesaba katılmadı. Miktarı {_units_hint(item)}."
    if item.portion_reason == "no_count_unit":
        return f"{_capitalize(name)} için yalnızca sayı yazdın ama hangi ölçü olduğunu bilemedim, bu yüzden hesaba katılmadı. Miktarı {_units_hint(item)}."
    return None
