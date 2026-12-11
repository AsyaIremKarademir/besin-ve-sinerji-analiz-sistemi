from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import streamlit as st

from besin_sinerji import evaluation, service
from besin_sinerji.assistant.agent import NutritionAssistant, answer
from besin_sinerji.config import load_settings
from besin_sinerji.data import profile_repository
from besin_sinerji.data.db import MEMORY_DB, connect, get_connection
from besin_sinerji.data.models import UserProfile
from besin_sinerji.data.schema import ALLERGENS, HEALTH_CONTEXT_MAX_LENGTH, MEAL_TEXT_MAX_LENGTH
from besin_sinerji.profile.energy import estimate_energy
from besin_sinerji.response.advice import advice_lines
from besin_sinerji.profile.validation import (
    ACTIVITY_EXAMPLES,
    ACTIVITY_LABELS,
    DIET_LABELS,
    GOAL_LABELS,
    LIFE_STAGE_LABELS,
    SEX_LABELS,
    validate_profile,
)
from besin_sinerji.response.format import MEAL_TIME_LABELS, number
from besin_sinerji.rules.checks import ALLERGEN_LABELS
from besin_sinerji.text.matching import FoodIndex

DISCLAIMER = (
    "Bu uygulama genel beslenme bilgisi verir; tanı veya tedavi önerisi değildir. "
    "Sağlık durumunla ilgili kararlar için hekimine veya diyetisyenine danış."
)
EXAMPLE_MEAL = "Öğlen 1 kase mercimek çorbası, 1 dilim tam buğday ekmeği ve 1 çay bardağı çay"
EXAMPLE_CHAT = "Bu sabah bir yumurta, 3-4 zeytin ve bir bardak çay içtim"

st.set_page_config(page_title="Besin ve Sinerji Analizi", page_icon="🥗", layout="wide")

settings = load_settings()


@st.cache_resource
def init_database() -> bool:
    with get_connection(settings.db_path) as conn:
        return service.prepare_database(conn)


@st.cache_resource
def _assistant_for(model: str, has_key: bool) -> NutritionAssistant | None:
    return NutritionAssistant.from_settings(settings)


def get_assistant() -> NutritionAssistant | None:
    return _assistant_for(settings.gemini_model, settings.has_gemini_key)


def connection():
    return get_connection(settings.db_path)


def profile_label(profile: UserProfile) -> str:
    return profile.display_name or f"Profil #{profile.user_id}"


def load_profiles() -> list[UserProfile]:
    with connection() as conn:
        return profile_repository.list_profiles(conn)


def current_profile(profiles: list[UserProfile]) -> UserProfile | None:
    user_id = st.session_state.get("user_id")
    return next((p for p in profiles if p.user_id == user_id), None)


def messages_for(user_id: int) -> list[dict]:
    return st.session_state.setdefault("messages", {}).setdefault(user_id, [])


def llm_history_for(user_id: int) -> list:
    return st.session_state.setdefault("llm_history", {}).setdefault(user_id, [])


def unsaved_day(user_id: int) -> dict:
    days = st.session_state.setdefault("unsaved_day", {})
    current = days.get(user_id)
    if current is None or current["day"] != service.today():
        current = days[user_id] = {"day": service.today(), "items": [], "meals": 0}
    return current


def sidebar(profiles: list[UserProfile]) -> UserProfile | None:
    st.sidebar.title("🥗 Besin ve Sinerji")
    options = [None] + [p.user_id for p in profiles]
    labels = {p.user_id: profile_label(p) for p in profiles}
    if "user_id" not in st.session_state and profiles:
        st.session_state["user_id"] = profiles[0].user_id
    current = st.session_state.get("user_id")
    index = options.index(current) if current in options else 0
    choice = st.sidebar.selectbox(
        "Profil",
        options,
        index=index,
        format_func=lambda uid: "➕ Yeni profil" if uid is None else labels[uid],
    )
    if choice != current:
        st.session_state["user_id"] = choice
        st.rerun()

    st.session_state.setdefault("save_history", settings.save_history)
    st.sidebar.toggle(
        "Analizleri geçmişe kaydet",
        key="save_history",
        help="Açık olduğunda yazdığın öğünler ve analiz sonuçları bu cihazdaki veri tabanında saklanır. "
        "Geçmişini istediğin zaman dışa aktarabilir veya silebilirsin.",
    )
    st.sidebar.caption(DISCLAIMER)
    return current_profile(profiles)


def allergy_defaults(profile: UserProfile | None, kind: str) -> list[str]:
    if profile is None:
        return []
    return [a.allergen for a in profile.allergies if a.kind == kind]


def profile_form(profile: UserProfile | None) -> None:
    st.subheader("Profil bilgileri" if profile else "Yeni profil oluştur")
    st.caption("Profil, enerji tahmini ve sana uygun referans değerlerin seçilmesi için kullanılır.")

    with st.form("profile_form"):
        display_name = st.text_input("Ad (isteğe bağlı)", value=profile.display_name or "" if profile else "")
        col1, col2, col3 = st.columns(3)
        age = col1.number_input("Yaş", min_value=18, max_value=120, value=profile.age if profile else 30, step=1)
        height = col2.number_input(
            "Boy (cm)", min_value=100.0, max_value=250.0, value=float(profile.height_cm) if profile else 165.0, step=1.0
        )
        weight = col3.number_input(
            "Kilo (kg)", min_value=30.0, max_value=300.0, value=float(profile.weight_kg) if profile else 65.0, step=0.5
        )

        col1, col2 = st.columns(2)
        sex = col1.selectbox(
            "Cinsiyet",
            list(SEX_LABELS),
            index=list(SEX_LABELS).index(profile.sex) if profile else 0,
            format_func=SEX_LABELS.get,
        )
        life_stage = col2.selectbox(
            "Gebelik / emzirme",
            list(LIFE_STAGE_LABELS),
            index=list(LIFE_STAGE_LABELS).index(profile.life_stage) if profile else 0,
            format_func=LIFE_STAGE_LABELS.get,
        )
        activity = st.selectbox(
            "Aktivite düzeyi",
            list(ACTIVITY_LABELS),
            index=list(ACTIVITY_LABELS).index(profile.activity_level) if profile else 1,
            format_func=lambda key: f"{ACTIVITY_LABELS[key]} — {ACTIVITY_EXAMPLES[key]}",
        )
        col1, col2 = st.columns(2)
        diet = col1.selectbox(
            "Beslenme biçimi",
            list(DIET_LABELS),
            index=list(DIET_LABELS).index(profile.diet_pattern) if profile else 0,
            format_func=DIET_LABELS.get,
        )
        goal = col2.selectbox(
            "Hedef",
            list(GOAL_LABELS),
            index=list(GOAL_LABELS).index(profile.goal) if profile else 0,
            format_func=GOAL_LABELS.get,
        )

        col1, col2 = st.columns(2)
        allergies = col1.multiselect(
            "Alerjiler",
            list(ALLERGENS),
            default=allergy_defaults(profile, "allergy"),
            format_func=ALLERGEN_LABELS.get,
        )
        intolerances = col2.multiselect(
            "İntoleranslar",
            list(ALLERGENS),
            default=allergy_defaults(profile, "intolerance"),
            format_func=ALLERGEN_LABELS.get,
        )
        health_context = st.text_area(
            "Sağlık notu (isteğe bağlı)",
            value=profile.health_context or "" if profile else "",
            max_chars=HEALTH_CONTEXT_MAX_LENGTH,
            help="Örneğin 'demir eksikliği tanısı var'. Yalnızca yanıtların temkinli yazılması için kullanılır.",
        )
        submitted = st.form_submit_button("Profili kaydet", type="primary")

    if not submitted:
        return

    raw = {
        "display_name": display_name,
        "age": age,
        "sex": sex,
        "life_stage": life_stage,
        "height_cm": height,
        "weight_kg": weight,
        "activity_level": activity,
        "diet_pattern": diet,
        "goal": goal,
        "health_context": health_context,
        "allergies": [{"allergen": a, "kind": "allergy"} for a in allergies]
        + [{"allergen": a, "kind": "intolerance"} for a in intolerances if a not in allergies],
    }
    result = validate_profile(raw)
    if not result.is_valid:
        for message in result.errors.values():
            st.error(message)
        return

    with connection() as conn:
        saved = service.save_profile(conn, result.profile, profile.user_id if profile else None)
    st.session_state["user_id"] = saved.user_id
    st.session_state["profile_warnings"] = list(result.warnings)
    st.toast("Profil kaydedildi.", icon="✅")
    st.rerun()


def energy_summary(profile: UserProfile) -> None:
    estimate = estimate_energy(profile)
    col1, col2 = st.columns(2)
    col1.metric("Bazal metabolizma (tahmini)", f"{number(estimate.bmr_kcal, 0)} kcal")
    col2.metric(
        "Günlük enerji ihtiyacı (tahmini)",
        f"{number(estimate.kcal_min, 0)}–{number(estimate.kcal_max, 0)} kcal",
    )
    with st.expander("Bu tahmin nasıl yapıldı?"):
        for note in estimate.notes:
            st.markdown(f"- {note}")


def profile_tab(profile: UserProfile | None) -> None:
    for warning in st.session_state.pop("profile_warnings", []):
        st.warning(warning)
    if profile is not None:
        energy_summary(profile)
        st.divider()
    profile_form(profile)
    if profile is not None:
        st.divider()
        delete_profile_section(profile)


def delete_profile_section(profile: UserProfile) -> None:
    st.subheader("Profili sil")
    st.caption("Profil silindiğinde bu profile ait bütün öğün geçmişi ve analizler de kalıcı olarak silinir.")
    confirm = st.checkbox("Profilimi ve bütün geçmişimi silmek istediğimi onaylıyorum", key="confirm_delete_profile")
    if st.button("Profili sil", disabled=not confirm):
        with connection() as conn:
            service.delete_user(conn, profile.user_id)
        st.session_state.get("messages", {}).pop(profile.user_id, None)
        st.session_state.get("llm_history", {}).pop(profile.user_id, None)
        st.session_state.get("unsaved_day", {}).pop(profile.user_id, None)
        st.session_state["user_id"] = None
        st.toast("Profil ve geçmiş silindi.", icon="🗑️")
        st.rerun()


def show_message(message: dict) -> None:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if message.get("breakdown"):
            with st.expander("Hangi besinden ne aldın?"):
                st.dataframe(message["breakdown"], hide_index=True)
        if message.get("rows"):
            with st.expander("Besin ögeleri tablosu"):
                st.dataframe(message["rows"], hide_index=True)
        if message.get("saved"):
            st.caption("Bu analiz geçmişine kaydedildi.")


def chat_tab(profile: UserProfile | None) -> None:
    if profile is None:
        st.info("Öğün analizi için önce **Profil** sayfasından bir profil oluştur.")
        return

    assistant = get_assistant()
    if assistant is not None:
        st.caption(f"Yediklerini günlük dille anlatabilir, sonrasında soru sorabilirsin. Örnek: _{EXAMPLE_CHAT}_")
    else:
        st.caption(f"Yediklerini miktarlarıyla birlikte yaz. Örnek: _{EXAMPLE_MEAL}_")
        st.caption("Sohbet asistanı kapalı: .env dosyasına GEMINI_API_KEY eklenirse doğal dilde sohbet açılır.")
    messages = messages_for(profile.user_id)
    llm_history = llm_history_for(profile.user_id)
    if messages and st.button("Sohbeti temizle"):
        messages.clear()
        llm_history.clear()
        st.rerun()
    for message in messages:
        show_message(message)

    text = st.chat_input("Ne yedin?", max_chars=MEAL_TEXT_MAX_LENGTH)
    if not text:
        return

    user_message = {"role": "user", "content": text}
    messages.append(user_message)
    show_message(user_message)
    day = unsaved_day(profile.user_id)
    try:
        with st.spinner("Düşünüyorum..." if assistant else "Öğün analiz ediliyor..."):
            with connection() as conn:
                result = answer(
                    conn,
                    profile,
                    text,
                    assistant,
                    llm_history,
                    save=st.session_state.get("save_history", False),
                    day_items=day["items"],
                    day_meals=day["meals"],
                )
    except ValueError as exc:
        reply = {"role": "assistant", "content": f"⚠️ {exc}"}
    else:
        if not result.fallback:
            llm_history[:] = result.history
        latest = result.latest
        has_items = bool(latest and latest.analysis.meal.items)
        if has_items and not latest.saved:
            day["items"].extend(service.meal_items(latest.analysis))
            day["meals"] += 1
        reply = {
            "role": "assistant",
            "content": result.text,
            "breakdown": service.breakdown_rows(latest.analysis) if has_items else [],
            "rows": service.nutrient_rows(latest.analysis) if has_items else [],
            "saved": any(a.saved for a in result.analyses),
        }
    messages.append(reply)
    show_message(reply)


def today_tab(profile: UserProfile | None) -> None:
    if profile is None:
        st.info("Günlük durumunu görmek için bir profil seç veya oluştur.")
        return

    day = unsaved_day(profile.user_id)
    with connection() as conn:
        advice = service.day_advice(conn, profile, day["items"], day["meals"])
    st.subheader("Bugünkü durumun")
    if not advice.meal_count:
        st.info(
            "Bugün henüz analiz edilmiş bir öğün yok. **Öğün analizi** sayfasında yediklerini yazdıkça "
            "günlük toplamın ve sonraki öğünler için öneriler burada güncellenir."
        )
    else:
        st.caption(
            f"Bugün analiz edilen {advice.meal_count} öğünün toplamı, günlük hedeflerinle karşılaştırıldı. "
            "Geçmişe kaydedilmeyen öğünler yalnızca bu oturum boyunca hesaba katılır."
        )
        e = advice.comparison.energy
        if e is not None and e.kcal is not None:
            col1, col2 = st.columns(2)
            col1.metric("Bugün alınan enerji", f"{number(e.kcal, 0)} kcal")
            col2.metric("Tahmini günlük ihtiyaç", f"{number(e.kcal_min, 0)}–{number(e.kcal_max, 0)} kcal")
        with st.expander("Günlük besin ögeleri tablosu"):
            st.dataframe(service.advice_rows(advice), hide_index=True)

    st.markdown("#### Sonraki öğünlerin için öneriler")
    lines = advice_lines(advice)
    if not advice.suggestions:
        st.success("Takip edilen bütün besin ögelerinde günlük hedefine ulaştın.")
    st.markdown("\n".join(f"- {line}" for line in lines))


def history_tab(profile: UserProfile | None) -> None:
    if profile is None:
        st.info("Geçmişi görmek için bir profil seç veya oluştur.")
        return

    with connection() as conn:
        entries = service.history(conn, profile.user_id)
        export = service.export_json(conn, profile.user_id)

    col1, col2 = st.columns([1, 1])
    col1.download_button(
        "Verilerimi dışa aktar (JSON)",
        data=export,
        file_name=f"besin_sinerji_profil_{profile.user_id}.json",
        mime="application/json",
    )

    if not entries:
        st.info(
            "Henüz kaydedilmiş bir analiz yok. Analizlerin saklanması için kenar çubuğundaki "
            "**Analizleri geçmişe kaydet** seçeneğini açabilirsin."
        )
        return

    with col2.popover("Bütün geçmişi sil"):
        st.write("Bu profile ait bütün öğünler ve analizler kalıcı olarak silinecek.")
        if st.button("Evet, geçmişi sil", type="primary"):
            with connection() as conn:
                count = service.delete_history(conn, profile.user_id)
            st.toast(f"{count} öğün silindi.", icon="🗑️")
            st.rerun()

    st.caption(f"Son {len(entries)} öğün gösteriliyor.")
    for entry in entries:
        meal = entry.meal
        when = MEAL_TIME_LABELS.get(meal.meal_time, "Öğün")
        preview = meal.raw_text if len(meal.raw_text) <= 60 else meal.raw_text[:57] + "..."
        with st.expander(f"{service.local_time(meal.created_at)} · {when} · {preview}"):
            st.markdown(f"> {meal.raw_text}")
            if entry.analysis is not None:
                st.markdown(entry.analysis.response_text)
            if st.button("Bu öğünü sil", key=f"delete_meal_{meal.meal_id}"):
                with connection() as conn:
                    service.delete_meal(conn, profile.user_id, meal.meal_id)
                st.rerun()


def _eval_files_version() -> tuple[float, ...]:
    paths = (evaluation.CASES_PATH, evaluation.LLM_PREDICTIONS_PATH)
    return tuple(p.stat().st_mtime if p.exists() else 0.0 for p in paths)


@st.cache_data(show_spinner="Değerlendirme seti çalıştırılıyor...")
def evaluation_results(version: tuple[float, ...]) -> tuple[list[evaluation.Summary], dict[str, str], list[dict]]:
    cases = evaluation.load_cases()
    conn = connect(MEMORY_DB)
    try:
        service.prepare_database(conn)
        summaries, meta = evaluation.run_evaluation(conn, cases, llm_data=evaluation.load_llm_predictions())
        index = FoodIndex.from_connection(conn)
        rows = [
            {
                "Vaka": c.case_id,
                "Kategori": c.category,
                "Metin": c.text,
                "Beklenen": evaluation.items_text(evaluation.gold_items(index, c)),
            }
            for c in cases
        ]
    finally:
        conn.close()
    return summaries, meta, rows


def percent(value: float | None) -> str:
    return "–" if value is None else f"%{number(value * 100, 1)}"


def performance_tab() -> None:
    summaries, meta, rows = evaluation_results(_eval_files_version())
    st.subheader("Sistem performansı")
    st.caption(
        f"Sistem, doğru gıdası ve miktarı elle etiketlenmiş {meta['Vaka sayısı']} öğün cümlesiyle test edildi. "
        f"Porsiyon, beklenen gramın {meta['Porsiyon toleransı']} içindeyse doğru sayıldı."
    )

    for summary in summaries:
        st.markdown(f"**{summary.method}**")
        cols = st.columns(4)
        cols[0].metric("Gıda tanıma", percent(summary.f1), help="F1: kesinlik ve duyarlılığın harmonik ortalaması")
        cols[1].metric("Porsiyon", percent(summary.portion_accuracy), help="Gramı tolerans içinde bulunan kalemlerin oranı")
        cols[2].metric("Enerji hatası", percent(summary.energy_mape), help="Öğün kalorisindeki ortalama yüzde sapma (MAPE)")
        cols[3].metric("Tam doğru", percent(summary.case_accuracy), help="Bütün gıdaları ve miktarları doğru bulunan öğün cümlelerinin oranı")

    if not any(s.method == evaluation.LLM_METHOD for s in summaries):
        st.info(
            "Gemini sonuçları henüz toplanmadı. Karşılaştırmayı görmek için terminalde "
            "`python scripts/evaluate.py --topla` komutunu çalıştır."
        )
    else:
        st.caption(" · ".join(f"{k}: {v}" for k, v in meta.items() if k.startswith("Gemini")))

    st.markdown("#### Ayrıntılı metrikler")
    st.dataframe(
        [
            {
                "Yöntem": s.method,
                "Vaka": s.cases,
                "Kesinlik": percent(s.precision),
                "Duyarlılık": percent(s.recall),
                "F1": percent(s.f1),
                "Porsiyon doğruluğu": percent(s.portion_accuracy),
                "Porsiyon MAE": "–" if s.portion_mae is None else f"{number(s.portion_mae, 1)} g",
                "Enerji MAPE": percent(s.energy_mape),
                "Tam doğru öğün": percent(s.case_accuracy),
            }
            for s in summaries
        ],
        hide_index=True,
    )

    st.markdown("#### Kategoriye göre tam doğru öğün oranı")
    categories = list(dict.fromkeys(c for s in summaries for c in s.by_category))
    chart = {"Kategori": categories}
    for s in summaries:
        chart[s.method] = [round(s.by_category.get(c, (0, 0.0, 0.0))[2] * 100, 1) for c in categories]
    st.bar_chart(chart, x="Kategori", y=[s.method for s in summaries], x_label="", y_label="Tam doğru öğün (%)", stack=False, horizontal=True, sort=False)

    for s in summaries:
        with st.expander(f"{s.method}: hatalı öğünler ({len(s.failures)})"):
            if not s.failures:
                st.write("Hatalı öğün yok.")
                continue
            st.dataframe(
                [
                    {
                        "Vaka": f.case.case_id,
                        "Metin": f.case.text,
                        "Beklenen": evaluation.items_text(f.gold),
                        "Tahmin": evaluation.items_text(f.predicted),
                    }
                    for f in s.failures
                ],
                hide_index=True,
            )

    with st.expander(f"Değerlendirme seti ({len(rows)} öğün)"):
        st.dataframe(rows, hide_index=True)


def main() -> None:
    init_database()
    profiles = load_profiles()
    profile = sidebar(profiles)

    page = st.navigation(
        [
            st.Page(lambda: chat_tab(profile), title="Öğün analizi", icon="💬", url_path="sohbet", default=True),
            st.Page(lambda: today_tab(profile), title="Bugün", icon="📅", url_path="bugun"),
            st.Page(lambda: profile_tab(profile), title="Profil", icon="👤", url_path="profil"),
            st.Page(lambda: history_tab(profile), title="Geçmiş", icon="🗂️", url_path="gecmis"),
            st.Page(performance_tab, title="Sistem performansı", icon="📊", url_path="performans"),
        ],
        position="top",
    )
    st.subheader("Kişiselleştirilmiş Besin ve Sinerji Analizi")
    page.run()


main()
