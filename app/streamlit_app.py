from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dataclasses import dataclass
from datetime import date, datetime
from uuid import uuid4

import streamlit as st

import facts
import scene
import ui
from besin_sinerji import evaluation, service, weekly, weekly_pdf
from besin_sinerji.analysis import MealAnalysis
from besin_sinerji.assistant.agent import NutritionAssistant, answer
from besin_sinerji.assistant.label_explainer import DAILY_REQUEST_LIMIT, ExplainerError, LabelExplainer, prepare_terms
from besin_sinerji.assistant.label_reader import UNREADABLE_MARK, LabelReader
from besin_sinerji.config import load_settings
from besin_sinerji.data import condition_repository, label_repository, profile_repository, rule_repository
from besin_sinerji.data.db import MEMORY_DB, connect, get_connection
from besin_sinerji.data.models import Condition, MealItem, UserProfile
from besin_sinerji.data.schema import ALLERGENS, HEALTH_CONTEXT_MAX_LENGTH, MEAL_TEXT_MAX_LENGTH
from besin_sinerji.nutrition.advice import DailyAdvice
from besin_sinerji.profile.energy import estimate_energy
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
from besin_sinerji.response.view import DISCLAIMER, details_text, fallback_text
from besin_sinerji.rules.checks import ALLERGEN_LABELS
from besin_sinerji.rules.conditions import PREGNANCY, active_codes, conditions_in_note
from besin_sinerji.rules.label import analyze_label
from besin_sinerji.text.matching import FoodIndex
from besin_sinerji.text.normalize import turkish_lower

EXAMPLES = (
    "Öğlen 1 kase mercimek çorbası, yarım limon ve 1 dilim tam buğday ekmeği",
    "Sabah 1 haşlanmış yumurta, 4 zeytin, 1 dilim beyaz peynir ve 1 çay bardağı çay",
    "Akşam 1 porsiyon kuru fasulye, 1 porsiyon pirinç pilavı ve 1 kase yoğurt",
)
LABEL_EXAMPLE = (
    "Buğday unu, şeker, bitkisel yağ (palm, ayçiçek), yağsız süt tozu, emülgatör (soya lesitini, E471), "
    "kabartıcı (sodyum bikarbonat), tuz, aroma verici. Eser miktarda fındık ve yer fıstığı içerebilir."
)
LABEL_MAX_LENGTH = 3000
APP_DIR = Path(__file__).resolve().parent
LOGO = str(APP_DIR / "logo.svg")

st.set_page_config(page_title="Besin ve Sinerji Analizi", page_icon=LOGO, layout="wide")

settings = load_settings()


@dataclass(frozen=True)
class UnsavedMeal:
    text: str
    analysis: MealAnalysis
    eaten_at: datetime


@st.cache_resource
def init_database() -> bool:
    with get_connection(settings.db_path) as conn:
        return service.prepare_database(conn)


@st.cache_resource
def _assistant_for(model: str, has_key: bool) -> NutritionAssistant | None:
    return NutritionAssistant.from_settings(settings)


def get_assistant() -> NutritionAssistant | None:
    return _assistant_for(settings.gemini_model, settings.has_gemini_key)


@st.cache_resource
def _explainer_for(model: str, has_key: bool) -> LabelExplainer | None:
    with connection() as conn:
        return LabelExplainer.from_settings(settings, condition_repository.label_tag_names(conn))


@st.cache_resource
def _reader_for(model: str, has_key: bool) -> LabelReader | None:
    return LabelReader.from_settings(settings)


def connection():
    return get_connection(settings.db_path)


def profile_label(profile: UserProfile) -> str:
    return profile.display_name or f"Profil #{profile.user_id}"


def load_profiles() -> list[UserProfile]:
    with connection() as conn:
        return profile_repository.list_profiles(conn)


def load_conditions() -> list[Condition]:
    with connection() as conn:
        return condition_repository.list_conditions(conn)


def note_hint(profile: UserProfile) -> None:
    found = conditions_in_note(load_conditions(), profile)
    if found:
        names = ", ".join(c.name for c in found)
        st.warning(
            f"Sağlık notunda şu durumlar geçiyor olabilir: {names}. Uyarı almak için **Profil** sayfasındaki "
            "**Sağlık durumu** listesinden seçip kaydet."
        )


def current_profile(profiles: list[UserProfile]) -> UserProfile | None:
    user_id = st.session_state.get("user_id")
    return next((p for p in profiles if p.user_id == user_id), None)


def messages_for(user_id: int) -> list[dict]:
    return st.session_state.setdefault("messages", {}).setdefault(user_id, [])


def llm_history_for(user_id: int) -> list:
    return st.session_state.setdefault("llm_history", {}).setdefault(user_id, [])


def unsaved_meals(user_id: int) -> dict[str, UnsavedMeal]:
    days = st.session_state.setdefault("unsaved_day", {})
    current = days.get(user_id)
    if current is None or current["day"] != service.today():
        current = days[user_id] = {"day": service.today(), "meals": {}}
    return current["meals"]


def unsaved_items(user_id: int) -> list[MealItem]:
    return [i for m in unsaved_meals(user_id).values() for i in service.meal_items(m.analysis)]


def save_meal(profile: UserProfile, message: dict) -> None:
    meals = unsaved_meals(profile.user_id)
    meal = meals.get(message["meal_key"])
    if meal is None:
        return
    with connection() as conn:
        service.store_analysis(conn, meal.text, meal.analysis, profile, True, meal.eaten_at)
    del meals[message["meal_key"]]
    message["saved"] = True
    st.toast("Öğün kaydedildi.")


def profile_menu(profiles: list[UserProfile], profile_page) -> UserProfile | None:
    options = [None] + [p.user_id for p in profiles]
    labels = {p.user_id: profile_label(p) for p in profiles}
    if "user_id" not in st.session_state and profiles:
        st.session_state["user_id"] = profiles[0].user_id
    current = st.session_state.get("user_id")
    st.session_state.setdefault("save_history", settings.save_history)
    with st.popover(labels.get(current, "Profil seç"), width="stretch"):
        choice = st.selectbox(
            "Profil",
            options,
            index=options.index(current) if current in options else 0,
            format_func=lambda uid: "Yeni profil oluştur" if uid is None else labels[uid],
        )
        st.toggle(
            "Öğünleri otomatik kaydet",
            key="save_history",
            help="Açık olduğunda kaydet düğmesine basmana gerek kalmaz: yazdığın öğünler ve analiz sonuçları bu cihazdaki veri tabanında saklanır. "
            "Geçmişini istediğin zaman dışa aktarabilir veya silebilirsin.",
        )
        if profiles and st.button("Yeni profil ekle", icon=":material/person_add:", width="stretch"):
            choice = None
    if choice != current:
        st.session_state["user_id"] = choice
        if choice is None:
            st.switch_page(profile_page)
        st.rerun()
    return current_profile(profiles)


def allergy_defaults(profile: UserProfile | None, kind: str) -> list[str]:
    if profile is None:
        return []
    return [a.allergen for a in profile.allergies if a.kind == kind]


def turkish_key(text: str) -> list[int]:
    return ["abcçdefgğhıijklmnoöpqrsştuüvwxyz".find(ch) for ch in turkish_lower(text)]


def profile_form(profile: UserProfile | None) -> None:
    names = {c.code: c.name for c in load_conditions() if c.code != PREGNANCY}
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
            placeholder="Seç",
        )
        intolerances = col2.multiselect(
            "İntoleranslar",
            list(ALLERGENS),
            default=allergy_defaults(profile, "intolerance"),
            format_func=ALLERGEN_LABELS.get,
            placeholder="Seç",
        )
        conditions = st.multiselect(
            "Sağlık durumu ve düzenli kullanılan ilaçlar (isteğe bağlı)",
            sorted(names, key=lambda code: turkish_key(names[code])),
            default=[c for c in profile.conditions if c in names] if profile else [],
            format_func=names.get,
            placeholder="Hastalık veya ilaç seç",
            help="Seçtiğin durumlara göre öğünlerinde uyarı gösterilir. Gebelik uyarıları, yukarıdaki "
            "Gebelik / emzirme alanından otomatik eklenir. Durumun listede yoksa o konuda kontrol yapılamaz.",
        )
        health_context = st.text_area(
            "Sağlık notu (isteğe bağlı)",
            value=profile.health_context or "" if profile else "",
            max_chars=HEALTH_CONTEXT_MAX_LENGTH,
            help="Listede olmayan bir durumu buraya yazabilirsin. Not tek başına hastalık uyarısı üretmez.",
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
        "conditions": conditions,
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
    st.toast("Profil kaydedildi.")
    st.rerun()


def profile_tab(profile: UserProfile | None) -> None:
    for warning in st.session_state.pop("profile_warnings", []):
        st.warning(warning)
    if profile is None:
        st.html(ui.heading("Yeni profil", "Her profilin öğünleri, değerleri ve geçmişi ayrı tutulur. Profiller arasında sağ üstteki menüden geçebilirsin."))
        profile_form(None)
        return
    note_hint(profile)
    if st.button("Yeni profil ekle", icon=":material/person_add:"):
        st.session_state["user_id"] = None
        st.rerun()
    form, panel = st.columns([1.9, 1], gap="large")
    with form:
        profile_form(profile)
        delete_profile_section(profile)
    with panel:
        st.html(ui.energy_panel(estimate_energy(profile)))
        codes = active_codes(profile)
        if codes:
            with connection() as conn:
                sources = {s.source_id: s for s in rule_repository.list_sources(conn)}
            st.html(ui.condition_panel([c for c in load_conditions() if c.code in codes], sources))


def delete_profile_section(profile: UserProfile) -> None:
    st.html(
        ui.heading("Profili sil", "Bu profile ait bütün öğün geçmişi ve analizler de kalıcı olarak silinir.")
    )
    confirm = st.checkbox("Profilimi ve bütün geçmişimi silmek istediğimi onaylıyorum", key="confirm_delete_profile")
    if st.button("Profili sil", disabled=not confirm):
        with connection() as conn:
            service.delete_user(conn, profile.user_id)
        st.session_state.get("messages", {}).pop(profile.user_id, None)
        st.session_state.get("llm_history", {}).pop(profile.user_id, None)
        st.session_state.get("unsaved_day", {}).pop(profile.user_id, None)
        st.session_state["user_id"] = None
        st.toast("Profil ve geçmiş silindi.")
        st.rerun()


def show_message(profile: UserProfile, message: dict, index: int) -> None:
    user = message["role"] == "user"
    with st.container(key=f"msg_{'user' if user else 'bot'}_{index}"):
        st.markdown(message["content"])
        if message.get("card"):
            st.html(message["card"])
        if message.get("breakdown"):
            with st.expander("Hangi besinden ne aldın?"):
                st.dataframe(message["breakdown"], hide_index=True)
        if message.get("rows"):
            with st.expander("Bütün besin ögeleri"):
                st.dataframe(message["rows"], hide_index=True)
        if message.get("details"):
            with st.expander("Notlar ve kaynaklar"):
                st.markdown(message["details"])
        if message.get("saved"):
            st.caption("Öğün kaydedildi. Uygulamayı kapatsan da Öğünlerim listesinde ve Geçmiş sayfasında kalır.")
        elif message.get("meal_key") in unsaved_meals(profile.user_id):
            st.button(
                "Öğünü kaydet",
                key=f"save_meal_{message['meal_key']}",
                type="primary",
                icon=":material/save:",
                on_click=save_meal,
                args=(profile, message),
            )


def ask(profile: UserProfile, text: str, assistant: NutritionAssistant | None) -> dict:
    llm_history = llm_history_for(profile.user_id)
    waiting = unsaved_meals(profile.user_id)
    try:
        with st.spinner("Öğünün hesaplanıyor..."):
            with connection() as conn:
                result = answer(
                    conn,
                    profile,
                    text,
                    assistant,
                    llm_history,
                    save=st.session_state.get("save_history", False),
                    day_items=unsaved_items(profile.user_id),
                    day_meals=len(waiting),
                )
    except ValueError as exc:
        return {"role": "assistant", "content": str(exc)}
    if not result.fallback:
        llm_history[:] = result.history
    latest = result.latest
    if latest is None or not latest.analysis.meal.items:
        return {"role": "assistant", "content": result.text}
    meal_key = None
    if not latest.saved:
        meal_key = uuid4().hex
        waiting[meal_key] = UnsavedMeal(text, latest.analysis, datetime.now().astimezone())
    return {
        "role": "assistant",
        "content": fallback_text(result.text, latest.analysis) if result.fallback else result.text,
        "card": ui.meal_card(latest.analysis),
        "breakdown": service.breakdown_rows(latest.analysis),
        "rows": service.nutrient_rows(latest.analysis),
        "details": details_text(latest.analysis),
        "saved": latest.saved,
        "meal_key": meal_key,
    }


def day_advice(profile: UserProfile) -> DailyAdvice:
    user_id = profile.user_id
    with connection() as conn:
        return service.day_advice(conn, profile, unsaved_items(user_id), len(unsaved_meals(user_id)))


def session_meals(profile: UserProfile) -> list[weekly.LoggedMeal]:
    return [weekly.from_analysis(m.analysis, m.text, m.eaten_at) for m in unsaved_meals(profile.user_id).values()]


def today_meals(profile: UserProfile) -> list[weekly.LoggedMeal]:
    with connection() as conn:
        return weekly.day_meals(conn, profile.user_id, date.today(), session_meals(profile))


def meal_log_note(meals: list[weekly.LoggedMeal]) -> str:
    if any(not m.saved for m in meals):
        return "Kaydetmediğin öğünler sayfa yenilenince silinir. Kalmaları için öğünün altındaki Öğünü kaydet düğmesine bas."
    return ""


def clear_chat(profile: UserProfile) -> None:
    messages_for(profile.user_id).clear()
    llm_history_for(profile.user_id).clear()
    st.session_state.get("unsaved_day", {}).pop(profile.user_id, None)
    with connection() as conn:
        service.reset_day(conn, profile.user_id)


def chat_tab(profile: UserProfile | None) -> None:
    if profile is None:
        facts.show()
        st.info("Öğün analizi için önce **Profil** sayfasından bir profil oluştur.")
        return

    note_hint(profile)
    assistant = get_assistant()
    messages = messages_for(profile.user_id)
    pending = st.session_state.pop("pending", None)
    text = pending
    if messages or pending:
        text = st.chat_input("Başka ne yedin?", max_chars=MEAL_TEXT_MAX_LENGTH, key="next_meal") or pending

    talk, log, side = st.columns([1.55, 1, 1], gap="medium")
    with talk:
        if not messages and not text:
            facts.show()
            first = st.chat_input("Örneğin: 1 kase mercimek çorbası ve 1 dilim ekmek", max_chars=MEAL_TEXT_MAX_LENGTH, key="first_meal")
            st.html(ui.heading("Bir örnekle dene", "Miktarı yazman yeterli: kase, dilim, adet, bardak ya da gram."))
            for index, example in enumerate(EXAMPLES):
                if st.button(example, key=f"example_{index}"):
                    first = example
            if first:
                st.session_state["pending"] = first
                st.rerun()
            if assistant is None:
                st.caption("Sohbet asistanı kapalı: .env dosyasına GEMINI_API_KEY eklenirse doğal dilde sohbet açılır.")
        for index, message in enumerate(messages):
            show_message(profile, message, index)
        if text:
            messages.append({"role": "user", "content": text})
            show_message(profile, messages[-1], len(messages) - 1)
            messages.append(ask(profile, text, assistant))
            show_message(profile, messages[-1], len(messages) - 1)
        if messages and st.button("Sohbeti temizle", help="Sohbet silinince bugünkü değerler de sıfırlanır. Geçmişe kaydedilen öğünler geçmişte ve haftalık listede kalır."):
            clear_chat(profile)
            st.rerun()
    with log, st.container(key="meal_log"):
        meals = today_meals(profile)
        st.html(ui.meal_log(weekly.by_slot(meals), meal_log_note(meals)))
    with side, st.container(key="day_label"):
        st.html(ui.day_label(day_advice(profile)))


def week_tab(profile: UserProfile | None) -> None:
    if profile is None:
        st.info("Haftalık listeyi görmek için bir profil seç veya oluştur.")
        return
    current = weekly.week_start(date.today())
    with connection() as conn:
        options = weekly.week_options(conn, profile.user_id, date.today())
    pick, _ = st.columns([1.3, 2])
    start = pick.selectbox("Hafta", options, format_func=lambda start: weekly.week_label(start, date.today()))
    end = date.fromordinal(start.toordinal() + 6)
    with connection() as conn:
        meals = weekly.saved_meals(conn, profile.user_id, start, end) + session_meals(profile)
        report = weekly.week_report(conn, profile, start, meals)

    if start == current:
        st.caption("Hafta henüz bitmedi; liste her öğünle güncellenir. Pazar gecesi tamamlanan hafta geçmiş haftalar arasında kalır.")
    if not st.session_state.get("save_history"):
        st.warning("Otomatik kaydetme kapalı: haftalık listede kalması için her öğünün altındaki **Öğünü kaydet** düğmesine bas veya profil menüsünden otomatik kaydetmeyi aç.")

    st.html(ui.week_summary(report))
    file_name = f"haftalik_rapor_{start.isoformat()}"
    actions = st.container(horizontal=True)
    actions.download_button(
        "PDF olarak indir",
        data=weekly_pdf.build_pdf(report, profile_label(profile), DISCLAIMER),
        file_name=f"{file_name}.pdf",
        mime="application/pdf",
        type="primary",
        disabled=not report.meal_count,
    )
    actions.download_button(
        "Tablo olarak indir (CSV)",
        data=weekly_pdf.build_csv(report),
        file_name=f"{file_name}.csv",
        mime="text/csv",
        disabled=not report.meal_count,
    )
    st.html(ui.heading("Haftanın öğünleri", "Öğün zamanı yazılmayanlar saatine göre yerleştirildi."))
    st.html(ui.week_table(report, service.today()))
    st.html(
        ui.heading(
            "Haftalık vitamin ve mineral alımı",
            "Günlük ortalama, öğün kaydı olan günlere göre hesaplanır ve günlük hedefinle karşılaştırılır.",
        )
    )
    st.html(ui.week_nutrients(report))


def fill_label_example() -> None:
    st.session_state["label_text"] = LABEL_EXAMPLE
    st.session_state["checked_label"] = LABEL_EXAMPLE


def check_label_text() -> None:
    st.session_state["checked_label"] = st.session_state.get("label_text", "").strip()


def reserve_label_request() -> bool:
    with connection() as conn:
        return label_repository.reserve_request(conn, service.today(), DAILY_REQUEST_LIMIT)


def requests_left() -> int:
    with connection() as conn:
        return max(0, DAILY_REQUEST_LIMIT - label_repository.requests_on(conn, service.today()))


def photo_section() -> None:
    reader = _reader_for(settings.gemini_model, settings.has_gemini_key)
    if reader is None:
        return
    photo = st.file_uploader("Etiketin fotoğrafını yükle", type=["jpg", "jpeg", "png", "webp"], key="label_photo")
    if photo is None:
        return
    left = requests_left()
    st.image(photo, width=420)
    if st.button("Yazıyı oku", type="primary", disabled=not left):
        try:
            with st.spinner("Etiket okunuyor..."):
                text = reader.read(photo.getvalue(), reserve_label_request)
        except ExplainerError as exc:
            st.warning(str(exc))
        else:
            st.session_state["label_text"] = text[:LABEL_MAX_LENGTH]
            st.session_state["read_photo"] = photo.file_id
            st.session_state.pop("checked_label", None)
        left = requests_left()
    if st.session_state.get("read_photo") == photo.file_id and st.session_state.get("label_text"):
        st.success("Yazı okundu. Yapay zekâ yanlış okumuş olabilir: aşağıdaki metni fotoğrafla karşılaştır, sonra **Kontrol et**'e bas.")
        if UNREADABLE_MARK in st.session_state["label_text"]:
            st.warning(f"{UNREADABLE_MARK} yazan yerler fotoğrafta okunamadı. Paketten bakıp tamamla veya daha net bir fotoğraf yükle.")
    st.caption(
        "Fotoğraf okunması için Google Gemini'ye gönderilir, bu uygulamada saklanmaz. Kadrajda yalnızca etiket olsun. "
        f"Bugün kalan hakkın: {left}/{DAILY_REQUEST_LIMIT}."
    )


def explain_section(terms: list[str]) -> None:
    explainer = _explainer_for(settings.gemini_model, settings.has_gemini_key)
    if explainer is None or not terms:
        return
    left = requests_left()
    names = ", ".join(terms)
    st.markdown("**Listemizde olmayan içerikler:**")
    st.text(names)
    if st.button("Yapay zekâya sor", disabled=not left):
        try:
            with st.spinner("Yapay zekâ açıklıyor..."):
                found = explainer.explain(terms, reserve_label_request)
        except ExplainerError as exc:
            st.warning(str(exc))
            return
        with connection() as conn:
            label_repository.save_explanations(conn, found)
        if found:
            st.rerun()
        st.warning("Yapay zekâdan bir açıklama gelmedi.")
        return
    st.caption(
        "Yalnızca yukarıdaki adlar Google Gemini'ye gönderilir; hastalık ve alerji bilgin gönderilmez. "
        f"Bugün kalan hakkın: {left}/{DAILY_REQUEST_LIMIT}."
    )


def label_tab(profile: UserProfile | None) -> None:
    if profile is None:
        st.info("Etiket kontrolü için önce **Profil** sayfasından bir profil oluştur.")
        return
    note_hint(profile)
    codes = active_codes(profile)
    if not codes and not profile.allergies:
        st.info(
            "Profilinde hastalık veya alerji seçili değil. İçeriklerin ne olduğunu görürsün, ama sana özel uyarı "
            "çıkması için **Profil** sayfasından seçim yapmalısın."
        )
    photo_section()
    st.text_area(
        "İçindekiler listesi",
        key="label_text",
        height=140,
        max_chars=LABEL_MAX_LENGTH,
        placeholder="Paketin arkasındaki içindekiler yazısını buraya yaz veya yapıştır",
    )
    actions = st.container(horizontal=True)
    actions.button("Kontrol et", type="primary", on_click=check_label_text)
    actions.button("Örnek bir ürünle dene", on_click=fill_label_example)
    text = st.session_state.get("checked_label")
    if text is None:
        return
    if not text:
        st.warning("Önce içindekiler listesini yaz.")
        return
    with connection() as conn:
        result = analyze_label(conn, text, profile)
        sources = [s for s in rule_repository.list_sources(conn) if s.source_id in result.source_ids]
    st.html(ui.label_verdict(result))
    explain_section(prepare_terms(result.unasked))
    st.html(ui.label_findings(result))
    if sources:
        with st.expander("Kaynaklar"):
            st.markdown("\n".join(f"- {s.citation}" for s in sources))
    st.caption(
        "“Sorun görünmüyor” ürünün kesin güvenli olduğu anlamına gelmez, yalnızca kayıtlarımızda uyarı çıkmadığını "
        "gösterir. Alerjin veya çölyağın varsa paketin üzerindeki uyarıları da mutlaka oku."
    )


def today_tab(profile: UserProfile | None) -> None:
    if profile is None:
        st.info("Günlük durumunu görmek için bir profil seç veya oluştur.")
        return

    advice = day_advice(profile)
    energy = advice.comparison.energy
    if not advice.meal_count:
        st.info(
            "Bugün henüz analiz edilmiş bir öğün yok. **Öğün analizi** sayfasında yediklerini yazdıkça "
            "günlük toplamın ve önerilerin burada güncellenir."
        )
    elif energy is not None and energy.kcal is not None:
        st.html(ui.energy_gauge(energy, advice.energy_left, advice.comparison.macros))

    label, suggestions = st.columns([1, 1.7], gap="large")
    with label:
        st.html(ui.day_label(advice, full=True))
        with st.expander("Tablo olarak göster"):
            st.dataframe(service.advice_rows(advice), hide_index=True)
    with suggestions:
        if advice.suggestions:
            st.html(ui.heading("Sonraki öğünlerinde bunlara yer aç", "En çok eksik kalan besin ögeleri ve birer porsiyonunun katkısı"))
            st.html(ui.suggestion_blocks(advice))
        else:
            st.success("Takip edilen bütün besin ögelerinde günlük hedefine ulaştın.")
        st.html(ui.day_notes(advice))


def history_tab(profile: UserProfile | None) -> None:
    if profile is None:
        st.info("Geçmişi görmek için bir profil seç veya oluştur.")
        return

    with connection() as conn:
        entries = service.history(conn, profile.user_id)
        export = service.export_json(conn, profile.user_id)

    actions = st.container(horizontal=True)
    actions.download_button(
        "Verilerimi dışa aktar (JSON)",
        data=export,
        file_name=f"besin_sinerji_profil_{profile.user_id}.json",
        mime="application/json",
    )

    if not entries:
        st.info(
            "Henüz kaydedilmiş bir öğün yok. **Öğün analizi** sayfasında öğününü yazdıktan sonra altındaki "
            "**Öğünü kaydet** düğmesine bas."
        )
        return

    with actions.popover("Bütün geçmişi sil"):
        st.write("Bu profile ait bütün öğünler ve analizler kalıcı olarak silinecek.")
        if st.button("Evet, geçmişi sil", type="primary"):
            with connection() as conn:
                count = service.delete_history(conn, profile.user_id)
            st.toast(f"{count} öğün silindi.")
            st.rerun()

    last_day = None
    for entry in entries:
        meal = entry.meal
        when = MEAL_TIME_LABELS.get(meal.meal_time, "Öğün")
        preview = meal.raw_text if len(meal.raw_text) <= 60 else meal.raw_text[:57] + "..."
        day, clock = service.local_time(meal.created_at).split(" ")
        if day != last_day:
            st.html(ui.day_heading(day))
            last_day = day
        with st.expander(f"{clock}  **{when}**  {preview}"):
            st.html(ui.quote(meal.raw_text))
            if entry.analysis is not None:
                st.html(ui.saved_card(entry.analysis.nutrient_summary, meal.meal_time) or "<p>Hesaplanabilen gıda yok.</p>")
                if st.toggle("Açıklamaları ve kaynakları göster", key=f"details_{meal.meal_id}"):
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


def performance_tab() -> None:
    summaries, meta, rows = evaluation_results(_eval_files_version())
    st.html(
        ui.heading(
            "Öğün cümlelerini ne kadar doğru anlıyor?",
            f"Doğru gıdası ve miktarı elle etiketlenmiş {meta['Vaka sayısı']} öğün cümlesiyle ölçüldü. "
            f"Porsiyon, beklenen gramın {meta['Porsiyon toleransı']} içindeyse doğru sayıldı.",
        )
    )
    board, chart = st.columns(2, gap="large")
    board.html(ui.heading("Genel sonuç") + ui.score_board(summaries))
    chart.html(ui.heading("Kategoriye göre tam doğru öğün oranı") + ui.category_bars(summaries))

    if not any(s.method == evaluation.LLM_METHOD for s in summaries):
        st.info(
            "Gemini sonuçları henüz toplanmadı. Karşılaştırmayı görmek için terminalde "
            "`python scripts/evaluate.py --topla` komutunu çalıştır."
        )
    else:
        st.caption(" · ".join(f"{k}: {v}" for k, v in meta.items() if k.startswith("Gemini")))

    st.html(ui.heading("Ayrıntılı metrikler"))
    st.dataframe(
        [
            {
                "Yöntem": s.method,
                "Vaka": s.cases,
                "Kesinlik": ui.percent_text(s.precision),
                "Duyarlılık": ui.percent_text(s.recall),
                "F1": ui.percent_text(s.f1),
                "Porsiyon doğruluğu": ui.percent_text(s.portion_accuracy),
                "Porsiyon MAE": "–" if s.portion_mae is None else f"{number(s.portion_mae, 1)} g",
                "Enerji MAPE": ui.percent_text(s.energy_mape),
                "Tam doğru öğün": ui.percent_text(s.case_accuracy),
            }
            for s in summaries
        ],
        hide_index=True,
    )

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


def page_header(profiles: list[UserProfile], text: str, sub: str, profile_page) -> UserProfile | None:
    left, right = st.columns([4, 1], vertical_alignment="top")
    left.html(ui.title(text, sub))
    with right:
        return profile_menu(profiles, profile_page)


def main() -> None:
    init_database()
    st.html(APP_DIR / "style.css")
    st.logo(LOGO, size="large")
    profiles = load_profiles()
    holder: dict[str, UserProfile | None] = {}
    chat = st.Page(lambda: chat_tab(holder["profile"]), title="Öğün analizi", url_path="sohbet", default=True)
    label = st.Page(lambda: label_tab(holder["profile"]), title="Etiket kontrolü", url_path="etiket")
    today = st.Page(lambda: today_tab(holder["profile"]), title="Bugün", url_path="bugun")
    profile = st.Page(lambda: profile_tab(holder["profile"]), title="Profil", url_path="profil")
    week = st.Page(lambda: week_tab(holder["profile"]), title="Haftalık", url_path="hafta")
    history = st.Page(lambda: history_tab(holder["profile"]), title="Geçmiş", url_path="gecmis")
    performance = st.Page(performance_tab, title="Sistem performansı", url_path="performans")
    texts = {
        "sohbet": ("Ne yedin?", "Öğününü günlük dille yaz, ardından soru sorabilirsin."),
        "etiket": ("Bu ürün sana uygun mu?", "Paketteki içindekiler listesini fotoğrafla veya yazarak ekle, neyin ne olduğunu ve sana uyup uymadığını gör."),
        "bugun": ("Bugün", "Analiz edilen öğünlerin toplamı. Kaydetmediğin öğünler sayfa yenilenince silinir."),
        "profil": ("Profil", "Enerji tahmini ve sana uygun referans değerler bu bilgilere göre seçilir."),
        "hafta": ("Haftalık", "Haftanın öğünleri ve aldığın vitamin, mineral değerleri. PDF olarak indirip paylaşabilirsin."),
        "gecmis": ("Geçmiş", "Kaydettiğin öğünler ve analizleri."),
        "performans": ("Sistem performansı", ""),
    }
    page = st.navigation([chat, label, today, week, profile, history, performance], position="top")
    text, sub = texts.get(page.url_path or "sohbet", texts["sohbet"])
    scene.show(page.url_path or "sohbet")
    holder["profile"] = page_header(profiles, text, sub, profile)
    page.run()
    st.html(ui.footer(DISCLAIMER))


main()
