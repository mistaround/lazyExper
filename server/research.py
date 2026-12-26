"""Incremental extraction from explicitly enrolled archive events."""

import asyncio
import hashlib
import json
import logging
import os
import sqlite3
import time
import zlib
from pathlib import Path
from typing import Literal

from fastapi import HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from .memory import Model, ModelError, redact
from .semantic import RULES, Match, grounded, retrieve, timestamp
from .threads import index_draft, references

SCHEMA = """
CREATE TABLE IF NOT EXISTS research_queue(
 event INTEGER PRIMARY KEY, target TEXT, project TEXT, session TEXT,
 offset INTEGER DEFAULT 0, due INTEGER, failures INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS research_due ON research_queue(target,due);
CREATE INDEX IF NOT EXISTS research_scope ON research_queue(target,project,session,event);
CREATE TABLE IF NOT EXISTS research_drafts(
 id INTEGER PRIMARY KEY, project TEXT, session TEXT, created INTEGER,
 model TEXT, prompt TEXT, body TEXT, UNIQUE(project,session,body));
CREATE INDEX IF NOT EXISTS research_project ON research_drafts(project,id);
"""
FORMAT = """
输出格式 {"drafts":[{"kind":"decision","summary":"暂停当前方案","experiment":null,"job_id":null,
"derived_from":null,"motivated_by":null,"evidence":[{"id":123,"quote":"先暂停这个方案"}]}]}。
job_id 仅填原文中明确标记的任务号。尽量在单条引文中包含实验编号和任务号，无法确定填 null。最多 8 条。无新增信息时返回 {"drafts":[]}。"""
BUDGET = 12000


class Strict(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, str_strip_whitespace=True, str_min_length=1
    )


class Quote(Strict):
    id: int = Field(gt=0)
    quote: str = Field(max_length=400)


class Draft(Strict):
    kind: Literal[
        "plan", "experiment", "result", "evaluation", "decision", "hypothesis"
    ]
    summary: str = Field(max_length=600)
    experiment: str | None = Field(None, max_length=128)
    job_id: str | None = Field(None, max_length=80)
    derived_from: str | None = Field(None, max_length=128)
    motivated_by: str | None = Field(None, max_length=128)
    match: Match | None = None
    evidence: list[Quote] = Field(min_length=1, max_length=6)


class Output(Strict):
    drafts: list[Draft] = Field(max_length=8)


class Research:
    def __init__(self, store, archive):
        self.store = store
        self.model = None
        self.projects = set()
        self.semantic = False
        self.overrides = {}
        self.profile = ""
        with store.open() as db:
            db.executescript(SCHEMA)
        raw = os.getenv("LAZYEXPER_RESEARCH_PROJECTS")
        if not archive or not raw:
            return
        names = json.loads(raw)
        if not isinstance(names, list) or not all(
            isinstance(n, str) and n.strip() == n and 0 < len(n) <= 128 for n in names
        ):
            raise ValueError("Expected a JSON array of project names")
        if not names or (
            os.getenv("LAZYEXPER_RESEARCH_MODELS")
            and not os.getenv("LAZYEXPER_RESEARCH_MODEL")
        ):
            return
        self.projects = set(names)
        self.idle = int(os.getenv("LAZYEXPER_RESEARCH_IDLE_SECONDS", "300"))
        if not 1 <= self.idle <= 86400:
            raise ValueError("Invalid research idle interval")
        self.model = Model(
            store,
            os.getenv("LAZYEXPER_RESEARCH_URL", ""),
            os.getenv("LAZYEXPER_RESEARCH_MODEL"),
            os.getenv("LAZYEXPER_RESEARCH_KEY", ""),
        )
        default = Path(__file__).parent / "prompts/research.md"
        prompt = (
            Path(os.getenv("LAZYEXPER_RESEARCH_PROMPT", default))
            .read_text(encoding="utf8")
            .strip()
        )
        if not 1 <= len(prompt) <= 16000:
            raise ValueError("Invalid research prompt")
        self.instruction = prompt + FORMAT
        self.version = hashlib.sha256(self.instruction.encode()).hexdigest()
        self.target = hashlib.sha256(
            json.dumps([self.model.url, self.model.name]).encode()
        ).hexdigest()

    def enroll(self, db, event, project, session):
        if project not in self.projects:
            return
        due = int(time.time()) + self.idle
        db.execute(
            "UPDATE research_queue SET due=? WHERE target=? AND project=? AND session=? AND due IS NOT NULL AND failures=0",
            (due, self.target, project, session),
        )
        db.execute(
            "INSERT INTO research_queue(event,target,project,session,due) VALUES(?,?,?,?,?)",
            (event, self.target, project, session, due),
        )

    def next_batch(self):
        with self.store.open() as db:
            db.row_factory = sqlite3.Row
            row = db.execute(
                "SELECT project,session FROM research_queue q WHERE target=? AND failures<3 AND due IS NOT NULL AND due<=? AND NOT EXISTS (SELECT 1 FROM research_queue prior WHERE prior.target=q.target AND prior.project=q.project AND prior.session=q.session AND prior.event<q.event AND prior.due IS NOT NULL) AND project IN ("
                + ",".join("?" for _ in self.projects)
                + ") ORDER BY due,event LIMIT 1",
                (self.target, int(time.time()), *self.projects),
            ).fetchone()
            if not row:
                return
            scope = (self.target, *row)
            sql = """SELECT q.event,q.offset,a.seq,a.role,a.time,a.body,q.failures,q.due
            FROM research_queue q JOIN archive_events a ON a.id=q.event
            WHERE q.target=? AND q.project=? AND q.session=? AND """
            context = []
            messages = []
            updates = []
            for r in db.execute(
                sql + "q.due IS NULL ORDER BY event DESC LIMIT 3", scope
            ):
                context.append(self.message(r, -600, None))
            remaining = BUDGET
            for r in db.execute(
                sql + "q.due IS NOT NULL ORDER BY event LIMIT 16", scope
            ):
                if r["failures"] >= 3 or r["due"] > time.time() or remaining <= 0:
                    break
                start = r["offset"]
                text = redact(zlib.decompress(r["body"]).decode())
                stop = min(len(text), start + remaining)
                messages.append(self.message(r, start, stop, text))
                remaining -= stop - start
                updates.append(
                    (stop, None if stop == len(text) else 0, r["event"], start)
                )
            if updates:
                return scope, context[::-1], messages, updates

    @staticmethod
    def message(row, start, stop, text=None):
        if text is None:
            text = redact(zlib.decompress(row["body"]).decode())
        return {
            "id": row["event"],
            "seq": row["seq"],
            "time": timestamp(row["time"]),
            "role": row["role"],
            "text": text[start:stop],
        }

    def extract(self, project, context, messages):
        scope = self.overrides.get(project, {})
        instruction = scope.get("prompt") or self.instruction.removesuffix(FORMAT)
        profile = scope.get("profile") or self.profile
        if profile:
            instruction += "\n研究者偏好仅供解释，不能作为实验事实或证据。\n" + profile
        instruction += FORMAT
        sources = {m["id"]: m["text"] for m in context + messages}
        fresh = {m["id"] for m in messages}
        payload = {"context": context, "messages": messages}
        candidates = retrieve(self.store, project, messages) if self.semantic else []
        if candidates:
            payload["candidates"] = candidates
            instruction += RULES
        if not self.semantic:
            for field in ("context", "messages"):
                payload[field] = [
                    {k: v for k, v in m.items() if k != "time"} for m in payload[field]
                ]
        output = Output.model_validate(self.model.ask(instruction, payload))
        for draft in output.drafts:
            if not any(q.id in fresh for q in draft.evidence) or any(
                q.quote not in sources.get(q.id, "") for q in draft.evidence
            ):
                raise ValueError("Invalid evidence")
            if draft.match and (
                draft.kind == "plan"
                or references(draft.model_dump())[2] != "missing"
                or not grounded(draft.match, candidates, draft.evidence)
            ):
                draft.match = None
            if draft.derived_from and draft.derived_from == draft.experiment:
                raise ValueError("Self-reference")
        with self.store.open() as db:
            originals = {}
            for draft in output.drafts:
                for quote in draft.evidence:
                    if quote.id not in originals:
                        body = db.execute(
                            "SELECT body FROM archive_events WHERE id=?",
                            (quote.id,),
                        ).fetchone()[0]
                        originals[quote.id] = zlib.decompress(body).decode()
                    if quote.quote not in originals[quote.id]:
                        raise ValueError("Quote changed by filtering")
        return output, hashlib.sha256(instruction.encode()).hexdigest()

    def step(self):
        if not self.model:
            return
        batch = self.next_batch()
        if not batch:
            return
        (_, project, session), context, messages, updates = batch
        try:
            output, version = self.extract(project, context, messages)
        except (ModelError, ValueError):
            with self.store.open() as db:
                db.execute(
                    "UPDATE research_queue SET failures=failures+1,due=?+min(3600,60*(1<<min(failures,6))) WHERE event=? AND offset=? AND due IS NOT NULL",
                    (int(time.time()), *updates[0][2:]),
                )
            logging.getLogger(__name__).warning(
                "Research extraction failed validation or request. Check retry status."
            )
            return
        with self.store.open() as db:
            db.execute("BEGIN IMMEDIATE")
            for offset, due, event, old in updates:
                changed = db.execute(
                    "UPDATE research_queue SET offset=?,due=?,failures=0 WHERE event=? AND offset=? AND due IS NOT NULL",
                    (offset, due, event, old),
                )
                if not changed.rowcount:
                    db.rollback()
                    return
            for draft in output.drafts:
                cursor = db.execute(
                    "INSERT OR IGNORE INTO research_drafts(project,session,created,model,prompt,body) VALUES(?,?,?,?,?,?)",
                    (
                        project,
                        session,
                        int(time.time()),
                        self.model.name,
                        version,
                        draft.model_dump_json(),
                    ),
                )

                if cursor.rowcount:
                    index_draft(db, cursor.lastrowid, project, draft.model_dump())

    async def worker(self, settings):
        while True:
            try:
                if settings.active.model and settings.active.projects:
                    await asyncio.to_thread(settings.active.step)
            except sqlite3.Error:
                logging.getLogger(__name__).warning("Research database unavailable")
            await asyncio.sleep(3)


def install_research(app, settings):
    @app.post("/api/research/retry")
    def retry(project: str, session: str | None = None):
        agent = settings.active
        if project not in agent.projects:
            raise HTTPException(403, "Research disabled")
        with agent.store.open() as db:
            count = db.execute(
                """UPDATE research_queue SET failures=0,due=0
            WHERE target=? AND project=? AND (? IS NULL OR session=?) AND failures>=3""",
                (agent.target, project, session, session),
            ).rowcount
        return {"resumed": count}

    @app.get("/api/research")
    def read(
        project: str,
        session: str | None = None,
        before: int | None = Query(None, ge=1, le=2**63 - 1),
    ):
        where = "project=?"
        params = [project]
        if session is not None:
            where += " AND session=?"
            params.append(session)
        agent = settings.active
        enabled = project in agent.projects
        with agent.store.open() as db:
            db.row_factory = sqlite3.Row
            counts = db.execute(
                "SELECT count(*) pending,count(CASE WHEN failures BETWEEN 1 AND 2 THEN 1 END) retrying,count(CASE WHEN failures>=3 THEN 1 END) paused FROM research_queue WHERE due IS NOT NULL AND "
                + where,
                params,
            ).fetchone()
            if before:
                where += " AND id<?"
                params.append(before)
            rows = db.execute(
                "SELECT d.*, (SELECT decision FROM research_reviews WHERE draft=d.id ORDER BY id DESC LIMIT 1) AS review FROM research_drafts d WHERE "
                + where
                + " ORDER BY id DESC LIMIT 51",
                params,
            ).fetchall()
        drafts = []
        for row in rows[:50]:
            item = dict(row)
            item.update(json.loads(item.pop("body")))
            drafts.append(item)
        return {
            "enabled": enabled,
            "model": agent.model.name if enabled else None,
            **dict(counts),
            "drafts": drafts,
            "before": rows[49]["id"] if len(rows) > 50 else None,
        }
