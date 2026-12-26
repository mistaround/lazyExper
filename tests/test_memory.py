import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from lazyexper import detail_row
from server.memory import Conflict, Memory, Model, ModelError
from server.store import Store, copy_database


class Research(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.store = Store(self.path / "db")
        self.sources = {"gpu": "one"}
        self.projects = {}
        for source in ["one", "two"]:
            project = uuid4().hex
            self.projects[source] = project
            row = detail_row(
                {
                    "id": "E1",
                    "name": "模型",
                    "parent_id": None,
                    "commit": "a" * 40,
                    "artifacts": [],
                    "reports": ["训练温度控制"],
                    "events": [],
                },
                project,
            )
            self.store.apply(source, (None, 0), project, 1, [row])

    def test_isolated_and_persistent(self):
        agent = Memory(self.store)
        args = (self.sources, "gpu/E1", "trial", "高光效果", "evaluation")
        self.assertEqual(agent.remember(*args)["created"], 1)
        self.assertEqual(agent.remember(*args)["created"], 0)
        with self.assertRaises(Conflict):
            agent.remember(self.sources, "gpu/E1", "trial", "其他")
        with self.assertRaises(LookupError):
            agent.remember(self.sources, "gpu/E2", "trial", "其他")
        with self.assertRaises(ModelError):
            agent.remember(
                self.sources, "gpu/E1", "model", "do not persist", use_model=True
            )
        self.assertFalse(agent.recall({"gpu": "two"}, "高光")["evidence"])
        self.assertEqual(
            agent.remember(
                self.sources, "gpu/E1", "duplicate", "高光效果", "evaluation"
            )["created"],
            0,
        )
        self.assertEqual(
            agent.recall(self.sources, "gpu/E1")["evidence"][0]["matches"][0][
                "excerpt"
            ],
            "高光效果",
        )
        node = self.store.detail("one", "E1")
        node.pop("memories")
        node["name"] = "更新记录"
        self.store.apply(
            "one", (self.projects["one"], 1), self.projects["one"], 2, [node]
        )
        copy_database(self.path / "db", self.path / "copy")
        saved = Store(self.path / "copy")
        evidence = Memory(saved).recall(self.sources, "高光")["evidence"]
        self.assertEqual(evidence[0]["matches"][0]["kind"], "evaluation")
        self.assertEqual(evidence[0]["name"], "更新记录")
        self.assertEqual(saved.stats()["memories"], 1)

    def test_model_protocol(self):
        requests = []
        replies = [
            {"notes": [{"kind": "hypothesis", "text": "可能受曝光影响"}]},
            {"terms": ["曝光"]},
            {"answer": "尚待验证", "citations": ["gpu/E1"]},
            {"terms": ["曝光"]},
            {"answer": "没有证据", "citations": ["other/E9"]},
            {"notes": [{"kind": "fact", "text": "invalid"}]},
        ]

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                requests.append(
                    (
                        self.path,
                        self.headers["Authorization"],
                        json.loads(
                            self.rfile.read(int(self.headers["Content-Length"]))
                        ),
                    )
                )
                self.send_response(200)
                self.end_headers()
                body = {
                    "choices": [{"message": {"content": json.dumps(replies.pop(0))}}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 50},
                }
                self.wfile.write(json.dumps(body).encode())

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                model = Model(
                    self.store,
                    f"http://127.0.0.1:{http.server_port}/v1",
                    "test-model",
                    "test-key",
                    [1, 2],
                )
                agent = Memory(self.store, model)
                args = (
                    self.sources,
                    "gpu/E1",
                    "a",
                    "private_context token=do-not-share https://example.org/?secret=not-for-model",
                )
                agent.remember(*args, use_model=True)
                agent.remember(*args, use_model=True)
                self.assertEqual(len(requests), 1)
                self.assertEqual(
                    requests[0][:2], ("/v1/chat/completions", "Bearer test-key")
                )
                self.assertNotIn("do-not-share", str(requests))
                self.assertNotIn("not-for-model", str(requests))
                self.assertNotIn("private_context", str(self.store.detail("one", "E1")))
                result = agent.recall(self.sources, "原因", True)
                self.assertEqual(result["citations"], ["gpu/E1"])
                self.assertEqual(result["answer"], "尚待验证")
                with self.assertRaises(ModelError):
                    agent.recall(self.sources, "原因", True)
                with self.assertRaises(ModelError):
                    agent.remember(
                        self.sources, "gpu/E1", "bad", "data", use_model=True
                    )
                self.assertEqual(self.store.stats()["memories"], 1)
                self.assertEqual(agent.usage()[0]["calls"], 6)
                self.assertAlmostEqual(agent.usage()[0]["cost"], 0.0012)
            finally:
                http.shutdown()
                thread.join()
