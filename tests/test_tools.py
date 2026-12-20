import pytest
from pydantic import ValidationError

from app.analysis import Reaction, fallback
from app.domain import CallSession
from app.engine import advance, instructions
from app.store import Store
from app.tools import Tools


@pytest.mark.asyncio
async def test_mixed_and_memory(tmp_path):
    url = "sqlite:///" + str(tmp_path / "test.db")
    store = Store(url)
    s = CallSession(recall=True)
    store.start(s, "opaque")
    tools = Tools(s, store, None)
    for turn in (1, 2):
        tools.observe("The ride was great but the queue was terrible.", "meteor", turn)
    tools.observe("I love dinosaurs.", "dino", 3)
    report = await tools.finish()
    store.update(s, report)
    store.db.close()
    reopened = Store(url)
    assert reopened.result(s.id)["report"]["saved"] == ["dinosaurs"]
    assert Tools(s, reopened, None).get_character_memory() == ["dinosaurs"]
    assert Tools(CallSession(recall=True), reopened, None).get_character_memory() == []
    assert [(r["category"], r["sentiment"]) for r in report["feedback"]] == [
        ("ride", "positive"),
        ("queue", "negative"),
    ]
    with pytest.raises(ValidationError):
        tools.save_memory("my address is 123")
    with pytest.raises(ValueError):
        tools.get_attraction_info("unknown")
    advance(s, "Okay")
    assert (
        "Meteor Mountain"
        not in instructions(s).split("one new ride from ")[1].split(" until")[0]
    )
    advance(s, "Let's just chat")
    assert s.chat_only and "No feedback questions" in instructions(s)


def test_scary_good():
    r = fallback("Scary-good. But the line took forever.", "meteor")
    assert r.reactions[0].sentiment == "positive"
    assert r.reactions[1].issue == "long_wait"
    with pytest.raises(ValidationError):
        Reaction.model_validate(
            {**r.reactions[0].model_dump(), "attraction": "unlisted"}
        )


def test_out_of_order():
    t = Tools(CallSession(), None, None)
    t.save_feedback(fallback("great", "dino").reactions[0], 2)
    t.save_feedback(fallback("awful", "dino").reactions[0], 1)
    assert t.s.feedback[("dino", "ride")].sentiment == "positive"
