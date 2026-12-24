from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from besin_sinerji.text.portion import Portion

SIMILAR = "similar"
COMPOSED = "composed"
GENERIC = "generic"
DEFAULT = "default"
UNRESOLVED = "unresolved"
ESTIMATE_CONFIDENCE = {DEFAULT: 0.8, SIMILAR: 0.7, COMPOSED: 0.7, GENERIC: 0.6}

MEASURED = "measured"
RECIPE = "recipe"
DERIVED = "derived"
VALUE_BASIS = {"Tarif hesaplaması": RECIPE, "Türetilmiş tahmin": DERIVED}

DESCRIPTORS = {
    "ev", "evde", "yapimi", "yapim", "yapilan", "yapilmis", "yaptigi", "yaptigim", "usulu", "usul", "annemin",
    "boy", "boyu", "orta", "annem", "anne", "babaannemin", "anneannemin", "taze", "sicak", "soguk", "sade", "normal", "klasik",
}
MAX_MODIFIERS = 3
MODIFIER = re.compile(r"^(\w{2,})(li|lu)$")
WITHOUT = re.compile(r"^(\w{2,})(siz|suz)$")


@dataclass(frozen=True)
class FoodEstimate:
    kind: str
    phrase: str
    base_id: int
    portion_food_id: int
    fillings: tuple[tuple[int, float], ...] = ()
    ignored: tuple[str, ...] = ()
    share_source: str | None = None
    alternatives: tuple[int, ...] = ()
    kept: tuple[str, ...] = ()

    @property
    def confidence(self) -> float:
        return ESTIMATE_CONFIDENCE[self.kind]

    @property
    def parts(self) -> tuple[tuple[int, float], ...]:
        filled = sum(share for _, share in self.fillings)
        return ((self.base_id, 1.0 - filled), *self.fillings)


def modifier_root(word: str) -> str | None:
    found = MODIFIER.match(word)
    return found.group(1) if found else None


def without_root(word: str) -> str | None:
    found = WITHOUT.match(word)
    return found.group(1) if found else None


def is_modifier(word: str) -> bool:
    return bool(MODIFIER.match(word) or WITHOUT.match(word))


def estimate_note(estimate: FoodEstimate, names: Mapping[int, str]) -> str:
    base = names[estimate.base_id]
    if estimate.kind == DEFAULT:
        others = ", ".join(names[i] for i in estimate.alternatives)
        return f"'{estimate.phrase}' için türünü yazmadın; {base} olarak hesapladım (diğer seçenekler: {others})."
    if estimate.kind == GENERIC:
        return f"'{estimate.phrase}' için türünü yazmadın; {base} değerleriyle tahmin ettim."
    if estimate.kind == COMPOSED:
        shares = " + ".join(f"%{share * 100:.0f} {names[food_id]}" for food_id, share in estimate.parts)
        note = (
            f"'{estimate.phrase}' veri tabanında birebir yok; içeriğinden tahmin ettim: {shares} "
            f"(oran {estimate.share_source} tarifinden)."
        )
    else:
        note = f"'{estimate.phrase}' veri tabanında birebir yok; en yakın karşılık olan {base} değerleriyle tahmin ettim."
    if estimate.kept:
        note += f" Bu tarifte {', '.join(estimate.kept)} var ve çıkarılmadı; değerler bununla birlikte."
    if estimate.ignored:
        note += f" '{', '.join(estimate.ignored)}' kısmının katkısı hesaba katılmadı; miktarıyla ayrıca yazarsan eklerim."
    return note


def estimate_label(estimate: FoodEstimate | None, name: str) -> str:
    if estimate is None or estimate.kind == DEFAULT:
        return name
    return f"{name} ({estimate.phrase} tahmini)"


def split_portion(portion: Portion, share: float) -> Portion:
    if portion.amount_g is None or share == 1.0:
        return portion
    return Portion(round(portion.amount_g * share, 1), "estimated", portion.note, portion.reason)
