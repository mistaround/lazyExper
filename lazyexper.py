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


def execute(args, db, folder):
    command = args.command
    readonly = command in ("summary", "tree", "source", "show", "diff", "compare")
    db.execute("BEGIN" if readonly else "BEGIN IMMEDIATE")
    if command == "init":
        db.execute("CREATE TABLE IF NOT EXISTS project(id TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS experiments(id TEXT PRIMARY KEY, body TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS requests(id TEXT PRIMARY KEY, params TEXT, result TEXT)")
        if not db.execute("SELECT id FROM project").fetchone():
            db.execute("INSERT INTO project VALUES (?)", (uuid4().hex,))
    project = db.execute("SELECT id FROM project").fetchone()[0]
    if command == "init":
        return {"project_id": project}
    def records():
        for key, body in db.execute("SELECT id,body FROM experiments ORDER BY rowid"):
            yield key, json.loads(body)

    # Stream fleet reads so historical reports do not accumulate in memory.
    nodes = None if command in ("summary", "show", "source") else dict(records())

    def lookup(key):
        if nodes is None:
            row = db.execute("SELECT body FROM experiments WHERE id=?", (key,)).fetchone()
            if row:
                return json.loads(row[0])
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

    if command == "summary":
        # Only export bounded metadata. Keep reports, file paths and logs remote.
        rows = []
        for key, node in records():
            last = node["runs"][-1:]
            rows.append(dict(id=key, uuid=identity(key), parent_id=node["parent_id"],
                             origin=node.get("origin"), name=node["name"][:128],
                             commit=node["commit"], weights=node.get("weights"),
                             config={k: v for k, v in node["config"].items()
                                     if k in ("lr", "augment")},
                             runs=[{k: r[k] for k in ("status", "accuracy") if k in r}
                                   for r in last]))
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
            configs = []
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
            configs = [validate(json.loads(args.config.read_text(encoding="utf8")))]
        request = [vars(args) | {"config": None, "json": None}, configs]
        if origin:
            request.append(origin)
        params = encode(request)
        if args.request_id:
            old = db.execute("SELECT params,result FROM requests WHERE id=?",
                             (args.request_id,)).fetchone()
            if old:
                if old[0] != params:
                    raise ValueError("Request ID conflict")
                return json.loads(old[1])
        if not parent and git("status", "--porcelain", "--untracked-files=no"):
            raise ValueError("Commit tracked changes before freezing the baseline")
        commit = parent["commit"] if parent else git("rev-parse", "HEAD")
        batch = []
        for i, config in enumerate(configs):
            key = f"E{len(nodes) + i + 1}"
            node = dict(id=key, name=args.name or args.set[i], config=config,
                        parent_id=parent["id"] if parent else None, commit=commit,
                        weights=getattr(args, "weights", None), runs=[], events=[],
                        reports=[], artifacts=[], conclusion=None)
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
        if command == "attach":
            node["artifacts"].append(args.text)
        elif command == "conclude":
            node["conclusion"] = args.text
        elif command == "report":
            lines = [f"# {node['id']} · {node['name']}（模拟）", encode(node["config"])]
            for run in node["runs"]:
                lines.append(f"- {run['id']} · {run['status']} · {run.get('error', run.get('accuracy'))}")
            lines += [node["conclusion"] or "待评价", *node["artifacts"]]
            node["reports"].append("\n\n".join(lines))
            result = dict(version=len(node["reports"]), markdown=node["reports"][-1])
        event(node, command, text=getattr(args, "text", None))
    save(node)
    return result


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main():
    parser = Parser()
    commands = parser.add_subparsers(dest="command", required=True)
    for name in "init create fork tree summary source show diff compare run log attach conclude report".split():
        cmd = commands.add_parser(name)
        cmd.add_argument("--json", action="store_true", help="JSON is the default")
        if name in ("create", "fork"):
            cmd.add_argument("--name", required=name == "create")
            cmd.add_argument("--request-id")
        if name == "create":
            cmd.add_argument("--config", type=Path, required=True)
        elif name == "fork":
            cmd.add_argument("base")
            cmd.add_argument("--set", action="append", required=True)
            cmd.add_argument("--weights")
            cmd.add_argument("--dry-run", action="store_true")
            cmd.add_argument("--worktree", metavar="PARENT_DIRECTORY")
        elif name not in ("init", "tree", "summary"):
            cmd.add_argument("id")
            if name in ("diff", "compare"):
                cmd.add_argument("other")
            if name in ("log", "attach", "conclude"):
                cmd.add_argument("text")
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
