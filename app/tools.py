import asyncio
import json

from httpx import HTTPError

from .analysis import INTERESTS, CharacterMemory, FeedbackRecord, Reaction, fallback
from .domain import Mode, event
from .engine import mentioned


class Tools:
    """Only the controller supplies identity. Model outputs can select finite park values."""

    def __init__(self, s, store, model):
        self.s = s
        self.store = store
        self.model = model
        self.turns = {}
        self.quota_exhausted = False
        self.context_cache = ""
        self.fallback_used = False
        self.incomplete = False

    def log(self, name):
        event(self.s, "tool", name=name)

    def get_visit_context(self):
        self.log("get_visit_context")
        v = self.s.visit
        if not v:
            return {}
        return {
            "date": v.date,
            "character": self.s.character.name,
            "visited": [self.s.park[k].name for k in v.rides],
        }

    def get_attraction_info(self, key):
        if key not in self.s.park:
            raise ValueError("Unknown ride")
        self.log("get_attraction_info")
        return self.s.park[key]

    def get_character_memory(self):
        self.log("get_character_memory")
        if not self.s.visitor or not self.s.recall:
            return []
        return [
            INTERESTS[m.interest]
            for m in self.store.memories(self.s.visitor.id, self.s.character.id)
        ]

    def get_recommendation(self):
        self.log("get_recommendation")
        s = self.s
        interests = s.preferences | {k for k, v in INTERESTS.items() if v in s.memories}
        candidates = (
            set(self.s.park) - s.discussed - set(s.visit.rides if s.visit else ())
        )
        too_much = any(r.issue == "too_intense" for r in s.feedback.values())
        if too_much:
            candidates = {k for k in candidates if self.s.park[k].intensity < 3}
        for item in s.feedback.values():
            if item.category == "ride" and item.sentiment == "positive":
                interests.update(self.s.park[item.attraction].tags)
        if candidates:
            return self.s.park[
                max(
                    sorted(candidates),
                    key=lambda k: (
                        len(interests.intersection(self.s.park[k].tags)),
                        -self.s.park[k].intensity,
                    ),
                )
            ].name

    def context(self):
        if not self.context_cache:
            lore = [self.get_attraction_info(k) for k in self.s.park]
            self.context_cache = (
                f"Visit: {self.get_visit_context()}. Fictional park guide: {lore}."
                + " Park information: "
                + json.dumps(
                    {"park": self.s.park_name, **self.s.updates}, ensure_ascii=False
                )
            )
        if self.s.stage == "recommend_or_chat":
            return (
                self.context_cache
                + f" Suggested next ride: {self.get_recommendation()}."
            )
        return self.context_cache

    def save_feedback(self, reaction: Reaction, turn):
        self.log("save_feedback")
        if (
            reaction.attraction not in self.s.park
            or reaction.confidence < 0.6
            or self.s.mode != Mode.POST
        ):
            return
        key = (reaction.attraction, reaction.category)
        if key in self.s.feedback and self.s.feedback[key].source_turn > turn:
            return
        self.s.feedback[key] = FeedbackRecord(**reaction.model_dump(), source_turn=turn)
        self.s.discussed.add(reaction.attraction)

    def save_memory(self, interest):
        memory = CharacterMemory(interest=interest, confidence=0.8)
        if self.s.recall and self.s.visitor and self.s.mode == Mode.POST:
            self.log("save_memory")
            self.store.remember(self.s.visitor.id, memory, self.s.character.id)
            return INTERESTS[interest]

    def observe(self, text, focus, turn):
        if self.s.mode != Mode.POST:
            return
        # Local hints keep the conversation responsive without competing for Gemini quota.
        known = fallback(text, focus, self.s.park)
        for item in known.reactions:
            self.save_feedback(item, turn)
        self.s.preferences.update(known.interests)
        if len(self.s.discussed) >= 2 and self.s.stage == "discuss_visit":
            self.s.stage = "recommend_or_chat"
        if hasattr(self.model, "extract"):
            if len(self.turns) >= 12:
                del self.turns[next(iter(self.turns))]
                self.incomplete = True
            self.turns[turn] = {"source_turn": turn, "focus": focus, "text": text}

    async def _analyze(self):
        if self.quota_exhausted:
            self.fallback_used = True
            self.turns.clear()
            return
        if not self.turns:
            return
        try:
            result = await asyncio.wait_for(
                self.model.extract(list(self.turns.values()), self.s.park), timeout=5
            )
            validated = []
            for row in result.reactions:
                src = self.turns.get(row.source_turn)
                if src and row.attraction in set(
                    mentioned(src["text"], self.s.park)
                ) | {src["focus"]}:
                    validated.append(
                        (
                            Reaction(**row.model_dump(exclude={"source_turn"})),
                            row.source_turn,
                        )
                    )
            # Only replace provisional results for turns included in the batch.
            self.s.feedback = {
                k: v
                for k, v in self.s.feedback.items()
                if v.source_turn not in self.turns
            }
            for item, turn in validated:
                self.save_feedback(item, turn)
            self.s.preferences = set(result.interests)
        except (
            HTTPError,
            ValueError,
            RuntimeError,
            KeyError,
            OSError,
            TimeoutError,
        ) as exc:
            self.fallback_used = True
            event(self.s, "extraction_fallback", kind=type(exc).__name__)
        finally:
            self.turns.clear()

    async def finish(self):
        await self._analyze()
        s = self.s
        feedback = [
            v.display(s.park)
            for v in sorted(
                s.feedback.values(), key=lambda r: (r.source_turn, r.category != "ride")
            )
        ]
        saved = [x for k in sorted(s.preferences)[:3] if (x := self.save_memory(k))]
        issues = [i["summary"] for i in feedback if i["sentiment"] == "negative"]
        summary = (
            " ".join(i["summary"] for i in feedback)
            or "No clear ride feedback was shared."
        )
        return {
            "feedback": feedback,
            "issues": issues,
            "summary": summary,
            "saved": saved,
            "recommended": self.get_recommendation()
            if s.mode == Mode.POST and feedback
            else None,
            "turns": s.turn,
            "interruptions": s.interruptions,
            "latency_ms": s.latencies,
            "fallback": self.fallback_used,
            "incomplete": self.incomplete,
        }
