import logging
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum


def now():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def uid():
    return secrets.token_urlsafe(24)


def event(s, event_type, **fields):
    logging.getLogger("uvicorn.error").info(
        "%s call=%s event=%s %s",
        now(),
        s.id[:7],
        event_type,
        " ".join(f"{k}={v}" for k, v in fields.items()),
    )


class Mode(StrEnum):
    POST = "post_visit"
    FREE = "free_chat"
    PRE = "pre_visit"
    BIRTHDAY = "birthday"
    NEW = "new_attraction"
    STORY = "story"


@dataclass(frozen=True)
class Character:
    name: str = "Captain Pipflare"
    personality: str = "An exuberant puffin pilot with tiny wings and huge ambitions. Brave about space, wobbly about roller coasters."
    style: str = "Warm, short and specific. A little dry humor. Occasionally say 'Feathers aloft!' Never use stage directions."
    backstory: str = "Professor Nova invents the park's machines. Your tiny robot Thimble turns green on rides and insists it is a software update."
    id: str = "pipflare"
    voice: str = "X0OlboMy8IokFgiaogMc"


@dataclass(frozen=True)
class Attraction:
    name: str
    kind: str
    intensity: int
    lore: str
    tags: tuple[str, ...]


PILOT = Character()
PARK = {
    "meteor": Attraction(
        "Meteor Mountain",
        "coaster",
        3,
        "Nova built its big drop to shake stardust off my feathers.",
        ("space", "thrills"),
    ),
    "dino": Attraction(
        "Dino River",
        "boat",
        1,
        "A sneezy little stegosaurus called Sprig sprays passing boats. I keep a towel in my hat.",
        ("dinosaurs", "water"),
    ),
    "moon": Attraction(
        "Moon Base",
        "walkthrough",
        1,
        "Thimble planted a flag in a crater made of moon cheese.",
        ("space", "gentle"),
    ),
    "galaxy": Attraction(
        "Galaxy Drop",
        "drop tower",
        3,
        "The capsule races a falling star. My scarf still hasn't landed.",
        ("space", "thrills"),
    ),
    "nebula": Attraction(
        "Nebula Speedway",
        "kart track",
        2,
        "Nova's neon karts chase a trail of fireflies through a glowing tunnel.",
        ("space", "racing"),
    ),
}


@dataclass
class VisitorProfile:
    id: str = field(default_factory=uid)
    nickname: str = "Max"
    created_at: str = field(default_factory=now)


@dataclass
class Visit:
    id: str = field(default_factory=uid)
    rides: tuple[str, ...] = ("meteor", "dino", "moon")
    date: str = "2026-12-12"
    character: str = PILOT.id
    consent: bool = False


@dataclass
class CallSession:
    character: Character = PILOT
    park_name: str = "Starfall Kingdom"
    park: dict = field(default_factory=lambda: dict(PARK))
    updates: dict = field(default_factory=dict)
    id: str = field(default_factory=uid)
    sid: str = ""
    mode: Mode = Mode.POST
    visitor: VisitorProfile | None = field(default_factory=VisitorProfile)
    visit: Visit | None = field(default_factory=Visit)
    recall: bool = False
    memories: list[str] = field(default_factory=list)
    stage: str = "greeting"
    discussed: set[str] = field(default_factory=set)
    asked: set[str] = field(default_factory=set)
    focus: str | None = None
    chat_only: bool = False
    turn: int = 0
    started: str = field(default_factory=now)
    ended: str | None = None
    status: str = "calling"
    latencies: list[int] = field(default_factory=list)
    interruptions: int = 0
    feedback: dict = field(default_factory=dict)
    preferences: set[str] = field(default_factory=set)

    @property
    def greeting(self):
        role = "puffin pilot" if self.character.id == "pipflare" else "park guide"
        intro = f"{self.character.name} here, your AI {role} from {self.park_name}!"
        if self.mode == Mode.POST:
            start = f"Hey {self.visitor.nickname}! {intro}"
            if not self.visit.rides:
                return start + " What was your favorite part of the visit?"
            ride = self.park[self.visit.rides[0]].name
            if self.character.id == "pipflare" and ride == "Meteor Mountain":
                return (
                    start
                    + " My robot turned green on Meteor Mountain. How did that big drop feel to you?"
                )
            return start + f" Tell me about {ride}. What stood out?"
        if self.memories:
            return f"{intro} Ready for another adventure with {self.memories[0]}?"
        return f"{intro} What should we explore today?"

    @property
    def objectives(self):
        return (
            ["swap stories", "discover two ride reactions", "suggest a ride"]
            if self.mode == Mode.POST
            else ["follow the caller's lead"]
        )

    @property
    def direction(self):
        return "outbound" if self.mode == Mode.POST else "inbound"
