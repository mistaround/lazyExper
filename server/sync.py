"""One independent poller per source. Never open a DB transaction over SSH."""

import asyncio
import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from tempfile import SpooledTemporaryFile

from adapters.dsh.fleet import encode, remote

ROOT = Path(__file__).resolve().parents[1]


def read_page(settings, host, after):
    args = ["sync", "--after", str(after)]
    if "local_repo" not in settings:
        return remote(settings, host, args)
    proc = subprocess.run(
        [sys.executable, "-I", ROOT / "lazyexper.py", *args],
        cwd=settings["local_repo"],
        check=True,
        timeout=30,
        capture_output=True,
        text=True,
    )
    return json.loads(proc.stdout)["data"]


def pull(store, source, settings, host, read=read_page):
    prior = store.position(source)
    with SpooledTemporaryFile(
        max_size=8 * 1024 * 1024, mode="w+t", encoding="utf8"
    ) as staged:
        return stage_pages(store, source, settings, host, read, prior, staged)


def stage_pages(store, source, settings, host, read, prior, staged):
    project, cursor = prior
    while True:
        data = read(settings, host, cursor)
        if data.get("initialized") is False:
            return "uninitialized", False
        if project is None:
            project = data["project_id"]
        if project != data["project_id"] or data["cursor"] < cursor:
            return "mismatch", False
        if data["more"] and data["cursor"] <= cursor:
            raise ValueError("non-advancing cursor")
        for row in data["nodes"]:
            staged.write(encode(row) + "\n")
        cursor = data["cursor"]
        if not data["more"]:
            break
    staged.seek(0)
    store.apply(source, prior, project, cursor, (json.loads(line) for line in staged))
    return "online", cursor != prior[1]


def source_ids(settings):
    return {
        host: hashlib.sha256(
            encode(
                [
                    settings["project"],
                    host,
                    spec,
                    settings.get("ssh_config"),
                    settings.get("local_repo"),
                ]
            ).encode()
        ).hexdigest()
        for host, spec in settings["hosts"].items()
    }


async def poll(service, index, host, interval, limit):
    settings = service.projects[index]
    source = service.sources[index][host]
    while True:
        async with limit:
            try:
                state, changed = await asyncio.to_thread(
                    pull, service.store, source, settings, host
                )
            except (OSError, subprocess.TimeoutExpired):
                state, changed = "offline", False
            except (
                ValueError,
                KeyError,
                TypeError,
                sqlite3.Error,
                subprocess.CalledProcessError,
            ) as exc:
                print(f"Sync failed for {host}: {type(exc).__name__}", file=sys.stderr)
                state, changed = "error", False
            previous = service.states.get(source)
            service.states[source] = state
            if changed or state != previous:
                service.invalidate(index)
        await asyncio.sleep(interval)
