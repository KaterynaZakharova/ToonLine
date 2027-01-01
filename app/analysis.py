"""All persisted interpretation is assembled from a closed vocabulary."""

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .domain import PARK, now
from .engine import mentioned

Ride = Annotated[
    str, Field(pattern=r"^(meteor|dino|moon|galaxy|nebula|ride_[0-9a-f]{10})$")
]
Interest = Literal["dinosaurs", "space", "thrills", "gentle", "water", "racing"]
INTERESTS = {
    "space": "space rides",
    "dinosaurs": "dinosaurs",
    "thrills": "thrill rides",
    "gentle": "gentle rides",
    "water": "water rides",
    "racing": "racing",
}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Reaction(Strict):
    attraction: Ride
    category: Literal["ride", "queue"]
    sentiment: Literal["positive", "negative", "neutral"]
    issue: Literal["long_wait", "too_intense", "other", "none"]
    confidence: float = Field(ge=0, le=1)


class Extraction(Strict):
    reactions: list[Reaction]
    interests: list[Interest]


class FeedbackRecord(Reaction):
    source_turn: int
    timestamp: str = Field(default_factory=now)

    def display(self, park=PARK):
        name = park[self.attraction].name
        label = {
            "positive": "enjoyed",
            "negative": "disliked",
            "neutral": "felt neutral about",
        }[self.sentiment]
        obj = name if self.category == "ride" else f"the queue at {name}"
        summary = f"The visitor {label} {obj}."
        if self.issue == "long_wait":
            summary = f"The wait at {name} felt too long."
        if self.issue == "too_intense":
            summary = f"{name} felt too intense."
        return {
            **self.model_dump(),
            "name": name,
            "summary": summary,
            "score": {"negative": -1, "neutral": 0, "positive": 1}[self.sentiment],
        }


class CharacterMemory(Strict):
    interest: Interest
    confidence: float = Field(ge=0, le=1)
    created_at: str = Field(default_factory=now)
    last_confirmed_at: str = Field(default_factory=now)


def fallback(text, focus, park=PARK):
    """Narrow deterministic fallback for a rehearsal or unavailable extraction service."""
    interests = []
    reactions = []
    text = text.lower().replace("scary-good", "great").replace("scary good", "great")
    for clause in re.split(r"[.!?,;]|\b(?:but|and|although|however)\b", text):
        keys = mentioned(clause, park)
        if keys:
            focus = keys[-1]
        liked = re.search(
            r"\b(love[d]?|enjoy(?:ed)?|like[d]?|favorite|favourite)\b", clause
        )
        negative = re.search(
            r"\b(awful|terrible|boring|hate[d]?|bad|horrible|too scary|never again|disliked|not good|didn't like|too fast|too long|not great)\b",
            clause,
        )
        positive = liked or re.search(
            r"\b(fun|great|amazing|awesome|fantastic|good|quick|fast|short|best)\b",
            clause,
        )
        if liked and not negative:
            for key in INTERESTS:
                if key in clause:
                    interests.append(key)
        queue = re.search(r"\b(queue|line|wait(?:ed|ing)?)\b", clause)
        long = (
            queue
            and re.search(r"\b(long|forever|hour|ages|slow|endless)\b", clause)
            and "not long" not in clause
        )
        if not focus or not (negative or positive or long):
            continue
        if not keys and not queue and any(k in clause for k in INTERESTS):
            continue
        issue = (
            "long_wait"
            if long
            else "too_intense"
            if not queue and "too scary" in clause
            else "none"
        )
        reactions.append(
            Reaction(
                attraction=focus,
                category="queue" if queue else "ride",
                sentiment="negative" if negative or long else "positive",
                issue=issue,
                confidence=0.75,
            )
        )
    return Extraction(reactions=reactions, interests=interests)
