"""PYTHONPATH=. python tests/bench_server.py. Local synthetic HTTP benchmark."""

import json
import socket
import subprocess
import sys
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter, sleep
from urllib.request import urlopen
from uuid import uuid4

from lazyexper import detail_row
from server.store import Store
from server.sync import source_ids


def bench(n, path):
    config = {
        "project": "Benchmark",
        "hosts": {"bench": {"repo": "/unused", "cli": "/unused"}},
        "ssh_config": str(path / "no-ssh"),
    }
    # Unreachable synthetic host; real network is never used.
    (path / "no-ssh").write_text("Host bench\n  ProxyCommand false\n")
    (path / "fleet.json").write_text(json.dumps(config))
    source = source_ids(config)["bench"]
    store = Store(path / "db")
    project = uuid4().hex

    def rows():
        for i in range(1, n + 1):
            yield detail_row(
                {
                    "id": f"E{i}",
                    "name": f"实验 {i}",
                    "parent_id": f"E{i // 2}" if i > 1 else None,
                    "events": [{"time": "2026-01-01", "kind": "created"}],
                    "commit": "a" * 40,
                    "reports": [f"高光修复测试样本{i}。"],
                    "changes": ["学习率减半"],
                },
                project,
            )

    store.apply(source, (None, 0), project, n, rows())
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = str(s.getsockname()[1])
    p = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "server",
            "--db",
            str(path / "db"),
            "serve",
            "--port",
            port,
            "--config",
            str(path / "fleet.json"),
        ],
        stderr=subprocess.DEVNULL,
    )

    def get(route):
        start = perf_counter()
        with urlopen("http://127.0.0.1:" + port + route, timeout=5) as response:
            data = response.read()
        return (perf_counter() - start) * 1000, data

    try:
        for _ in range(100):
            try:
                get("/api/storage")
                break
            except OSError:
                sleep(0.05)
        sleep(0.3)
        tree = "/lazyexper/tree.json"
        cold, data = get(tree)
        assert len(json.loads(data)["data"]["nodes"]) == n
        print(n, "tree bytes", len(data), "first ms", round(cold, 1))
        for route in [
            tree,
            tree + "?experiment=bench/E1",
            "/api/search?q=%E9%AB%98%E5%85%89%E4%BF%AE%E5%A4%8D",
        ]:
            results = sorted(get(route)[0] for _ in range(20))
            print(
                route[:22],
                "median/p95 ms",
                round(median(results), 2),
                round(results[18], 2),
            )
    finally:
        p.terminate()
        p.wait(15)


if __name__ == "__main__":
    for count in (1000, 10000):
        with TemporaryDirectory() as tmp:
            bench(count, Path(tmp))
