"""Opt-in long-lived evidence. Ingestion does not run the memory worker."""

import sqlite3
import zlib

from fastapi import HTTPException, Query
from pydantic import Field

from .capture import Delivery, Fragment


class Message(Fragment):
    text: str = Field(min_length=1, max_length=1048576)
    truncated: bool = False


class Envelope(Delivery):
    events: list[Message] = Field(min_length=1, max_length=1)


def install_archive(app, store, enabled, max_mib, research):
    if max_mib < 0:
        raise ValueError("Negative archive limit")
    cap = max_mib * 1048576
    with store.open() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS archive_events(
        id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,session TEXT,seq INTEGER,
        turn INTEGER,time INTEGER,role TEXT,preview TEXT,body BLOB,
        UNIQUE(project,session,seq));
        CREATE INDEX IF NOT EXISTS archive_session ON archive_events(project,session,id);
        CREATE TABLE IF NOT EXISTS archive_usage(id INTEGER PRIMARY KEY,bytes INTEGER);
        INSERT OR IGNORE INTO archive_usage VALUES(1,0);
        """)

    @app.post("/api/archive")
    def save(batch: Envelope):
        if not enabled:
            raise HTTPException(403, "Archive writes disabled")
        item = batch.events[0]
        if item.truncated:
            raise HTTPException(422, "Expected an untruncated message")
        raw = item.text.encode()
        body = zlib.compress(raw)
        identity = (batch.project, item.session, item.seq)
        metadata = (item.turn, item.time, item.role)
        with store.open() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute(
                "SELECT turn,time,role,body FROM archive_events WHERE project=? AND session=? AND seq=?",
                identity,
            ).fetchone()
            if old:
                if old[:3] != metadata or zlib.decompress(old[3]) != raw:
                    raise HTTPException(409, "Conflicting event")
                return {"accepted": 1, "created": 0}
            if (
                cap
                and db.execute("SELECT bytes FROM archive_usage").fetchone()[0]
                + len(body)
                > cap
            ):
                raise HTTPException(507, "Archive quota reached")
            event = db.execute(
                "INSERT INTO archive_events(project,session,seq,turn,time,role,preview,body) VALUES(?,?,?,?,?,?,?,?)",
                (*identity, *metadata, item.text[:240], body),
            )
            research.enroll(db, event.lastrowid, batch.project, item.session)
            db.execute("UPDATE archive_usage SET bytes=bytes+?", (len(body),))
        return {"accepted": 1, "created": 1}

    @app.get("/api/archive")
    def listing(
        project: str | None = None,
        session: str | None = None,
        before: int | None = Query(None, ge=1, le=2**63 - 1),
    ):
        clauses = ["1"]
        params = []
        for field, value in (("project", project), ("session", session)):
            if value is not None:
                clauses.append(field + "=?")
                params.append(value)
        if before is not None:
            clauses.append("id<?")
            params.append(before)
        with store.open() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "SELECT id,project,session,seq,turn,time,role,preview AS text FROM archive_events WHERE "
                + " AND ".join(clauses)
                + " ORDER BY id DESC LIMIT 51",
                params,
            ).fetchall()
            used = db.execute("SELECT bytes FROM archive_usage").fetchone()[0]
        return {
            "enabled": enabled,
            "limit": cap,
            "bytes": used,
            "events": [dict(row) for row in rows[:50]],
            "before": rows[49]["id"] if len(rows) > 50 else None,
        }

    @app.get("/api/archive/{event_id}")
    def detail(event_id: int):
        if not 0 < event_id < 2**63:
            raise HTTPException(404)
        with store.open() as db:
            db.row_factory = sqlite3.Row
            row = db.execute(
                "SELECT id,project,session,seq,turn,time,role,body FROM archive_events WHERE id=?",
                (event_id,),
            ).fetchone()
        if row is None:
            raise HTTPException(404)
        result = dict(row)
        result["text"] = zlib.decompress(result.pop("body")).decode()
        return result
