import json
import sqlite3
from dataclasses import asdict

from .analysis import CharacterMemory
from .domain import PILOT, VisitorProfile, now


class Store:
    """Single app worker. Short SQLite transactions, no network operations inside."""

    def __init__(self, url):
        if not url.startswith("sqlite:///"):
            raise ValueError("DATABASE_URL must use sqlite:///")
        self.db = sqlite3.connect(
            url.removeprefix("sqlite:///"), check_same_thread=False
        )
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS visitors(id TEXT PRIMARY KEY, return_key TEXT UNIQUE, nickname TEXT, created TEXT);
        CREATE TABLE IF NOT EXISTS visits(id TEXT PRIMARY KEY, visitor TEXT, data TEXT);
        CREATE TABLE IF NOT EXISTS calls(id TEXT PRIMARY KEY, sid TEXT UNIQUE, visitor TEXT, visit TEXT,
          direction TEXT, mode TEXT, character TEXT, started TEXT, ended TEXT, status TEXT,
          stage TEXT, objectives TEXT, report TEXT, remember INTEGER);
        CREATE TABLE IF NOT EXISTS feedback(session TEXT, ride TEXT, category TEXT, data TEXT,
          PRIMARY KEY(session,ride,category));
        CREATE TABLE IF NOT EXISTS memory(visitor TEXT, character TEXT, interest TEXT, data TEXT,
          PRIMARY KEY(visitor,character,interest));
        """)
        with self.db:
            self.db.execute(
                "UPDATE calls SET status='failed', ended=? WHERE ended IS NULL",
                (now(),),
            )

    def visitor(self, key):
        row = self.db.execute(
            "SELECT id,nickname,created FROM visitors WHERE return_key=?", (key,)
        ).fetchone()
        return VisitorProfile(*row) if row else None

    def start(self, s, key=None):
        with self.db:
            if s.visit:
                v = s.visitor
                self.db.execute(
                    "INSERT OR IGNORE INTO visitors VALUES(?,?,?,?)",
                    (v.id, key, v.nickname, v.created_at),
                )
                self.db.execute(
                    "INSERT INTO visits VALUES(?,?,?)",
                    (s.visit.id, v.id, json.dumps(asdict(s.visit))),
                )
            self.db.execute(
                "INSERT INTO calls VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    s.id,
                    s.sid or None,
                    s.visitor.id if s.visitor else None,
                    s.visit.id if s.visit else None,
                    s.direction,
                    s.mode.value,
                    s.character.id,
                    s.started,
                    None,
                    s.status,
                    s.stage,
                    json.dumps(s.objectives),
                    None,
                    s.recall,
                ),
            )

    def update(self, s, report=None):
        with self.db:
            self.db.execute(
                "UPDATE calls SET sid=?,status=?,stage=?,ended=?,report=? WHERE id=?",
                (
                    s.sid or None,
                    s.status,
                    s.stage,
                    s.ended,
                    json.dumps(report) if report else None,
                    s.id,
                ),
            )
            if report:
                for item in report["feedback"]:
                    self.db.execute(
                        "INSERT OR REPLACE INTO feedback VALUES(?,?,?,?)",
                        (s.id, item["attraction"], item["category"], json.dumps(item)),
                    )

    def result(self, key):
        row = self.db.execute(
            "SELECT status,report FROM calls WHERE id=? AND direction='outbound'",
            (key,),
        ).fetchone()
        if row:
            return {"status": row[0], "report": json.loads(row[1]) if row[1] else None}

    def memories(self, visitor, character=PILOT.id):
        rows = self.db.execute(
            """SELECT data FROM memory WHERE visitor=? AND character=?
          ORDER BY json_extract(data,'$.last_confirmed_at') DESC LIMIT 3""",
            (visitor, character),
        )
        return [CharacterMemory.model_validate_json(row[0]) for row in rows]

    def remember(self, visitor, memory: CharacterMemory, character=PILOT.id):
        with self.db:
            self.db.execute(
                """INSERT INTO memory VALUES(?,?,?,?) ON CONFLICT(visitor,character,interest)
                DO UPDATE SET data=json_set(excluded.data,'$.created_at',json_extract(memory.data,'$.created_at'))""",
                (visitor, character, memory.interest, memory.model_dump_json()),
            )
