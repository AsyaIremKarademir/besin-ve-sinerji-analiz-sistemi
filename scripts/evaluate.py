from __future__ import annotations

import argparse
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from besin_sinerji import evaluation as ev
from besin_sinerji import service
from besin_sinerji.config import load_settings
from besin_sinerji.data.db import MEMORY_DB, connect
from besin_sinerji.data.models import UserProfile
from besin_sinerji.text.matching import FoodIndex

PROFILE = UserProfile(age=30, sex="female", height_cm=165.0, weight_kg=60.0, activity_level="low_active")


def collect_llm(conn, cases, refresh: bool, wait: float) -> dict:
    from besin_sinerji.assistant.agent import NutritionAssistant

    settings = load_settings()
    assistant = NutritionAssistant.from_settings(settings)
    if assistant is None:
        raise SystemExit("GEMINI_API_KEY ayarlı değil; LLM tahminleri toplanamaz.")
    data = ev.load_llm_predictions()
    if refresh or data.get("model") != settings.gemini_model:
        data = {"model": settings.gemini_model, "tahminler": {}}
    stored = data["tahminler"]
    todo = [c for c in cases if c.case_id not in stored or stored[c.case_id].get("hata") or stored[c.case_id].get("metin") != c.text]
    for number, case in enumerate(todo, 1):
        print(f"[{number}/{len(todo)}] {case.case_id}: {case.text}")
        entry = {"metin": case.text, "kalemler": [], "hata": None}
        try:
            reply = assistant.reply(conn, PROFILE, case.text)
            if reply.latest is not None:
                items = ev.items_from_parse(reply.latest.analysis.parse)
                entry["kalemler"] = [{"gida": i.food, "gram": i.grams} for i in items]
        except Exception as exc:
            entry["hata"] = f"{type(exc).__name__}: {exc}"
            print(f"  hata: {entry['hata']}")
        stored[case.case_id] = entry
        data["tarih"] = date.today().isoformat()
        ev.save_llm_predictions(data)
        if number < len(todo):
            time.sleep(wait)
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description="Etiketli öğün setiyle kural tabanlı ayrıştırıcıyı ve Gemini asistanını ölçer")
    parser.add_argument("--yontem", choices=("kural", "llm", "hepsi"), default="hepsi")
    parser.add_argument("--topla", action="store_true", help="eksik LLM tahminlerini Gemini'den topla (kota harcar)")
    parser.add_argument("--yenile", action="store_true", help="kayıtlı bütün LLM tahminlerini silip baştan topla")
    parser.add_argument("--bekle", type=float, default=6.0, help="Gemini istekleri arasında beklenecek saniye")
    parser.add_argument("--cikti", type=Path, help="markdown raporunun yazılacağı dosya")
    args = parser.parse_args()

    conn = connect(MEMORY_DB)
    service.prepare_database(conn)
    index = FoodIndex.from_connection(conn)
    energy = ev.energy_table(conn, index)
    cases = ev.load_cases()

    summaries = []
    meta = {"Vaka sayısı": str(len(cases)), "Porsiyon toleransı": f"±%{ev.PORTION_TOLERANCE * 100:.0f}"}
    if args.yontem in ("kural", "hepsi"):
        summaries.append(ev.evaluate("Kural tabanlı", cases, index, energy, ev.rule_predictions(index, cases)))
    if args.yontem in ("llm", "hepsi"):
        data = collect_llm(conn, cases, args.yenile, args.bekle) if args.topla or args.yenile else ev.load_llm_predictions()
        predictions = ev.llm_items(data, cases)
        if predictions:
            summaries.append(ev.evaluate("Gemini", cases, index, energy, predictions))
            meta["Gemini modeli"] = str(data.get("model"))
            meta["Gemini tahmin tarihi"] = str(data.get("tarih", "–"))
            if len(predictions) < len(cases):
                meta["Gemini kapsamı"] = f"{len(predictions)}/{len(cases)} vaka (eksikler hesaba katılmadı)"
        else:
            print("Kayıtlı LLM tahmini yok; toplamak için --topla kullan.", file=sys.stderr)

    report = ev.render_markdown(summaries, meta)
    if args.cikti:
        args.cikti.parent.mkdir(parents=True, exist_ok=True)
        args.cikti.write_text(report, encoding="utf-8")
        print(f"Rapor yazıldı: {args.cikti}")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
