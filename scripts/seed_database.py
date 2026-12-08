from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from besin_sinerji.config import load_settings
from besin_sinerji.data.db import get_connection
from besin_sinerji.data.schema import create_schema
from besin_sinerji.data.seed import SeedError, seed_all


def main() -> int:
    parser = argparse.ArgumentParser(description="Veri tabanı şemasını kurar ve bütün seed verilerini yükler")
    parser.add_argument("--db", type=Path, help="veri tabanı dosyası (varsayılan: BESIN_DB_PATH)")
    parser.add_argument("--reset", action="store_true", help="var olan veri tabanı dosyasını silip baştan kur")
    args = parser.parse_args()

    db_path = args.db or load_settings().db_path
    if args.reset and db_path.exists():
        db_path.unlink()

    try:
        with get_connection(db_path) as conn:
            create_schema(conn)
            counts = seed_all(conn)
    except SeedError as exc:
        print(f"Seed başarısız, hiçbir değişiklik kaydedilmedi: {exc}", file=sys.stderr)
        return 1

    print(f"Veri tabanı hazır: {db_path}")
    for name, count in counts.items():
        print(f"  {count:>5} {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
