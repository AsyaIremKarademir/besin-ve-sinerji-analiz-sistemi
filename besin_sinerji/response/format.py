from __future__ import annotations

EVIDENCE_LABELS = {
    "well_supported": "güçlü kanıt",
    "conditional": "koşullu kanıt",
    "limited": "sınırlı kanıt",
}
PORTION_LABELS = {"given": "yazdığın miktar", "estimated": "standart porsiyon tahmini"}
MACRO_LABELS = {"protein": "Protein", "carbohydrate": "Karbonhidrat", "fat": "Yağ"}
POSITION_LABELS = {
    "below": "önerilen aralığın altında",
    "within": "önerilen aralıkta",
    "above": "önerilen aralığın üstünde",
}
MEAL_TIME_LABELS = {
    "breakfast": "Kahvaltı",
    "lunch": "Öğle yemeği",
    "dinner": "Akşam yemeği",
    "snack": "Ara öğün",
    "unknown": "Öğün",
}


def number(value: float, digits: int = 1) -> str:
    rounded = round(value, digits)
    if rounded == int(rounded):
        text = f"{int(rounded):,}".replace(",", ".")
    else:
        whole, frac = f"{rounded:.{digits}f}".split(".")
        text = f"{int(whole):,}".replace(",", ".") + "," + frac.rstrip("0")
    return text


def amount(value: float, unit: str) -> str:
    digits = 0 if value >= 100 else 1 if value >= 1 else 2
    return f"{number(value, digits)} {unit}"


def pct(value: float) -> str:
    return f"%{number(value, 0)}"


def join(words: list[str] | tuple[str, ...]) -> str:
    words = list(words)
    if len(words) <= 1:
        return "".join(words)
    return ", ".join(words[:-1]) + " ve " + words[-1]


def capitalize(text: str) -> str:
    if not text:
        return text
    first = text[0]
    first = "İ" if first == "i" else "I" if first == "ı" else first.upper()
    return first + text[1:]
