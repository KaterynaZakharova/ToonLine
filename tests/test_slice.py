import json
from xml.etree.ElementTree import fromstring

import httpx
from fastapi.testclient import TestClient
from twilio.http.http_client import TwilioHttpClient
from twilio.http.response import Response
from twilio.request_validator import RequestValidator

from app.config import Settings
from app.main import create_app
from app.provider import GeminiProvider
from app.voice import Voice

NUMBER = "+12025550123"
SID = "CA" + "1" * 32


def config(**kw):
    return Settings(
        _env_file=None,
        live=True,
        public_base_url="https://test.example",
        twilio_account_sid="AC" + "2" * 32,
        twilio_auth_token="fixture",
        twilio_phone_number="+12025550124",
        demo_code="test-only-123",
        identity_key="x" * 32,
        gemini_api_key="fixture",
        database_url="sqlite:///:memory:",
        **kw,
    )


class FakeTransport(TwilioHttpClient):
    def request(self, method, url, **kw):
        assert method == "POST" and url.endswith("/Calls.json")
        self.sent = kw["data"]
        return Response(
            201,
            json.dumps({"sid": SID, "status": "queued"}),
            {"Content-Type": "application/json"},
        )


def example_stream():
    frames = [
        {"event_type": "step.start", "index": 0, "step": {"type": "thought"}},
        {
            "event_type": "step.delta",
            "index": 0,
            "delta": {"type": "thought_summary", "text": "never read aloud"},
        },
        {
            "event_type": "step.start",
            "index": 1,
            "step": {
                "type": "model_output",
                "content": [{"type": "text", "text": "Great"}],
            },
        },
        {
            "event_type": "step.delta",
            "index": 1,
            "delta": {"type": "text", "text": " flying!"},
        },
        {"event_type": "step.stop", "index": 1},
        {"event_type": "interaction.completed", "interaction": {"status": "completed"}},
    ]
    return httpx.Response(
        200,
        headers={"Content-Type": "text/event-stream"},
        text="".join("data: " + json.dumps(e) + "\n\n" for e in frames)
        + "data: [DONE]\n\n",
    )


def sign(cfg, url, params=None):
    return {
        "X-Twilio-Signature": RequestValidator(cfg.twilio_auth_token).compute_signature(
            url, params or {}
        )
    }


def request_call(c, cfg, **kwargs):
    return c.post(
        "/calls/outbound",
        json={"number": NUMBER, "code": cfg.demo_code, "consent": True, **kwargs},
    )


def setup(cfg, key):
    return {
        "type": "setup",
        "accountSid": cfg.twilio_account_sid,
        "callSid": SID,
        "customParameters": {"session": key},
    }


def test_outbound_slice():
    cfg = config()
    transport = FakeTransport()
    requests = []

    def handle(request):
        payload = json.loads(request.content)
        requests.append(payload)
        if payload.get("stream"):
            return example_stream()
        return httpx.Response(503)

    model = GeminiProvider(cfg, httpx.MockTransport(handle))
    with TestClient(create_app(cfg, Voice(cfg, transport), model)) as c:
        response = request_call(c, cfg)
        assert response.status_code == 200, response.text
        data = transport.sent
        assert data["To"] == NUMBER and data["From"] == cfg.twilio_phone_number
        relay = fromstring(data["Twiml"]).find("Connect/ConversationRelay")
        assert relay.get("url") == cfg.socket
        assert "Captain Pipflare" in relay.get("welcomeGreeting")
        key = relay.find("Parameter").get("value")
        with c.websocket_connect("/voice/relay", headers=sign(cfg, cfg.socket)) as ws:
            ws.send_json(setup(cfg, key))
            ws.send_json({"type": "prompt", "voicePrompt": "It", "last": False})
            ws.send_json(
                {"type": "prompt", "voicePrompt": "It was great", "last": True}
            )
            chunks = [ws.receive_json() for _ in range(3)]
            assert [m["last"] for m in chunks] == [False, False, True]
            assert "".join(m["token"] for m in chunks) == "Great flying!"
            args = requests[0]
            assert args["input"][-1]["content"] == "It was great" and args["stream"]
