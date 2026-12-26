import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from server.app import create_app
from server.store import Store, copy_database


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = Store(self.root / "main.sqlite")
        self.event = {
            "session": "s",
            "seq": 1,
            "turn": 2,
            "time": 3,
            "role": "user",
            "text": "实验🧪\n" * 20000 + "结尾",
        }

    def client(self, enabled=True):
        app = create_app(self.store, None, archive=enabled, archive_max_mib=1)
        return TestClient(
            app, base_url="http://localhost", headers={"X-LazyExper": "1"}
        )

    def send(self, client, **overrides):
        return client.post(
            "/api/archive", json={"project": "P", "events": [self.event | overrides]}
        )

    def test_archive_backup(self):
        with self.client(False) as client:
            self.assertEqual(self.send(client).status_code, 403)
        with self.client() as client:
            self.assertEqual(self.send(client).json(), {"accepted": 1, "created": 1})
            self.assertEqual(self.send(client).json(), {"accepted": 1, "created": 0})
            self.assertEqual(self.send(client, text="changed").status_code, 409)
            self.assertEqual(self.send(client, truncated=True).status_code, 422)
            data = client.get("/api/archive?project=P&session=s").json()
            self.assertEqual(len(data["events"][0]["text"]), 240)
            self.assertLess(data["bytes"], 10000)
            self.assertFalse(client.get("/api/inbox").json()["events"])
            copy_database(self.store.path, self.root / "backup.sqlite")
        copy_database(self.root / "backup.sqlite", self.root / "restored.sqlite")
        self.store = Store(self.root / "restored.sqlite")
        with self.client(False) as client:
            self.assertEqual(
                client.get("/api/archive/1").json()["text"], self.event["text"]
            )
            self.assertEqual(client.get("/api/archive/2").status_code, 404)

    def test_quota_and_paging(self):
        with self.client() as client:
            for i in range(51):
                self.assertEqual(self.send(client, seq=i, text="abc").status_code, 200)
            data = client.get("/api/archive").json()
            self.assertEqual(len(data["events"]), 50)
            page = client.get("/api/archive", params={"before": data["before"]}).json()
            self.assertEqual([r["seq"] for r in page["events"]], [0])
            with self.store.open() as db:
                db.execute("UPDATE archive_usage SET bytes=1048576")
            self.assertEqual(self.send(client, seq=52).status_code, 507)
            self.assertEqual(self.send(client, seq=0, text="abc").json()["created"], 0)
