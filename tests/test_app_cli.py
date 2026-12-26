import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from server.app import create_app
from server.store import Store


class Application(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.store = Store(self.folder / "memory.sqlite")
        self.headers = {"X-LazyExper": "1"}

    def test_no_host_or_repo(self):
        env = {
            **os.environ,
            "HOME": str(self.folder),
            "PATH": "",
            "LAZYEXPER_FLEET": "missing",
        }
        script = Path(__file__).resolve().parents[1] / "app_cli.py"
        for command, code in [("stats", 0), ("connect", 1), ("remote", 1), ("run", 1)]:
            p = subprocess.run(
                [sys.executable, "-I", script, command],
                cwd=self.folder,
                env=env,
                capture_output=True,
                check=False,
            )
            self.assertEqual(p.returncode, code)
        self.assertFalse((self.folder / ".git").exists())

    def test_local_records(self):
        with TestClient(
            create_app(self.store, None), base_url="http://localhost"
        ) as client:

            def post(action, project="PDM", **fields):
                return client.post(
                    "/api/record",
                    json=dict(action=action, project=project, **fields),
                    headers=self.headers,
                )

            self.assertEqual(client.post("/api/record", json={}).status_code, 403)
            self.assertEqual(post("create", parent="E1", name="bad").status_code, 404)
            self.assertFalse(client.get("/api/projects").json()["projects"])
            self.assertEqual(
                post("create", name="Base", request_id="start").json()["id"], "E1"
            )
            self.assertTrue(
                post("create", name="Base", request_id="start").json()["duplicate"]
            )
            self.assertEqual(
                post("create", name="Conflict", request_id="start").status_code, 409
            )
            self.assertEqual(
                post("create", name="Child", parent="E1").json()["id"], "E2"
            )
            path = self.folder / "never"
            self.assertTrue(
                post(
                    "update",
                    experiment="E2",
                    training_command=f"touch {path}",
                    status="completed",
                    conclusion="有效",
                ).is_success
            )
            self.assertFalse(path.exists())
            self.assertEqual(
                post("update", experiment="E2", tracking_url="file:///tmp").status_code,
                400,
            )
            self.assertTrue(post("report", experiment="E2", text="高光改善").is_success)
            self.assertEqual(post("create", "Other", name="Other").json()["id"], "E1")
            self.assertEqual(
                post("log", "Other", experiment="E2", text="unknown").status_code, 404
            )
            r = client.post(
                "/api/remember",
                json={
                    "project": "PDM",
                    "experiment": "E2",
                    "request_id": "obs",
                    "text": "应复测",
                },
                headers=self.headers,
            )
            self.assertEqual(r.json()["created"], 1)
        with TestClient(
            create_app(self.store, None), base_url="http://localhost"
        ) as client:
            body = client.get("/api/show?project=PDM&experiment=E2").json()
            self.assertEqual(body["context"]["latest_report"], "高光改善")
            self.assertEqual(len(body["context"]["path"]), 2)
            self.assertEqual(body["experiment"]["memories"][0]["text"], "应复测")
            self.assertEqual(
                client.get("/api/projects").json()["projects"], ["PDM", "Other"]
            )
            self.assertEqual(
                client.get("/lazyexper/tree.json?fleet=1").json()["data"]["nodes"][0][
                    "name"
                ],
                "Other",
            )
