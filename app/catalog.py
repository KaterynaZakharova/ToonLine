"""One park, one SQLite catalog. Each call gets a snapshot of the published facts."""

import json
import re
import secrets
from dataclasses import replace
from pathlib import Path

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .domain import PARK, PILOT, Attraction, Character

VOICES = json.loads(Path(__file__).with_name("voices.json").read_text())


def enabled(voice):
    return bool(re.fullmatch(r"[a-zA-Z0-9]{20}", voice or ""))


class Fields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Ride(Fields):
    id: str = ""
    name: str = Field(min_length=1, max_length=60)
    description: str = Field(default="", max_length=500)
    intensity: int = Field(default=2, ge=1, le=3)
    visited: bool = False


class Guide(Fields):
    name: str = Field(min_length=1, max_length=60)
    rides: list[Ride] = Field(max_length=30)
    offers: str = Field(default="", max_length=1500)
    rewards: str = Field(default="", max_length=1500)
    news: str = Field(default="", max_length=1500)
    notes: str = Field(default="", max_length=1500)

    @model_validator(mode="after")
    def validate_guide(self):
        names = [r.name.casefold() for r in self.rides]
        ids = [r.id for r in self.rides if r.id]
        if len(set(names)) != len(names) or len(set(ids)) != len(ids):
            raise ValueError("Give every attraction a distinct name.")
        if (
            sum(len(r.description) + len(r.name) for r in self.rides)
            + sum(map(len, self.notes_list()))
            > 10000
        ):
            raise ValueError(
                "Keep all park descriptions and updates under 10,000 characters."
            )
        return self

    def notes_list(self):
        return (self.offers, self.rewards, self.news, self.notes)

    def park(self):
        data = {}
        for r in self.rides:
            seed = PARK.get(r.id)
            original = seed and seed.name == r.name
            data[r.id] = Attraction(
                r.name,
                seed.kind if original else "attraction",
                r.intensity,
                r.description,
                seed.tags if original else (),
            )
        return data


def initial():
    return Guide(
        name="Starfall Kingdom",
        rides=[
            Ride(
                id=k,
                name=r.name,
                description=r.lore,
                intensity=r.intensity,
                visited=k in ("meteor", "dino", "moon"),
            )
            for k, r in PARK.items()
        ],
    )


class Catalog:
    def __init__(self, db):
        self.db = db
        with db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS park_guide (id INTEGER PRIMARY KEY,data TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS cast_members (id TEXT PRIMARY KEY, digit INTEGER UNIQUE,name TEXT UNIQUE COLLATE NOCASE,voice TEXT,persona TEXT,portrait BLOB,version TEXT)"
            )
            db.execute(
                "INSERT OR IGNORE INTO park_guide VALUES(1,?)",
                (initial().model_dump_json(),),
            )
            db.execute(
                "INSERT OR IGNORE INTO cast_members VALUES(?,1,?,?,?,NULL,'seed')",
                (PILOT.id, PILOT.name, PILOT.voice, PILOT.personality),
            )

    def guide(self):
        return Guide.model_validate_json(
            self.db.execute("SELECT data FROM park_guide WHERE id=1").fetchone()[0]
        )

    def save(self, guide):
        known = {r.id for r in self.guide().rides}
        for r in guide.rides:
            if r.id and r.id not in known:
                raise HTTPException(409, "Attraction list changed. Reload the page.")
            if not r.id:
                r.id = "ride_" + secrets.token_hex(5)
        with self.db:
            self.db.execute(
                "UPDATE park_guide SET data=? WHERE id=1", (guide.model_dump_json(),)
            )
        return guide

    def cast(self, private=False):
        result = []
        for key, digit, name, voice, persona, v in self.db.execute(
            "SELECT id,digit,name,voice,persona,version FROM cast_members ORDER BY digit"
        ):
            info = {
                "id": key,
                "digit": digit,
                "name": name,
                "image": "/pipflare.png" if v == "seed" else f"/portraits/{key}?v={v}",
            }
            if private:
                info.update(voice=voice, persona=persona)
            result.append(info)
        return result

    def publish(self, key, name, voice, persona, picture):
        members = self.cast(True)
        if voice not in VOICES.values() or not enabled(voice):
            raise HTTPException(422, "Select a configured voice.")
        if any(
            c["name"].casefold() == name.casefold() and c["id"] != key for c in members
        ):
            raise HTTPException(409, "That name is already in use.")
        with self.db:
            if key:
                if not any(c["id"] == key for c in members):
                    raise HTTPException(404, "Character not found.")
                self.db.execute(
                    "UPDATE cast_members SET name=?,voice=?,persona=? WHERE id=?",
                    (name, voice, persona, key),
                )
                if picture:
                    self.db.execute(
                        "UPDATE cast_members SET portrait=?,version=? WHERE id=?",
                        (picture, secrets.token_hex(6), key),
                    )
            else:
                if not picture:
                    raise HTTPException(422, "Choose a character image.")
                digit = next(
                    (i for i in range(2, 10) if all(c["digit"] != i for c in members)),
                    None,
                )
                if not digit:
                    raise HTTPException(409, "All nine telephone keys are assigned.")
                key = secrets.token_hex(8)
                self.db.execute(
                    "INSERT INTO cast_members VALUES(?,?,?,?,?,?,?)",
                    (key, digit, name, voice, persona, picture, secrets.token_hex(6)),
                )
        return key

    def snapshot(self, key):
        row = self.db.execute(
            "SELECT name,voice,persona FROM cast_members WHERE id=?", (key,)
        ).fetchone()
        if not row:
            raise HTTPException(404, "That character is unavailable. Refresh the page.")
        name, voice, persona = row
        if key == PILOT.id:
            char = replace(
                PILOT, name=name, voice=voice, personality=persona or PILOT.personality
            )
        else:
            char = Character(
                name,
                persona or "A cheerful, curious park guide.",
                "Warm and playful. Short natural spoken replies.",
                "",
                key,
                voice,
            )
        g = self.guide()
        return {
            "character": char,
            "park_name": g.name,
            "park": g.park(),
            "updates": g.model_dump(exclude={"name", "rides"}),
        }, tuple(r.id for r in g.rides if r.visited)

    def public(self):
        g = self.guide()
        return {
            "name": g.name,
            "characters": self.cast(),
            "visit": [r.name for r in g.rides if r.visited],
            "rides": [r.name for r in g.rides],
        }
