from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from besin_sinerji import facts
from besin_sinerji.config import PROJECT_ROOT
from besin_sinerji.data.db import connect
from besin_sinerji.data.schema import create_schema
from besin_sinerji.data.seed import seed_all, seed_version

CATALOG_PATH = PROJECT_ROOT / "mobil" / "assets" / "data" / "katalog.db"
FACTS_PATH = CATALOG_PATH.with_name("gida-bilgileri.json")
VERSION_PATH = PROJECT_ROOT / "mobil" / "src" / "db" / "catalog-version.ts"

USER_TABLES = (
    "AnalysisResult",
    "MealItem",
    "Meal",
    "DayReset",
    "UserAllergy",
    "UserCondition",
    "UserProfile",
    "LabelExplanation",
    "LabelRequestCount",
)


def build_catalog(path: Path) -> dict[str, int]:
    conn = connect(path)
    try:
        create_schema(conn)
        counts = seed_all(conn)
        for table in USER_TABLES:
            conn.execute(f"DROP TABLE {table}")
        conn.commit()
        conn.execute("VACUUM")
    finally:
        conn.close()
    return counts


def version_source() -> str:
    return f"export const CATALOG_VERSION = {seed_version()};\n"


def facts_source() -> str:
    content = {"slides": facts.slides(), "drawings": facts.drawings()}
    return json.dumps(content, ensure_ascii=False, indent=1) + "\n"


def main() -> int:
    CATALOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    VERSION_PATH.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CATALOG_PATH.parent) as folder:
        fresh = Path(folder) / CATALOG_PATH.name
        counts = build_catalog(fresh)
        os.replace(fresh, CATALOG_PATH)
    VERSION_PATH.write_text(version_source(), encoding="utf-8", newline="\n")
    FACTS_PATH.write_text(facts_source(), encoding="utf-8", newline="\n")

    print(f"Mobil katalog hazır: {CATALOG_PATH} ({CATALOG_PATH.stat().st_size // 1024} KB)")
    for name, count in counts.items():
        print(f"  {count:>5} {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
