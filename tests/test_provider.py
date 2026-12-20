import asyncio
import json

import httpx
import pytest

from app.domain import CallSession
from app.provider import GeminiProvider
from app.relay import Relay
from app.tools import Tools

from .test_relay import prompt
from .test_slice import config, example_stream


@pytest.mark.asyncio
async def test_gemini_dialogue_and_batched_extraction():
    calls = []

    async def handle(req):
        data = json.loads(req.content)
        assert req.headers["x-goog-api-key"] == "fixture"
        assert req.headers["api-revision"] == "2026-05-20"
        assert (
            req.url.host == "generativelanguage.googleapis.com"
            and req.url.path == "/v1beta/interactions"
        )
        assert data["model"] == "gemini-3.5-flash-lite" and data["store"] is False
        calls.append(data)
        if data.get("stream"):
            assert req.url.params["alt"] == "sse"
            return example_stream()
        assert data["response_format"]["mime_type"] == "application/json"
        assert "reactions" in data["response_format"]["schema"]["properties"]
        result = {
            "reactions": [
                {
                    "attraction": "meteor",
                    "source_turn": 1,
                    "category": "ride",
                    "sentiment": "positive",
                    "issue": "none",
                    "confidence": 0.96,
                },
                {
                    "attraction": "meteor",
                    "source_turn": 2,
                    "category": "queue",
                    "sentiment": "negative",
                    "issue": "long_wait",
                    "confidence": 0.9,
                },
            ],
            "interests": ["space"],
        }
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "steps": [
                    {"type": "thought"},
                    {
                        "type": "model_output",
                        "content": [{"type": "text", "text": json.dumps(result)}],
                    },
                ],
            },
        )

    model = GeminiProvider(config(), httpx.MockTransport(handle))
    async with model.client:
        s = CallSession()
        tools = Tools(s, None, model)
        q = asyncio.Queue()
        r = Relay(s, model, q.put, tools)
        for utterance in ["It was a blast!", "The queue dragged on for ages."]:
            await r.receive(prompt(utterance))
            await r.writer
            assert r.pending == "Great flying!"
        assert len(calls) == 2 and all(c["stream"] for c in calls)
        assert calls[1]["input"][-2] == {
            "type": "model_output",
            "content": [{"type": "text", "text": "Great flying!"}],
        }
        report = await tools.finish()
        assert not tools.turns
        assert len(calls) == 3 and len(json.loads(calls[2]["input"])) == 2
        assert [item["sentiment"] for item in report["feedback"]] == [
            "positive",
            "negative",
        ]
        assert report["feedback"][1]["source_turn"] == 2
        assert not report["fallback"]


@pytest.mark.asyncio
async def test_quota_no_retry_no_second_model():
    requests = []

    def handle(req):
        requests.append(req)
        return httpx.Response(429, json={"error": {"code": 429}})

    model = GeminiProvider(config(), httpx.MockTransport(handle))
    async with model.client:
        s = CallSession()
        tools = Tools(s, None, model)
        q = asyncio.Queue()
        r = Relay(s, model, q.put, tools)
        await r.receive(prompt("The ride was great but the line took forever"))
        await r.writer
        assert "radio" in r.pending
        report = await tools.finish()
        assert (
            report["fallback"] and len(report["feedback"]) == 2 and len(requests) == 1
        )


@pytest.mark.asyncio
async def test_invalid_json_falls_back_and_clears():
    model = GeminiProvider(
        config(),
        httpx.MockTransport(
            lambda req: httpx.Response(200, json={"status": "completed", "steps": []})
        ),
    )
    async with model.client:
        tools = Tools(CallSession(), None, model)
        tools.observe("It was great", "dino", 1)
        report = await tools.finish()
        assert (
            not tools.turns
            and report["feedback"][0]["attraction"] == "dino"
            and report["fallback"]
        )


@pytest.mark.asyncio
async def test_private_text_never_sent():
    requests = []

    def handle(req):
        requests.append(req)
        return example_stream()

    model = GeminiProvider(config(), httpx.MockTransport(handle))
    async with model.client:
        s = CallSession()
        tools = Tools(s, None, model)
        r = Relay(s, model, asyncio.Queue().put, tools)
        await r.receive(prompt("Call me at 202-555-0123"))
        await r.writer
        await tools.finish()
        assert not requests and "555" not in str(r.history)
