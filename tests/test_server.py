import json
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.simulate import call, scenario
from server.store import Store, copy_database
from server.sync import pull, source_ids


class ServerTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.repo = self.path / "local"
        self.repo.mkdir()
        scenario(self.repo)
        self.store = Store(self.path / "local.db")
        self.config = {
            "project": "demo",
            "local_repo": str(self.repo),
            "hosts": {"local": {}},
        }
        self.sources = source_ids(self.config)
        self.source = self.sources["local"]

    def sync(self):
        return pull(self.store, self.source, self.config, "local")

    def test_incremental_and_backup(self):
        self.assertEqual(self.sync(), ("online", True))
        self.assertEqual(self.sync(), ("online", False))
        project, seq = self.store.position(self.source)
        call(self.repo, "log", "E2", "高光样本复检")
        call(self.repo, "update", "E2", "--job-id", "run-222")
        delta = call(self.repo, "sync", "--after", str(seq))
        self.assertEqual([r["id"] for r in delta["nodes"]], ["E2"])
        self.assertNotIn("config", delta["nodes"][0])
        self.assertNotIn("runs", delta["nodes"][0])
        self.sync()
        self.assertEqual(self.store.stats()["records"], 4)
        copy_database(self.store.path, self.path / "snapshot")
        copy_database(self.path / "snapshot", self.path / "restored")
        with self.assertRaises(FileExistsError):
            copy_database(self.path / "snapshot", self.store.path)
        restored = Store(self.path / "restored")
        self.assertEqual(restored.search(self.sources, "高光样本")[0]["id"], "local/E2")
        self.assertEqual(restored.detail(self.source, "E2")["job_id"], "run-222")
        self.assertTrue(restored.detail(self.source, "E4")["reports"])
        tree = restored.tree("demo", self.sources, {self.source: "offline"})
        self.assertEqual(tree["hosts"]["local"]["state"], "saved")
        self.assertNotIn("高光样本", json.dumps(tree, ensure_ascii=False))
        self.assertEqual(tree["nodes"][-1]["parent_id"], "local/E2")
        self.assertEqual(tree["relations"][0]["source_id"], "local/E3")
        self.assertEqual(restored.position(self.source)[0], project)

    def test_failure_keeps_last_complete_snapshot(self):
        self.sync()
        prior = self.store.position(self.source)
        key = self.source
        good = self.store.detail(key, "E1")
        old = good["name"]
        good["name"] = "uncommitted"
        with self.assertRaises(ValueError):
            self.store.apply(
                key, prior, prior[0], prior[1] + 2, [good, dict(good, uuid="wrong")]
            )
        self.assertEqual(self.store.position(key), prior)
        self.assertEqual(self.store.detail(key, "E1")["name"], old)

        def wrong(*args):
            return {"project_id": "changed", "cursor": 100, "more": False, "nodes": []}

        self.assertEqual(
            pull(self.store, key, self.config, "local", wrong), ("mismatch", False)
        )
        self.assertEqual(self.store.position(key), prior)

        def interrupted(settings, host, cursor):
            if cursor == prior[1]:
                return {
                    "project_id": prior[0],
                    "cursor": cursor + 1,
                    "more": True,
                    "nodes": [good],
                }
            raise ConnectionError()

        with self.assertRaises(ConnectionError):
            pull(self.store, key, self.config, "local", interrupted)
        self.assertEqual(self.store.detail(key, "E1")["name"], old)

    def test_upgrade_v02(self):
        # An unindexed pre-v0.3 source is read without changing its schema.
        with sqlite3.connect(self.repo / ".git/lazyexper/ledger.sqlite") as db:
            db.execute("DROP TRIGGER lx_INSERT")
            db.execute("DROP TRIGGER lx_UPDATE")
            db.execute("DROP TABLE lx_version")
        self.sync()
        call(self.repo, "log", "E1", "第一次升级")
        self.assertEqual(self.sync(), ("online", True))
        self.assertEqual(self.store.search(self.sources, "升级")[0]["id"], "local/E1")

    def test_paged_initial_sync_and_cursor_replay(self):
        with sqlite3.connect(self.repo / ".git/lazyexper/ledger.sqlite") as db:
            item = json.loads(
                db.execute("SELECT body FROM experiments WHERE id='E1'").fetchone()[0]
            )
            db.executemany(
                "INSERT INTO experiments VALUES(?,?)",
                ((f"E{i}", json.dumps(item | {"id": f"E{i}"})) for i in range(5, 1006)),
            )
        first = call(self.repo, "sync")
        self.assertTrue(first["more"])
        self.assertEqual(len(first["nodes"]), 1000)
        self.assertEqual(
            len(call(self.repo, "sync", "--after", str(first["cursor"]))["nodes"]), 5
        )
        self.sync()
        self.assertEqual(self.store.stats()["records"], 1005)
        self.assertEqual(self.sync(), ("online", False))
        self.assertEqual(self.store.stats()["records"], 1005)
