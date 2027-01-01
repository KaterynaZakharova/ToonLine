"""Single operator login. No credential or session is embedded in public assets."""

import io
import secrets
from collections import deque
from pathlib import Path
from time import monotonic

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from PIL import Image, ImageOps
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .catalog import VOICES, Guide, enabled


class Login(BaseModel):
    username: str = Field(max_length=80)
    password: str = Field(max_length=256)


def portrait(data):
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "Choose an image up to 5 MB.")
    try:
        with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as im:
            if im.width * im.height > 16000000 or getattr(im, "is_animated", False):
                raise ValueError
            im.thumbnail((1400, 1600))
            cleaned = ImageOps.exif_transpose(im).convert("RGBA")
            cleaned.info.clear()
            dest = io.BytesIO()
            cleaned.save(dest, "WEBP", quality=90)
            return dest.getvalue()
    except (ValueError, OSError, Image.DecompressionBombError, SyntaxError):
        raise HTTPException(
            422, "Use a valid still PNG, JPEG or WebP up to 16 megapixels."
        ) from None


def install(app, ctrl):
    cfg = ctrl.cfg
    catalog = ctrl.catalog
    sessions = {}
    attempts = deque()

    def check(request: Request):
        if sessions.get(request.cookies.get("toonline_admin"), 0) <= monotonic():
            raise HTTPException(401, "Please sign in.")
        if request.method != "GET" and request.headers.get("x-toonline") != "admin":
            raise HTTPException(403, "Missing form header.")

    @app.get("/admin")
    async def page():
        return FileResponse(
            Path(__file__).resolve().parent.parent / "web/admin.html",
            headers={"X-Frame-Options": "DENY", "Cache-Control": "no-store"},
        )

    @app.post("/api/admin/login")
    async def login(data: Login, response: Response):
        if len(cfg.admin_password) < 12 or cfg.admin_password == cfg.demo_code:
            raise HTTPException(
                503,
                "Set a separate ADMIN_PASSWORD of 12 or more characters in .env and restart.",
            )
        t = monotonic()
        while attempts and attempts[0] < t - 60:
            attempts.popleft()
        if len(attempts) >= 10:
            raise HTTPException(429, "Please wait one minute before trying again.")
        if data.username != "admin" or not secrets.compare_digest(
            data.password.encode(), cfg.admin_password.encode()
        ):
            attempts.append(t)
            raise HTTPException(401, "Check the username and password.")
        attempts.clear()
        sessions.clear()
        token = secrets.token_urlsafe(32)
        sessions[token] = t + 8 * 3600
        response.set_cookie(
            "toonline_admin",
            token,
            max_age=28800,
            httponly=True,
            samesite="strict",
            secure=cfg.live,
            path="/api/admin",
        )
        return {"ok": True}

    @app.get("/api/park")
    async def public(response: Response):
        response.headers["Cache-Control"] = "no-store"
        return catalog.public()

    @app.get("/portraits/{key}")
    async def image(key: str):
        row = catalog.db.execute(
            "SELECT portrait FROM cast_members WHERE id=?", (key,)
        ).fetchone()
        if not row or not row[0]:
            raise HTTPException(404)
        return Response(
            row[0],
            media_type="image/webp",
            headers={"X-Content-Type-Options": "nosniff"},
        )

    router = APIRouter(prefix="/api/admin", dependencies=[Depends(check)])

    @router.get("/settings")
    async def settings(response: Response):
        response.headers["Cache-Control"] = "no-store"
        return {
            "characters": catalog.cast(True),
            "guide": catalog.guide(),
            "voices": [
                {"name": k, "id": v, "enabled": enabled(v)} for k, v in VOICES.items()
            ],
        }

    @router.post("/logout")
    async def logout(request: Request, response: Response):
        sessions.pop(request.cookies.get("toonline_admin"), None)
        response.delete_cookie("toonline_admin", path="/api/admin")
        return {"ok": True}

    @router.put("/guide")
    async def save(guide: Guide):
        return catalog.save(guide)

    @router.post("/characters")
    async def publish(request: Request):
        if int(request.headers.get("content-length", "0")) > 6 * 1024 * 1024:
            raise HTTPException(413, "Choose an image up to 5 MB.")
        async with request.form(max_files=1, max_fields=5, max_part_size=8192) as form:
            name = str(form.get("name", "")).strip()
            persona = str(form.get("persona", "")).strip()
            if not 1 <= len(name) <= 45 or not name.isprintable() or len(persona) > 500:
                raise HTTPException(
                    422,
                    "Use a name of 1–45 characters and at most 500 characters of personality.",
                )
            upload = form.get("image")
            image = None
            if getattr(upload, "filename", None):
                image = await run_in_threadpool(portrait, await upload.read(5242881))
            key = catalog.publish(
                str(form.get("id", "")),
                name,
                str(form.get("voice", "")),
                persona,
                image,
            )
            return {"id": key}

    @router.delete("/characters/{key}")
    async def remove(key: str):
        if key == "pipflare":
            raise HTTPException(409, "The original character stays on line 1.")
        with catalog.db:
            if not catalog.db.execute(
                "DELETE FROM cast_members WHERE id=?", (key,)
            ).rowcount:
                raise HTTPException(404, "Character not found.")
        return {"ok": True}

    app.include_router(router)
