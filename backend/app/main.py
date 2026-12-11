"""Bill Bolo API. Also serves the built frontend on the same port."""

from __future__ import annotations

import logging
import secrets
from decimal import Decimal
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import (
    COOKIE,
    STATE_COOKIE,
    exchange_google_code,
    google_auth_url,
    google_enabled,
    read_session,
    sign_session,
    upsert_google_user,
    user_public,
)
from app.auth import cookie_from_scope as _cookie_from_scope
from app.auth import create_demo_user
from app.auth import reset_request_user, set_request_user
from app.billing import (
    acting_user_id,
    add_known,
    apply_parsed,
    create_catalogue_item,
    get_active_bill,
    get_or_create_active,
    parsed_for_json,
    reply_speech,
    serialize_bill,
    owns,
    scoped_key,
    set_adjustments,
    set_line_rate,
    start_new_bill,
    summarize_bill,
)
from app.customer import apply_customer
from app.config import public_config, static_dir, stt_provider
from app.db import get_db, init_db
from app.gst import D
from app.i18n import current_lang, reset_lang, set_lang
from app.langdetect import detect_lang
from app.layout_settings import dumps_layout, loads_layout
from app.llm import parse_utterance
from app.models import Bill, Item
from app.parser import canonical_unit
from app.stt import transcribe

log = logging.getLogger("billbolo")
logging.basicConfig(level=logging.INFO)

ALLOWED_UNITS = {"kg", "g", "l", "ml", "packet", "piece", "dozen"}
ALLOWED_GST = {"0", "5", "12", "18"}


class UtteranceIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    # The follow-up question this utterance answers, echoed back from the last reply.
    context: dict | None = None


class LineRateIn(BaseModel):
    unit_price: str | None = None
    gst_rate: str | None = None
    qty: str | None = None
    save_to_catalogue: bool = False
    discount_kind: str | None = None
    discount_value: str | None = None


class AdjustIn(BaseModel):
    discount_kind: str | None = None
    discount_value: str | None = None
    gst_mode: str | None = None
    tax_split: str | None = None
    shop_state: str | None = None


class ChooseIn(BaseModel):
    item_id: int
    qty: str = "1"
    unit: str | None = None
    heard: str = ""


class ItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    name_hi: str = ""
    aliases: list[str] = []
    unit: str
    price: str
    gst_rate: str
    category: str = "other"


class NewItemOnBill(ItemIn):
    qty: str = "1"
    heard: str = ""


class PlanIn(BaseModel):
    plan: str


class SpeechIn(BaseModel):
    text: str = Field(min_length=1, max_length=600)
    # Language to speak. Omitted: detected from the phrase, then the on-screen language.
    lang: str | None = None


class CustomerIn(BaseModel):
    name: str | None = None
    phone: str | None = None
    gstin: str | None = None
    state: str | None = None


def _check_money(price: str, gst_rate: str, unit: str) -> str:
    unit_c = canonical_unit(unit) or unit
    if unit_c not in ALLOWED_UNITS:
        raise HTTPException(400, "Unit must be kg, g, l, packet, piece, or darjan")
    try:
        amount = D(price)
        rate = D(gst_rate)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, "Price and GST must be numbers") from exc
    if amount <= 0:
        raise HTTPException(400, "Price must be more than zero")
    rate_s = str(int(rate)) if rate == rate.to_integral() else ""
    if rate_s not in ALLOWED_GST:
        raise HTTPException(400, "GST rate must be 0, 5, 12, or 18")
    return unit_c


def _item_dict(item: Item) -> dict:
    import json

    try:
        aliases = json.loads(item.aliases or "[]")
    except json.JSONDecodeError:
        aliases = []
    return {
        "id": item.id,
        "slug": item.slug,
        "name": item.name,
        "name_hi": item.name_hi,
        "aliases": aliases,
        "unit": item.unit,
        "price": item.price,
        "gst_rate": item.gst_rate,
        "category": item.category,
    }


class UserMiddleware:
    """Read the session cookie into a context var for this request. The value is an id, not a secret."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        token = set_request_user(read_session(_cookie_from_scope(scope, COOKIE)))
        try:
            await self.app(scope, receive, send)
        finally:
            reset_request_user(token)


class LanguageMiddleware:
    """Pick the reply language per request from X-Bill-Lang or ?lang=."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        chosen = None
        for key, value in scope.get("headers") or []:
            if key == b"x-bill-lang":
                chosen = value.decode("latin-1")
                break
        if chosen is None:
            from urllib.parse import parse_qs

            query = parse_qs((scope.get("query_string") or b"").decode("latin-1"))
            if query.get("lang"):
                chosen = query["lang"][0]
        token = set_lang(chosen)
        try:
            await self.app(scope, receive, send)
        finally:
            reset_lang(token)


def create_app() -> FastAPI:
    init_db()
    app = FastAPI(title="Bill Bolo", version="1.0.0")
    app.add_middleware(LanguageMiddleware)
    app.add_middleware(UserMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/config")
    def config():
        body = public_config()
        body["google_signin"] = google_enabled()
        return body

    def _set_session(response: Response, request: Request, user_id: int) -> None:
        response.set_cookie(
            COOKIE,
            sign_session(user_id),
            httponly=True,
            samesite="lax",
            max_age=60 * 60 * 24 * 30,
            path="/",
            secure=request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").startswith("https"),
        )

    @app.get("/api/auth/config")
    def auth_config():
        return {"google": google_enabled(), "demo": True}

    @app.get("/api/auth/me")
    def auth_me(db: Session = Depends(get_db)):
        from app.models import User

        user_id = acting_user_id(db)
        if user_id is None:
            raise HTTPException(401, "Sign in required")
        user = db.get(User, user_id)
        if user is None:
            raise HTTPException(401, "Sign in required")
        return user_public(user)

    @app.post("/api/auth/demo")
    def auth_demo(request: Request, response: Response, db: Session = Depends(get_db)):
        from app.billing import now_iso

        user = create_demo_user(db, now_iso())
        db.commit()
        _set_session(response, request, user.id)
        return user_public(user)

    @app.post("/api/auth/plan")
    def auth_plan(body: PlanIn, db: Session = Depends(get_db)):
        from app.models import User

        user_id = acting_user_id(db)
        if user_id is None:
            raise HTTPException(401, "Sign in required")
        if body.plan not in {"free", "pro"}:
            raise HTTPException(400, "Plan must be free or pro")
        user = db.get(User, user_id)
        if user is None:
            raise HTTPException(401, "Sign in required")
        user.plan = body.plan
        db.commit()
        return user_public(user)

    @app.post("/api/auth/logout")
    def auth_logout(response: Response):
        response.delete_cookie(COOKIE, path="/")
        return {"ok": True}

    @app.get("/api/auth/google")
    def auth_google(request: Request):
        if not google_enabled():
            raise HTTPException(404, "Google sign-in is not configured on this server.")
        state = secrets.token_urlsafe(24)
        response = RedirectResponse(google_auth_url(request, state), status_code=302)
        response.set_cookie(STATE_COOKIE, state, httponly=True, samesite="lax", max_age=600, path="/")
        return response

    @app.get("/api/auth/google/callback")
    def auth_google_callback(request: Request, db: Session = Depends(get_db), code: str = "", state: str = ""):
        if not google_enabled():
            raise HTTPException(404, "Google sign-in is not configured on this server.")
        expected = request.cookies.get(STATE_COOKIE, "")
        if not state or not expected or not secrets.compare_digest(state, expected):
            raise HTTPException(400, "Google sign-in could not be confirmed. Start it again.")
        try:
            profile = exchange_google_code(request, code)
            from app.billing import now_iso

            user = upsert_google_user(db, profile, now_iso())
            db.commit()
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(502, "Google sign-in did not complete.") from exc
        response = RedirectResponse("/app", status_code=302)
        _set_session(response, request, user.id)
        response.delete_cookie(STATE_COOKIE, path="/")
        return response

    @app.get("/api/catalogue")
    def list_catalogue(db: Session = Depends(get_db)):
        rows = db.scalars(select(Item).where(Item.active == 1)).all()
        rank = {
            "staples": 0,
            "dairy": 1,
            "fresh": 2,
            "spices": 3,
            "snacks": 4,
            "drinks": 5,
            "household": 6,
            "other": 7,
        }
        rows.sort(key=lambda item: (rank.get(item.category, 9), item.name))
        return [_item_dict(item) for item in rows]

    @app.post("/api/catalogue")
    def create_item(body: ItemIn, db: Session = Depends(get_db)):
        unit = _check_money(body.price, body.gst_rate, body.unit)
        item = create_catalogue_item(
            db,
            name=body.name,
            name_hi=body.name_hi,
            aliases=body.aliases,
            unit=unit,
            price=body.price,
            gst_rate=body.gst_rate,
            category=body.category,
        )
        db.commit()
        db.refresh(item)
        return _item_dict(item)

    @app.put("/api/catalogue/{item_id}")
    def update_item(item_id: int, body: ItemIn, db: Session = Depends(get_db)):
        item = db.get(Item, item_id)
        if item is None or not item.active:
            raise HTTPException(404, "Item not found")
        unit = _check_money(body.price, body.gst_rate, body.unit)
        import json

        aliases = []
        for alias in body.aliases:
            alias = alias.strip()
            if alias and alias not in aliases:
                aliases.append(alias)
        if body.name not in aliases:
            aliases.insert(0, body.name)
        item.name = body.name.strip()
        item.name_hi = (body.name_hi or "").strip()
        item.aliases = json.dumps(aliases, ensure_ascii=False)
        item.unit = unit
        item.price = f"{D(body.price):.2f}"
        item.gst_rate = str(int(D(body.gst_rate)))
        item.category = body.category or "other"
        db.commit()
        db.refresh(item)
        return _item_dict(item)

    @app.delete("/api/catalogue/{item_id}")
    def archive_item(item_id: int, db: Session = Depends(get_db)):
        item = db.get(Item, item_id)
        if item is None:
            raise HTTPException(404, "Item not found")
        item.active = 0
        db.commit()
        return {"ok": True}

    @app.get("/api/settings/layout")
    def get_layout(db: Session = Depends(get_db)):
        from app.models import Setting

        row = db.get(Setting, scoped_key("layout", acting_user_id(db)))
        return loads_layout(row.value if row else None)

    @app.put("/api/settings/layout")
    def put_layout(body: dict, db: Session = Depends(get_db)):
        from app.billing import _set_setting

        try:
            stored = dumps_layout(body)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        _set_setting(db, scoped_key("layout", acting_user_id(db)), stored)
        db.commit()
        return loads_layout(stored)

    @app.get("/api/bill")
    def current_bill(db: Session = Depends(get_db)):
        bill = get_or_create_active(db)
        return serialize_bill(bill)

    @app.patch("/api/bill/adjustments")
    def update_adjustments(body: AdjustIn, db: Session = Depends(get_db)):
        bill = get_or_create_active(db)
        try:
            set_adjustments(
                db,
                bill,
                discount_kind=body.discount_kind,
                discount_value=body.discount_value,
                gst_mode=body.gst_mode,
                tax_split=body.tax_split,
                shop_state_name=body.shop_state,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        db.commit()
        db.refresh(bill)
        return serialize_bill(bill)

    @app.patch("/api/bill/customer")
    def update_customer(body: CustomerIn, db: Session = Depends(get_db)):
        bill = get_or_create_active(db)
        try:
            apply_customer(bill, body.model_dump(exclude_unset=True))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        db.commit()
        db.refresh(bill)
        return serialize_bill(bill)

    @app.post("/api/bill/utterance")
    def utterance(body: UtteranceIn, db: Session = Depends(get_db)):
        bill = get_or_create_active(db)
        parsed, parser_name = parse_utterance(body.text, db)
        result = apply_parsed(db, bill, parsed, body.context)
        db.commit()
        db.refresh(result["bill"])
        spoken_lang = detect_lang(body.text, fallback=current_lang())
        return {
            "transcript": body.text,
            "parsed": parsed_for_json(parsed),
            "parser": parser_name,
            "effects": result["effects"],
            # On screen. The header language, not the language that was spoken.
            "speech": result["speech"],
            "spoken": reply_speech(result, spoken_lang),
            "speech_lang": spoken_lang,
            "clarify": next((effect for effect in result["effects"] if effect["type"] == "clarify"), None),
            "bill": serialize_bill(result["bill"]),
        }

    @app.post("/api/bill/choose")
    def choose(body: ChooseIn, db: Session = Depends(get_db)):
        bill = get_or_create_active(db)
        item = db.get(Item, body.item_id)
        if item is None or not item.active:
            raise HTTPException(404, "Item not found")
        try:
            qty = D(body.qty)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(400, "Quantity must be a number") from exc
        if qty <= 0:
            raise HTTPException(400, "Quantity must be more than zero")
        add_known(db, bill, item, qty, canonical_unit(body.unit) if body.unit else None, body.heard)
        db.refresh(bill)
        return serialize_bill(bill)

    @app.post("/api/bill/add-new")
    def add_new(body: NewItemOnBill, db: Session = Depends(get_db)):
        bill = get_or_create_active(db)
        unit = _check_money(body.price, body.gst_rate, body.unit)
        try:
            qty = D(body.qty)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(400, "Quantity must be a number") from exc
        item = create_catalogue_item(
            db,
            name=body.name,
            name_hi=body.name_hi,
            aliases=body.aliases or [body.name],
            unit=unit,
            price=body.price,
            gst_rate=body.gst_rate,
            category=body.category,
        )
        add_known(db, bill, item, qty, None, body.heard or body.name)
        db.refresh(bill)
        return serialize_bill(bill)

    @app.patch("/api/bill/lines/{line_id}")
    def update_line(line_id: int, body: LineRateIn, db: Session = Depends(get_db)):
        bill = get_or_create_active(db)
        line = next((row for row in bill.lines if row.id == line_id), None)
        if line is None:
            raise HTTPException(404, "Line not found")
        if body.unit_price is not None and body.unit_price.strip():
            try:
                price = D(body.unit_price.strip())
            except Exception as exc:  # noqa: BLE001
                raise HTTPException(400, "Rate must be a number") from exc
            if price <= 0 or price > Decimal("1000000"):
                raise HTTPException(400, "Rate must be more than zero")
        if body.gst_rate is not None and body.gst_rate not in ALLOWED_GST:
            raise HTTPException(400, "GST must be 0, 5, 12 or 18")
        if body.qty is not None:
            try:
                if D(body.qty) <= 0:
                    raise ValueError
            except Exception as exc:  # noqa: BLE001
                raise HTTPException(400, "Quantity must be more than zero") from exc
        set_line_rate(
            db,
            bill,
            line,
            unit_price=body.unit_price,
            gst_rate=body.gst_rate,
            qty=body.qty,
            save_to_catalogue=body.save_to_catalogue,
            discount_kind=body.discount_kind,
            discount_value=body.discount_value,
        )
        return serialize_bill(bill)

    @app.delete("/api/bill/lines/{line_id}")
    def delete_line(line_id: int, db: Session = Depends(get_db)):
        bill = get_or_create_active(db)
        line = next((row for row in bill.lines if row.id == line_id), None)
        if line is None:
            raise HTTPException(404, "Line not found")
        db.delete(line)
        db.commit()
        db.refresh(bill)
        return serialize_bill(bill)

    @app.post("/api/bill/new")
    def new_bill(db: Session = Depends(get_db)):
        bill = start_new_bill(db)
        db.commit()
        db.refresh(bill)
        return serialize_bill(bill)

    @app.get("/api/customers")
    def customers(q: str = "", db: Session = Depends(get_db)):
        from app.customer import list_customers

        return list_customers(db, q)

    @app.get("/api/bills")
    def list_bills(db: Session = Depends(get_db)):
        active = get_active_bill(db)
        active_id = active.id if active else None
        user_id = acting_user_id(db)
        rows = db.scalars(select(Bill).order_by(Bill.id.desc())).all()
        out = []
        for bill in rows:
            if not bill.lines or not owns(bill, user_id):
                continue
            out.append(summarize_bill(bill, active_id))
        return out

    @app.get("/api/bills/{bill_id}")
    def get_bill(bill_id: int, db: Session = Depends(get_db)):
        bill = db.get(Bill, bill_id)
        if bill is None or not owns(bill, acting_user_id(db)):
            raise HTTPException(404, "Bill not found")
        return serialize_bill(bill)

    @app.post("/api/bills/{bill_id}/reopen")
    def reopen(bill_id: int, db: Session = Depends(get_db)):
        from app.billing import _set_setting

        user_id = acting_user_id(db)
        bill = db.get(Bill, bill_id)
        if bill is None or not owns(bill, user_id):
            raise HTTPException(404, "Bill not found")
        bill.status = "open"
        _set_setting(db, scoped_key("active_bill_id", user_id), str(bill.id))
        db.commit()
        db.refresh(bill)
        return serialize_bill(bill)

    @app.post("/api/stt")
    async def stt(file: UploadFile = File(...), db: Session = Depends(get_db)):
        if stt_provider() == "browser":
            raise HTTPException(400, "This setup uses the browser microphone. Type, or dictate into the box.")
        audio = await file.read()
        if not audio:
            raise HTTPException(400, "Empty audio")
        if len(audio) > 8_000_000:
            raise HTTPException(400, "Audio is too long")
        try:
            text = transcribe(audio, file.filename or "audio.webm", file.content_type, db)
        except RuntimeError as exc:
            raise HTTPException(502, str(exc)) from exc
        return {"text": text, "provider": stt_provider()}

    @app.post("/api/tts")
    def tts(payload: SpeechIn):
        from app.tts import synthesize

        try:
            audio = synthesize(payload.text, payload.lang)
        except RuntimeError as exc:
            raise HTTPException(503, "Spoken replies are not available") from exc
        return Response(content=audio, media_type="audio/mpeg")

    from app.whatsapp.routes import router as whatsapp_router

    app.include_router(whatsapp_router)

    directory = _static_path()
    if directory is not None:
        app.mount("/", SPAStaticFiles(directory=directory, html=True), name="static")
    return app


class SPAStaticFiles(StaticFiles):
    """Serve index.html for paths like /app so the client router can run."""

    async def get_response(self, path: str, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or "." in path.rsplit("/", 1)[-1]:
                raise
            return await super().get_response("index.html", scope)


def _static_path() -> Path | None:
    configured = static_dir()
    candidates = []
    if configured:
        candidates.append(Path(configured))
    candidates.append(Path(__file__).resolve().parents[2] / "frontend" / "dist")
    for path in candidates:
        if (path / "index.html").is_file():
            return path
    return None


app = create_app()
