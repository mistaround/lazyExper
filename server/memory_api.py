"""Bounded in-memory dispatch. Never persist unprocessed prompts or exceptions."""

import asyncio
import sqlite3
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .memory import Conflict, Memory, Model, ModelError


class Remember(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: str
    experiment: str
    request_id: str = Field(min_length=1, max_length=128)
    text: str = Field(min_length=1, max_length=16000)
    kind: str = "observation"
    use_model: bool = False
    background: bool = False


class Recall(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: str
    query: str = Field(min_length=1, max_length=200)
    use_model: bool = False
    limit: int = Field(default=6, ge=1, le=10)


def install(app, service):
    store = service.store
    memory = Memory(store, Model.configured(store))
    pending = asyncio.Queue(maxsize=32)
    jobs = {}

    async def invoke(body):
        index = next(
            (i for i, p in enumerate(service.projects) if p["project"] == body.project),
            None,
        )
        if index is None:
            raise HTTPException(404, "Unknown project")
        sources = service.sources[index]
        if service.native:
            if isinstance(body, Remember) and "/" not in body.experiment:
                body.experiment = "local/" + body.experiment
            if (
                isinstance(body, Recall)
                and body.query.startswith("E")
                and body.query[1:].isdigit()
            ):
                body.query = "local/" + body.query
        try:
            if isinstance(body, Recall):
                return await asyncio.to_thread(
                    memory.recall, sources, body.query, body.use_model, body.limit
                )
            result = await asyncio.to_thread(
                memory.remember,
                sources,
                body.experiment,
                body.request_id,
                body.text,
                body.kind,
                body.use_model,
            )
            if result["created"]:
                service.invalidate(index)
            return result
        except ModelError as exc:
            raise HTTPException(502, str(exc)) from exc
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except LookupError as exc:
            raise HTTPException(404, "Unknown experiment") from exc
        except ValueError as exc:
            raise HTTPException(400, "Invalid memory request") from exc
        except sqlite3.Error as exc:
            raise HTTPException(503, "Storage unavailable") from exc

    async def worker():
        while True:
            job, body = await pending.get()
            jobs[job] = {"state": "running"}
            try:
                jobs[job] = {"state": "done", "result": await invoke(body)}
            except HTTPException as exc:
                jobs[job] = {
                    "state": "failed",
                    "error": exc.detail,
                    "status": exc.status_code,
                }
            except Exception:  # noqa: BLE001 - isolate jobs; never log a model input
                jobs[job] = {"state": "failed", "error": "Memory worker failed"}
            finally:
                del body
                pending.task_done()

    @app.post("/api/remember")
    async def remember(body: Remember):
        if not body.background:
            return await invoke(body)
        if pending.full():
            raise HTTPException(429, "Memory queue full")
        if len(jobs) >= 256:
            expired = next(
                k for k, v in jobs.items() if v["state"] in ("done", "failed")
            )
            del jobs[expired]
        job = uuid4().hex
        jobs[job] = {"state": "queued"}
        pending.put_nowait((job, body))
        return {"job": job, "state": "queued"}

    @app.get("/api/jobs/{job}")
    async def status(job: str):
        if job not in jobs:
            raise HTTPException(404, "Unknown or expired job")
        return jobs[job]

    @app.post("/api/recall")
    async def recall(body: Recall):
        return await invoke(body)

    @app.get("/api/memory/usage")
    def usage():
        return {
            "model": memory.model.name if memory.model else None,
            "usage": memory.usage(),
        }

    return worker
