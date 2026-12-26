"""Local experiment ledger and deterministic CPU simulator. Python 3.10+."""
import argparse
import json
import math
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4, uuid5
import re
from urllib.parse import urlsplit
import socket

FIELDS = ("motivation", "hypothesis", "config_path", "training_command",
          "tracking_url", "job_id", "output_dir", "checkpoint", "changes", "tags", "status")
STATUSES = ("planned", "queued", "running", "paused", "completed", "failed", "cancelled")
VERDICTS = ("positive", "negative", "neutral", "unclear")
IMPORT_FIELDS = ("motivation", "hypothesis", "config_path", "training_command",
                 "tracking_url", "job_id", "output_dir", "checkpoint", "changes", "tags", "status",
                 "name", "conclusion", "verdict", "commit", "branch", "workspace", "host",
                 "artifacts", "reports", "evidence")


def validate_link(patch):
    if "tracking_url" not in patch:
        return
    value = patch["tracking_url"]
    if not isinstance(value, str) or not value or len(value)>4000 or "\\" in value or any(
            c.isspace() or not c.isprintable() for c in value):
        raise ValueError("Expected a tracking URL without whitespace")
    url = urlsplit(value)
    if url.scheme not in ("https", "http") or not url.hostname or url.username is not None:
        raise ValueError("Expected HTTP(S) URL without credentials")
    if url.port == 0:
        raise ValueError("Invalid URL port")


def normalize_record(node):
    if "swanlab_url" in node:
        node.setdefault("tracking_url", node.pop("swanlab_url"))
    return node


def metadata(args):
    patch = {k: getattr(args, k) for k in FIELDS if getattr(args, k, None) is not None}
    if getattr(args, "name", None):
        patch["name"] = args.name
    validate_link(patch)
    return patch


def import_metadata(row, source):
    """Validate a historical row without copying configuration or log content."""
    if not isinstance(row, dict):
        raise ValueError("Expected object node")
    if "swanlab_url" in row:
        if "tracking_url" in row:
            raise ValueError("Provide only one tracking URL")
        row = normalize_record(row.copy())
    allowed = set(IMPORT_FIELDS) | {"source_id", "parent_id", "origin"}
    extra = sorted(set(row) - allowed)
    if extra:
        raise ValueError(f"Unsupported import field: {extra[0]}")
    patch = {}
    for key in ("motivation", "hypothesis", "config_path", "training_command",
                "output_dir", "checkpoint", "conclusion", "name", "tracking_url", "job_id",
                "commit", "branch", "workspace", "host"):
        value = row.get(key)
        if value is None:
            continue
        if not isinstance(value, str) or len(value) > 4000:
            raise ValueError(f"Expected bounded text for {key}")
        if value.strip():
            patch[key] = value.strip()
    for key in ("changes", "tags", "artifacts", "reports", "evidence"):
        value = row.get(key)
        if value is None:
            continue
        if not isinstance(value, list) or any(
                not isinstance(item, str) or len(item) > 20000 for item in value):
            raise ValueError(f"Expected bounded text list for {key}")
        if value:
            patch[key] = value
    validate_link(patch)
    status = row.get("status")
    if status is not None and status not in STATUSES:
        raise ValueError("Unknown status")
    verdict = row.get("verdict")
    if verdict is not None and verdict not in VERDICTS:
        raise ValueError("Unknown verdict")
    if verdict is not None and not patch.get("conclusion"):
        raise ValueError("A verdict requires a conclusion")
    if patch.get("name") == "" or "name" in patch and not patch["name"]:
        raise ValueError("Expected non-empty name")
    source_id = row.get("source_id")
    if source_id is not None and (not isinstance(source_id, str) or not source_id.strip()):
        raise ValueError("Expected non-empty source_id")
    parent_id = row.get("parent_id")
    if parent_id is not None and (not isinstance(parent_id, str) or not parent_id.strip()):
        raise ValueError("Expected non-empty parent_id")
    origin = row.get("origin")
    if origin is not None:
        if not isinstance(origin, dict) or set(origin) != {"uuid", "project_id", "id", "commit"}:
            raise ValueError("Expected origin with uuid, project_id, id and commit")
        if not all(isinstance(origin[k], str) and origin[k] for k in origin):
            raise ValueError("Expected text origin fields")
        if not re.fullmatch(r"[0-9a-f]{32}", origin["uuid"]):
            raise ValueError("Expected 32-hex origin uuid")
        if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", origin["commit"]):
            raise ValueError("Expected full origin commit")
        if not re.fullmatch(r"E[1-9][0-9]*", origin["id"]):
            raise ValueError("Expected origin experiment id")
    patch.update(status=status or "planned", verdict=verdict)
    patch["_source_id"] = source_id or patch.get("config_path") or patch.get("name")
    if not patch["_source_id"]:
        raise ValueError("Expected source_id")
    patch["_parent_id"] = parent_id
    patch["_origin"] = origin
    return patch


def brief(node):
    return {k: node.get(k) for k in ("id", "name", "parent_id", "motivation",
            "hypothesis", "changes", "status", "verdict", "conclusion", "tags",
            "archived", "commit", "tracking_url", "job_id", "origin")} | {
            "report_count": len(node["reports"])}


def render_report(node):
    title = f"# {node['id']} · {node['name']}"
    lines = [title, node.get("motivation"), node.get("hypothesis")]
    lines.extend("- " + text for text in node.get("changes", []))
    for key in ("commit", "config_path", "training_command", "tracking_url", "job_id", "output_dir", "checkpoint"):
        if node.get(key):
            lines.append(f"- {key} · {node[key]}")
    for run in node["runs"]:
        lines.append(f"- 模拟 {run['id']} · {run['status']} · {run.get('error', run.get('accuracy'))}")
    lines.extend([node["conclusion"] or "待评价", *node["artifacts"]])
    return "\n\n".join(filter(None, lines))



def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


def git(*args):
    result = subprocess.run(["git", *args], capture_output=True, text=True)
    if result.returncode:
        raise ValueError(result.stderr.strip())
    return result.stdout.strip()


def event(node, kind, **fields):
    node["events"].append(dict(time=datetime.now(timezone.utc).isoformat(),
                               kind=kind, **fields))


def validate(config):
    if not isinstance(config, dict) or any(isinstance(v, (list, dict)) for v in config.values()):
        raise ValueError("Expected a flat JSON object")
    lr = config.get("lr", 0.001)
    if type(lr) not in (float, int) or not 0 < lr <= 1:
        raise ValueError("Expected 0 < lr <= 1")
    if "augment" in config and not isinstance(config["augment"], bool):
        raise ValueError("Expected boolean augment")
    encode(config)
    return config


def simulate(node, folder, fail):
    number = len(node["runs"]) + 1
    run = dict(id=f"{node['id']}-R{number}", config=node["config"].copy(),
               commit=node["commit"], simulated=True, exit_code=1 if fail else 0,
               status="failed" if fail else "success")
    if fail:
        run["error"] = "模拟数据加载失败"
    else:
        # Synthetic validation surface, never a measured training score.
        lr = node["config"].get("lr", 0.001)
        score = 0.90 - 0.03 * abs(math.log2(lr / 0.0005))
        run["accuracy"] = round(max(0, score + 0.015 * bool(node["config"].get("augment"))), 4)
        artifact = folder / (run["id"] + "-" + uuid4().hex + ".json")
        artifact.write_text(encode(run), encoding="utf8")
        run["artifact"] = str(artifact)
    node["runs"].append(run)
    event(node, "run", run=run["id"], status=run["status"])
    return run


def summary_row(node, uid):
    changes = node.get("changes", [])
    return dict(id=node["id"], uuid=uid, parent_id=node["parent_id"],
                origin=node.get("origin"), name=node["name"][:128], commit=node["commit"],
                weights=node.get("weights"), config={}, status=node.get("status", "planned"),
                verdict=node.get("verdict"), archived=node.get("archived", False),
                tags=[tag[:64] for tag in node.get("tags", [])[:10]],
                change=changes[0][:120] if changes else "",
                revision=node["events"][-1]["time"] if node["events"] else "")


def detail_row(node, project):
    uid = uuid5(UUID(project), node["id"]).hex
    return {k: v for k, v in node.items() if k not in ("config", "runs")} | {
        "uuid": uid, "project_id": project}


def index_writes(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='lx_version'").fetchone():
        return
    db.execute("CREATE TABLE lx_version(seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE)")
    db.execute("INSERT INTO lx_version SELECT rowid,id FROM experiments ORDER BY rowid")
    for op in ("INSERT", "UPDATE"):
        db.execute(f"""CREATE TRIGGER lx_{op} AFTER {op} ON experiments BEGIN
                       DELETE FROM lx_version WHERE id=new.id;
                       INSERT INTO lx_version(id) VALUES(new.id);
                       END""")


def execute(args, db, folder):
    command = args.command
    readonly = command in ("sync", "detail", "search", "context", "summary", "tree", "source",
                           "show", "diff", "compare") or (command == "import-history" and args.dry_run)
    db.execute("BEGIN" if readonly else "BEGIN IMMEDIATE")
    if command == "init":
        db.execute("CREATE TABLE IF NOT EXISTS project(id TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS experiments(id TEXT PRIMARY KEY, body TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS requests(id TEXT PRIMARY KEY, params TEXT, result TEXT)")
        if not db.execute("SELECT id FROM project").fetchone():
            db.execute("INSERT INTO project VALUES (?)", (uuid4().hex,))
    project = db.execute("SELECT id FROM project").fetchone()[0]
    if not readonly and not getattr(args, "dry_run", False):
        index_writes(db)
    if command == "init":
        return {"project_id": project}
    def records():
        for key, body in db.execute("SELECT id,body FROM experiments ORDER BY rowid"):
            yield key, normalize_record(json.loads(body))

    # Stream fleet reads so historical reports do not accumulate in memory.
    nodes = dict(records()) if command == "tree" else None

    def lookup(key):
        if nodes is None:
            row = db.execute("SELECT body FROM experiments WHERE id=?", (key,)).fetchone()
            if row:
                return normalize_record(json.loads(row[0]))
            raise ValueError(f"Unknown experiment: {key}")
        if key not in nodes:
            raise ValueError(f"Unknown experiment: {key}")
        return nodes[key]

    def save(node):
        db.execute("INSERT INTO experiments VALUES (?,?) "
                   "ON CONFLICT(id) DO UPDATE SET body=excluded.body",
                   (node["id"], encode(node)))

    def identity(key):
        return uuid5(UUID(project), key).hex

    if command == "register":
        node = lookup(args.id)
        if node.get("origin"):
            raise ValueError("Cannot reparent an external origin")
        cursor, seen = args.parent, {args.id}
        while cursor is not None:
            if cursor in seen:
                raise ValueError("Cycle in ancestry")
            seen.add(cursor)
            cursor = lookup(cursor)["parent_id"]
        previous = node["parent_id"]
        if previous != args.parent:
            node["parent_id"] = args.parent
            event(node, "register", fields=dict(previous=previous, parent_id=args.parent))
            save(node)
        return dict(id=args.id, parent_id=args.parent, changed=previous != args.parent)

    if command == "import-history":
        payload_path = getattr(args, "file", None)
        if payload_path:
            payload = json.loads(Path(payload_path).read_text(encoding="utf8"))
        else:
            payload = json.load(sys.stdin)
        if not isinstance(payload, dict) or payload.get("schema_version") != 1 \
                or not isinstance(payload.get("nodes"), list):
            raise ValueError("Expected import payload {schema_version: 1, nodes: [...]}")
        source_names = {}
        rows = []
        for row in payload["nodes"]:
            patch = import_metadata(row, None)
            source_id = patch.pop("_source_id")
            if source_id in source_names:
                raise ValueError(f"Duplicate source_id: {source_id}")
            parent_id = patch.pop("_parent_id")
            origin = patch.pop("_origin")
            source_names[source_id] = source_id
            rows.append((source_id, patch, parent_id, origin))
        existing = dict(records())
        imported = {}
        by_source = {}
        for key, node in existing.items():
            sid = node.get("source_id")
            if sid:
                by_source[sid] = key
        seen_origins = set()
        for source_id, patch, parent_id, origin in rows:
            if origin is not None:
                uid = origin["uuid"]
                if uid in seen_origins:
                    raise ValueError(f"Duplicate origin uuid: {uid}")
                seen_origins.add(uid)
        for source_id, patch, parent_id, origin in rows:
            if source_id in by_source:
                imported[source_id] = by_source[source_id]
        for source_id, patch, parent_id, origin in rows:
            if source_id in imported:
                continue
            if not patch["name"]:
                raise ValueError(f"Expected name for {source_id}")
            parent_key = None
            if origin is not None:
                parent_key = None
            elif parent_id is not None:
                if parent_id not in source_names:
                    raise ValueError(f"Unknown parent_id {parent_id} for {source_id}")
                parent_key = imported.get(parent_id)
                if parent_key is None:
                    raise ValueError(f"Parent appears after child: {source_id}")
            if getattr(args, "dry_run", False):
                imported[source_id] = f"preview:{source_id}"
                continue
            if origin is not None:
                if not patch.get("commit"):
                    raise ValueError(f"Remote origin needs commit: {source_id}")
            count = db.execute("SELECT COUNT(*) FROM experiments").fetchone()[0]
            key = f"E{count + 1}"
            node = dict(id=key, name=patch["name"], config={}, parent_id=parent_key,
                        commit=patch.get("commit"), weights=None, runs=[], events=[],
                        reports=list(patch.get("reports", [])), artifacts=list(patch.get("artifacts", [])),
                        conclusion=patch.get("conclusion"), status=patch.get("status", "planned"),
                        verdict=patch.get("verdict"), archived=False,
                        host=patch.get("host", ""), workspace=patch.get("workspace", ""),
                        branch=patch.get("branch", ""), tags=list(patch.get("tags", [])),
                        changes=list(patch.get("changes", [])), source_id=source_id,
                        evidence=list(patch.get("evidence", [])))
            for field in ("motivation", "hypothesis", "config_path", "training_command",
                          "tracking_url", "job_id", "output_dir", "checkpoint"):
                if field in patch:
                    node[field] = patch[field]
            if origin is not None:
                node["origin"] = origin
            event(node, "import", text="历史实验导入")
            save(node)
            imported[source_id] = key
        result = {"imported": [dict(source_id=source_id, id=key)
                               for source_id, key in imported.items()]}
        return result

    if command == "search":
        query = args.query.casefold()
        return [brief(n) for _, n in records()
                if (args.all or not n.get("archived")) and
                query in encode([*brief(n).values(), n["events"], n["reports"]]).casefold()]
    if command == "context":
        chain, seen = [], set()
        key = args.id
        while key:
            if key in seen:
                raise ValueError("Cycle in ancestry")
            seen.add(key)
            item = lookup(key)
            chain.append(brief(item))
            key = item["parent_id"]
        node = lookup(args.id)
        return dict(project_id=project, path=chain[::-1], recent_events=node["events"][-5:],
                    latest_report=node["reports"][-1] if node["reports"] else None,
                    references=node["artifacts"], config_path=node.get("config_path"),
                    training_command=node.get("training_command"), output_dir=node.get("output_dir"),
                    checkpoint=node.get("checkpoint"))
    if command == "detail":
        return detail_row(lookup(args.id), project)
    if command == "sync":
        # Old ledgers remain readable. The first normal write seeds the index
        # with the same rowids, then tracks updates even from older writers.
        indexed = db.execute("SELECT 1 FROM sqlite_master WHERE name='lx_version'").fetchone()
        if indexed:
            query = ("SELECT seq, body FROM lx_version JOIN experiments USING(id) "
                     "WHERE seq>? ORDER BY seq LIMIT 1001")
            latest = db.execute("SELECT coalesce(max(seq),0) FROM lx_version").fetchone()[0]
        else:
            query = "SELECT rowid,body FROM experiments WHERE rowid>? ORDER BY rowid LIMIT 1001"
            latest = db.execute("SELECT coalesce(max(rowid),0) FROM experiments").fetchone()[0]
        if not 0 <= args.after <= latest:
            raise ValueError("Invalid cursor or restored source")
        rows, cursor = [], args.after
        for seq, body in db.execute(query, (cursor,)):
            if len(rows) == 1000:
                break
            rows.append(detail_row(normalize_record(json.loads(body)), project))
            cursor = seq
        return dict(project_id=project, cursor=cursor, more=cursor < latest, nodes=rows)
    if command == "summary":
        # Only export bounded metadata. Keep reports, file paths and logs remote.
        rows = []
        for key, node in records():
            rows.append(summary_row(node, identity(key)))
        return dict(project_id=project, nodes=rows)
    if command == "source":
        node = lookup(args.id)
        return dict(uuid=identity(args.id), project_id=project, id=args.id,
                    commit=node["commit"], config=node["config"])
    if command == "tree":
        edges = [dict(type="weights", source_id=n["weights"], target_id=n["id"])
                 for n in nodes.values() if n.get("weights")]
        return dict(project_id=project, nodes=list(nodes.values()), relations=edges)
    if command in ("create", "fork"):
        if args.name is not None and not args.name.strip():
            raise ValueError("Expected non-empty experiment name")
        origin = None
        parent = None
        if command == "fork":
            if args.base == "@remote":
                source = json.load(sys.stdin)
                if (source["project_id"] == project or not re.fullmatch(r"E[1-9][0-9]*", source["id"])
                        or uuid5(UUID(source["project_id"]), source["id"]).hex != source["uuid"]):
                    raise ValueError("Invalid or local source")
                commit = source["commit"]
                if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit):
                    raise ValueError("Invalid commit")
                try:
                    git("cat-file", "-e", commit + "^{commit}")
                except ValueError as exc:
                    raise ValueError(f"Missing source commit {commit} on destination") from exc
                origin = {k: source[k] for k in ("uuid","project_id","id","commit")}
                parent = dict(id=None, config=validate(source["config"]), commit=commit)
            else:
                parent = lookup(args.base)
        if parent:
            if not args.set and not args.changes and not args.name:
                raise ValueError("Supply --change or --name for a logical fork")
            configs = [] if args.set else [parent["config"]]
            for change in args.set:
                key, sep, raw = change.partition("=")
                if not sep or not key or key != args.set[0].partition("=")[0]:
                    raise ValueError("Use one key per sweep, e.g. --set lr=0.001")
                configs.append(validate({**parent["config"], key: json.loads(raw)}))
            if len(set(map(encode, configs))) != len(configs):
                raise ValueError("Duplicate sweep values")
            if args.weights:
                lookup(args.weights)
        else:
            configs = [validate(json.loads(args.config.read_text(encoding="utf8")))] if args.config else [{}]
        registration = lookup(args.parent) if command == "create" and args.parent is not None else parent
        params_for_request = vars(args) | {"config": None, "json": None}
        # Keep pre-0.2 idempotency keys valid when no new fields are supplied.
        for field in (*FIELDS, "parent"):
            if params_for_request.get(field) is None:
                params_for_request.pop(field, None)
        request = [params_for_request, configs]
        if origin:
            request.append(origin)
        params = encode(request)
        if args.request_id:
            old = db.execute("SELECT params,result FROM requests WHERE id=?",
                             (args.request_id,)).fetchone()
            if old:
                previous = json.loads(old[0])
                if "swanlab_url" in previous[0]:
                    previous[0]["tracking_url"] = previous[0].pop("swanlab_url")
                if encode(previous) != params:
                    raise ValueError("Request ID conflict")
                return json.loads(old[1])
        if not parent and args.config and git("status", "--porcelain", "--untracked-files=no"):
            raise ValueError("Commit tracked changes before freezing the baseline")
        commit = parent["commit"] if parent else git("rev-parse", "HEAD")
        batch = []
        count = db.execute("SELECT COUNT(*) FROM experiments").fetchone()[0]
        for i, config in enumerate(configs):
            key = f"E{count + i + 1}"
            node = dict(id=key, name=args.name or (args.set[i] if args.set else args.changes[0]), config=config,
                        parent_id=registration["id"] if registration else None, commit=commit,
                        weights=getattr(args, "weights", None), runs=[], events=[],
                        reports=[], artifacts=[], conclusion=None)
            node.update(status="planned", verdict=None, archived=False,
                        host=socket.gethostname(), workspace=git("rev-parse","--show-toplevel"),
                        branch=git("branch","--show-current"), tags=[], changes=[])
            node.update(metadata(args))
            if getattr(args, "set", None):
                node["changes"] = [*node["changes"], args.set[i]]
            if origin:
                node["origin"] = origin
            if getattr(args, "worktree", False):
                destination = Path(args.worktree).resolve() / key
                if destination.exists() or destination.is_symlink():
                    raise ValueError(f"Destination exists: {destination}")
                node["worktree"] = str(destination)
            batch.append(node)
        if getattr(args, "dry_run", False):
            return {"preview": batch}
        for node in batch:
            if "worktree" in node:
                git("worktree", "add", "--detach", node["worktree"], commit)
            event(node, "created")
            save(node)
        result = {"created": batch}
        if args.request_id:
            db.execute("INSERT INTO requests VALUES (?,?,?)", (args.request_id, params, encode(result)))
        return result

    node = lookup(args.id)
    if command == "show":
        return node
    if command in ("diff", "compare"):
        other = lookup(args.other)
        a, b = node["config"], other["config"]
        delta = {k: [a.get(k), b.get(k)] for k in a.keys() | b.keys()
                 if k not in a or k not in b or encode(a[k]) != encode(b[k])}
        result = dict(changes=delta)
        if command == "compare":
            result["latest"] = [n["runs"][-1] if n["runs"] else None for n in (node, other)]
        return result
    if command == "run":
        result = simulate(node, folder, args.fail)
    else:
        result = node
        if command == "update":
            patch = metadata(args)
            if args.capture_git:
                patch.update(commit=git("rev-parse", "HEAD"), branch=git("branch","--show-current"),
                             workspace=git("rev-parse","--show-toplevel"), host=socket.gethostname())
            if not patch:
                raise ValueError("No fields supplied")
            node.update(patch)
        elif command == "archive":
            node["archived"] = not args.restore
        elif command == "attach":
            node["artifacts"].append(args.text)
        elif command == "conclude":
            node["conclusion"] = args.text
            if args.verdict:
                node["verdict"] = args.verdict
        elif command == "report":
            if args.file:
                body = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf8")
            else:
                body = render_report(node)
            if not body.strip():
                raise ValueError("Empty report")
            node["reports"].append(body)
            result = dict(version=len(node["reports"]), markdown=body)
        extra = {}
        if command == "update":
            extra["fields"] = patch
        if command == "archive":
            extra["archived"] = node["archived"]
        if command == "conclude":
            extra["verdict"] = node.get("verdict")
        event(node, command, text=getattr(args, "text", None), **extra)
    save(node)
    return result


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main():
    parser = Parser()
    commands = parser.add_subparsers(dest="command", required=True)
    for name in (
        "init sync create fork update archive context search detail tree summary source show "
        "diff compare run log attach conclude report import-history register"
    ).split():
        cmd = commands.add_parser(name)
        cmd.add_argument("--json", action="store_true", help="JSON is the default")
        if name == "sync":
            cmd.add_argument("--after", type=int, default=0)
            continue
        if name == "register":
            position = cmd.add_mutually_exclusive_group(required=True)
            position.add_argument("--parent")
            position.add_argument("--root", action="store_true")
        if name == "import-history":
            cmd.add_argument("--file", type=Path)
            cmd.add_argument("--dry-run", action="store_true")
        if name in ("create", "fork", "update"):
            for field in FIELDS:
                if field in ("tags", "changes"):
                    cmd.add_argument("--"+field[:-1], dest=field, action="append")
                elif field == "tracking_url":
                    cmd.add_argument("--tracking-url", "--swanlab-url", dest=field)
                elif field == "status":
                    cmd.add_argument("--status", choices=STATUSES)
                else:
                    cmd.add_argument("--"+field.replace("_","-"))
        if name in ("create", "fork"):
            cmd.add_argument("--name", required=name == "create")
            cmd.add_argument("--request-id")
        if name == "create":
            cmd.add_argument("--config", type=Path)
            cmd.add_argument("--parent")
        elif name == "fork":
            cmd.add_argument("base")
            cmd.add_argument("--set", action="append", default=[])
            cmd.add_argument("--weights")
            cmd.add_argument("--dry-run", action="store_true")
            cmd.add_argument("--worktree", metavar="PARENT_DIRECTORY")
        elif name == "search":
            cmd.add_argument("query")
            cmd.add_argument("--all", action="store_true")
        elif name not in ("init", "tree", "summary", "import-history"):
            cmd.add_argument("id")
            if name in ("diff", "compare"):
                cmd.add_argument("other")
            if name in ("log", "attach", "conclude"):
                cmd.add_argument("text")
            if name == "update":
                cmd.add_argument("--name")
                cmd.add_argument("--capture-git", action="store_true")
            if name == "report":
                cmd.add_argument("--file")
            if name == "archive":
                cmd.add_argument("--restore", action="store_true")
            if name == "conclude":
                cmd.add_argument("--verdict", choices=VERDICTS)
            if name == "run":
                cmd.add_argument("--fail", action="store_true")
    data = error = None
    try:
        args = parser.parse_args()
        folder = Path(git("rev-parse", "--git-common-dir")).resolve() / "lazyexper"
        path = folder / "ledger.sqlite"
        if args.command == "init":
            folder.mkdir(exist_ok=True)
        elif not path.exists():
            if args.command in ("sync", "summary"):
                print(encode(dict(schema_version=1, ok=True, error=None,
                                  data=dict(initialized=False, project_id=None, nodes=[]))))
                return 0
            raise ValueError("Run init first")
        with sqlite3.connect(path, timeout=10) as db:
            data = execute(args, db, folder)
        if args.command == "run" and data["exit_code"]:
            error = dict(code="SIMULATED_FAILURE", message=data["error"])
    except (ValueError, OSError, sqlite3.Error, OverflowError, KeyError, TypeError, AttributeError) as exc:
        error = dict(code="COMMAND_ERROR", message=str(exc))
    print(encode(dict(schema_version=1, ok=error is None, data=data, error=error)))
    return int(error is not None)


if __name__ == "__main__":
    sys.exit(main())
