from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass, replace

from besin_sinerji.data import condition_repository, label_repository
from besin_sinerji.data.models import Condition, ConditionRule, LabelExplanation, LabelFunction, UserProfile
from besin_sinerji.rules.checks import ALLERGEN_LABELS, SEVERITY_ORDER
from besin_sinerji.rules.conditions import LEVEL_SEVERITY, active_conditions
from besin_sinerji.rules.warning import HealthWarning
from besin_sinerji.text.label import (
    ALLERGEN_TAGS,
    CONTAINS,
    MAY_CONTAIN,
    POSSIBLE_TAGS,
    LabelEntry,
    LabelMatcher,
    parse_label,
)

UNSUITABLE = "unsuitable"
CAUTION = "caution"
OK = "ok"
UNKNOWN = "unknown"
UNSPECIFIED = "unspecified"
EXPLAINED = "explained"
UNREADABLE = "unreadable"
STATUS_LABELS = {
    UNSUITABLE: "Uygun değil",
    CAUTION: "Dikkat",
    OK: "Sorun görünmüyor",
    UNKNOWN: "Kayıtlı bilgimiz yok",
    UNSPECIFIED: "Türü yazmıyor",
    EXPLAINED: "Yapay zekâ açıkladı, doğrulanmadı",
    UNREADABLE: "İçindekiler listesi okunamadı",
}
VERDICT_TEXTS = {
    UNSUITABLE: "Bu üründe profiline uymayan içerikler var.",
    CAUTION: "Bu üründe dikkat etmen gereken içerikler var.",
    UNKNOWN: "Tanıdığımız içeriklerde uyarı çıkmadı, ama hakkında bilgimiz olmayan içerikler var.",
    EXPLAINED: "Bir uyarı çıkmadı, ama bazı içerikleri yapay zekâ açıkladı ve bu bilgiler doğrulanmadı.",
    UNSPECIFIED: "Bir uyarı çıkmadı, ama bazı içeriklerin hangi madde olduğu etikette yazmıyor.",
    OK: "Kayıtlarımızda profilin için bir uyarı çıkmadı.",
    UNREADABLE: "Yazdıklarında tanıdığımız bir içerik bulamadık. Listeyi paketteki gibi, virgülleriyle yaz.",
}
NUTRIENT_LABELS = {
    "salt_high": "tuz",
    "sugars_high": "şeker",
    "saturated_fat_high": "doymuş yağ",
    "fat_high": "yağ",
    "fiber_source": "lif",
}
GROUP_DESCRIPTIONS = {
    "enzim": "Gıdadaki tepkimeleri hızlandıran protein; hamur, peynir ve meyve suyu üretiminde kullanılır.",
}
SPICE_DESCRIPTION = "Baharatların veya tat vericilerin karışımı."
DIET_LABELS = {"vegetarian": "vejetaryen", "vegan": "vegan", "pescatarian": "pesketaryen"}
MEAT_TAGS = frozenset({"red_meat", "organ_meat", "liver", "cured_meat"})
MEAT_NAMES = frozenset({"tavuk eti", "hindi eti", "jelatin", "kuyruk yağı", "et", "tavuk yağı", "sığır bağırsağı", "et suyu", "tavuk suyu", "kan plazması", "kolajen", "piliç eti", "dana yağı", "domuz yağı"})
SEAFOOD_TAGS = frozenset({"fish", "shellfish", "mollusc"})
ANIMAL_TAGS = frozenset({"milk", "egg"})
ANIMAL_NAMES = frozenset({"bal"})
UNCERTAIN_ORIGIN_NAMES = frozenset(
    {"peynir mayası", "marshmallow", "şekerleme", "mantı", "hyalüronik asit", "glukozamin", "kondroitin", "protein tozu"}
)
ADDITIVE_DIET_SOURCE = 21
LEVELS = {**LEVEL_SEVERITY, "info": "low"}
REASON_ORDER = {**SEVERITY_ORDER, "good": 3}


@dataclass(frozen=True)
class LabelFinding:
    entry: LabelEntry
    status: str
    description: str
    reasons: tuple[HealthWarning, ...] = ()
    explanation: LabelExplanation | None = None

    @property
    def status_label(self) -> str:
        return STATUS_LABELS[self.status]


@dataclass(frozen=True)
class LabelAnalysis:
    verdict: str
    findings: tuple[LabelFinding, ...]
    warnings: tuple[HealthWarning, ...]
    favors: tuple[HealthWarning, ...]
    unchecked_nutrients: tuple[str, ...] = ()

    @property
    def verdict_label(self) -> str:
        return STATUS_LABELS[self.verdict]

    @property
    def unknown(self) -> tuple[LabelFinding, ...]:
        return tuple(f for f in self.findings if f.entry.kind == "unknown")

    @property
    def unasked(self) -> tuple[str, ...]:
        return tuple(f.entry.name for f in self.unknown if f.explanation is None)

    @property
    def explained(self) -> tuple[LabelFinding, ...]:
        return tuple(f for f in self.findings if f.entry.kind == "explained")

    @property
    def unspecified(self) -> tuple[LabelFinding, ...]:
        return tuple(f for f in self.findings if f.entry.kind == "class")

    @property
    def is_complete(self) -> bool:
        return bool(self.findings) and not (self.unknown or self.unspecified or self.explained)

    @property
    def source_ids(self) -> tuple[int, ...]:
        used = {i for w in (*self.warnings, *self.favors) for i in w.source_ids}
        used |= {f.entry.ingredient.source_id for f in self.findings if f.entry.ingredient}
        return tuple(sorted(used - {None}))


def _uncertain_message(entry: LabelEntry, name: str) -> str:
    if entry.kind == "explained":
        return f"Yapay zekâya göre {name} içerebilir. Doğrulanmadı; etiketi veya üreticiyi kontrol et."
    if entry.trace:
        return f"Etikette eser miktar veya çapraz bulaşma uyarısı var: {name}."
    return f"Kaynağı veya içeriği kesin değil, {name} içerebilir. Etiketi veya üreticiyi kontrol et."


def _condition_reasons(entry: LabelEntry, condition: Condition, names: dict[str, str]) -> list[HealthWarning]:
    reasons: list[HealthWarning] = []
    rules = [r for r in condition.rules if r.target_type == "tag" and r.level in LEVELS]
    covered = {
        target for r in rules for tag in r.targets if entry.tags.get(tag) == CONTAINS for target in POSSIBLE_TAGS.get(tag, ())
    }
    for rule in rules:
        hits = [t for t in rule.targets if t in entry.tags]
        certain = any(entry.tags[t] == CONTAINS for t in hits)
        if certain:
            reasons.append(_reason(condition, rule, LEVELS[rule.level], rule.message))
            continue
        uncertain = [t for t in hits if t not in covered]
        if not uncertain or rule.level in ("favor", "info") or (entry.trace and rule.level != "avoid"):
            continue
        message = _uncertain_message(entry, " / ".join(names[t].lower() for t in uncertain))
        reasons.append(_reason(condition, rule, "medium" if rule.level == "avoid" else "low", message))
    return reasons


def _reason(condition: Condition, rule: ConditionRule, severity: str, message: str) -> HealthWarning:
    return HealthWarning("condition", severity, f"{condition.name}: {message}", (), condition.code, (rule.source_id,))


def _allergy_reasons(entry: LabelEntry, profile: UserProfile, sources: dict[str, int]) -> list[HealthWarning]:
    reasons = []
    for allergy in profile.allergies:
        certainty = entry.tags.get(allergy.allergen)
        if allergy.allergen == "shellfish" and certainty is None and "mollusc" in entry.tags:
            certainty = MAY_CONTAIN
        if certainty is None:
            continue
        label = ALLERGEN_LABELS[allergy.allergen]
        word = "alerjin" if allergy.kind == "allergy" else "intoleransın"
        if certainty == CONTAINS:
            severity = "high" if allergy.kind == "allergy" else "medium"
            message = f"{label.capitalize()} içeriyor; profilinde {label} {word} kayıtlı."
        else:
            severity = "medium"
            message = f"{_uncertain_message(entry, label)} Profilinde {label} {word} kayıtlı."
        source = sources.get(allergy.allergen)
        reasons.append(
            HealthWarning("allergy", severity, message, (), allergy.allergen, () if source is None else (source,))
        )
    return reasons


def _diet_certainty(entry: LabelEntry, diet: str) -> str | None:
    tags = entry.tags
    meat = [tags[t] for t in MEAT_TAGS if t in tags]
    seafood = [tags[t] for t in SEAFOOD_TAGS if t in tags]
    animal = [tags[t] for t in ANIMAL_TAGS if t in tags]
    if entry.name in MEAT_NAMES:
        meat.append(CONTAINS)
    if entry.name in ANIMAL_NAMES:
        animal.append(CONTAINS)
    found = list(meat)
    if diet != "pescatarian":
        found += seafood
    if diet == "vegan":
        found += animal
    if entry.name in UNCERTAIN_ORIGIN_NAMES:
        found.append(MAY_CONTAIN)
    item = entry.ingredient
    suitability = None if item is None else item.vegan if diet == "vegan" else item.vegetarian
    found += {"no": [CONTAINS], "maybe": [MAY_CONTAIN]}.get(suitability, [])
    if not found:
        return None
    return CONTAINS if CONTAINS in found else MAY_CONTAIN


def _diet_reasons(entry: LabelEntry, profile: UserProfile) -> list[HealthWarning]:
    if profile.diet_pattern not in DIET_LABELS or entry.trace:
        return []
    certainty = _diet_certainty(entry, profile.diet_pattern)
    if certainty is None:
        return []
    ending = "hayvansal kaynaklı." if certainty == CONTAINS else "hayvansal kaynaklı olabilir; kaynağı etikette yazmıyorsa üreticiye sor."
    message = f"Profilinde {DIET_LABELS[profile.diet_pattern]} beslenme seçili, bu içerik {ending}"
    is_additive = entry.ingredient is not None and entry.ingredient.e_code is not None
    return [
        HealthWarning("diet", "low", message, (), profile.diet_pattern, (ADDITIVE_DIET_SOURCE,) if is_additive else ())
    ]


def describe(entry: LabelEntry, names: dict[str, str], functions: dict[str, LabelFunction]) -> str:
    if entry.kind == "class":
        function = functions.get(entry.name)
        text = function.description if function else GROUP_DESCRIPTIONS.get(entry.name, SPICE_DESCRIPTION)
        return f"{text} Etikette hangi madde olduğu yazmıyor."
    if entry.kind == "unknown":
        text = "Bu içerik hakkında kayıtlı bilgimiz yok."
        return f"{text} “{entry.suggestion}” yazılmak istenmiş olabilir." if entry.suggestion else text
    if entry.trace:
        return "Üretici bu içeriğin eser miktarda bulunabileceğini belirtiyor."
    if entry.declared:
        return "Üretici bu içeriği alerjen olarak bildiriyor."
    parts = []
    item = entry.ingredient
    if item is not None and item.e_code:
        roles = [entry.role] if entry.role else [f.name for code in item.functions for f in functions.values() if f.code == code]
        parts.append(f"{item.e_code} kodlu katkı maddesi" + (f", görevi {' ve '.join(roles)}." if roles else "."))
        parts += [functions[r].description for r in roles[:1] if r in functions]
        if not item.permitted:
            parts.append("Türk Gıda Kodeksi'nin 2023 katkı listesinde izinli görünmüyor.")
    elif item is not None and item.description:
        parts.append(item.description)
    if entry.inferred:
        parts.append("Adı tam eşleşmedi; aşağıdaki özellikler yalnızca bir olasılık.")
    allergens = [t for t in entry.tags if t in ALLERGEN_TAGS]
    certain = [names[t] for t in allergens if entry.tags[t] == CONTAINS]
    maybe = [names[t] for t in allergens if entry.tags[t] == MAY_CONTAIN]
    if certain:
        parts.append(f"Alerjen: {', '.join(certain)}.")
    if maybe:
        parts.append(f"Şunları içerebilir: {', '.join(maybe)}.")
    if item is not None and item.note:
        parts.append(item.note)
    return " ".join(parts) or "Hangisi olduğu etikette yazmıyor."


def _status(entry: LabelEntry, reasons: Iterable[HealthWarning]) -> str:
    if entry.kind in ("class", "unknown"):
        return UNSPECIFIED if entry.kind == "class" else UNKNOWN
    severities = {r.severity for r in reasons}
    if "high" in severities:
        return UNSUITABLE
    if severities & {"medium", "low"}:
        return CAUTION
    return EXPLAINED if entry.kind == "explained" else OK


def _verdict(findings: list[LabelFinding]) -> str:
    if all(f.entry.kind == "unknown" for f in findings):
        return UNREADABLE
    statuses = {f.status for f in findings}
    return next(s for s in (UNSUITABLE, CAUTION, UNKNOWN, EXPLAINED, UNSPECIFIED, OK) if s in statuses)


def _grouped(findings: Iterable[LabelFinding]) -> list[HealthWarning]:
    groups: dict[tuple, list[str]] = {}
    for finding in findings:
        for r in finding.reasons:
            foods = groups.setdefault((r.kind, r.severity, r.message, r.code, r.source_ids), [])
            if finding.entry.name not in foods:
                foods.append(finding.entry.name)
    warnings = [HealthWarning(kind, sev, msg, tuple(foods), code, src) for (kind, sev, msg, code, src), foods in groups.items()]
    return sorted(warnings, key=lambda w: REASON_ORDER[w.severity])


def _unchecked_nutrients(conditions: Iterable[Condition]) -> tuple[str, ...]:
    targets = [t for c in conditions for r in c.rules if r.target_type == "nutrient" for t in r.targets]
    return tuple(dict.fromkeys(NUTRIENT_LABELS[t] for t in targets))


def analyze_label(conn: sqlite3.Connection, text: str, profile: UserProfile) -> LabelAnalysis:
    functions = {f.name: f for f in label_repository.list_label_functions(conn)}
    matcher = LabelMatcher(label_repository.list_label_ingredients(conn), functions.values())
    conditions = active_conditions(conn, profile)
    names = condition_repository.label_tag_names(conn)
    sources = condition_repository.label_tag_sources(conn)
    explanations = label_repository.list_explanations(conn)
    findings = []
    for entry in parse_label(text, matcher):
        explanation = None
        if entry.kind == "unknown":
            explanation = explanations.get(label_repository.explanation_key(entry.name))
            if explanation is not None and explanation.recognized:
                tags = {t: MAY_CONTAIN for t in explanation.tags if t in names}
                entry = replace(entry, kind="explained", tags=tags)
        reasons = [r for c in conditions for r in _condition_reasons(entry, c, names)]
        reasons += _allergy_reasons(entry, profile, sources) + _diet_reasons(entry, profile)
        reasons.sort(key=lambda r: REASON_ORDER[r.severity])
        description = describe(entry, names, functions)
        if explanation is not None:
            description = explanation.description or "Bu içerik listemizde yok, yapay zekâ da tanıyamadı."
        findings.append(LabelFinding(entry, _status(entry, reasons), description, tuple(reasons), explanation))
    grouped = _grouped(findings)
    return LabelAnalysis(
        _verdict(findings),
        tuple(findings),
        tuple(w for w in grouped if w.severity != "good"),
        tuple(w for w in grouped if w.severity == "good"),
        _unchecked_nutrients(conditions),
    )
