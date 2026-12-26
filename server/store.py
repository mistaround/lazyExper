"""Local durable read model. No network calls in any query path."""

import json
import os
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import UUID, uuid5

from .formatting import assemble, brief, encode, summary_row
from .memory import SCHEMA as MEMORY_SCHEMA

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS local_projects(name TEXT UNIQUE,source TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS local_requests(source TEXT,request TEXT,digest TEXT,id TEXT, PRIMARY KEY(source,request));
CREATE TABLE IF NOT EXISTS sources(
    source TEXT PRIMARY KEY, project TEXT, cursor INTEGER, fetched INTEGER);
CREATE TABLE IF NOT EXISTS records(
    source TEXT, id TEXT, summary TEXT, body TEXT, UNIQUE(source,id));
CREATE VIRTUAL TABLE IF NOT EXISTS documents USING fts5(
    body, content='records', content_rowid='rowid', tokenize='trigram', detail=none);
CREATE TRIGGER IF NOT EXISTS doc_insert AFTER INSERT ON records BEGIN
    INSERT INTO documents(rowid,body) VALUES(new.rowid,new.body);
END;
CREATE TRIGGER IF NOT EXISTS doc_update AFTER UPDATE ON records BEGIN
    INSERT INTO documents(documents,rowid,body) VALUES('delete',old.rowid,old.body);
    INSERT INTO documents(rowid,body) VALUES(new.rowid,new.body);
END;
PRAGMA user_version=1;
"""


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path.touch(mode=0o600, exist_ok=True)
        with self.open() as db:
            db.executescript(SCHEMA + MEMORY_SCHEMA)

    @contextmanager
    def open(self):
        with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
            yield db

    def position(self, source):
        with self.open() as db:
            return db.execute(
                "SELECT project,cursor FROM sources WHERE source=?", (source,)
            ).fetchone() or (None, 0)

    def apply(self, source, prior, project, cursor, changes):
        # Commit an entire pull together, including the checkpoint. On failure
        # readers still see the last complete snapshot, never half a lineage.
        uid = UUID(project)
        if prior[0] not in (None, project) or cursor < prior[1]:
            raise ValueError("source changed")
        with self.open() as db:
            db.execute("BEGIN IMMEDIATE")
            pos = db.execute(
                "SELECT project,cursor FROM sources WHERE source=?", (source,)
            ).fetchone()
            if (pos or (None, 0)) != prior:
                raise ValueError("stale checkpoint")
            for node in changes:
                key = node["id"]
                if (
                    not re.fullmatch(r"E[1-9]\d*", key)
                    or node["project_id"] != project
                    or node["uuid"] != uuid5(uid, key).hex
                ):
                    raise ValueError("invalid identity")
                summary = summary_row(node, node["uuid"])
                detail = {k: v for k, v in node.items() if k not in ("config", "runs")}
                db.execute(
                    """INSERT INTO records VALUES (?,?,?,?)
                            ON CONFLICT(source,id) DO UPDATE SET
                            summary=excluded.summary,body=excluded.body""",
                    (source, key, encode(summary), encode(detail)),
                )
            db.execute(
                "INSERT OR REPLACE INTO sources VALUES(?,?,?,?)",
                (source, project, cursor, int(time.time())),
            )

    def tree(self, project, sources, states):
        batches = []
        with self.open() as db:
            db.execute("BEGIN")
            for host, source in sources.items():
                state = states.get(source, "syncing")
                pos = db.execute(
                    "SELECT project,fetched FROM sources WHERE source=?", (source,)
                ).fetchone()
                data = None
                if pos:
                    rows = db.execute(
                        "SELECT summary FROM records WHERE source=? ORDER BY length(id),id",
                        (source,),
                    )
                    versions = dict(
                        db.execute(
                            "SELECT experiment,max(id) FROM memories WHERE source=? GROUP BY experiment",
                            (source,),
                        )
                    )
                    summaries = [json.loads(r[0]) for r in rows]
                    for item in summaries:
                        if item["id"] in versions:
                            item["revision"] += "/" + str(versions[item["id"]])
                    data = {
                        "project_id": pos[0],
                        "fetched": pos[1],
                        "nodes": summaries,
                    }
                    if state != "online":
                        state = "saved"
                batches.append((host, (state, data)))
        result = assemble(project, batches)
        for host, status in result["hosts"].items():
            status["sync"] = states.get(sources[host], "syncing")
        return result

    def detail(self, source, key):
        with self.open() as db:
            row = db.execute(
                "SELECT body FROM records WHERE source=? AND id=?", (source, key)
            ).fetchone()
            if row is None:
                return None
            data = json.loads(row[0])
            data["memories"] = self.notes(db, source, key)
            return data

    @staticmethod
    def notes(db, source, key):
        return [
            {
                "id": mid,
                "kind": kind,
                "text": text,
                "author": author,
                "created": created,
            }
            for mid, kind, text, author, created in db.execute(
                "SELECT id,kind,note,author,created FROM memories WHERE source=? AND experiment=? ORDER BY id DESC",
                (source, key),
            )
        ]

    def context(self, sources, experiment):
        """Follow only source identities configured for this logical project."""
        host, _, key = experiment.partition("/")
        if host not in sources:
            return None
        path, seen, first, missing = [], set(), None, False
        with self.open() as db:
            db.execute("BEGIN")
            hosts = {}
            for alias, source in sources.items():
                pos = db.execute(
                    "SELECT project FROM sources WHERE source=?", (source,)
                ).fetchone()
                if pos:
                    if pos[0] in hosts:
                        raise ValueError("Duplicate source")
                    hosts[pos[0]] = alias
            notes = self.notes(db, sources[host], key)
            expected = None
            while key and host:
                row = db.execute(
                    "SELECT body FROM records WHERE source=? AND id=?",
                    (sources[host], key),
                ).fetchone()
                if not row:
                    missing = True
                    break
                item = json.loads(row[0])
                if item["uuid"] in seen or (expected and item["uuid"] != expected):
                    raise ValueError("Invalid lineage")
                seen.add(item["uuid"])
                first = first or item
                path.append(brief(item) | {"id": host + "/" + key})
                key, expected = item["parent_id"], None
                if not key and item.get("origin"):
                    origin = item["origin"]
                    host = hosts.get(origin["project_id"])
                    key, expected = origin["id"], origin["uuid"]
                    missing = host is None
                path[-1]["parent_id"] = host + "/" + key if host and key else None
        if not first:
            return None
        return {
            "path": path[::-1],
            "memories": notes,
            "missing_parent": missing,
            "recent_events": first["events"][-5:],
            "references": first["artifacts"],
            "latest_report": first["reports"][-1] if first["reports"] else None,
        }

    def search(self, sources, query):
        # Trigram LIKE handles Chinese without word segmentation. Short
        # queries transparently fall back to a scan. Treat % and _ literally.
        names = {v: k for k, v in sources.items()}
        if not names:
            return []
        slots = ",".join("?" for _ in names)
        sql = f"""SELECT r.source,r.id,r.summary FROM memories m
                  JOIN records r ON m.source=r.source AND m.experiment=r.id
                  WHERE m.source IN ({slots}) AND instr(lower(m.note),lower(?))>0
                  UNION SELECT r.source,r.id,r.summary FROM documents d
                  JOIN records r ON r.rowid=d.rowid WHERE r.source IN ({slots})
                  AND d.body LIKE ? AND instr(lower(d.body),lower(?))>0 LIMIT 100"""
        with self.open() as db:
            return [
                {"id": names[s] + "/" + k, "name": json.loads(row)["name"]}
                for s, k, row in db.execute(
                    sql, (*names, query, *names, "%" + query + "%", query)
                )
            ]

    def stats(self):
        with self.open() as db:
            return {
                "memories": db.execute("SELECT count(*) FROM memories").fetchone()[0],
                "records": db.execute("SELECT count(*) FROM records").fetchone()[0],
                "sources": db.execute("SELECT count(*) FROM sources").fetchone()[0],
                "bytes": sum(
                    p.stat().st_size
                    for p in (
                        self.path,
                        Path(str(self.path) + "-wal"),
                        Path(str(self.path) + "-shm"),
                    )
                    if p.exists()
                ),
            }


def copy_database(src, dest):
    """SQLite online backup and restore to a new file only."""
    src, dest = Path(src), Path(dest)
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(src.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA user_version").fetchone()[0] != 1:
            raise ValueError("unsupported database")
        db.execute("SELECT source,summary,body FROM records LIMIT 0")
        os.close(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        try:
            with closing(sqlite3.connect(dest)) as out:
                db.backup(out)
                if out.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("backup integrity check failed")
        except Exception:
            dest.unlink(missing_ok=True)
            raise
