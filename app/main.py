import asyncio
import re
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import (
    FastAPI,
    Header,
    HTTPException,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictBool, ValidationError
from requests import RequestException
from tac.models.voice import SetupMessage
from twilio.base.exceptions import TwilioException

from .admin import install
from .config import PHONE, Settings
from .controller import Controller, digest
from .domain import event
from .provider import GeminiProvider, Rehearsal
from .voice import Voice, signed, twiml


class Choice(BaseModel):
    character: str = Field(default="pipflare", max_length=40)


class Dial(Choice):
    number: str = Field(pattern=PHONE)
    consent: StrictBool
    code: str = Field(max_length=128)
    recall: StrictBool = False

    visit: Literal["demo"] = "demo"


class Practice(BaseModel):
    text: str = Field(min_length=1, max_length=500)


def create_app(cfg=None, voice=None, provider=None):
    cfg = cfg or Settings()
    cfg.check()
    if cfg.live:
        voice = voice or Voice(cfg)
        provider = provider or GeminiProvider(cfg)
    else:
        provider = Rehearsal()
    ctrl = Controller(cfg, provider)

    @asynccontextmanager
    async def lifespan(app):
        yield
        for s in list(ctrl.active.values()):
            await ctrl.finish(s, "failed")
        if ctrl.finishers:
            await asyncio.gather(*ctrl.finishers)
        ctrl.store.db.close()
        if isinstance(provider, GeminiProvider):
            await provider.client.aclose()

    app = FastAPI(
        title="ToonLine",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.controller = ctrl
    install(app, ctrl)

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        if request.url.path.startswith("/api/admin"):
            return JSONResponse({"detail": str(exc.errors()[0]["msg"])}, 422)
        return JSONResponse(
            {"detail": "Check the number, consent and form fields."}, 422
        )

    @app.get("/health")
    async def health():
        return {"ok": True, "live": cfg.live}

    @app.post("/calls/outbound")
    async def outbound(data: Dial):
        if (
            not cfg.live
            or not data.consent
            or not secrets.compare_digest(data.code.encode(), cfg.demo_code.encode())
        ):
            raise HTTPException(403, "Check consent and your judge code.")
        if data.number == cfg.twilio_phone_number or (
            cfg.allowed_numbers
            and data.number not in cfg.allowed_numbers.replace(" ", "").split(",")
        ):
            raise HTTPException(403, "This destination isn't enabled for the demo.")
        ctrl.limit(data.number)
        s, token = ctrl.prepare(
            data.number, recall=data.recall, character=data.character
        )
        try:
            sid = await voice.dial(s, data.number)
            if not sid or (s.sid and sid != s.sid):
                raise ValueError("Call mismatch")
            s.sid = sid
            if s.id in ctrl.active:
                ctrl.store.update(s)
        except (
            TwilioException,
            RequestException,
            OSError,
            ValueError,
            RuntimeError,
        ) as exc:
            event(s, "dial_error", kind=type(exc).__name__)
            await ctrl.finish(s, "failed")
            raise HTTPException(
                502, "Call could not be started. Check provider settings."
            ) from None
        return {"id": token}

    @app.get("/calls/report")
    async def report(x_call_key: str = Header()):
        row = ctrl.store.result(digest(x_call_key))
        if not row:
            raise HTTPException(404, "Call not found.")
        return JSONResponse(row, headers={"Cache-Control": "no-store"})

    if not cfg.live:

        @app.post("/practice")
        async def practice(data: Choice | None = None):
            s, token = ctrl.prepare(
                recall=True, character=data.character if data else "pipflare"
            )
            return {"id": token, "reply": s.greeting}

        @app.post("/practice/turn")
        async def turn(p: Practice, x_call_key: str = Header()):
            s = ctrl.active.get(digest(x_call_key))
            if not s:
                raise HTTPException(404, "Rehearsal ended.")
            return {"reply": await ctrl.rehearse(s, p.text), "ended": bool(s.ended)}

    async def verified(request):
        form = await request.form()
        if (
            not signed(cfg, request, form)
            or form.get("AccountSid") != cfg.twilio_account_sid
            or not form.get("CallSid")
        ):
            raise HTTPException(403)
        return form

    @app.post("/voice/inbound")
    async def inbound(request: Request):
        form = await verified(request)
        if form.get("To") != cfg.twilio_phone_number:
            raise HTTPException(403)
        from twilio.twiml.voice_response import VoiceResponse

        response = VoiceResponse()
        gather = response.gather(
            input="dtmf",
            num_digits=1,
            timeout=6,
            action=cfg.public_base_url + "/voice/consent",
            method="POST",
        )
        gather.say(
            "Welcome to ToonLine. This private AI demo is for invited adults only. Google Gemini processes dialogue and may review it. Use fictional details only. If you are at least eighteen and agree, choose your character. "
            + " ".join(
                f"Press {c['digit']} for {c['name']}." for c in ctrl.catalog.cast()
            )
        )
        response.hangup()
        return Response(str(response), media_type="application/xml")

    @app.post("/voice/consent")
    async def consent(request: Request):
        form = await verified(request)
        if form.get("To") != cfg.twilio_phone_number:
            raise HTTPException(403)
        selection = next(
            (
                c["id"]
                for c in ctrl.catalog.cast()
                if str(c["digit"]) == form.get("Digits")
            ),
            None,
        )
        if not selection:
            return Response(
                "<Response><Hangup/></Response>", media_type="application/xml"
            )
        s = next((s for s in ctrl.active.values() if s.sid == form["CallSid"]), None)
        if not s:
            number = form.get("From", "")
            s, _ = ctrl.prepare(
                number if re.fullmatch(PHONE, number) else "",
                inbound=True,
                character=selection,
                sid=form["CallSid"],
            )
        return Response(twiml(cfg, s), media_type="application/xml")

    @app.post("/voice/done")
    async def done(request: Request):
        form = await verified(request)
        goodbye = (
            "Thanks for visiting! ToonLine, signing off."
            if "goodbye" in form.get("HandoffData", "")
            else "My radio lost the signal. See you next flight!"
        )
        return Response(
            f"<Response><Say>{goodbye}</Say><Hangup/></Response>",
            media_type="application/xml",
        )

    @app.post("/voice/status")
    async def status(request: Request):
        form = await verified(request)
        state = form.get("CallStatus")
        s = next((s for s in ctrl.active.values() if s.sid == form["CallSid"]), None)
        if s and s.id not in ctrl.loops:
            if state in {"failed", "busy", "no-answer", "canceled", "completed"}:
                await ctrl.finish(s, state if state != "completed" else "failed")
            elif state == "ringing":
                s.status = "ringing"
                ctrl.store.update(s)
        return Response(status_code=204)

    @app.websocket("/voice/relay")
    async def relay(ws: WebSocket):
        if not signed(cfg, ws):
            return await ws.close(code=1008)
        await ws.accept()
        try:
            setup = SetupMessage.model_validate(
                await asyncio.wait_for(ws.receive_json(), 8)
            )
            key = (setup.custom_parameters or {}).get("session")
            s = ctrl.active.get(key) if isinstance(key, str) else None
            if (
                not s
                or key in ctrl.loops
                or not setup.call_sid
                or setup.account_sid != cfg.twilio_account_sid
                or (s.sid and setup.call_sid != s.sid)
            ):
                return await ws.close(code=1008)
            s.sid = setup.call_sid
            loop = ctrl.connect(s, ws.send_json)
            try:
                async with asyncio.timeout(245):
                    while True:
                        await loop.receive(await ws.receive_json())
            finally:
                ctrl.schedule_finish(s)
        except WebSocketDisconnect:
            pass
        except (TimeoutError, ValidationError, ValueError):
            await ws.close(code=1008)

    static = Path(__file__).parent.parent / "web"
    if static.exists():
        app.mount("/", StaticFiles(directory=static, html=True))
    return app
