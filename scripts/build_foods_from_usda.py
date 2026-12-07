from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from besin_sinerji.config import PROJECT_ROOT, SEED_DIR
from besin_sinerji.data.usda import SrLegacyArchive, apply_derived, apply_usda_values

DEFAULT_ZIP = PROJECT_ROOT / "data" / "raw" / "sr_legacy_csv.zip"
DOWNLOAD_URL = (
    "https://fdc.nal.usda.gov/fdc-datasets/FoodData_Central_sr_legacy_food_csv_2018-04.zip"
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="foods.json besin değerlerini USDA SR Legacy CSV arşivinden doldurur"
    )
    parser.add_argument("--file", type=Path, default=SEED_DIR / "foods.json")
    parser.add_argument("--zip", type=Path, default=DEFAULT_ZIP)
    args = parser.parse_args()

    if not args.zip.exists():
        print(f"Arşiv bulunamadı: {args.zip}\nİndirme adresi: {DOWNLOAD_URL}", file=sys.stderr)
        return 1

    foods = json.loads(args.file.read_text(encoding="utf-8"))
    targets = [f for f in foods if f.get("usda_description")]

    archive = SrLegacyArchive(args.zip)
    try:
        ids = archive.food_ids(f["usda_description"] for f in targets)
        missing = [f["name"] for f in targets if f["usda_description"] not in ids]
        if missing:
            print("USDA'da birebir bulunamadı: " + ", ".join(missing), file=sys.stderr)
            return 1
        values = archive.nutrient_values(ids.values())
    finally:
        archive.close()

    for food in targets:
        fdc_id = ids[food["usda_description"]]
        apply_usda_values(food, fdc_id, values[fdc_id])
    apply_derived(foods)

    args.file.write_text(json.dumps(foods, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(targets)} gıda USDA arşivinden dolduruldu, {len(foods) - len(targets)} gıda türetildi.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
