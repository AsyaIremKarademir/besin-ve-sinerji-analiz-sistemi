from __future__ import annotations

from collections.abc import Iterable

from besin_sinerji.assistant.label_explainer import prepare_terms
from besin_sinerji.data.models import Condition, Source, UserProfile
from besin_sinerji.data.schema import AGE_RANGE, ALLERGENS, HEIGHT_CM_RANGE, WEIGHT_KG_RANGE
from besin_sinerji.profile.validation import (
    ACTIVITY_EXAMPLES,
    ACTIVITY_LABELS,
    DIET_LABELS,
    GOAL_LABELS,
    LIFE_STAGE_LABELS,
    SEX_LABELS,
)
from besin_sinerji.response.format import capitalize
from besin_sinerji.response.view import DISCLAIMER
from besin_sinerji.rules.checks import ALLERGEN_LABELS
from besin_sinerji.rules.conditions import PREGNANCY, active_codes, conditions_in_note
from besin_sinerji.rules.label import VERDICT_TEXTS, LabelAnalysis, LabelFinding
from besin_sinerji.rules.warning import HealthWarning

SAFETY_NOTE = (
    "“Sorun görünmüyor” ürünün kesin güvenli olduğu anlamına gelmez, yalnızca kayıtlarımızda uyarı çıkmadığını gösterir. "
    "Alerjin veya çölyağın varsa paketin üzerindeki uyarıları da mutlaka oku."
)
PROFILE_KEYS = (
    "display_name",
    "age",
    "sex",
    "life_stage",
    "height_cm",
    "weight_kg",
    "activity_level",
    "diet_pattern",
    "goal",
    "health_context",
)


def _options(labels: dict[str, str]) -> list[dict]:
    return [{"code": code, "name": name} for code, name in labels.items()]


def options_payload(conditions: Iterable[Condition]) -> dict:
    return {
        "sexes": _options(SEX_LABELS),
        "life_stages": _options(LIFE_STAGE_LABELS),
        "activity_levels": [
            {"code": code, "name": name, "example": ACTIVITY_EXAMPLES[code]} for code, name in ACTIVITY_LABELS.items()
        ],
        "diet_patterns": _options(DIET_LABELS),
        "goals": _options(GOAL_LABELS),
        "allergens": [{"code": code, "name": capitalize(ALLERGEN_LABELS[code])} for code in ALLERGENS],
        "conditions": [
            {"code": c.code, "name": c.name, "kind": c.kind, "summary": c.summary} for c in conditions if c.code != PREGNANCY
        ],
        "disclaimer": DISCLAIMER,
        "ranges": {"age": AGE_RANGE, "height_cm": HEIGHT_CM_RANGE, "weight_kg": WEIGHT_KG_RANGE},
    }


def profile_payload(profile: UserProfile, conditions: Iterable[Condition]) -> dict:
    return {
        "id": profile.user_id,
        **{key: getattr(profile, key) for key in PROFILE_KEYS},
        "conditions": list(profile.conditions),
        "allergies": [{"allergen": a.allergen, "kind": a.kind, "note": a.note} for a in profile.allergies],
        "note_conditions": [c.name for c in conditions_in_note(conditions, profile)],
    }


def _warning(warning: HealthWarning) -> dict:
    return {
        "kind": warning.kind,
        "severity": warning.severity,
        "message": capitalize(warning.message),
        "ingredients": [capitalize(f) for f in warning.foods],
        "source_ids": list(warning.source_ids),
    }


def _finding(finding: LabelFinding) -> dict:
    return {
        "name": capitalize(finding.entry.name),
        "status": finding.status,
        "status_label": finding.status_label,
        "description": finding.description,
        "reasons": [_warning(r) for r in finding.reasons],
        "trace": finding.entry.trace,
        "explained_by_ai": finding.entry.kind == "explained",
    }


def label_payload(
    result: LabelAnalysis, profile: UserProfile, conditions: Iterable[Condition], sources: Iterable[Source]
) -> dict:
    return {
        "verdict": result.verdict,
        "verdict_label": result.verdict_label,
        "verdict_text": VERDICT_TEXTS[result.verdict],
        "personalized": bool(active_codes(profile) or profile.allergies),
        "note_conditions": [c.name for c in conditions_in_note(conditions, profile)],
        "findings": [_finding(f) for f in result.findings],
        "warnings": [_warning(w) for w in result.warnings],
        "favors": [_warning(w) for w in result.favors],
        "unknown_count": len(result.unknown),
        "unasked": prepare_terms(result.unasked),
        "unchecked_nutrients": list(result.unchecked_nutrients),
        "sources": [
            {"id": s.source_id, "citation": s.citation, "url": f"https://doi.org/{s.doi}" if s.doi else s.url}
            for s in sources
        ],
        "safety_note": SAFETY_NOTE,
    }
