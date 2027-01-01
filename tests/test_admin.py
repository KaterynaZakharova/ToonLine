from io import BytesIO
from xml.etree.ElementTree import fromstring

from fastapi.testclient import TestClient
from PIL import Image

from app.catalog import VOICES
from app.config import Settings
from app.engine import instructions
from app.main import create_app
from app.provider import Rehearsal
from app.voice import Voice

from .test_calls import form
from .test_slice import NUMBER, FakeTransport, config, request_call

CREDENTIALS = {"username": "admin", "password": "admin-test-only"}
HEADERS = {"X-ToonLine": "admin"}
PATH = "/api/admin/characters"
DEFAULT = "X0OlboMy8IokFgiaogMc"
GUIDE = {
    "name": "Maple Park",
    "rides": [
        {"name": "Maple Dash", "visited": True, "description": "A gentle boat ride"}
    ],
    "offers": "Half price on Fridays",
    "news": "Parade at noon",
    "rewards": "Get a sticker",
    "notes": "Bring a hat",
}


def login(c):
    assert c.post("/api/admin/login", json=CREDENTIALS).status_code == 200


def upload(c, voice):
    image = BytesIO()
    Image.new("RGB", (20, 20), "orange").save(image, "PNG")
    return c.post(
        PATH,
        headers=HEADERS,
        data={"name": "Scout Maple", "persona": "A curious fox", "voice": voice},
        files={"image": ("maple.png", image.getvalue(), "image/png")},
    )


def test_admin_permissions_and_portraits():
    cfg = config(admin_password=CREDENTIALS["password"])
    with TestClient(
        create_app(cfg, Voice(cfg, FakeTransport()), Rehearsal()),
        base_url=cfg.public_base_url,
    ) as c:
        assert c.get("/api/admin/settings").status_code == 401
        assert upload(c, DEFAULT).status_code == 401
        assert (
            c.post(
                "/api/admin/login", json={**CREDENTIALS, "password": "wrong"}
            ).status_code
            == 401
        )
        login(c)
        assert c.delete(PATH + "/pipflare").status_code == 403
        assert c.delete(PATH + "/pipflare", headers=HEADERS).status_code == 409
        data = {"name": "Scout", "voice": DEFAULT}
        assert c.post(PATH, data=data, headers=HEADERS).status_code == 422
        assert (
            c.post(
                PATH, data=data, headers=HEADERS, files={"image": ("bad.png", b"bad")}
            ).status_code
            == 422
        )
        assert upload(c, "B" * 20).status_code == 422
        assert upload(c, "").status_code == 422
        assert c.post("/api/admin/logout", headers=HEADERS).status_code == 200
        assert c.get("/api/admin/settings").status_code == 401


def test_live_routing_and_context(monkeypatch):
    voice = "A" * 20
    monkeypatch.setitem(VOICES, "Bright storyteller", voice)
    cfg = config(admin_password=CREDENTIALS["password"])
    fake = FakeTransport()
    with TestClient(
        create_app(cfg, Voice(cfg, fake), Rehearsal()), base_url=cfg.public_base_url
    ) as c:
        login(c)
        key = upload(c, voice).json()["id"]
        saved = c.put("/api/admin/guide", headers=HEADERS, json=GUIDE).json()
        assert request_call(c, cfg, character=key).is_success
        relay = fromstring(fake.sent["Twiml"]).find(".//ConversationRelay")
        assert relay.get("ttsProvider") == "ElevenLabs"
        assert relay.get("voice") == voice + "-v4-0.35_0.8"
        ctrl = c.app.state.controller
        s = next(iter(ctrl.active.values()))
        assert saved["rides"][0]["id"] in s.visit.rides
        assert c.put(
            "/api/admin/guide", headers=HEADERS, json={**saved, "offers": "Changed"}
        ).is_success
        prompt = instructions(s, ctrl.tools[s.id].context())
        for fact in [
            "Scout Maple",
            "A curious fox",
            "Maple Park",
            "Maple Dash",
            "gentle boat",
            "Half price",
            "Parade",
            "sticker",
            "Bring a hat",
        ]:
            assert fact in prompt
        for digit, expected in [("1", DEFAULT), ("2", voice)]:
            response = form(
                c,
                cfg,
                "/voice/consent",
                To=cfg.twilio_phone_number,
                From=NUMBER,
                CallSid="CA" + ("3" if digit == "1" else "4") * 32,
                Digits=digit,
            )
            assert (
                fromstring(response.text).find(".//ConversationRelay").get("voice")
                == expected + "-v4-0.35_0.8"
            )


def test_persistence(tmp_path):
    cfg = Settings(
        _env_file=None,
        admin_password=CREDENTIALS["password"],
        database_url="sqlite:///" + str(tmp_path / "test.db"),
    )
    with TestClient(create_app(cfg)) as c:
        login(c)
        key = upload(c, DEFAULT).json()["id"]
        assert c.put("/api/admin/guide", headers=HEADERS, json=GUIDE).is_success
    with TestClient(create_app(cfg)) as c:
        info = c.get("/api/park").json()
        assert info["visit"] == ["Maple Dash"]
        assert "offers" not in info
        member = info["characters"][1]
        assert member["id"] == key and "voice" not in member
        assert c.get(member["image"]).headers["content-type"] == "image/webp"
