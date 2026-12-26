"""WSL/Linux controller. Only local settings choose SSH hosts and executable paths."""
import argparse
import concurrent.futures
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time
import zlib
from uuid import UUID, uuid5


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def remote(settings, host, args, payload=None):
    spec = settings["hosts"][host]
    root, cli = spec["repo"], spec["cli"]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", host):
        raise ValueError("Expected an SSH alias")
    if not all(Path(p).is_absolute() for p in (root, cli)):
        raise ValueError("Use absolute remote paths")
    opts = ["ssh", "-T", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes",
            "-oConnectTimeout=5", "-oClearAllForwardings=yes", "-oForwardAgent=no"]
    if settings.get("ssh_config"):
        opts.extend(["-F", settings["ssh_config"]])
    script = "cd " + shlex.quote(root) + " && " + shlex.join(["python3", cli, *args])
    p = subprocess.run([*opts, host, script], text=True, capture_output=True,
                       input=encode(payload) if payload else "", timeout=15)
    if p.returncode == 255:
        raise ConnectionError("SSH connection or authentication failed")
    if not p.stdout:
        raise ValueError("Check remote repository, Python and CLI path")
    reply = json.loads(p.stdout)
    if reply.get("schema_version") != 1 or not reply.get("ok") or p.returncode:
        raise ValueError((reply.get("error") or {}).get("message", "Remote command failed"))
    return reply["data"]


class Cache:
    """One compressed summary per endpoint, globally limited under a directory lock."""
    def __init__(self, settings, directory=None):
        self.directory = directory or Path.home() / ".cache/lazyexper/summaries"
        self.limit = min(100_000_000, max(0, int(settings.get("cache_bytes", 100_000_000))))
        self.ttl = max(0, int(settings.get("ttl_seconds", 604800)))

    def access(self, key="", value=None, clear=False):
        self.directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        fd = os.open(self.directory, os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            now = time.time()
            files = []
            for path in self.directory.glob("*.json.gz"):
                if not re.fullmatch(r"[a-f0-9]{64}\.json\.gz", path.name) or path.is_symlink():
                    continue
                if clear or now - path.stat().st_mtime >= self.ttl:
                    path.unlink()
                else:
                    files.append(path)
            target = self.directory / (key + ".json.gz")
            if value is not None and target in files:
                files.remove(target)
                target.unlink()
            blob = gzip.compress(encode(value).encode(), compresslevel=3) if value is not None else b""
            if len(blob) > self.limit or not self.ttl:
                blob = b""
            total = sum(f.stat().st_size for f in files)
            for path in sorted(files, key=lambda f: f.stat().st_atime):
                if total + len(blob) <= self.limit:
                    break
                total -= path.stat().st_size
                path.unlink()
            if blob:
                with target.open("xb") as out:
                    try:
                        out.write(blob)
                        out.flush()
                    except OSError:
                        target.unlink(missing_ok=True)
                        raise
            if not key:
                return dict(bytes=total, limit=self.limit)
            if value is None and target.is_file() and not target.is_symlink():
                try:
                    data = json.loads(gzip.decompress(target.read_bytes()))
                    os.utime(target, (now, target.stat().st_mtime))
                    return data
                except (ValueError, OSError, EOFError, zlib.error):
                    target.unlink()
        finally:
            os.close(fd)


def collect(settings, cache):
    def fetch(host):
        key = hashlib.sha256(encode([settings["project"], host, settings["hosts"][host],
                                     settings.get("ssh_config")]).encode()).hexdigest()
        try:
            data = remote(settings, host, ["summary"])
            if data.get("initialized") is False:
                return "uninitialized", None
            data["fetched"] = int(time.time())
            try:
                cache.access(key, data)
            except OSError:
                return "uncached", data
            return "online", data
        except (ConnectionError, subprocess.TimeoutExpired):
            try:
                data = cache.access(key)
            except OSError:
                data = None
            return ("cached" if data else "offline"), data
        except (KeyError, TypeError, ValueError):
            return "error", None

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        return assemble(settings["project"], zip(settings["hosts"], pool.map(fetch, settings["hosts"])))


def assemble(project, results):
    status, ids, nodes, relations = {}, {}, [], []
    for host, (state, data) in results:
        status[host] = dict(state=state, fetched=data and data["fetched"])
        if not data:
            continue
        for row in data["nodes"]:
            uid = row["uuid"]
            if uid != uuid5(UUID(data["project_id"]), row["id"]).hex or uid in ids:
                raise ValueError("Invalid or duplicated experiment UUID")
            prefix = host + "/"
            ids[uid] = prefix + row["id"]
            node = dict(row, id=ids[uid], host=host,
                        parent_id=prefix + row["parent_id"] if row["parent_id"] else None)
            nodes.append(node)
            if row.get("weights"):
                relations.append(dict(type="weights", source_id=prefix + row["weights"],
                                      target_id=node["id"]))
    for node in nodes:
        if node.get("origin"):
            node["parent_id"] = ids.get(node["origin"]["uuid"])
            node["missing_parent"] = node["parent_id"] is None
    return dict(project_id=project, hosts=status, nodes=nodes, relations=relations)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=os.getenv("LAZYEXPER_FLEET"))
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("tree", "stats", "clear"):
        sub.add_parser(name)
    for name in ("detail", "show", "context"):
        sub.add_parser(name).add_argument("source")
    fork = sub.add_parser("fork")
    fork.add_argument("source")
    fork.add_argument("--to", required=True)
    fork.add_argument("--set", action="append", default=[])
    fork.add_argument("--name")
    fork.add_argument("--change", action="append", default=[])
    fork.add_argument("--request-id", required=True)
    fork.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    data = error = None
    try:
        if not args.config:
            raise ValueError("Specify --config or LAZYEXPER_FLEET")
        settings = json.loads(Path(args.config).read_text())
        cache = Cache(settings)
        if args.command == "tree":
            data = collect(settings, cache)
        elif args.command in ("stats", "clear"):
            data = cache.access(clear=args.command == "clear")
        else:
            host, key = args.source.split("/")
            if not re.fullmatch("E[1-9][0-9]*", key):
                raise ValueError("Use host/E1")
            if args.command in ("detail", "show", "context"):
                data = remote(settings, host, [args.command, key])
            else:
                origin = remote(settings, host, ["source", key])
                command = ["fork", "@remote", "--request-id", args.request_id]
                if args.name:
                    command.extend(["--name", args.name])
                for change in args.change:
                    command.extend(["--change", change])
                for change in args.set:
                    command.extend(["--set", change])
                if not args.apply:
                    command.append("--dry-run")
                data = remote(settings, args.to, command, origin)
    except (ValueError, KeyError, TypeError, OSError, subprocess.TimeoutExpired) as exc:
        error = dict(code="FLEET_ERROR", message=str(exc))
    print(encode(dict(schema_version=1, ok=error is None, data=data, error=error)))
    return int(error is not None)


if __name__ == "__main__":
    sys.exit(main())
