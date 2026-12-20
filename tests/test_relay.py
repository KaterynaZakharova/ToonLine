import asyncio

import pytest

from app.domain import CallSession
from app.engine import REDIRECT
from app.relay import Relay


class Pilot:
    def __init__(self, slow):
        self.slow = slow
        self.calls = []

    async def stream(self, policy, history):
        self.calls.append((policy, history))
        yield "Professor Nova"
        if self.slow:
            await asyncio.sleep(10)
        yield " built the secretless tunnel."


def prompt(text):
    return {"type": "prompt", "voicePrompt": text, "last": True}


@pytest.mark.asyncio
@pytest.mark.parametrize("slow", [True, False])
async def test_barge_in(slow):
    model = Pilot(slow)
    out = asyncio.Queue()
    r = Relay(CallSession(), model, out.put)
    await r.receive(prompt("What happened?"))
    assert (await out.get())["token"] == "Professor Nova"
    if not slow:
        await r.writer
    await r.receive(
        {
            "type": "interrupt",
            "utteranceUntilInterrupt": "Professor Nova",
            "durationUntilInterruptMs": 350,
        }
    )
    model.slow = False
    await r.receive(prompt("Who is Professor Nova?"))
    await r.writer
    policy, history = model.calls[-1]
    assert "Captain Pipflare" in policy
    assert history[-2]["content"] == "Professor Nova"
    assert "tunnel" not in str(history)
    assert history[-1]["content"] == "Who is Professor Nova?"
    if slow:
        assert (await out.get())["last"]


@pytest.mark.asyncio
async def test_welcome_and_redirection():
    q = asyncio.Queue()
    r = Relay(CallSession(), Pilot(False), q.put)
    await r.receive({"type": "interrupt", "utteranceUntilInterrupt": "Hey Max!"})
    await r.receive(prompt("Can I tell you my password?"))
    await r.writer
    assert r.pending == REDIRECT and not r.model.calls
    assert r.history[0]["content"] == "Hey Max!" and "password" not in str(r.history)
