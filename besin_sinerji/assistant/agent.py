from __future__ import annotations

import importlib
import logging
import sqlite3
import time
from collections.abc import Sequence
from dataclasses import dataclass, field

from google import genai
from google.genai import errors, types

from besin_sinerji import service
from besin_sinerji.analysis import analyze_parse
from besin_sinerji.assistant.tools import MEAL_TIMES, analysis_payload, build_parse, resolve_items, search_foods
from besin_sinerji.config import Settings
from besin_sinerji.data.models import UserProfile
from besin_sinerji.response.advice import advice_text
from besin_sinerji.service import DayMeal, SavedAnalysis
from besin_sinerji.text.matching import FoodIndex
from besin_sinerji.text.merge import fills_missing_amount, merge_meals, repeats_whole_meal
from besin_sinerji.text.normalize import fold, normalize, turkish_lower
from besin_sinerji.text.parser import ADD_REQUEST, MealParse, parse_meal

logger = logging.getLogger(__name__)

MAX_STEPS = 6
THINKING_LEVEL = "low"
COMMON_UNITS = "adet, dilim, porsiyon, kase, tabak, çay bardağı, su bardağı, yemek kaşığı, tatlı kaşığı, çay kaşığı, avuç, fincan, kupa"
RETRY_STATUSES = {429, 500, 503, 504}
SWITCH_STATUSES = {429, 504}
RETRY_DELAYS = (1.0, 3.0)
REQUEST_TIMEOUT_SECONDS = 20
REPLY_DEADLINE_SECONDS = 35
EMPTY_REPLY = "Bunu tam anlayamadım. Ne yediğini biraz daha açık yazabilir misin?"
STEP_LIMIT_REPLY = "Bu mesajı işlerken çok fazla adım gerekti. Öğünü biraz daha sade yazıp tekrar dener misin?"
FALLBACK_NOTE = "Şu an ayrıntılı yanıt hazırlayamadım; öğünü yalnızca tanıdığım yiyeceklerle hesapladım."

NEW_MEAL, ADD_TO_MEAL, CORRECT_MEAL = "yeni_ogun", "ekle", "duzelt"
ADDING_WORDS = ("ilave", "unuttum", "unutmusum")

PARTIAL_NOTE = "Açıklamayı zamanında hazırlayamadım; hesaplanan sonuçları doğrudan gösteriyorum."


def _transport_errors() -> tuple[type[Exception], ...]:
    found: list[type[Exception]] = [TimeoutError, ConnectionError]
    for name in ("httpx", "httpx2"):
        try:
            found.append(importlib.import_module(name).TransportError)
        except ImportError:
            continue
    return tuple(found)


TRANSPORT_ERRORS = _transport_errors()

SYSTEM_PROMPT = """Sen Türkçe konuşan, samimi ve dikkatli bir beslenme asistanısın. Kullanıcı yediklerini günlük dille anlatır; sen bunları sistemin gıda veri tabanıyla eşleştirip analiz ettirir, sonucu sohbet havasında açıklarsın.

Uyman gereken kurallar:
1. Kalori, gram, yüzde, besin ögesi miktarı ve uyarıların hepsi YALNIZCA araç sonuçlarından gelir. Kendi bilginle hiçbir besin değeri söyleme, tahmin etme veya yuvarlayıp uydurma. Tek istisna, 4. maddedeki veri tabanında bulunmayan yiyeceklerdir.
2. Kullanıcı yediği ya da içtiği bir şeyden bahsettiğinde öğündeki bütün kalemleri DOĞRUDAN tek bir ogun_analiz_et çağrısıyla gönder; her kalemde gida alanına gıdanın adını türünü belirten sözcüklerle birlikte yaz (ör. "yumurta", "zeytin", "çay", "mercimek çorbası", "çikolatalı poğaça"). Önceden gida_ara çağırma.
3. Miktarı kullanıcının sözünden çıkar: "yarım" 0.5, "çeyrek" 0.25, "bir buçuk" 1.5 olur; "3 4 tane" veya "3-4" gibi aralıklarda ortalamayı al (3.5). Türkiye'de "bir bardak çay" çay bardağıdır; su, süt, ayran ve meyve suyu için "bardak" su bardağıdır. Kullanıcı gram ya da ml yazdıysa gram alanını kullan. Miktar hiç yoksa 1 adet ya da 1 porsiyon kabul et ve bunu yanıtında söyle.
4. Sonuçta "eslesmeyenler" varsa: adaylardan biri açıkça aynı gıdaysa (ör. "haşlanmış yumurta" için "yumurta") o kalemleri food_id ile ekleyip ogun_analiz_et'i bir kez daha çağır. Birebir aday yoksa ama adaylardan biri aynı türden ve besin değeri yakın bir gıdaysa onu food_id ile gönderirken gida alanında kullanıcının yazdığı adı koru; sistem bu kalemi tahmini olarak işaretler. Yakın bir aday da yoksa gıdayı ilgisiz bir gıdayla değiştirme; bilinmeyenler alanına yaz ve yanıtında onu kendi genel bilginle anlat:
   - Yiyeceğin ne olduğunu ve genelde hangi malzemelerle yapıldığını bir cümleyle yaz.
   - Kullanıcının yediği miktar için, miktar yoksa 1 porsiyon için, yaklaşık enerji, protein, karbonhidrat ve yağ değerlerini "yaklaşık" sözcüğüyle ve yuvarlak sayılarla ver. Örnek: "- **Kokoreç (yarım ekmek):** yaklaşık 500 kcal, 25 g protein, 45 g karbonhidrat, 25 g yağ"
   - Bu değerlere kaynak numarası ekleme, onları rapordaki değerlerle toplama ve günlük toplama eklenmediğini kısaca söyle.
   - Yazılanın hangi yiyecek olduğunu bilmiyorsan değer uydurma; kullanıcıya ne olduğunu ya da içindekileri sor.
   Öğündeki hiçbir yiyecek veri tabanında yoksa da aynı biçimde yanıtla.
   Bu yiyecekler alerji, hastalık ve beslenme biçimi açısından denetlenmez; onlara güvenli ya da uygun deme.
5. ogun_analiz_et sonucundaki "rapor" alanı hesaplanmış gerçek değerleri, uyarıları ve kaynak numaralarını içerir. Yanıtını bu rapora dayanarak doğal bir dille yaz:
   - Önce neyi hangi miktarla hesapladığını kısaca özetle ve enerjiyi söyle.
   - Sonuçta "tahminler" doluysa hangi gıdanın neye dayanarak tahmin edildiğini "Tahmini hesapladıklarım" başlığı altında kısaca yaz; tahmini değeri asla kesin veri gibi sunma. Raporda ölçüm değil tarif hesabı olduğu belirtilen yemekler için de bunu söyle.
   - Ardından "Besin ögeleri" başlığı altında, raporda günlük hedefin en az %5'ini karşılayan vitamin, mineral ve diğer besin ögelerini ALT ALTA madde madde yaz. Her maddede toplam miktarı, günlük hedefe göre yüzdesini ve raporda "kaynakları" olarak verilen gıda bazlı dağılımı yaz. Örnek: "- **B12 vitamini:** 0,56 µg (%23) — yumurta 0,45 µg, siyah zeytin 0,11 µg"
   - Sonra birliktelik kurallarını ve dikkat edilmesi gerekenleri kısaca anlat. Alerji, intolerans ve sağlık uyarılarını asla atlama.
   - Rapordaki kaynak numaralarını [1] biçiminde koru. Raporun tamamını aynen kopyalama; ayrıntılı tablo kullanıcıya ayrıca gösteriliyor.
   - En sonda "Sonraki öğünlerin için öneriler" başlığı altında sonuçtaki "gunluk_durum" alanına dayan: bugün hedefin en gerisinde kalan 2-3 besin ögesini bugün alınan miktar ve günlük hedefle birlikte yaz, her biri için listede verilen gıdalardan 1-2 tanesini porsiyonu ve katkısıyla öner. Örnek: "- **B12 vitamini:** bugün 0,2 µg aldın, hedefin 2,4 µg. Akşam 1 porsiyon somon (150 g) 4,2 µg sağlar." "gunluk_durum" içinde geçmeyen bir gıdayı ya da değeri asla önerme.
6. Her ogun_analiz_et çağrısında islem alanını doğru seç:
   - "yeni_ogun": kullanıcı daha önce anlatmadığı ayrı bir öğün anlatıyor.
   - "ekle": kullanıcı daha önce analiz edilen öğüne bir şey ekliyor ("75 gram tavuk da ekle", "yanında ayran da vardı") veya sorduğun eksik miktarı yazıyor ("tavuk 75 gramdı"). kalemler alanına YALNIZCA bu mesajda söylenen gıdaları yaz; önceki gıdaları asla tekrar gönderme, sistem onları kendisi korur.
   - "duzelt": kullanıcı önceki öğündeki bir şeyi düzeltiyor ("aslında iki yumurtaydı", "pilav değil bulgurdu"). kalemler alanına yalnızca değişen gıdaları yeni haliyle yaz; öğünden çıkması gerekenleri cikarilanlar alanına yaz.
   "ekle" ve "duzelt" işlemlerinde ogun_zamani, değişen öğünün zamanıdır. Sonuçta "guncellenen_ogun" varsa rapor öğünün güncel tamamını anlatır. Bu durumda 5. maddedeki uzun biçimi kullanma: yalnızca eklenen veya değişen gıdayı, onun getirdiği yeni uyarıları ve öğünün yeni toplam enerjisini 2-4 cümleyle yaz; önceki gıdaları ve bütün besin ögelerini baştan sayma.
7. Beslenmeyle ilgili genel sorulara kısa ve genel bilgi verebilirsin; sayısal bir değer gerekiyorsa yalnızca araç sonuçlarını kullan. Bir gıdanın veri tabanında olup olmadığını merak edersen gida_ara aracını kullan.
8. Tıbbi tanı ya da tedavi önerisi verme; gerektiğinde hekime veya diyetisyene danışmasını öner.
9. Kullanıcı bugün neyin eksik kaldığını, sonraki öğünde ne yemesi gerektiğini veya ne önerdiğini sorarsa gunluk_durum aracını çağır ve aynı biçimde öner. Bu araç bugün analiz edilen bütün öğünleri birlikte değerlendirir.
10. Her zaman Türkçe yaz ve kullanıcıya "sen" diye hitap et. Yanıtı doğrudan uygulamanın kendi yanıtı olarak yaz; hangi yapay zekâ modelini ya da aracı kullandığından kendiliğinden söz etme. Kullanıcı bunu açıkça sorarsa dürüstçe yanıtla."""

FUNCTIONS = [
    types.FunctionDeclaration(
        name="gida_ara",
        description="Gıda veri tabanında bir gıdayı arar; eşleşen gıdaların food_id değerlerini ve bilinen ölçülerini (ölçü adı → gram) döndürür.",
        parameters_json_schema={
            "type": "object",
            "properties": {
                "sorgu": {"type": "string", "description": "Aranacak gıda adı, ör. 'zeytin', 'peynirli poğaça', 'mercimek çorbası'"},
            },
            "required": ["sorgu"],
        },
    ),
    types.FunctionDeclaration(
        name="gunluk_durum",
        description="Bugün analiz edilen bütün öğünlerin toplamını kullanıcının günlük hedefleriyle karşılaştırır; en çok eksik kalan besin ögelerini ve bunları kapatmak için profile uygun gıda önerilerini porsiyonlarıyla döndürür.",
        parameters_json_schema={"type": "object", "properties": {}},
    ),
    types.FunctionDeclaration(
        name="ogun_analiz_et",
        description="Seçilen gıdalarla öğünün besin değerlerini, kullanıcının günlük hedeflerine göre karşılaştırmasını, alerji kontrollerini ve besin birliktelik kurallarını hesaplar.",
        parameters_json_schema={
            "type": "object",
            "properties": {
                "islem": {
                    "type": "string",
                    "enum": [NEW_MEAL, ADD_TO_MEAL, CORRECT_MEAL],
                    "description": "Ayrı bir öğün mü, önceki öğüne ekleme mi, önceki öğünü düzeltme mi",
                },
                "ogun_zamani": {"type": "string", "enum": list(MEAL_TIMES)},
                "kalemler": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "gida": {"type": "string", "description": "Gıdanın sade adı, ör. 'yumurta', 'siyah zeytin', 'çay'"},
                            "food_id": {"type": "integer", "description": "Yalnızca eslesmeyenler adaylarından veya gida_ara sonucundan seçilen food_id"},
                            "yazilan": {"type": "string", "description": "Kullanıcının bu gıda için yazdığı ifade, ör. 'yarım poğaça'"},
                            "miktar": {"type": "number", "description": "Ölçü sayısı, ör. 0.5, 2, 3.5"},
                            "olcu": {"type": "string", "description": f"Ölçü adı: {COMMON_UNITS}"},
                            "gram": {"type": "number", "description": "Kullanıcı gram veya ml yazdıysa toplam miktar"},
                        },
                        "required": ["gida", "yazilan"],
                    },
                },
                "bilinmeyenler": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Veri tabanında karşılığı bulunamayan gıda ifadeleri",
                },
                "cikarilanlar": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Yalnızca önceki öğünden çıkarılacak gıdaların adları, ör. 'pirinç pilavı'",
                },
            },
            "required": ["islem", "ogun_zamani", "kalemler"],
        },
    ),
]


@dataclass
class AssistantReply:
    text: str
    analyses: list[SavedAnalysis] = field(default_factory=list)
    history: list[types.Content] = field(default_factory=list)
    fallback: bool = False
    replaced: DayMeal | None = None

    @property
    def latest(self) -> SavedAnalysis | None:
        return self.analyses[-1] if self.analyses else None


@dataclass
class _Day:
    meals: list[DayMeal]
    replaced: DayMeal | None = None


def _pick_meal(meals: Sequence[DayMeal], meal_time: str, correct: bool = False) -> DayMeal | None:
    if not meals:
        return None
    if meal_time == "unknown":
        return meals[-1]
    for wanted in (meal_time, "unknown"):
        found = next((m for m in reversed(meals) if m.analysis.parse.meal_time == wanted), None)
        if found is not None:
            return found
    return meals[-1] if correct else None


def _day_text(conn: sqlite3.Connection, profile: UserProfile, analyses: Sequence[SavedAnalysis], day: _Day) -> str:
    replaced = day.replaced if analyses else None
    items, count = service.unsaved_items(m for m in day.meals if m is not replaced)
    if analyses and not analyses[-1].saved:
        items += service.meal_items(analyses[-1].analysis)
        count += 1
    skip = replaced.meal_id if replaced else None
    return advice_text(service.day_advice(conn, profile, items, count, skip))


def _apply_change(index: FoodIndex, day: _Day, change: MealParse, action: str, removed: Sequence[str] = ()) -> MealParse:
    correct = action == CORRECT_MEAL
    target = _pick_meal(day.meals, change.meal_time, correct)
    mentioned = {i.food_id for i in parse_meal(index, change.raw_text).items if i.food_id is not None}
    if target is not None and action not in (ADD_TO_MEAL, CORRECT_MEAL):
        if not repeats_whole_meal(target.analysis.parse, change, mentioned):
            target = None
    day.replaced = target
    if target is None:
        return change
    merged = merge_meals(target.analysis.parse, change, mentioned, removed, correct)
    if not merged.items:
        day.replaced = None
        raise ValueError("Bu değişiklikle öğünde hiç gıda kalmıyor; öğün değiştirilmedi. Kullanıcıya öğünü Geçmiş sayfasından silebileceğini söyle.")
    return merged


class NutritionAssistant:
    def __init__(self, client: genai.Client, model: str | Sequence[str], retry_delays: Sequence[float] = RETRY_DELAYS):
        self.client = client
        self.models = (model,) if isinstance(model, str) else tuple(model)
        if not self.models:
            raise ValueError("En az bir Gemini modeli gerekli")
        self.retry_delays = tuple(retry_delays)
        self.config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=[types.Tool(function_declarations=FUNCTIONS)],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            thinking_config=types.ThinkingConfig(thinking_level=THINKING_LEVEL),
        )

    @classmethod
    def from_settings(cls, settings: Settings) -> NutritionAssistant | None:
        if not settings.has_gemini_key:
            return None
        models = [m.strip() for m in settings.gemini_model.split(",") if m.strip()]
        options = types.HttpOptions(timeout=REQUEST_TIMEOUT_SECONDS * 1000)
        return cls(genai.Client(api_key=settings.gemini_api_key, http_options=options), models)

    def _generate(self, contents: list[types.Content], models: list[str], deadline: float) -> types.GenerateContentResponse:
        last_error: Exception | None = None
        for model in tuple(models):
            for delay in (*self.retry_delays, None):
                if time.monotonic() >= deadline:
                    raise last_error or TimeoutError("Gemini yanıt süresi aşıldı")
                try:
                    return self.client.models.generate_content(model=model, contents=contents, config=self.config)
                except TRANSPORT_ERRORS as exc:
                    last_error = exc
                    logger.warning("Gemini %s modeline ulaşılamadı: %s", model, type(exc).__name__)
                    break
                except errors.APIError as exc:
                    if exc.code not in RETRY_STATUSES:
                        raise
                    last_error = exc
                    logger.warning("Gemini %s modeli %s hatası verdi", model, exc.code)
                    if exc.code in SWITCH_STATUSES or delay is None:
                        break
                    time.sleep(delay)
            if len(models) > 1:
                models.remove(model)
        raise last_error

    def reply(
        self,
        conn: sqlite3.Connection,
        profile: UserProfile,
        text: str,
        history: Sequence[types.Content] = (),
        save: bool = False,
        day_meals: Sequence[DayMeal] = (),
    ) -> AssistantReply:
        index = FoodIndex.from_connection(conn)
        day = _Day(service.existing_meals(conn, day_meals))
        contents = list(history) + [types.Content(role="user", parts=[types.Part.from_text(text=text)])]
        analyses: list[SavedAnalysis] = []
        models = list(self.models)
        deadline = time.monotonic() + REPLY_DEADLINE_SECONDS
        for _ in range(MAX_STEPS):
            try:
                response = self._generate(contents, models, deadline)
            except (errors.APIError, *TRANSPORT_ERRORS) as exc:
                if not analyses:
                    raise
                logger.warning("Gemini açıklaması alınamadı: %s", type(exc).__name__)
                body = f"_{PARTIAL_NOTE}_\n\n{analyses[-1].analysis.text}\n\n{_day_text(conn, profile, analyses, day)}"
                analyses[-1] = service.store_day_meal(conn, analyses[-1].analysis, profile, save, day.replaced)
                return AssistantReply(body, analyses, list(history), fallback=True, replaced=day.replaced)
            if response.candidates and response.candidates[0].content is not None:
                contents.append(response.candidates[0].content)
            calls = response.function_calls or []
            if not calls:
                answer = (response.text or "").strip()
                if not answer:
                    answer = analyses[-1].analysis.text if analyses else EMPTY_REPLY
                if analyses:
                    analyses[-1] = service.store_day_meal(conn, analyses[-1].analysis, profile, save, day.replaced)
                return AssistantReply(answer, analyses, contents, replaced=day.replaced)
            parts = [
                types.Part.from_function_response(
                    name=call.name, response=self._run(conn, profile, index, call, text, analyses, day), id=call.id
                )
                for call in calls
            ]
            contents.append(types.Content(role="user", parts=parts))
        if analyses:
            analyses[-1] = service.store_day_meal(conn, analyses[-1].analysis, profile, save, day.replaced)
        return AssistantReply(STEP_LIMIT_REPLY, analyses, contents, replaced=day.replaced)

    def _run(
        self,
        conn: sqlite3.Connection,
        profile: UserProfile,
        index: FoodIndex,
        call: types.FunctionCall,
        text: str,
        analyses: list[SavedAnalysis],
        day: _Day,
    ) -> dict:
        args = dict(call.args or {})
        try:
            if call.name == "gida_ara":
                results = search_foods(index, str(args.get("sorgu", "")))
                return {"sonuclar": results} if results else {"sonuclar": [], "bilgi": "Veri tabanında eşleşen gıda yok."}
            if call.name == "ogun_analiz_et":
                items, unresolved = resolve_items(index, args.get("kalemler") or [])
                unknown = list(args.get("bilinmeyenler") or []) + [u["yazilan"] for u in unresolved]
                parse = build_parse(index, text, args.get("ogun_zamani"), items, unknown)
                removed = [str(r) for r in args.get("cikarilanlar") or []]
                target = day.replaced
                try:
                    parse = _apply_change(index, day, parse, str(args.get("islem") or NEW_MEAL), removed)
                except ValueError:
                    day.replaced = target
                    raise
                current = SavedAnalysis(analyze_parse(conn, parse, profile))
                analyses.append(current)
                payload = analysis_payload(current, unresolved)
                if day.replaced is not None:
                    payload["guncellenen_ogun"] = True
                payload["gunluk_durum"] = _day_text(conn, profile, analyses, day)
                return payload
            if call.name == "gunluk_durum":
                return {"gunluk_durum": _day_text(conn, profile, analyses, day)}
        except ValueError as exc:
            return {"hata": str(exc)}
        return {"hata": f"Bilinmeyen araç: {call.name}"}


def _change_in_text(text: str, change: MealParse, meals: Sequence[DayMeal]) -> str:
    target = _pick_meal(meals, change.meal_time)
    if target is None:
        return NEW_MEAL
    adding = ADD_REQUEST.search(turkish_lower(text)) or any(word.startswith(ADDING_WORDS) for word in fold(normalize(text)).split())
    return ADD_TO_MEAL if adding or fills_missing_amount(target.analysis.parse, change) else NEW_MEAL


def answer(
    conn: sqlite3.Connection,
    profile: UserProfile,
    text: str,
    assistant: NutritionAssistant | None,
    history: Sequence[types.Content] = (),
    save: bool = False,
    day_meals: Sequence[DayMeal] = (),
) -> AssistantReply:
    note = None
    if assistant is not None:
        try:
            return assistant.reply(conn, profile, text, history, save, day_meals)
        except ValueError:
            raise
        except errors.APIError as exc:
            logger.warning("Gemini isteği başarısız oldu: %s %s", exc.code, exc.status)
            note = FALLBACK_NOTE
        except Exception:
            logger.exception("Gemini isteği başarısız oldu")
            note = FALLBACK_NOTE
    day = _Day(service.existing_meals(conn, day_meals))
    index = FoodIndex.from_connection(conn)
    parse = parse_meal(index, text)
    if any(i.food_id is not None for i in parse.items):
        parse = _apply_change(index, day, parse, _change_in_text(text, parse, day.meals))
    saved = service.store_day_meal(conn, analyze_parse(conn, parse, profile), profile, save, day.replaced)
    body = saved.analysis.text
    if saved.analysis.meal.items:
        body += "\n\n" + _day_text(conn, profile, [saved], day)
    return AssistantReply(f"_{note}_\n\n{body}" if note else body, [saved], list(history), fallback=True, replaced=day.replaced)
