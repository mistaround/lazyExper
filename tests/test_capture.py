import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from server.app import create_app
from server.capture import Inbox
from server.store import Store


class Capture(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "memory.sqlite"
        self.store = Store(self.path)
        self.batch = {
            "project": "PDM",
            "events": [
                {
                    "session": "s1",
                    "seq": 3,
                    "turn": 1,
                    "time": 1720000000000,
                    "role": "user",
                    "text": "主观评价",
                }
            ],
        }
        self.headers = {"X-LazyExper": "1"}

    def client(self):
        return TestClient(create_app(self.store, None), base_url="http://localhost")

    def test_replay_and_scope(self):
        with self.client() as c:
            self.assertEqual(c.post("/api/capture", json=self.batch).status_code, 403)
            self.assertEqual(
                c.post("/api/capture", headers=self.headers, json=self.batch).json(),
                {"accepted": 1, "created": 1},
            )
        with self.client() as c:
            self.assertEqual(
                c.post("/api/capture", headers=self.headers, json=self.batch).json(),
                {"accepted": 1, "created": 0},
            )
            other = {**self.batch, "project": "Other"}
            self.assertEqual(
                c.post("/api/capture", headers=self.headers, json=other).json()[
                    "created"
                ],
                1,
            )
            rows = c.get("/api/inbox?project=PDM&session=s1").json()["events"]
            self.assertEqual([r["text"] for r in rows], ["主观评价"])
            self.assertEqual(c.get("/api/inbox?session=s2").json()["events"], [])
            self.assertEqual(c.get("/api/projects").json()["projects"], [])
            self.assertEqual(self.store.stats()["memories"], 0)
            bad = {**self.batch["events"][0], "role": "system"}
            self.assertEqual(
                c.post(
                    "/api/capture",
                    headers=self.headers,
                    json={"project": "PDM", "events": [bad]},
                ).status_code,
                422,
            )

    def test_quota_age_and_pagination(self):
        with self.client() as c:
            for start in (0, 30):
                events = [
                    {**self.batch["events"][0], "seq": i}
                    for i in range(start, start + 30)
                ]
                self.assertEqual(
                    c.post(
                        "/api/capture",
                        headers=self.headers,
                        json={"project": "PDM", "events": events},
                    ).json()["created"],
                    30,
                )
            first = c.get("/api/inbox").json()
            second = c.get("/api/inbox", params={"before": first["before"]}).json()
            self.assertEqual(
                [e["seq"] for e in first["events"] + second["events"]],
                list(reversed(range(60))),
            )
            with patch("server.capture.CAP", 2000):
                c.post("/api/capture", headers=self.headers, json=self.batch)
            self.assertGreater(c.get("/api/inbox").json()["evicted"], 0)
            with patch("server.capture.TTL", -1):
                Inbox(self.path.with_suffix(".inbox.sqlite")).prune()
            self.assertEqual(c.get("/api/inbox").json()["bytes"], 0)
