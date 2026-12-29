import asyncio
import base64
import json
import logging
import secrets
import sqlite3
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .archive import install_archive
from .capture import install_capture
from .connection import endpoint, key_at
from .memory_api import install
from .records import catalog, install_records
from .research import Research, install_research
from .settings import Settings
from .threads import install_threads, timeline

ROOT = Path(__file__).resolve().parents[1]


def packed(data):
    return json.dumps(
        {"ok": True, "schema_version": 1, "data": data, "error": None},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode()


class Service:
    def __init__(self, store, projects):
        self.store = store
        self.native = projects is None
        projects = catalog(store) if self.native else projects
        self.projects = projects
        if self.native:
            self.sources = [{"local": p["source"]} for p in projects]
        else:
            from .sync import source_ids

            self.sources = [source_ids(p) for p in projects]
        self.states = {p["source"]: "online" for p in projects} if self.native else {}
        self.cache = {}
        self.versions = [0 for _ in projects]
        self.locks = [threading.Lock() for _ in projects]
        self.listeners = set()
        self.dirty = [asyncio.Event() for _ in projects]

    def ensure(self, name, source):
        for i, p in enumerate(self.projects):
            if p["project"] == name:
                return i
        i = len(self.projects)
        self.states[source] = "online"
        self.sources.append({"local": source})
        self.versions.append(0)
        self.locks.append(threading.Lock())
        self.dirty.append(asyncio.Event())
        self.projects.append({"project": name, "source": source})
        self.workers.append(asyncio.create_task(self.refresh(i)))
        return i

    def invalidate(self, index):
        if self.native:
            self.cache.pop(index, None)
        self.dirty[index].set()

    def rebuild(self, index, initial=False):
        with self.locks[index]:
            if initial and index in self.cache:
                return self.cache[index]
            data = self.store.tree(
                self.projects[index]["project"], self.sources[index], self.states.copy()
            )
            self.cache[index] = packed(data)
            return self.cache[index]

    def tree(self, index):
        # Readers continue using the last complete payload while it is rebuilt.
        return self.cache.get(index) or self.rebuild(index, initial=True)

    async def refresh(self, index):
        dirty = self.dirty[index]
        dirty.set()
        while True:
            await dirty.wait()
            dirty.clear()
            try:
                await asyncio.to_thread(self.rebuild, index)
            except (sqlite3.Error, ValueError, KeyError, TypeError, OSError) as exc:
                logging.getLogger(__name__).error(
                    "Snapshot %s: %s", index, type(exc).__name__
                )
                await asyncio.sleep(5)
                dirty.set()
                continue
            self.versions[index] += 1
            for event in self.listeners:
                event.set()


def create_app(
    store, projects, interval=30, public_url=None, archive=False, archive_max_mib=0
):
    hosts = ["127.0.0.1", "localhost"]
    keyfile = store.path.parent / "api.key"
    protected = bool(public_url or keyfile.exists())
    if public_url:
        hosts.append(urlsplit(endpoint(public_url, remote=True)).hostname)
    if protected:
        key_at(keyfile)
    service = Service(store, projects)
    projects = service.projects

    @asynccontextmanager
    async def lifespan(app):
        limit = asyncio.Semaphore(4)
        service.workers = workers = []
        if not service.native:
            from .sync import poll

            workers.extend(
                asyncio.create_task(poll(service, i, host, interval, limit))
                for i, sources in enumerate(service.sources)
                for host in sources
            )
        if service.native:
            workers.append(asyncio.create_task(cleanup()))
            workers.append(asyncio.create_task(research.worker(settings)))
        workers.append(asyncio.create_task(memory_worker()))
        workers.extend(
            asyncio.create_task(service.refresh(i)) for i in range(len(projects))
        )
        try:
            yield
        finally:
            for task in workers:
                task.cancel()
            await asyncio.gather(*workers, return_exceptions=True)

    app = FastAPI(title="lazyExper", version="0.6.4-alpha.1", lifespan=lifespan)
    app.state.service = service
    memory_worker = install(app, service)
    if service.native:
        install_records(app, service)
        cleanup = install_capture(app, store)
        research = Research(store, archive)
        settings = Settings(app, research, archive)
        install_research(app, settings)
        install_archive(app, store, archive, archive_max_mib, settings)
        install_threads(app, store)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.middleware("http")
    async def private(request: Request, call_next):
        if request.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
            return Response(status_code=403)
        if protected:
            try:
                key = key_at(keyfile)
            except (OSError, ValueError):
                return Response(status_code=503)
            authorization = request.headers.get("authorization", "").encode()
            basic = b"Basic " + base64.b64encode(("lazyexper:" + key).encode())
            if not (
                secrets.compare_digest(authorization, ("Bearer " + key).encode())
                or secrets.compare_digest(authorization, basic)
            ):
                return Response(
                    status_code=401,
                    headers={
                        "WWW-Authenticate": 'Basic realm="lazyExper"',
                        "Cache-Control": "no-store",
                    },
                )
        if request.method == "POST" and (
            request.headers.get("x-lazyexper") != "1"
            or request.headers.get("content-type", "").split(";")[0]
            != "application/json"
        ):
            return Response(status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.get("/")
    def home():
        return FileResponse(ROOT / "dist/server/index.html")

    @app.get("/app.js")
    def bundle():
        return FileResponse(
            ROOT / "dist/server/app.js", media_type="application/javascript"
        )

    @app.get("/api/storage")
    def stats():
        return store.stats()

    @app.get("/api/events")
    async def events():
        async def stream():
            event = asyncio.Event()
            service.listeners.add(event)
            try:
                while True:
                    event.clear()
                    yield "data: " + json.dumps(service.versions) + "\n\n"
                    try:
                        await asyncio.wait_for(event.wait(), 15)
                    except TimeoutError:
                        pass
            finally:
                service.listeners.discard(event)

        return StreamingResponse(stream(), media_type="text/event-stream")

    index_arg = Query(0, ge=0)

    def check(index):
        if index >= len(projects):
            raise HTTPException(404, "Unknown project")

    @app.get("/api/search")
    def search(q: str = Query(min_length=1, max_length=200), fleet: int = index_arg):
        check(fleet)
        return store.search(service.sources[fleet], q)

    @app.get("/api/context")
    def context(experiment: str, fleet: int = index_arg):
        check(fleet)
        try:
            result = store.context(service.sources[fleet], experiment)
        except ValueError as exc:
            raise HTTPException(409, "Invalid lineage") from exc
        if result is None:
            raise HTTPException(404, "Unknown experiment")
        return result

    @app.get("/lazyexper/tree.json")
    def read(request: Request, fleet: int = index_arg, experiment: str | None = None):
        if "projects" in request.query_params:
            return {
                "projects": [
                    {
                        "fleet": str(i),
                        "title": p["project"],
                        "binding": p.get("binding"),
                    }
                    for i, p in enumerate(projects)
                ]
            }
        check(fleet)
        if experiment is None:
            return Response(service.tree(fleet), media_type="application/json")
        host, _, key = experiment.partition("/")
        source = service.sources[fleet].get(host)
        detail = store.detail(source, key) if source else None
        if detail is None:
            raise HTTPException(404, "Unknown experiment")
        if service.native:
            detail["research"] = timeline(
                store, projects[fleet]["project"], key, limit=10
            )["entries"]
        return Response(packed(detail), media_type="application/json")

    return app
