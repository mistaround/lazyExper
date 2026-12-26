"""Short-lived, bounded inbox, separate from the long-term research database."""

import asyncio
import sqlite3
import time
from contextlib import closing, contextmanager
from typing import Literal

from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field

TTL = 7 * 86400
CAP = 32 * 1024 * 1024


class Fragment(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    session: str = Field(min_length=1, max_length=256)
    seq: int = Field(ge=0, le=2**53 - 1)
    turn: int | None = Field(default=None, ge=0, le=2**53 - 1)
    time: int = Field(ge=0, le=253402300799999)
    role: Literal["user", "assistant", "tool"]
    text: str = Field(min_length=1, max_length=2000)
    truncated: bool = False


class Delivery(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    project: str = Field(min_length=1, max_length=128)
    events: list[Fragment] = Field(min_length=1, max_length=32)


class Inbox:
    def __init__(self, path):
        self.path = path
        path.touch(mode=0o600, exist_ok=True)
        with self.open() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS fragments(
                id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,session TEXT,seq INTEGER,
                turn INTEGER,time INTEGER,role TEXT,text TEXT,truncated INTEGER,received INTEGER,
                size INTEGER,UNIQUE(project,session,seq));
                CREATE INDEX IF NOT EXISTS expires ON fragments(received);
                CREATE TABLE IF NOT EXISTS totals(bytes INTEGER,evicted INTEGER);
                INSERT INTO totals SELECT 0,0 WHERE NOT EXISTS(SELECT 1 FROM totals);
                CREATE TRIGGER IF NOT EXISTS added AFTER INSERT ON fragments BEGIN UPDATE totals SET bytes=bytes+new.size; END;
                CREATE TRIGGER IF NOT EXISTS removed AFTER DELETE ON fragments BEGIN UPDATE totals SET bytes=bytes-old.size; END;
            """)
        self.prune()

    @contextmanager
    def open(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA secure_delete=ON")
            yield db

    def prune(self):
        with self.open() as db:
            db.execute(
                "DELETE FROM fragments WHERE received<=?", (int(time.time()) - TTL,)
            )

    def ingest(self, batch):
        created = 0
        with self.open() as db:
            db.execute("BEGIN IMMEDIATE")
            for item in batch.events:
                size = len(item.model_dump_json().encode()) + len(
                    batch.project.encode()
                )
                created += db.execute(
                    """INSERT INTO fragments
                    (project,session,seq,turn,time,role,text,truncated,received,size)
                    VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(project,session,seq) DO NOTHING""",
                    (
                        batch.project,
                        item.session,
                        item.seq,
                        item.turn,
                        item.time,
                        item.role,
                        item.text,
                        item.truncated,
                        int(time.time()),
                        size,
                    ),
                ).rowcount
            while db.execute("SELECT bytes FROM totals").fetchone()[0] > CAP:
                count = db.execute(
                    "DELETE FROM fragments WHERE id IN (SELECT id FROM fragments ORDER BY id LIMIT 32)"
                ).rowcount
                db.execute("UPDATE totals SET evicted=evicted+?", (count,))
                if not count:
                    break
        return {"accepted": len(batch.events), "created": created}

    def read(self, project, session, before):
        with self.open() as db:
            conditions = ["received>?"]
            params = [int(time.time()) - TTL]
            for field, value in [("project", project), ("session", session)]:
                if value is not None:
                    conditions.append(field + "=?")
                    params.append(value)
            if before is not None:
                conditions.append("id<?")
                params.append(before)
            rows = db.execute(
                "SELECT id,project,session,seq,turn,time,role,text,truncated FROM fragments WHERE "
                + " AND ".join(conditions)
                + " ORDER BY id DESC LIMIT 51",
                params,
            ).fetchall()
            totals = dict(db.execute("SELECT * FROM totals").fetchone())
            return {
                **totals,
                "events": [dict(row) for row in rows[:50]],
                "before": rows[49]["id"] if len(rows) > 50 else None,
            }


def install_capture(app, store):
    inbox = Inbox(store.path.with_suffix(".inbox.sqlite"))

    @app.post("/api/capture")
    def capture(body: Delivery):
        return inbox.ingest(body)

    @app.get("/api/inbox")
    def read_inbox(
        project: str | None = None,
        session: str | None = None,
        before: int | None = Query(None, ge=1),
    ):
        return inbox.read(project, session, before)

    async def cleanup():
        while True:
            await asyncio.sleep(3600)
            await asyncio.to_thread(inbox.prune)

    return cleanup
