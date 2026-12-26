"""Server-owned model credentials and versioned research preferences."""

import hashlib
import json
import os
import sqlite3
import threading
import time
from copy import copy
from pathlib import Path
from typing import Annotated

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .memory import Model, ModelError
from .research import BUDGET, FORMAT, Research

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]


class Rules(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    prompt: str = Field("", max_length=16000)
    profile: str = Field("", max_length=4000)


class Preferences(Rules):
    semantic: bool = False
    target: str = Field("", max_length=64)
    idle: int = Field(300, ge=1, le=86400)
    projects: list[Name] = Field(default_factory=list, max_length=128)
    overrides: dict[Name, Rules] = Field(default_factory=dict, max_length=128)


class Save(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    revision: int
    config: Preferences


class Trial(Save):
    project: Name
    session: str = Field(min_length=1, max_length=256)
    ids: list[Annotated[int, Field(gt=0, lt=2**63)]] = Field(
        min_length=1, max_length=16
    )


def identity(model):
    return hashlib.sha256(json.dumps([model.url, model.name]).encode()).hexdigest()


class Settings:
    def __init__(self, app, base, archive):
        self.base = base
        self.archive = archive
        self.lock = threading.Lock()
        self.models = {}
        self.labels = {}
        self.limit = None
        if "LAZYEXPER_RESEARCH_PROJECTS" in os.environ:
            self.limit = set(
                json.loads(os.environ["LAZYEXPER_RESEARCH_PROJECTS"] or "[]")
            )

        def register(label, model):
            key = identity(model)
            self.models[key] = model
            self.labels[key] = {"label": label, "name": model.name, "url": model.url}
            return key

        default = ""
        if os.getenv("LAZYEXPER_RESEARCH_URL") and os.getenv(
            "LAZYEXPER_RESEARCH_MODEL"
        ):
            default = register(
                "默认模型",
                base.model
                or Model(
                    base.store,
                    os.environ["LAZYEXPER_RESEARCH_URL"],
                    os.environ["LAZYEXPER_RESEARCH_MODEL"],
                    os.getenv("LAZYEXPER_RESEARCH_KEY", ""),
                ),
            )
        for name, spec in json.loads(
            os.getenv("LAZYEXPER_RESEARCH_MODELS", "{}")
        ).items():
            key = os.environ[spec["key_env"]] if spec.get("key_env") else ""
            register(name, Model(base.store, spec["url"], spec["model"], key))
        self.builtin = (
            Path(__file__)
            .with_name("prompts")
            .joinpath("research.md")
            .read_text(encoding="utf8")
            .strip()
        )
        self.defaults = Preferences(
            target=default,
            idle=int(os.getenv("LAZYEXPER_RESEARCH_IDLE_SECONDS", "300")),
            projects=sorted(base.projects),
            prompt=Path(os.environ["LAZYEXPER_RESEARCH_PROMPT"]).read_text(
                encoding="utf8"
            )
            if os.getenv("LAZYEXPER_RESEARCH_PROMPT")
            else self.builtin,
        )
        with base.store.open() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS research_settings(id INTEGER PRIMARY KEY AUTOINCREMENT,created INTEGER,body TEXT)"
            )
            row = db.execute(
                "SELECT id,body FROM research_settings ORDER BY id DESC LIMIT 1"
            ).fetchone()
        self.revision = row[0] if row else 0
        self.config = Preferences.model_validate_json(row[1]) if row else self.defaults
        self.active = self.build(self.config)
        app.get("/api/settings")(self.read)
        app.post("/api/settings")(self.save)
        app.post("/api/settings/probe")(self.probe)
        app.post("/api/settings/trial")(self.trial)

    def build(self, c):
        agent = copy(self.base)
        agent.model = self.models.get(c.target)
        agent.projects = set(c.projects) if agent.model and self.archive else set()
        if self.limit is not None:
            agent.projects &= self.limit
        agent.target = c.target
        agent.semantic = c.semantic
        agent.idle = c.idle
        agent.profile = c.profile
        agent.overrides = {n: r.model_dump() for n, r in c.overrides.items()}
        agent.instruction = (c.prompt or self.builtin) + FORMAT
        return agent

    def enroll(self, db, event, project, session):
        self.active.enroll(db, event, project, session)

    def read(self):
        with self.lock, self.base.store.open() as db:
            history = db.execute(
                "SELECT id,created,body FROM research_settings ORDER BY id DESC LIMIT 15"
            ).fetchall()
            names = [
                r[0]
                for r in db.execute(
                    "SELECT DISTINCT project FROM archive_events ORDER BY project"
                )
            ]
            return {
                "archive": self.archive,
                "models": self.labels,
                "builtin": self.builtin,
                "revision": self.revision,
                "config": self.config,
                "projects": names,
                "allowed": self.limit,
                "active": sorted(self.active.projects),
                "history": [
                    {"revision": i, "created": t, "config": json.loads(body)}
                    for i, t, body in history
                ],
            }

    def save(self, body: Save):
        c = body.config
        if c.target and c.target not in self.models:
            raise HTTPException(400, "请选择服务器已登记的模型")
        if c.projects and (not c.target or not self.archive):
            raise HTTPException(400, "自动提炼需要开启归档并选择模型")
        if self.limit is not None and not set(c.projects) <= self.limit:
            raise HTTPException(403, "部分工程不在服务器授权范围内")
        if len(c.model_dump_json()) > 200000:
            raise HTTPException(400, "配置过大，请减少工程覆盖项")
        with self.lock:
            agent = self.build(c)
            with self.base.store.open() as db:
                db.execute("BEGIN IMMEDIATE")
                if (
                    body.revision
                    != db.execute(
                        "SELECT coalesce(max(id),0) FROM research_settings"
                    ).fetchone()[0]
                ):
                    raise HTTPException(409, "配置已变更，请刷新页面后再编辑")
                revision = db.execute(
                    "INSERT INTO research_settings(created,body) VALUES(?,?)",
                    (int(time.time()), c.model_dump_json()),
                ).lastrowid
                db.execute(
                    "DELETE FROM research_settings WHERE id<=?", (revision - 15,)
                )
            self.active = agent
            self.config = c
            self.revision = revision
        return self.read()

    def probe(self, target: str):
        if target not in self.models:
            raise HTTPException(400, "未知模型")
        try:
            reply = self.models[target].ask('仅返回 {"ok":true}', {})
            if reply.get("ok") is not True:
                raise ValueError()
        except (ModelError, ValueError):
            raise HTTPException(
                502, "无法连接或模型未返回预期 JSON，请检查服务器配置"
            ) from None
        return {"ok": True}

    def trial(self, body: Trial):
        agent = self.build(body.config)
        if not agent.model or (
            self.limit is not None and body.project not in self.limit
        ):
            raise HTTPException(403, "请检查模型及工程授权")
        messages = []
        remaining = BUDGET
        with self.base.store.open() as db:
            db.row_factory = sqlite3.Row
            for event in body.ids:
                row = db.execute(
                    "SELECT id AS event,seq,role,time,body FROM archive_events WHERE id=? AND project=? AND session=?",
                    (event, body.project, body.session),
                ).fetchone()
                if not row:
                    raise HTTPException(404, "消息不属于所选工程和会话")
                msg = Research.message(row, 0, remaining + 1)
                remaining -= len(msg["text"])
                if remaining < 0:
                    raise HTTPException(400, "试跑最多 12000 字，请减少消息数量")
                messages.append(msg)
        try:
            output, version = agent.extract(
                body.project, [], sorted(messages, key=lambda m: m["seq"])
            )
        except (ModelError, ValueError):
            raise HTTPException(
                502, "模型请求或证据校验失败，请检查模型与提示词"
            ) from None
        return {"drafts": output.drafts, "prompt": version, "model": agent.model.name}
