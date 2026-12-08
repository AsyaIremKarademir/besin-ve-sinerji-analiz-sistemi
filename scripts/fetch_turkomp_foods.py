from __future__ import annotations

import argparse
import http.cookiejar
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from besin_sinerji.config import SEED_DIR
from besin_sinerji.data.turkomp import (
    BASE_URL,
    CITATION,
    TurkompParseError,
    apply_turkomp_values,
    parse_food_list,
    parse_food_page,
    to_nutrients,
)

LIST_PATH = "database?type=foods"
DELAY_SECONDS = 1.5
TIMEOUT_SECONDS = 60
RETRIES = 4


class TurkompClient:
    def __init__(self) -> None:
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )
        self._opener.addheaders = [("User-Agent", "Mozilla/5.0 (besin-sinerji bitirme projesi)")]
        self.get("")

    def get(self, path: str) -> str:
        for attempt in range(1, RETRIES + 1):
            try:
                with self._opener.open(BASE_URL + path, timeout=TIMEOUT_SECONDS) as response:
                    body = response.read().decode("utf-8")
                break
            except (urllib.error.URLError, TimeoutError):
                if attempt == RETRIES:
                    raise
                time.sleep(DELAY_SECONDS * 4 * attempt)
        time.sleep(DELAY_SECONDS)
        return body


def save(path: Path, foods: list[dict]) -> None:
    path.write_text(json.dumps(foods, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="turkomp_foods.json besin değerlerini TürKomp sayfalarından doldurur"
    )
    parser.add_argument("--file", type=Path, default=SEED_DIR / "turkomp_foods.json")
    parser.add_argument("--force", action="store_true", help="dolu kayıtları da yeniden çek")
    args = parser.parse_args()

    foods = json.loads(args.file.read_text(encoding="utf-8"))
    targets = [f for f in foods if args.force or not f.get("nutrients")]
    if not targets:
        print("Bütün kayıtlar dolu; yeniden çekmek için --force kullanın.")
        return 0

    try:
        client = TurkompClient()
        links = parse_food_list(client.get(LIST_PATH))
        missing = [f["turkomp_name"] for f in targets if f["turkomp_name"] not in links]
        if missing:
            print("TürKomp listesinde birebir bulunamadı: " + "; ".join(missing), file=sys.stderr)
            return 1
        for i, food in enumerate(targets, start=1):
            code, components = parse_food_page(client.get(links[food["turkomp_name"]]))
            apply_turkomp_values(food, code, to_nutrients(components))
            save(args.file, foods)
            print(f"{i}/{len(targets)} {food['name']} ({code})")
    except (urllib.error.URLError, TimeoutError) as exc:
        print(f"TürKomp'a ulaşılamadı: {exc}", file=sys.stderr)
        return 1
    except TurkompParseError as exc:
        print(f"TürKomp sayfası okunamadı: {exc}", file=sys.stderr)
        return 1

    print(f"Tamamlandı. Kaynak: {CITATION}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
