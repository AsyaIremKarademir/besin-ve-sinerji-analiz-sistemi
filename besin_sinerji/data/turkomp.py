from __future__ import annotations

import html
import re

BASE_URL = "https://turkomp.tarimorman.gov.tr/"
SOURCE_NAME = "TürKomp"
SOURCE_VERSION = "TürKomp, Ulusal Gıda Kompozisyon Veri Tabanı, versiyon 1.0"
CITATION = f"{SOURCE_VERSION}, {BASE_URL}"

COMPONENTS = {
    "energy": ("ENERC", "kcal"),
    "protein": ("PROT", "g"),
    "carbohydrate": ("CHO", "g"),
    "fat": ("FAT", "g"),
    "fiber": ("FIBT", "g"),
    "iron": ("FE", "mg"),
    "calcium": ("CA", "mg"),
    "zinc": ("ZN", "mg"),
    "magnesium": ("MG", "mg"),
    "potassium": ("K", "mg"),
    "sodium": ("NA", "mg"),
    "vitamin_c": ("VITC", "mg"),
    "vitamin_d": ("CHOCAL", "µg"),
    "vitamin_e": ("TOCPHA", "mg"),
    "vitamin_k": ("VITK1", "µg"),
    "vitamin_b12": ("VITB12", "µg"),
    "folate": ("FOLFD", "µg"),
}
UNMAPPED_NUTRIENTS = {
    "copper": "TürKomp bakır değeri yayımlamıyor",
    "vitamin_a": "TürKomp A vitaminini RE biriminde veriyor; sistem RAE kullanıyor",
}

_LIST_LINK = re.compile(r'href="(food-[^"]+)" class="link"[^>]*>([^<]+)</a>')
_ROW = re.compile(r'<tr tabindex="0" class="line[^"]*">(.*?)</tr>', re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_COMP = re.compile(r"\?comp=([A-Z0-9_]+)")
_CODE = re.compile(r"Gıda Kodu\s*<span[^>]*>:</span>\s*</div>\s*<div[^>]*>\s*([0-9.]+)")


class TurkompParseError(ValueError):
    pass


def _text(fragment: str) -> str:
    fragment = fragment.split("<!--")[0]
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", fragment)).split())


def parse_number(text: str) -> float | None:
    text = text.strip().replace(".", "").replace(",", ".") if "," in text else text.strip()
    if text in {"", "-", "—"}:
        return None
    try:
        return float(text)
    except ValueError as exc:
        raise TurkompParseError(f"Sayı okunamadı: {text!r}") from exc


def parse_food_list(page: str) -> dict[str, str]:
    links = {_text(name): slug for slug, name in _LIST_LINK.findall(page)}
    if not links:
        raise TurkompParseError("Gıda listesinde bağlantı bulunamadı")
    return links


def parse_food_page(page: str) -> tuple[str, dict[str, tuple[str, float | None]]]:
    code = _CODE.search(page)
    if code is None:
        raise TurkompParseError("TürKomp gıda kodu bulunamadı")
    components: dict[str, tuple[str, float | None]] = {}
    for row in _ROW.findall(page):
        tag = _COMP.search(row)
        cells = [_text(c) for c in _CELL.findall(row)]
        if tag is None or len(cells) < 3:
            continue
        components.setdefault(tag.group(1), (cells[1], parse_number(cells[2])))
    if "ENERC" not in components:
        raise TurkompParseError(f"{code.group(1)}: enerji değeri bulunamadı")
    return code.group(1), components


def to_nutrients(components: dict[str, tuple[str, float | None]]) -> dict[str, float | None]:
    nutrients: dict[str, float | None] = {code: None for code in UNMAPPED_NUTRIENTS}
    for code, (tag, unit) in COMPONENTS.items():
        found = components.get(tag)
        if found is None:
            nutrients[code] = None
            continue
        found_unit, value = found
        if found_unit != unit:
            raise TurkompParseError(f"{tag}: beklenen birim {unit}, bulunan {found_unit}")
        nutrients[code] = value
    return nutrients


def apply_turkomp_values(food: dict, turkomp_code: str, nutrients: dict[str, float | None]) -> None:
    food["turkomp_code"] = turkomp_code
    food["source_version"] = SOURCE_VERSION
    food["status"] = "measured"
    food["nutrients"] = nutrients
