import logging
import sqlite3
from datetime import date, timedelta
from collections.abc import Callable
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from besin_sinerji import facts, service, weekly, weekly_pdf
from besin_sinerji.api.access import RateLimiter, key_matches
from besin_sinerji.api.meals import (
    ChatStore,
    conditions_payload,
    day_payload,
    energy_payload,
    history_payload,
    log_payload,
    reply_message,
    week_payload,
)
from besin_sinerji.api.payloads import label_payload, options_payload, profile_payload
from besin_sinerji.assistant.agent import NutritionAssistant, answer
from besin_sinerji.assistant.label_explainer import (
    DAILY_REQUEST_LIMIT,
    ExplainerError,
    LabelExplainer,
    LimitReachedError,
    prepare_terms,
)
from besin_sinerji.assistant.label_reader import MAX_PHOTO_BYTES, UNREADABLE_MARK, LabelReader, PhotoError
from besin_sinerji.config import Settings
from besin_sinerji.data import (
    condition_repository,
    device_repository,
    label_repository,
    profile_repository,
    rule_repository,
)
from besin_sinerji.data.db import get_connection
from besin_sinerji.data.errors import NotFoundError
from besin_sinerji.data.models import UserProfile
from besin_sinerji.data.schema import MEAL_TEXT_MAX_LENGTH
from besin_sinerji.profile.energy import estimate_energy
from besin_sinerji.profile.validation import validate_profile
from besin_sinerji.response.view import DISCLAIMER
from besin_sinerji.rules.conditions import active_codes
from besin_sinerji.rules.label import analyze_label
from besin_sinerji.weekly import WeekReport

KEY_HEADER = "X-Api-Key"
log = logging.getLogger("uvicorn.error")
LABEL_MAX_LENGTH = 3000
MAX_BODY_BYTES = MAX_PHOTO_BYTES + 64 * 1024
OPEN_ROUTES = {("GET", "/health"), ("POST", "/devices")}
DEVICES_PER_DAY = 200
PROFILES_PER_DEVICE = 10
REQUESTS_PER_MINUTE = 90
LABELS_PER_DEVICE = 10
CHATS_PER_DEVICE = 50
CHATS_PER_DAY = 200


def _device_of(request: Request) -> int | None:
    return request.state.device_id


DeviceId = Annotated[int | None, Depends(_device_of)]


class AllergyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allergen: str = Field(max_length=40)
    kind: Literal["allergy", "intolerance"] = "allergy"
    note: str | None = Field(default=None, max_length=200)


class ProfileInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, max_length=80)
    age: int
    sex: str = Field(max_length=20)
    life_stage: str = Field(default="none", max_length=20)
    height_cm: float
    weight_kg: float
    activity_level: str = Field(max_length=20)
    diet_pattern: str = Field(default="omnivore", max_length=20)
    goal: str = Field(default="general", max_length=20)
    health_context: str | None = Field(default=None, max_length=2000)
    conditions: list[str] = Field(default_factory=list, max_length=60)
    allergies: list[AllergyInput] = Field(default_factory=list, max_length=40)


class MealInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile_id: int
    text: str = Field(max_length=MEAL_TEXT_MAX_LENGTH)
    save: bool = False


class LabelInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile_id: int
    text: str = Field(max_length=LABEL_MAX_LENGTH)


def _error(status: int, message: str, **extra: object) -> JSONResponse:
    return JSONResponse({"detail": message, **extra}, status_code=status)


def create_app(
    settings: Settings,
    access_key: str | None,
    reader: LabelReader | None = None,
    explainer: LabelExplainer | None = None,
    assistant: NutritionAssistant | None = None,
    public: bool = False,
) -> FastAPI:
    if not public and not access_key:
        raise ValueError("API için erişim anahtarı gerekli")
    with get_connection(settings.db_path) as conn:
        service.prepare_database(conn)
        tag_names = condition_repository.label_tag_names(conn)
    reader = reader or LabelReader.from_settings(settings)
    explainer = explainer or LabelExplainer.from_settings(settings, tag_names)
    assistant = assistant or NutritionAssistant.from_settings(settings)
    chats = ChatStore()
    limiter = RateLimiter(REQUESTS_PER_MINUTE)
    app = FastAPI(title="Besin ve Sinerji API", docs_url=None, redoc_url=None, openapi_url=None)

    def reserver(device: int | None) -> Callable[[], bool]:
        def reserve() -> bool:
            day = service.today()
            with get_connection(settings.db_path) as conn:
                if device is None:
                    return label_repository.reserve_request(conn, day, DAILY_REQUEST_LIMIT)
                return device_repository.reserve_request(
                    conn, device, "label", day, LABELS_PER_DEVICE, DAILY_REQUEST_LIMIT
                )

        return reserve

    def requests_left(device: int | None) -> int:
        day = service.today()
        with get_connection(settings.db_path) as conn:
            if device is None:
                return max(0, DAILY_REQUEST_LIMIT - label_repository.requests_on(conn, day))
            own = LABELS_PER_DEVICE - device_repository.requests_on(conn, device, "label", day)
            return max(0, min(own, DAILY_REQUEST_LIMIT - device_repository.total_requests_on(conn, "label", day)))

    def assistant_for(device: int | None) -> NutritionAssistant | None:
        if assistant is None or device is None:
            return assistant
        with get_connection(settings.db_path) as conn:
            allowed = device_repository.reserve_request(
                conn, device, "chat", service.today(), CHATS_PER_DEVICE, CHATS_PER_DAY
            )
        return assistant if allowed else None

    def profile_for(conn: sqlite3.Connection, device: int | None, profile_id: int) -> UserProfile:
        if device is not None:
            device_repository.require_owner(conn, device, profile_id)
        return profile_repository.get_profile(conn, profile_id)

    def find_device(token: str) -> int | None:
        with get_connection(settings.db_path) as conn:
            return device_repository.find(conn, token)

    def analysis(conn: sqlite3.Connection, device: int | None, data: LabelInput) -> dict:
        text = data.text.strip()
        if not text:
            raise HTTPException(422, "Önce içindekiler listesini yaz.")
        profile = profile_for(conn, device, data.profile_id)
        result = analyze_label(conn, text, profile)
        sources = [s for s in rule_repository.list_sources(conn) if s.source_id in result.source_ids]
        return label_payload(result, profile, condition_repository.list_conditions(conn), sources)

    def stored_profile(conn: sqlite3.Connection, data: ProfileInput, user_id: int | None = None) -> dict:
        known = condition_repository.list_conditions(conn)
        unknown = set(data.conditions) - {c.code for c in known}
        checked = validate_profile(data.model_dump())
        errors = dict(checked.errors)
        if unknown:
            errors["conditions"] = "Listede olmayan bir sağlık durumu seçildi."
        if errors:
            raise HTTPException(422, {"message": " ".join(errors.values()), "fields": errors})
        saved = service.save_profile(conn, checked.profile, user_id)
        return {"profile": profile_payload(saved, known), "warnings": list(checked.warnings)}

    def week_of(conn: sqlite3.Connection, profile: UserProfile, start: date | None) -> tuple[WeekReport, list[date]]:
        session = chats.get(profile.user_id)
        options = weekly.week_options(conn, profile.user_id, date.today())
        chosen = start if start in options else weekly.week_start(date.today())
        meals = weekly.saved_meals(conn, profile.user_id, chosen, chosen + timedelta(days=6)) + list(session.logged)
        return weekly.week_report(conn, profile, chosen, meals), options

    @app.middleware("http")
    async def guard(request: Request, call_next):
        request.state.device_id = None
        given = request.headers.get(KEY_HEADER)
        if public:
            if (request.method, request.url.path) not in OPEN_ROUTES:
                device = await run_in_threadpool(find_device, given) if given else None
                if device is None:
                    return _error(401, "Bu telefon sunucuda tanınmıyor.")
                if not limiter.allow(device):
                    return _error(429, "Çok hızlı istek gönderildi. Bir dakika sonra tekrar dene.")
                request.state.device_id = device
        elif not key_matches(access_key, given):
            log.warning("Anahtarsız istek reddedildi: %s %s", request.method, request.url.path)
            return _error(401, "Bağlantı anahtarı yanlış veya eksik.")
        if request.method in ("POST", "PUT", "PATCH"):
            length = request.headers.get("content-length", "")
            if not length.isdigit():
                log.warning("Boyutu belirtilmemiş istek reddedildi: %s %s", request.method, request.url.path)
                return _error(411, "İsteğin boyutu belirtilmemiş.")
            if int(length) > MAX_BODY_BYTES:
                log.warning("Çok büyük istek reddedildi: %s %s, %s bayt", request.method, request.url.path, length)
                return _error(413, "Gönderilen dosya çok büyük. 15 MB'tan küçük bir fotoğraf yükle.")
        return await call_next(request)

    @app.exception_handler(NotFoundError)
    async def not_found(request: Request, exc: NotFoundError) -> JSONResponse:
        return _error(404, f"{exc.entity} bulunamadı. Silinmiş olabilir.")

    @app.exception_handler(ExplainerError)
    async def assistant_failed(request: Request, exc: ExplainerError) -> JSONResponse:
        status = 422 if isinstance(exc, PhotoError) else 429 if isinstance(exc, LimitReachedError) else 503
        return _error(status, str(exc), requests_left=requests_left(request.state.device_id))

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        fields = sorted({str(e["loc"][-1]) for e in exc.errors() if e.get("loc")})
        return _error(422, "Gönderilen bilgiler eksik veya hatalı.", fields=fields)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict):
            return _error(exc.status_code, exc.detail["message"], fields=exc.detail["fields"])
        return _error(exc.status_code, str(exc.detail))

    if public:

        @app.get("/health")
        def health() -> dict:
            return {"ok": True}

        @app.post("/devices", status_code=201)
        def add_device() -> dict:
            with get_connection(settings.db_path) as conn:
                token = device_repository.register(conn, service.today(), DEVICES_PER_DAY)
            if token is None:
                raise HTTPException(429, "Bugün çok fazla yeni telefon eklendi. Yarın tekrar dene.")
            return {"token": token}

    @app.get("/status")
    def status(device: DeviceId) -> dict:
        return {
            "ok": True,
            "ai_available": reader is not None,
            "requests_left": requests_left(device),
            "daily_limit": DAILY_REQUEST_LIMIT if device is None else LABELS_PER_DEVICE,
            "chat_ai": assistant is not None,
            "save_history": settings.save_history,
        }

    @app.get("/options")
    def options() -> dict:
        with get_connection(settings.db_path) as conn:
            return options_payload(condition_repository.list_conditions(conn))

    @app.get("/facts")
    def food_facts() -> dict:
        return {"slides": facts.slides(), "drawings": facts.drawings()}

    @app.get("/profiles")
    def profiles(device: DeviceId) -> list[dict]:
        with get_connection(settings.db_path) as conn:
            known = condition_repository.list_conditions(conn)
            if device is None:
                stored = profile_repository.list_profiles(conn)
            else:
                ids = sorted(device_repository.profile_ids(conn, device))
                stored = [profile_repository.get_profile(conn, i) for i in ids]
            return [profile_payload(p, known) for p in stored]

    @app.post("/profiles", status_code=201)
    def create_profile(data: ProfileInput, device: DeviceId) -> dict:
        with get_connection(settings.db_path) as conn:
            if device is not None and len(device_repository.profile_ids(conn, device)) >= PROFILES_PER_DEVICE:
                raise HTTPException(409, f"Bir telefonda en fazla {PROFILES_PER_DEVICE} profil olabilir.")
            saved = stored_profile(conn, data)
            if device is not None:
                device_repository.own(conn, device, saved["profile"]["id"])
            return saved

    @app.put("/profiles/{profile_id}")
    def update_profile(profile_id: int, data: ProfileInput, device: DeviceId) -> dict:
        with get_connection(settings.db_path) as conn:
            profile_for(conn, device, profile_id)
            return stored_profile(conn, data, profile_id)

    @app.post("/label/read")
    def read_label(photo: Annotated[UploadFile, File()], device: DeviceId) -> dict:
        if reader is None:
            raise HTTPException(503, "Fotoğraf okumak için bilgisayarda Gemini anahtarı tanımlı olmalı.")
        log.warning("Fotoğraf geldi: %s, %s", photo.content_type, photo.size)
        text = reader.read(photo.file.read(MAX_PHOTO_BYTES + 1), reserver(device))[:LABEL_MAX_LENGTH]
        return {"text": text, "has_unreadable": UNREADABLE_MARK in text, "requests_left": requests_left(device)}

    @app.post("/label/check")
    def check_label(data: LabelInput, device: DeviceId) -> dict:
        with get_connection(settings.db_path) as conn:
            return analysis(conn, device, data)

    @app.post("/label/explain")
    def explain_label(data: LabelInput, device: DeviceId) -> dict:
        if explainer is None:
            raise HTTPException(503, "Açıklama almak için bilgisayarda Gemini anahtarı tanımlı olmalı.")
        with get_connection(settings.db_path) as conn:
            terms = prepare_terms(analysis(conn, device, data)["unasked"])
        if terms:
            found = explainer.explain(terms, reserver(device))
            with get_connection(settings.db_path) as conn:
                label_repository.save_explanations(conn, found)
        with get_connection(settings.db_path) as conn:
            return {**analysis(conn, device, data), "requests_left": requests_left(device)}

    @app.get("/profiles/{profile_id}/details")
    def profile_details(profile_id: int, device: DeviceId) -> dict:
        with get_connection(settings.db_path) as conn:
            profile = profile_for(conn, device, profile_id)
            codes = active_codes(profile)
            conditions = [c for c in condition_repository.list_conditions(conn) if c.code in codes]
            sources = {s.source_id: s for s in rule_repository.list_sources(conn)}
        return {"energy": energy_payload(estimate_energy(profile)), "conditions": conditions_payload(conditions, sources)}

    @app.delete("/profiles/{profile_id}")
    def delete_profile(profile_id: int, device: DeviceId) -> dict:
        with get_connection(settings.db_path) as conn:
            profile_for(conn, device, profile_id)
            service.delete_user(conn, profile_id)
        chats.forget(profile_id)
        return {"ok": True}

    @app.post("/meals/chat")
    def chat(data: MealInput, device: DeviceId) -> dict:
        text = data.text.strip()
        if not text:
            raise HTTPException(422, "Önce yediklerini yaz.")
        with get_connection(settings.db_path) as conn:
            profile = profile_for(conn, device, data.profile_id)
        helper = assistant_for(device)
        session = chats.get(data.profile_id)
        with session.lock:
            with get_connection(settings.db_path) as conn:
                try:
                    reply = answer(
                        conn, profile, text, helper, session.history, data.save, session.items, session.meals
                    )
                except ValueError as exc:
                    return {"text": str(exc), "card": None, "saved": False}
            if not reply.fallback:
                session.history[:] = reply.history
            latest = reply.latest
            if latest is not None and latest.analysis.meal.items and not latest.saved:
                session.items.extend(service.meal_items(latest.analysis))
                session.meals += 1
                session.logged.append(weekly.from_analysis(latest.analysis, text))
        return reply_message(reply)

    @app.delete("/meals/chat/{profile_id}")
    def clear_chat(profile_id: int, device: DeviceId) -> dict:
        with get_connection(settings.db_path) as conn:
            profile_for(conn, device, profile_id)
        session = chats.get(profile_id)
        with session.lock:
            with get_connection(settings.db_path) as conn:
                service.reset_day(conn, profile_id)
            chats.clear_chat(profile_id)
        return {"ok": True}

    @app.get("/profiles/{profile_id}/today")
    def today(profile_id: int, device: DeviceId) -> dict:
        with get_connection(settings.db_path) as conn:
            profile = profile_for(conn, device, profile_id)
            session = chats.get(profile_id)
            advice = service.day_advice(conn, profile, list(session.items), session.meals)
            meals = weekly.day_meals(conn, profile_id, date.today(), list(session.logged))
            return {**day_payload(advice), "log": log_payload(meals)}

    @app.get("/profiles/{profile_id}/week")
    def week(profile_id: int, device: DeviceId, start: date | None = None) -> dict:
        with get_connection(settings.db_path) as conn:
            report, options = week_of(conn, profile_for(conn, device, profile_id), start)
            return week_payload(report, options, date.today())

    @app.get("/profiles/{profile_id}/week/{kind}")
    def week_file(profile_id: int, kind: Literal["pdf", "csv"], device: DeviceId, start: date | None = None) -> Response:
        with get_connection(settings.db_path) as conn:
            profile = profile_for(conn, device, profile_id)
            report, _ = week_of(conn, profile, start)
        if not report.meal_count:
            raise HTTPException(404, "Bu hafta kayıtlı öğün yok.")
        name = f"haftalik_rapor_{report.start.isoformat()}.{kind}"
        if kind == "pdf":
            content = weekly_pdf.build_pdf(report, profile.display_name or f"Profil #{profile_id}", DISCLAIMER)
            media_type = "application/pdf"
        else:
            content = weekly_pdf.build_csv(report)
            media_type = "text/csv"
        return Response(content, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/profiles/{profile_id}/history")
    def history(profile_id: int, device: DeviceId) -> list[dict]:
        with get_connection(settings.db_path) as conn:
            profile_for(conn, device, profile_id)
            return history_payload(service.history(conn, profile_id))

    @app.delete("/profiles/{profile_id}/history")
    def delete_history(profile_id: int, device: DeviceId) -> dict:
        with get_connection(settings.db_path) as conn:
            profile_for(conn, device, profile_id)
            return {"deleted": service.delete_history(conn, profile_id)}

    @app.delete("/profiles/{profile_id}/history/{meal_id}")
    def delete_meal(profile_id: int, meal_id: int, device: DeviceId) -> dict:
        with get_connection(settings.db_path) as conn:
            profile_for(conn, device, profile_id)
            service.delete_meal(conn, profile_id, meal_id)
        return {"ok": True}

    @app.get("/profiles/{profile_id}/export")
    def export(profile_id: int, device: DeviceId) -> dict:
        with get_connection(settings.db_path) as conn:
            profile_for(conn, device, profile_id)
            return service.export_data(conn, profile_id)

    return app
