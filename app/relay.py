import asyncio
from contextlib import suppress
from time import perf_counter

from fastapi import WebSocketDisconnect
from httpx import HTTPError
from tac.models.voice import InterruptMessage, PromptMessage

from . import engine
from .domain import event
from .provider import QuotaExceeded


class Relay:
    """One reader and one cancellable writer per call. A sent reply stays provisional."""

    def __init__(self, session, model, send, tools=None):
        self.s = session
        self.model = model
        self.send = send
        self.tools = tools
        self.writer = None
        self.history = []
        self.pending = session.greeting
        self.complete = True
        self.epoch = 0

    async def cancel(self):
        self.epoch += 1
        if self.writer:
            self.writer.cancel()
            with suppress(
                asyncio.CancelledError, WebSocketDisconnect, RuntimeError, OSError
            ):
                await self.writer
            self.writer = None

    def commit(self, text):
        if text:
            self.history.append({"role": "assistant", "content": text})
            engine.heard(self.s, text)
        self.pending = ""
        self.complete = False

    async def finish_call(self):
        event(self.s, "tool", name="finish_call")
        await self.send({"type": "end", "handoffData": '{"reason":"goodbye"}'})

    async def receive(self, msg):
        kind = msg.get("type")
        if kind == "interrupt":
            interrupt = InterruptMessage.model_validate(msg)
            self.s.interruptions += 1
            event(
                self.s,
                "interruption",
                duration_ms=interrupt.duration_until_interrupt_ms,
            )
            await self.cancel()
            prefix = interrupt.utterance_until_interrupt or ""
            self.commit(prefix if self.pending.startswith(prefix) else "")
            await self.send({"type": "text", "token": "", "last": True})
            return
        if kind == "error":
            event(self.s, "relay_error")
            return
        if kind != "prompt":
            return
        p = PromptMessage.model_validate(msg)
        text = (p.voice_prompt or "").strip()
        if not p.last or not text:
            return
        start = perf_counter()
        event(self.s, "stt_final")
        await self.cancel()
        self.commit(self.pending if self.complete else "")
        if engine.BYE.search(text):
            self.s.stage = "goodbye"
            await self.finish_call()
            return
        blocked = len(text) > 800 or engine.BLOCK.search(text)
        safe = "[private or unsafe request]" if blocked else text
        focus = engine.advance(self.s, safe)
        self.history = (self.history + [{"role": "user", "content": safe}])[-12:]
        if self.tools and not blocked:
            self.tools.observe(text, focus, self.s.turn)
        context = self.tools.context() if self.tools else ""
        self.writer = asyncio.create_task(
            self.respond(self.epoch, start, bool(blocked), context)
        )

    async def respond(self, epoch, start, blocked, context):
        async def emit(part):
            if self.epoch != epoch:
                return
            first = not self.pending
            self.pending += part
            await self.send({"type": "text", "token": part, "last": False})
            if first:
                latency = round((perf_counter() - start) * 1000)
                self.s.latencies.append(latency)
                event(self.s, "tts_first_text", latency_ms=latency)

        if blocked:
            await emit(engine.REDIRECT)
        elif self.tools and self.tools.quota_exhausted:
            await self.finish_call()
            return
        else:
            event(self.s, "model_start")
            try:
                async with asyncio.timeout(12):
                    async for part in self.model.stream(
                        engine.instructions(self.s, context), self.history.copy()
                    ):
                        if self.epoch != epoch:
                            return
                        if not self.pending:
                            event(self.s, "model_first_token")
                        if engine.BLOCK.search(self.pending[-80:] + part):
                            await emit(" Let's talk about the park instead.")
                            break
                        await emit(part)
            except (WebSocketDisconnect, OSError):
                return
            except QuotaExceeded:
                event(self.s, "gemini_quota_exceeded")
                if self.tools:
                    self.tools.quota_exhausted = True
                if not self.pending:
                    await emit("My radio needs a rest. Let's fly again later!")
            except (HTTPError, ValueError, RuntimeError, TimeoutError, KeyError) as exc:
                event(self.s, "generation_error", kind=type(exc).__name__)
            if not self.pending:
                await emit("My radio fluttered! Could you say that again?")
        if self.epoch == epoch:
            await self.send({"type": "text", "token": "", "last": True})
            self.complete = True
