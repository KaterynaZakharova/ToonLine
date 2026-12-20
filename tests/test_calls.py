from time import sleep
from xml.etree.ElementTree import fromstring

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.main import create_app
from app.provider import Rehearsal
from app.voice import Voice

from .test_relay import prompt
from .test_slice import NUMBER, SID, FakeTransport, config, request_call, setup, sign


def form(c, cfg, path, **extra):
    data = {"AccountSid": cfg.twilio_account_sid, "CallSid": SID, **extra}
    return c.post(path, data=data, headers=sign(cfg, cfg.public_base_url + path, data))


def poll(c, token, status):
    for i in range(50):
        row = c.get("/calls/report", headers={"X-Call-Key": token}).json()
        if row.get("status") == status:
            return row["report"]
        sleep(0.02)
    raise AssertionError(row)


def test_consent_and_signatures():
    cfg = config(allowed_numbers=NUMBER)
    with TestClient(create_app(cfg, Voice(cfg, FakeTransport()), Rehearsal())) as c:
        assert request_call(c, cfg, consent=False).status_code == 403
        assert request_call(c, cfg, number="123").status_code == 422
        assert request_call(c, cfg, number="+12025550129").status_code == 403
        assert request_call(c, cfg, code="wrong").status_code == 403
        assert c.post("/voice/inbound", data={"From": NUMBER}).status_code == 403
        assert c.post("/voice/status", data={"CallSid": SID}).status_code == 403
        with pytest.raises(WebSocketDisconnect), c.websocket_connect("/voice/relay"):
            pass
        assert c.post("/practice").status_code != 200
        token = request_call(c, cfg).json()["id"]
        assert request_call(c, cfg).status_code == 429
        assert form(c, cfg, "/voice/status", CallStatus="ringing").status_code == 204
        poll(c, token, "ringing")
        form(c, cfg, "/voice/status", CallStatus="no-answer")
        form(c, cfg, "/voice/status", CallStatus="ringing")
        poll(c, token, "no-answer")


def test_complete_and_return():
    cfg = config()
    fake = FakeTransport()
    with TestClient(create_app(cfg, Voice(cfg, fake), Rehearsal())) as c:
        token = request_call(c, cfg, recall=True).json()["id"]
        key = fromstring(fake.sent["Twiml"]).find(".//Parameter").get("value")
        assert c.get("/calls/report", headers={"X-Call-Key": key}).status_code == 404
        with c.websocket_connect("/voice/relay", headers=sign(cfg, cfg.socket)) as ws:
            ws.send_json(setup(cfg, key))
            for text in [
                "Scary-good. But the line took forever.",
                "Dino River was amazing! I love dinosaurs.",
                "My school is Secret Academy",
            ]:
                ws.send_json(prompt(text))
                while not ws.receive_json()["last"]:
                    pass
            poll(c, token, "connected")
            ws.send_json(prompt("Goodbye!"))
            assert ws.receive_json()["type"] == "end"
        result = poll(c, token, "completed")
        assert len(result["feedback"]) == 3 and result["saved"] == ["dinosaurs"]
        assert result["recommended"] and result["issues"]
        assert "Academy" not in "".join(c.app.state.controller.store.db.iterdump())
        for i, number in enumerate([NUMBER, "anonymous", "+12025550129"]):
            sid = "CA" + str(i + 4) * 32
            response = form(
                c,
                cfg,
                "/voice/inbound",
                CallSid=sid,
                From=number,
                To=cfg.twilio_phone_number,
            )
            intro = fromstring(response.content)
            assert (
                intro.find("Gather").get("action")
                == cfg.public_base_url + "/voice/consent"
            )
            assert intro.find(".//ConversationRelay") is None
            response = form(
                c,
                cfg,
                "/voice/consent",
                CallSid=sid,
                From=number,
                To=cfg.twilio_phone_number,
                Digits="1",
            )
            xml = fromstring(response.content)
            greeting = xml.find(".//ConversationRelay").get("welcomeGreeting")
            assert ("dinosaurs" in greeting) == (number == NUMBER)
            assert "Max" not in greeting
            with c.websocket_connect(
                "/voice/relay", headers=sign(cfg, cfg.socket)
            ) as ws:
                ws.send_json(
                    {
                        **setup(cfg, xml.find(".//Parameter").get("value")),
                        "callSid": sid,
                    }
                )
                ws.send_json(prompt("Who's Professor Nova?"))
                assert ws.receive_json()["token"] == "Professor "


def test_rehearsal():
    with TestClient(
        create_app(Settings(_env_file=None, database_url="sqlite:///:memory:"))
    ) as c:
        assert not c.get("/health").json()["live"]
        token = c.post("/practice").json()["id"]
        for text in ("The ride was great but the queue was terrible.", "Goodbye"):
            r = c.post(
                "/practice/turn", headers={"X-Call-Key": token}, json={"text": text}
            )
            assert r.status_code == 200
        assert len(poll(c, token, "completed")["feedback"]) == 2


def test_signed_completion_and_wrong_binding():
    cfg = config()
    fake = FakeTransport()
    with TestClient(create_app(cfg, Voice(cfg, fake), Rehearsal())) as c:
        request_call(c, cfg)
        key = fromstring(fake.sent["Twiml"]).find(".//Parameter").get("value")
        with c.websocket_connect("/voice/relay", headers=sign(cfg, cfg.socket)) as ws:
            ws.send_json({**setup(cfg, key), "callSid": "CA" + "5" * 32})
            assert ws.receive()["code"] == 1008
        response = form(c, cfg, "/voice/done", HandoffData='{"reason":"goodbye"}')
        assert "signing off" in fromstring(response.content).find("Say").text


def test_no_credentials_fail_closed():
    with pytest.raises(RuntimeError):
        create_app(Settings(_env_file=None, live=True, twilio_auth_token=""))


def test_inbound_decline():
    cfg = config()
    with TestClient(create_app(cfg, Voice(cfg, FakeTransport()), Rehearsal())) as c:
        for digits in ("2", ""):
            r = form(
                c,
                cfg,
                "/voice/consent",
                From=NUMBER,
                To=cfg.twilio_phone_number,
                Digits=digits,
            )
            assert fromstring(r.content).find("Hangup") is not None
            assert not c.app.state.controller.active
        assert c.post("/voice/consent", data={"Digits": "1"}).status_code == 403
