import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from server.app import create_app
from server.memory import Model
from server.store import Store


class SettingsTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.store = Store(Path(temp) / "db.sqlite")
        catalog = {
            "small": {
                "url": "http://localhost:7010/v1",
                "model": "small",
                "key_env": "MOCK_KEY",
            },
            "large": {"url": "https://example.com/v1", "model": "large"},
        }
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "LAZYEXPER_RESEARCH_PROJECTS": '["A"]',
                    "LAZYEXPER_RESEARCH_MODELS": json.dumps(catalog),
                    "MOCK_KEY": "test-secret",
                },
                clear=True,
            )
        )
        self.client = self.connect()
        self.meta = self.client.get("/api/settings").json()
        self.target = next(iter(self.meta["models"]))
        self.config = self.meta["config"] | {
            "target": self.target,
            "projects": ["A"],
            "idle": 30,
        }

    def connect(self):
        return TestClient(
            create_app(self.store, None, archive=True),
            base_url="http://localhost",
            headers={"X-LazyExper": "1"},
        )

    def post(self, config, revision=0):
        return self.client.post(
            "/api/settings", json={"revision": revision, "config": config}
        )

    def archive(self):
        event = {
            "session": "s",
            "seq": 1,
            "time": 123,
            "role": "user",
            "text": "停止 E1",
        }
        self.assertEqual(
            self.client.post(
                "/api/archive", json={"project": "A", "events": [event]}
            ).status_code,
            200,
        )

    def test_history_and_reload(self):
        self.assertNotIn("test-secret", json.dumps(self.meta))
        self.assertEqual(len(self.meta["models"]), 2)
        self.assertEqual(self.post(self.config).json()["active"], ["A"])
        self.assertEqual(self.post(self.config).status_code, 409)
        self.archive()
        self.assertEqual(
            self.client.get("/api/research?project=A").json()["pending"], 1
        )
        changed = self.config | {"projects": []}
        self.assertEqual(self.post(changed, 1).json()["active"], [])
        after = self.connect().get("/api/settings").json()
        self.assertEqual(after["history"][1]["config"]["idle"], 30)
        self.assertEqual(after["config"]["projects"], [])

    def test_limits(self):
        self.assertEqual(self.post(self.config | {"projects": ["B"]}).status_code, 403)
        self.assertEqual(self.post(self.config | {"target": "fake"}).status_code, 400)
        self.assertEqual(self.post(self.config | {"idle": 0}).status_code, 422)
        self.assertEqual(self.post(self.config | {"key": "secret"}).status_code, 422)
        with patch.object(Model, "ask", return_value={"ok": True}) as ask:
            self.assertTrue(
                self.client.post(
                    "/api/settings/probe?target=" + self.target, json={}
                ).json()["ok"]
            )
            self.assertEqual(ask.call_args.args[-1], {})

    def test_trial(self):
        self.archive()
        c = self.config | {
            "profile": "global",
            "prompt": "custom",
            "overrides": {"A": {"profile": "special"}},
        }
        payload = {
            "project": "A",
            "session": "s",
            "ids": [1],
            "config": c,
            "revision": 0,
        }
        answer = {
            "drafts": [
                {
                    "kind": "decision",
                    "summary": "停止实验",
                    "evidence": [{"id": 1, "quote": "停止 E1"}],
                }
            ]
        }
        with patch.object(Model, "ask", return_value=answer) as ask:
            url = "/api/settings/trial"
            self.assertEqual(
                self.client.post(
                    url, json=payload | {"session": "mismatch"}
                ).status_code,
                404,
            )
            self.assertEqual(
                self.client.post(url, json=payload | {"project": "B"}).status_code, 403
            )
            data = self.client.post(url, json=payload).json()
            self.assertEqual(data["drafts"][0]["summary"], "停止实验")
            ask.assert_called_once()
            prompt = ask.call_args.args[0]
            self.assertIn("custom", prompt)
            self.assertIn("special", prompt)
            self.assertNotIn("global", prompt)
        state = self.client.get("/api/research?project=A").json()
        self.assertEqual(state["drafts"], [])
        self.assertEqual(state["pending"], 0)
        self.assertEqual(self.client.get("/api/settings").json()["revision"], 0)
