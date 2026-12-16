from __future__ import annotations

import html
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from besin_sinerji.config import SEED_DIR
from besin_sinerji.data.seed import load_json

DELAY_SECONDS = 1.0
TIMEOUT_SECONDS = 40


def page_text(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        body = response.read().decode("utf-8", errors="replace")
    body = re.sub(r"<(script|style)\b.*?</\1>", " ", body, flags=re.S | re.I)
    return simplify(html.unescape(re.sub(r"<[^>]+>", " ", body)))


def simplify(text: str) -> str:
    text = text.replace("’", "'").lower()
    return " ".join(re.sub(r"\s+([,.;:)])", r"\1", " ".join(text.split())).split())


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sources = {s["source_id"]: s for s in load_json(SEED_DIR / "sources.json")}
    by_source: dict[int, list[dict]] = {}
    for condition in load_json(SEED_DIR / "conditions.json"):
        for rule in condition["rules"]:
            by_source.setdefault(rule["source_id"], []).append(rule)

    found, missing, unreachable, manual = 0, [], [], []
    for source_id, rules in by_source.items():
        source = sources[source_id]
        if source["url"].endswith(".pdf"):
            manual.extend(r["rule_id"] for r in rules)
            continue
        try:
            text = page_text(source["url"])
        except (urllib.error.URLError, TimeoutError) as exc:
            unreachable.append(f"{source['ref_key']}: {exc}")
            continue
        for rule in rules:
            if simplify(rule["evidence"]) in text:
                found += 1
            else:
                missing.append(f"{rule['rule_id']} ({source['ref_key']}): {rule['evidence']}")
        time.sleep(DELAY_SECONDS)

    print(f"Kaynağında doğrulanan kural: {found}")
    print(f"Elle doğrulanan (taranmış PDF): {', '.join(manual) or '-'}")
    for line in unreachable:
        print(f"Erişilemedi: {line}")
    for line in missing:
        print(f"Bulunamadı: {line}")
    return 1 if missing or unreachable else 0


if __name__ == "__main__":
    raise SystemExit(main())
