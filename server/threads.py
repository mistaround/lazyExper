"""Read-only, project-scoped joins between evidence and experiment records."""

import json
import re
import time
from collections import defaultdict
from typing import Literal

from fastapi import HTTPException, Query
from pydantic import BaseModel, Field

EXPERIMENT = re.compile(r"(?<![A-Za-z0-9_-])E[1-9][0-9]*(?![A-Za-z0-9_-])")
JOB = re.compile(
    r"(?i)(?:任务(?:号|编号|\s*id)?|(?<![a-z0-9_-])(?:submitted batch job|job|task)(?:[ _-]?id)?(?![a-z]))\s*[:：=#]?\s*([a-z0-9](?:[a-z0-9_.-]{0,78}[a-z0-9])?)(?![a-z0-9_-]|\.[a-z0-9])"
)
REASONS = {
    "candidate": "语义候选，等待核实",
    "rejected": "已否决语义候选",
    "missing": "没有可核对的实验或任务编号",
    "ambiguous": "引文含多个编号",
    "mismatch": "草稿编号与引文不一致",
    "conflict": "同一任务关联了多个实验",
    "different": "任务号与已登记的实验不一致",
    "unconfirmed": "任务与实验缺少共同的提交证据",
}


def references(draft):
    quotes = [q["quote"] for q in draft["evidence"]]
    experiments = {e for s in quotes for e in EXPERIMENT.findall(s)}
    jobs = {
        j
        for s in quotes
        for j in JOB.findall(s)
        if any(c.isdigit() for c in j) and not EXPERIMENT.fullmatch(j)
    }
    claimed = draft.get("experiment") or ""
    expected = draft.get("job_id")
    if len(jobs) > 1 or len(experiments) > 1:
        return None, None, "ambiguous"
    exp = next(iter(experiments), None)
    job = next(iter(jobs), None)
    if (expected and expected != job) or (
        EXPERIMENT.fullmatch(claimed) and claimed != exp
    ):
        return None, None, "mismatch"
    if not exp and not job:
        return None, None, "missing"
    # Do not use an incidental mention as the subject of a draft.
    if exp and claimed != exp:
        return None, None, "mismatch"
    if (
        exp
        and job
        and draft["kind"] == "experiment"
        and any(exp in EXPERIMENT.findall(q) and job in JOB.findall(q) for q in quotes)
    ):
        return exp, job, "bridge"
    return exp, job, ""


def index_draft(db, key, project, draft):
    exp, job, reason = references(draft)
    if draft.get("match") and reason == "missing":
        reason = "candidate"
    ids = [q["id"] for q in draft["evidence"]]
    at = db.execute(
        "SELECT max(time) FROM archive_events WHERE project=? AND id IN ("
        + ",".join("?" for _ in ids)
        + ")",
        (project, *ids),
    ).fetchone()[0]
    db.execute(
        "INSERT OR IGNORE INTO research_refs VALUES(?,?,?,?,?,?)",
        (key, project, exp, job, reason, at or 0),
    )


def initialize(store):
    with store.open() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS research_reviews(
            id INTEGER PRIMARY KEY, draft INTEGER, experiment TEXT, decision TEXT, created INTEGER);
        CREATE INDEX IF NOT EXISTS reviews_by_draft ON research_reviews(draft,id);
        CREATE TABLE IF NOT EXISTS research_refs(
            draft INTEGER PRIMARY KEY,project TEXT,experiment TEXT,job TEXT,reason TEXT,at INTEGER);
        CREATE INDEX IF NOT EXISTS refs_by_project ON research_refs(project,at,draft);
        """)
        for (
            key,
            project,
            body,
        ) in db.execute("""SELECT d.id,d.project,d.body FROM research_drafts d
          LEFT JOIN research_refs r ON r.draft=d.id WHERE r.draft IS NULL"""):
            index_draft(db, key, project, json.loads(body))


def timeline(store, project, thread=None, before=None, limit=50):
    # Re-resolve ownership on read so late registrations and conflicting
    # submissions cannot leave stale links in experiment details.
    owners = defaultdict(set)
    registered = {}
    disputed = set()
    names = {}
    groups = {}
    with store.open() as db:
        db.execute("BEGIN")
        for key, name, job in db.execute(
            """SELECT r.id,json_extract(r.body,'$.name'),json_extract(r.body,'$.job_id')
        FROM local_projects p JOIN records r ON r.source=p.source WHERE p.name=?""",
            (project,),
        ):
            names[key] = name
            if job:
                registered[key] = job
                owners[job].add(key)
        refs = db.execute(
            """SELECT r.draft,r.experiment,r.job,r.reason,r.at,d.session
        FROM research_refs r JOIN research_drafts d ON d.id=r.draft
        WHERE r.project=? ORDER BY r.at DESC,r.draft DESC""",
            (project,),
        ).fetchall()
        for _, exp, job, reason, _, _ in refs:
            if reason == "bridge":
                if exp in registered and registered[exp] != job:
                    disputed.add(job)
                owners[job].add(exp)
        reviews = {
            k: (e, d)
            for k, e, d in db.execute(
                """SELECT v.draft,v.experiment,v.decision FROM research_reviews v JOIN research_refs r ON r.draft=v.draft WHERE r.project=? ORDER BY v.id""",
                (project,),
            )
        }
        selected = []
        for key, exp, job, reason, at, session in refs:
            if reason == "bridge":
                reason = ""
            if job:
                matches = owners[job]
                if len(matches) > 1 or (exp and matches and exp not in matches):
                    reason = "conflict"
                elif job in disputed:
                    reason = "different"
                elif exp and not matches:
                    reason = "unconfirmed"
                elif matches:
                    exp = next(iter(matches))
            if reason == "candidate" and key in reviews:
                target, decision = reviews[key]
                if decision == "accept" and target in names:
                    reason, exp = "", target
                elif decision == "reject":
                    reason = "rejected"
            group = "pending" if reason else exp or "job:" + job
            item = groups.setdefault(
                group,
                {
                    "id": group,
                    "name": names.get(group),
                    "count": 0,
                    "sessions": set(),
                    "last": at,
                },
            )
            item["count"] += 1
            item["sessions"].add(session)
            if thread == group:
                selected.append((key, at, reason, job))
        for item in groups.values():
            item["sessions"] = len(item["sessions"])
        if before is not None:
            pos = next((i for i, r in enumerate(selected) if r[0] == before), None)
            selected = selected[pos + 1 :] if pos is not None else []
        entries = []
        for key, at, reason, job in selected[:limit]:
            session, model, body = db.execute(
                "SELECT session,model,body FROM research_drafts WHERE id=? AND project=?",
                (key, project),
            ).fetchone()
            entries.append(
                json.loads(body)
                | {
                    "id": key,
                    "session": session,
                    "model": model,
                    "time": at,
                    "reason": REASONS.get(reason),
                    "review": reviews.get(key, (None, None))[1],
                    "matched_job": job,
                }
            )
        return {
            "groups": list(groups.values()),
            "entries": entries,
            "before": selected[limit - 1][0] if len(selected) > limit else None,
        }


class Review(BaseModel):
    project: str = Field(min_length=1, max_length=128)
    draft: int = Field(gt=0, lt=2**63)
    experiment: str = Field(pattern=r"^E[1-9][0-9]*$")
    decision: Literal["accept", "reject", "reset"]


def install_threads(app, store):
    initialize(store)

    @app.post("/api/threads/review")
    def review(body: Review):
        with store.open() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """SELECT json_extract(d.body,'$.match.experiment') FROM research_refs r
                JOIN research_drafts d ON d.id=r.draft AND d.project=r.project
                WHERE r.project=? AND r.draft=? AND r.reason='candidate'""",
                (body.project, body.draft),
            ).fetchone()
            if not row or row[0] != body.experiment:
                raise HTTPException(409, "No matching proposal")
            if (
                body.decision == "accept"
                and not db.execute(
                    """SELECT 1 FROM records r JOIN local_projects p ON r.source=p.source WHERE p.name=? AND r.id=?""",
                    (body.project, body.experiment),
                ).fetchone()
            ):
                raise HTTPException(404, "Unknown experiment")
            db.execute(
                "INSERT INTO research_reviews(draft,experiment,decision,created) VALUES(?,?,?,?)",
                (body.draft, body.experiment, body.decision, int(time.time())),
            )
        return body.model_dump()

    @app.get("/api/threads")
    def read(
        project: str | None = None,
        thread: str | None = None,
        before: int | None = Query(None, ge=1),
    ):
        if project is None:
            with store.open() as db:
                return {
                    "projects": [
                        r[0]
                        for r in db.execute(
                            "SELECT DISTINCT project FROM research_refs ORDER BY project"
                        )
                    ]
                }
        return timeline(store, project, thread, before)
