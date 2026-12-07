from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from besin_sinerji.config import SEED_DIR, load_settings
from besin_sinerji.data.usda import NUTRIENT_NUMBERS, apply_derived, apply_usda_values

SEARCH_URL = "https://api.nal.usda.gov/fdc/v1/foods/search"
DATA_TYPE = "SR Legacy"
BATCH_SIZE = 6
TIMEOUT_SECONDS = 240


def search_exact(descriptions: list[str], api_key: str) -> dict[str, dict]:
    query = " OR ".join(f'description:"{d}"' for d in descriptions)
    body = json.dumps({"query": query, "dataType": [DATA_TYPE], "pageSize": 200}).encode()
    url = f"{SEARCH_URL}?{urllib.parse.urlencode({'api_key': api_key})}"
    request = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        foods = json.load(response).get("foods", [])
    wanted = set(descriptions)
    return {f["description"]: f for f in foods if f["description"] in wanted}


def extract_nutrients(usda_food: dict) -> dict[str, float | None]:
    values = {n.get("nutrientNumber"): n.get("value") for n in usda_food.get("foodNutrients", [])}
    return {code: values.get(number) for code, number in NUTRIENT_NUMBERS.items()}


def apply_usda_food(food: dict, usda_food: dict) -> None:
    apply_usda_values(food, usda_food["fdcId"], extract_nutrients(usda_food))


def save(path: Path, foods: list[dict]) -> None:
    path.write_text(json.dumps(foods, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="foods.json besin değerlerini USDA'dan günceller")
    parser.add_argument("--file", type=Path, default=SEED_DIR / "foods.json")
    parser.add_argument("--force", action="store_true", help="dolu kayıtları da yeniden çek")
    args = parser.parse_args()

    settings = load_settings()
    if not settings.has_usda_key:
        print("USDA_API_KEY tanımlı değil (.env dosyasına ekleyin).", file=sys.stderr)
        return 1

    foods = json.loads(args.file.read_text(encoding="utf-8"))
    targets = [
        f for f in foods if f.get("usda_description") and (args.force or not f.get("nutrients"))
    ]

    for start in range(0, len(targets), BATCH_SIZE):
        batch = targets[start : start + BATCH_SIZE]
        try:
            found = search_exact([f["usda_description"] for f in batch], settings.usda_api_key)
        except urllib.error.HTTPError as exc:
            print(f"USDA isteği başarısız: HTTP {exc.code}", file=sys.stderr)
            return 1
        except (urllib.error.URLError, TimeoutError) as exc:
            print(f"USDA'ya ulaşılamadı: {exc}", file=sys.stderr)
            return 1
        for food in batch:
            if food["usda_description"] in found:
                apply_usda_food(food, found[food["usda_description"]])
        save(args.file, foods)
        print(f"{min(start + BATCH_SIZE, len(targets))}/{len(targets)} gıda işlendi")

    missing = [f["name"] for f in foods if f.get("usda_description") and not f.get("nutrients")]
    if missing:
        print("USDA'da birebir bulunamadı: " + ", ".join(missing), file=sys.stderr)
        return 1

    apply_derived(foods)
    save(args.file, foods)
    print("Tüm gıdaların besin değerleri hazır.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
