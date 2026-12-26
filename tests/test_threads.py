import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from server.app import create_app
from server.research import Research
from server.store import Store
from server.threads import references


class ThreadsTest(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.store = Store(Path(tmp) / "db.sqlite")
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "LAZYEXPER_RESEARCH_PROJECTS": '["PDM","Other"]',
                    "LAZYEXPER_RESEARCH_URL": "http://localhost:3011",
                    "LAZYEXPER_RESEARCH_MODEL": "mock",
                },
                clear=True,
            )
        )
        self.connect()
        self.agent = Research(self.store, True)

    def connect(self):
        self.client = TestClient(
            create_app(self.store, None, archive=True),
            base_url="http://localhost",
            headers={"X-LazyExper": "1"},
        )

        self.enterContext(self.client)

    def create(self, name, job=None, project="PDM"):
        data = {
            "action": "create",
            "name": name,
            "project": project,
            "conclusion": "人工结论",
        }
        if job:
            data["job_id"] = job
        return self.client.post("/api/record", json=data).json()["id"]

    def add(self, session, t, kind, text, exp=None, project="PDM", match=None):
        event = {"session": session, "seq": 1, "time": t, "role": "user", "text": text}
        resp = self.client.post(
            "/api/archive", json={"project": project, "events": [event]}
        )
        self.assertEqual(resp.status_code, 200)
        with self.store.open() as db:
            db.execute("UPDATE research_queue SET due=0 WHERE due IS NOT NULL")
            key = db.execute(
                "SELECT id FROM archive_events WHERE session=? AND project=?",
                (session, project),
            ).fetchone()[0]
        draft = {
            "match": match,
            "kind": kind,
            "summary": text,
            "experiment": exp,
            "evidence": [{"id": key, "quote": text}],
        }
        with patch.object(
            self.agent.model, "ask", return_value={"drafts": [draft]}
        ) as ask:
            self.agent.step()
            return ask.call_args.args[1]

    def read(self, thread):
        return self.client.get(
            "/api/threads", params={"project": "PDM", "thread": thread}
        ).json()["entries"]

    def test_late_submission_and_rebuild(self):
        self.add("results", 200, "result", "任务 8472 的 PSNR 增加 0.2")
        self.assertEqual(len(self.read("job:8472")), 1)
        self.add("submission", 100, "experiment", "E1 已提交任务 8472", "E1")
        self.add("decision", 300, "decision", "暂停 E1", "E1")
        self.add("results", 400, "result", "任务 8472 已失败", project="Other")
        self.assertEqual(
            [r["session"] for r in self.read("E1")],
            ["decision", "results", "submission"],
        )
        self.assertEqual(self.read("job:8472"), [])
        self.create("baseline")
        with self.store.open() as db:
            db.execute("DELETE FROM research_refs")
        self.connect()
        item = self.client.get("/api/show?project=PDM&experiment=E1").json()
        self.assertEqual(len(item["research"]), 3)
        self.assertEqual(item["experiment"]["conclusion"], "人工结论")
        self.assertEqual(item["context"]["memories"], [])
        tree = self.client.get(
            "/lazyexper/tree.json?fleet=0&experiment=local/E1"
        ).json()
        self.assertEqual(tree["data"]["research"], item["research"])

    def test_conflicts_retract_automatically(self):
        self.create("base", "8472")
        self.add("S1", 100, "result", "Submitted batch job 8472.")
        self.assertEqual(len(self.read("E1")), 1)
        self.create("conflicting", "8472")
        self.assertEqual(self.read("E1"), [])
        self.assertEqual(self.read("E2"), [])
        self.assertTrue(self.read("pending")[0]["reason"])

    def test_disputed_identifier(self):
        self.create("base", "444")
        self.add("S1", 100, "experiment", "E1 已提交任务 8472", "E1")
        self.add("S2", 200, "result", "任务编号 8472 完成")
        self.assertEqual(self.read("E1"), [])
        self.assertEqual(len(self.read("pending")), 2)

    def test_only_cited_identifiers(self):
        for quote, reason in [
            ("E10 失败", "mismatch"),
            ("E1 和 E2 对照", "ambiguous"),
            ("昨天效果不错", "mismatch"),
            ("任务 84 与任务 8472", "ambiguous"),
        ]:
            self.assertEqual(
                references(
                    {
                        "experiment": "E1",
                        "kind": "result",
                        "evidence": [{"quote": quote}],
                    }
                )[-1],
                reason,
            )

    def test_semantic_review_lifecycle(self):
        self.create("Ref baseline")
        self.create("LPIPS 0.01")
        self.create("LPIPS private", project="Other")
        m = {
            "experiment": "E2",
            "clue": "加了 LPIPS",
            "basis": "LPIPS 0.01",
            "reason": "评价主体是损失实验，Ref 是回退目标",
        }
        text = "昨天加了 LPIPS 的效果不好，还是回到 Ref"
        payload = self.add("off", 100, "evaluation", text, match=m)
        self.assertNotIn("candidates", payload)
        self.assertIsNone(self.read("pending")[0]["match"])
        self.agent.semantic = True
        payload = self.add("on", 200, "evaluation", text, match=m)
        self.assertEqual(len(payload["candidates"]), 2)
        self.assertNotIn("private", str(payload))
        self.assertNotIn("人工结论", str(payload))
        proposal = self.read("pending")[0]
        self.assertEqual(proposal["match"], m)
        self.assertFalse(self.read("E2"))
        url = "/api/threads/review"
        body = {
            "project": "PDM",
            "draft": proposal["id"],
            "experiment": "E2",
            "decision": "accept",
        }
        for bad in [{"project": "Other"}, {"experiment": "E1"}]:
            self.assertEqual(self.client.post(url, json=body | bad).status_code, 409)
        self.assertEqual(self.client.post(url, json=body).status_code, 200)
        self.connect()
        self.assertEqual(self.read("E2")[0]["review"], "accept")
        self.assertFalse(self.read("E1"))
        self.assertEqual(
            self.client.post(url, json=body | {"decision": "reject"}).status_code, 200
        )
        self.assertFalse(self.read("E2"))
        self.assertEqual(self.read("pending")[0]["review"], "reject")
        self.client.post(url, json=body | {"decision": "reset"})
        self.assertEqual(self.read("pending")[0]["review"], "reset")

    def test_no_invented_or_ambiguous_candidate(self):
        self.agent.semantic = True
        self.create("LPIPS 0.01")
        self.create("LPIPS 0.02")
        m = {
            "experiment": "E1",
            "clue": "感知损失",
            "basis": "LPIPS 0.01",
            "reason": "同一损失",
        }
        for i, bad in enumerate(
            [
                {"basis": "LPIPS"},
                {"experiment": "E3"},
                {"clue": "幻觉"},
                {"basis": "未引用"},
            ]
        ):
            self.add(str(i), 100 + i, "evaluation", "感知损失效果差", match=m | bad)
        self.assertEqual(len(self.read("pending")), 4)
        self.assertTrue(all(not d["match"] for d in self.read("pending")))
        self.add("strong", 200, "decision", "E2 的感知损失需要调整", "E2", match=m)
        self.assertIsNone(self.read("E2")[0]["match"])
