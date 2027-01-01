import asyncio
import hashlib
import hmac
import sqlite3
from collections import deque
from time import monotonic

from fastapi import HTTPException

from .domain import CallSession, Mode, Visit, VisitorProfile, event, now, uid
from .relay import Relay
from .store import Store
from .tools import Tools


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


from .catalog import Catalog


class Controller:
    def __init__(self, cfg, model):
        self.cfg = cfg
        self.model = model
        self.store = Store(cfg.database_url)
        self.catalog = Catalog(self.store.db)
        self.active = {}
        self.tools = {}
        self.loops = {}
        self.timers = {}
        self.dials = deque()
        self.finishers = set()

    def identity(self, number):
        return hmac.digest(
            self.cfg.identity_key.encode(), number.encode(), "sha256"
        ).hex()

    def limit(self, number):
        t = monotonic()
        while self.dials and self.dials[0][0] < t - 3600:
            self.dials.popleft()
        key = self.identity(number)
        if len(self.dials) >= 25 or any(
            k == key and t - ts < 45 for ts, k in self.dials
        ):
            raise HTTPException(
                429, "Call limit reached. Please wait before trying again."
            )
        self.dials.append((t, key))

    def prepare(
        self, number="", inbound=False, recall=False, sid="", character="pipflare"
    ):
        snapshot, visited = self.catalog.snapshot(character)
        if len(self.active) >= 32:
            raise HTTPException(503, "All lines are busy.")
        token = uid()
        key = self.identity(number) if number and (inbound or recall) else None
        returning = self.store.visitor(key) if key else None
        if inbound:
            s = CallSession(
                id=digest(token),
                **snapshot,
                sid=sid,
                mode=Mode.FREE,
                visitor=returning,
                visit=None,
                recall=bool(returning),
            )
        else:
            s = CallSession(
                id=digest(token),
                **snapshot,
                visitor=returning or VisitorProfile(),
                visit=Visit(consent=True, rides=visited, character=character),
                recall=recall,
            )
        event(s, "call_received", direction=s.direction)
        self.store.start(s, key)
        tools = Tools(s, self.store, self.model)
        self.active[s.id] = s
        self.tools[s.id] = tools
        s.memories = tools.get_character_memory()
        tools.context()
        event(s, "initialized")
        self.timers[s.id] = asyncio.get_running_loop().call_later(
            90 if self.cfg.live else 600, self.expire, s
        )
        return s, token

    def expire(self, s):
        if s.id in self.active:
            self.schedule_finish(s, "failed" if self.cfg.live else "completed")

    def connect(self, s, send):
        self.timers.pop(s.id).cancel()
        s.status = "connected"
        self.store.update(s)
        model = (
            self.model.for_session(s)
            if hasattr(self.model, "for_session")
            else self.model
        )
        loop = Relay(s, model, send, self.tools[s.id])
        self.loops[s.id] = loop
        event(s, "connected")
        return loop

    def schedule_finish(self, s, status="completed"):
        task = asyncio.create_task(self.finish(s, status))
        self.finishers.add(task)
        task.add_done_callback(self.finishers.discard)

    async def finish(self, s, status="completed"):
        if not self.active.pop(s.id, None):
            return
        if timer := self.timers.pop(s.id, None):
            timer.cancel()
        tools = self.tools.pop(s.id)
        loop = self.loops.pop(s.id, None)
        s.status = "analyzing"
        event(s, "call_ended")
        self.store.update(s)
        if loop:
            await loop.cancel()
        report = None
        try:
            if status == "completed":
                report = await tools.finish()
        except (ValueError, sqlite3.Error, RuntimeError) as exc:
            event(s, "analysis_error", kind=type(exc).__name__)
            status = "failed"
        s.status = status
        s.ended = now()
        self.store.update(s, report)
        event(s, "post_call_completed", status=status)

    async def rehearse(self, s, text):
        out = []

        async def send(message):
            out.append(message)

        if s.id not in self.loops:
            loop = self.connect(s, send)
            self.timers[s.id] = asyncio.get_running_loop().call_later(
                600, self.expire, s
            )
        else:
            loop = self.loops[s.id]
            loop.send = send
        await loop.receive({"type": "prompt", "voicePrompt": text, "last": True})
        if loop.writer:
            await loop.writer
        if s.stage == "goodbye":
            await self.finish(s)
            return f"{s.character.name}, signing off. See you soon!"
        return "".join(m.get("token", "") for m in out).strip()
