import json
import os
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from server.app import create_app
from server.research import BUDGET, Research
from server.store import Store


class ResearchTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / "main.sqlite")
        self.env = {
            "LAZYEXPER_RESEARCH_PROJECTS": '["P"]',
            "LAZYEXPER_RESEARCH_URL": "http://localhost:7070/v1",
            "LAZYEXPER_RESEARCH_MODEL": "research-test",
        }
        self.enterContext(patch.dict(os.environ, self.env))
        self.client = TestClient(
            create_app(self.store, None, archive=True),
            base_url="http://localhost",
            headers={"X-LazyExper": "1"},
        )
        self.agent = Research(self.store, True)

    def send(self, seq=1, project="P", text="放弃 E3，基于 E2 启动 E4", session="s"):
        result = self.client.post(
            "/api/archive",
            json={
                "project": project,
                "events": [
                    {
                        "session": session,
                        "seq": seq,
                        "time": 123,
                        "role": "user",
                        "text": text,
                    }
                ],
            },
        )
        self.assertEqual(result.status_code, 200)

    def due(self):
        with self.store.open() as db:
            db.execute("UPDATE research_queue SET due=0 WHERE due IS NOT NULL")

    def status(self):
        return self.client.get("/api/research?project=P").json()

    def test_opt_in_and_restart(self):
        self.send(project="secret")
        self.send()
        self.send()
        self.assertEqual(self.status()["pending"], 1)
        self.assertIsNone(self.agent.next_batch())
        self.due()
        with patch.dict(os.environ, {"LAZYEXPER_RESEARCH_MODEL": "other"}):
            self.assertIsNone(Research(self.store, True).next_batch())
        agent = Research(self.store, True)
        draft = {
            "kind": "experiment",
            "summary": "启动 E4",
            "derived_from": "E2",
            "motivated_by": "E3",
            "experiment": "E4",
            "evidence": [{"id": 2, "quote": "放弃 E3，基于 E2 启动 E4"}],
        }
        with patch.object(
            agent.model, "ask", return_value={"drafts": [draft, draft]}
        ) as ask:
            agent.step()
            agent.step()
            ask.assert_called_once()
            self.assertEqual([m["id"] for m in ask.call_args.args[1]["messages"]], [2])
        data = self.status()
        self.assertEqual(len(data["drafts"]), 1)
        self.assertEqual(data["drafts"][0]["derived_from"], "E2")
        self.assertEqual(data["drafts"][0]["motivated_by"], "E3")
        self.assertEqual(data["pending"], 0)
        self.assertEqual(self.client.get("/api/projects").json()["projects"], [])
        self.assertFalse(
            self.client.get("/api/research?project=P&session=other").json()["drafts"]
        )

    def test_reject_false_evidence_and_recover(self):
        self.send()
        self.send(session="other")
        self.due()
        bad = {
            "kind": "result",
            "summary": "指标",
            "evidence": [{"id": 1, "quote": "PSNR 35"}],
        }
        with patch.object(self.agent.model, "ask", return_value={"drafts": [bad]}):
            self.agent.step()
        self.assertEqual(self.status()["retrying"], 1)
        self.assertFalse(self.status()["drafts"])
        with patch.object(self.agent.model, "ask", return_value={"drafts": []}) as ask:
            self.agent.step()
            self.assertEqual(ask.call_args.args[1]["messages"][0]["id"], 2)
            self.due()
            self.agent.step()
        self.assertEqual(self.status()["pending"], 0)

    def test_pause_and_retry(self):
        self.send()
        with patch.object(
            self.agent.model, "ask", return_value={"drafts": [{}]}
        ) as ask:
            for _ in range(4):
                self.due()
                self.agent.step()
            self.assertEqual(ask.call_count, 3)
        self.assertEqual(self.status()["paused"], 1)
        self.assertEqual(
            self.client.post("/api/research/retry?project=P", json={}).json(),
            {"resumed": 1},
        )
        with patch.object(self.agent.model, "ask", return_value={"drafts": []}):
            self.agent.step()
        self.assertEqual(self.status()["pending"], 0)

    def test_chunk_and_context(self):
        self.send(text="token=hidden " + "长" * BUDGET + "结束")
        self.due()
        with patch.object(self.agent.model, "ask", return_value={"drafts": []}) as ask:
            self.agent.step()
            self.assertEqual(self.status()["pending"], 1)
            self.agent.step()
            text = "".join(c.args[1]["messages"][0]["text"] for c in ask.call_args_list)
            self.assertEqual(text, "[redacted] " + "长" * BUDGET + "结束")
            self.send(seq=2, text="继续")
            self.due()
            self.agent.step()
            self.assertEqual(ask.call_args.args[1]["context"][0]["id"], 1)

    def test_disabled_history_and_automatic_http_worker(self):
        calls = []

        class Fake(BaseHTTPRequestHandler):
            def do_POST(self):
                calls.append(
                    json.loads(self.rfile.read(int(self.headers["content-length"])))
                )
                self.send_response(200)
                self.end_headers()
                self.wfile.write(
                    b'{"choices":[{"message":{"content":"{\\"drafts\\":[]}"}}]}'
                )

        server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        with patch.dict(os.environ, {"LAZYEXPER_RESEARCH_PROJECTS": ""}):
            self.client = TestClient(
                create_app(self.store, None, archive=True),
                base_url="http://localhost",
                headers={"X-LazyExper": "1"},
            )
            self.send(text="private history")
            self.assertFalse(self.status()["enabled"])
        prompt = self.store.path.parent / "custom.md"
        prompt.write_text("custom prompt")
        with patch.dict(
            os.environ,
            {
                "LAZYEXPER_RESEARCH_URL": f"http://127.0.0.1:{server.server_port}/v1",
                "LAZYEXPER_RESEARCH_PROMPT": str(prompt),
            },
        ):
            self.client = TestClient(
                create_app(self.store, None, archive=True),
                base_url="http://localhost",
                headers={"X-LazyExper": "1"},
            )
            self.send(seq=2, text="new")
            self.due()
            with self.client:
                for _ in range(50):
                    if not self.status()["pending"]:
                        break
                    time.sleep(0.05)
                self.assertEqual(self.status()["pending"], 0)
        self.assertEqual(len(calls), 1)
        self.assertIn("custom prompt", calls[0]["messages"][0]["content"])
        self.assertNotIn("private history", str(calls))
