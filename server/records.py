"""Local experiment records. All input fields are inert data."""

import asyncio
import hashlib
import json
import time
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .formatting import detail_row, encode, summary_row, validate_link
from .threads import timeline


class Record(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, str_max_length=4000, str_min_length=1
    )
    project: str = Field(max_length=128)
    action: Literal["create", "update", "log", "report"]
    experiment: str | None = Field(default=None, pattern=r"^E[1-9][0-9]*$")
    parent: str | None = Field(default=None, pattern=r"^E[1-9][0-9]*$")
    request_id: str | None = Field(default=None, max_length=128)
    name: str | None = Field(default=None, max_length=128)
    status: (
        Literal[
            "planned", "queued", "running", "paused", "completed", "failed", "cancelled"
        ]
        | None
    ) = None
    verdict: Literal["positive", "negative", "neutral", "unclear"] | None = None
    commit: str | None = None
    training_command: str | None = None
    tracking_url: str | None = None
    job_id: str | None = None
    output_dir: str | None = None
    checkpoint: str | None = None
    motivation: str | None = None
    hypothesis: str | None = None
    conclusion: str | None = None
    changes: list[str] | None = Field(default=None, max_length=32)
    tags: list[str] | None = Field(default=None, max_length=32)
    text: str | None = Field(default=None, max_length=100000)


def catalog(store):
    with store.open() as db:
        return [
            {"project": name, "source": source}
            for name, source in db.execute(
                "SELECT name,source FROM local_projects ORDER BY rowid"
            )
        ]


def write(store, body):
    fields = body.model_dump(
        exclude_none=True,
        exclude={"action", "project", "request_id", "experiment", "parent", "text"},
    )
    create = body.action == "create"
    if (
        create
        and (not body.name or body.experiment)
        or not create
        and (not body.experiment or body.parent)
    ):
        raise ValueError(
            "Create requires a name. Other operations require an existing experiment and cannot reparent it."
        )
    if body.action in ("log", "report"):
        if fields or not body.text:
            raise ValueError("Provide only text for logs and reports")
    elif not fields or body.text:
        raise ValueError("Provide experiment metadata")
    validate_link(fields)
    digest = hashlib.sha256(encode(body.model_dump()).encode()).hexdigest()
    with store.open() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT source FROM local_projects WHERE name=?", (body.project,)
        ).fetchone()
        if not row:
            if not create:
                raise LookupError("Unknown project")
            source = "local:" + uuid4().hex
            db.execute("INSERT INTO local_projects VALUES(?,?)", (body.project, source))
            db.execute("INSERT INTO sources VALUES(?,?,0,0)", (source, uuid4().hex))
        else:
            source = row[0]
        if body.request_id:
            prior = db.execute(
                "SELECT digest,id FROM local_requests WHERE source=? AND request=?",
                (source, body.request_id),
            ).fetchone()
            if prior:
                if prior[0] != digest:
                    raise HTTPException(
                        409, "Request ID already used with different content"
                    )
                return source, prior[1], True
        project, num = db.execute(
            "SELECT project,cursor FROM sources WHERE source=?", (source,)
        ).fetchone()

        def fetch(key):
            item = db.execute(
                "SELECT body FROM records WHERE source=? AND id=?", (source, key)
            ).fetchone()
            if not item:
                raise LookupError("Experiment not found in this project")
            return json.loads(item[0])

        if create:
            if body.parent:
                fetch(body.parent)
            num += 1
            node = {
                "id": f"E{num}",
                "parent_id": body.parent,
                "status": "planned",
                "commit": "",
                "events": [],
                "reports": [],
                "artifacts": [],
            }
        else:
            node = fetch(body.experiment)
        node.update(fields)
        event = {
            "kind": "created" if create else body.action,
            "time": datetime.now(timezone.utc).isoformat(),
        }
        if body.action == "report":
            node["reports"].append(body.text)
        elif body.action == "log":
            event["text"] = body.text
        else:
            event["fields"] = fields
        node["events"].append(event)
        item = detail_row(node, project)
        key = item["id"]
        db.execute(
            """INSERT INTO records VALUES(?,?,?,?) ON CONFLICT(source,id) DO UPDATE SET
                    summary=excluded.summary,body=excluded.body""",
            (source, key, encode(summary_row(item, item["uuid"])), encode(item)),
        )
        db.execute(
            "UPDATE sources SET cursor=?,fetched=? WHERE source=?",
            (num, int(time.time()), source),
        )
        if body.request_id:
            db.execute(
                "INSERT INTO local_requests VALUES(?,?,?,?)",
                (source, body.request_id, digest, key),
            )
        return source, key, False


def install_records(app, service):
    lock = asyncio.Lock()

    @app.get("/api/projects")
    def projects():
        return {"projects": [p["project"] for p in service.projects]}

    @app.get("/api/show")
    def show(project: str, experiment: str):
        source = next(
            (p["source"] for p in service.projects if p["project"] == project), None
        )
        item = service.store.detail(source, experiment) if source else None
        if not item:
            raise HTTPException(404, "Unknown experiment")
        return {
            "experiment": item,
            "research": timeline(service.store, project, experiment, limit=10)[
                "entries"
            ],
            "context": service.store.context({"local": source}, "local/" + experiment),
        }

    @app.post("/api/record")
    async def record(body: Record):
        async with lock:
            try:
                source, key, duplicate = await asyncio.to_thread(
                    write, service.store, body
                )
            except LookupError as exc:
                raise HTTPException(404, str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            index = service.ensure(body.project, source)
            service.invalidate(index)
            return {"project": body.project, "id": key, "duplicate": duplicate}
