"""Local candidate retrieval. A model proposal is never an authoritative link."""

import heapq
import json
import re
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field

from .memory import redact

RULES = """
candidates 仅供识别当前研究对象，包含同工程部分实验摘要，可能不完整。它们不构成会话事实。
仅当引文缺乏明确编号且能指向一项历史实验时，草稿可附加 match 对象，格式为
{"experiment":"E2","clue":"这次对话引文中的连续原话","basis":"候选 name、change 或单个 tags 中的连续原文","reason":"简述匹配依据及疑点"}。
match.experiment 必须是候选编号，不能把推测的编号写入草稿 experiment、job_id 或引文。
区别被评价的实验、对比对象、派生基线和回退目标。比如“加了 LPIPS 的效果不好，回到 Ref”，评价主体为 LPIPS 实验，不是 Ref。
结合参数和上下文判断。updated 是记录更新时间，不是训练时间。仅时间相近、候选有歧义、纯计划或线索不足时省略 match。"""


class Match(BaseModel):
    model_config = ConfigDict(
        strict=True, extra="forbid", str_strip_whitespace=True, str_min_length=2
    )
    experiment: str = Field(pattern=r"^E[1-9][0-9]*$", max_length=32)
    clue: str = Field(max_length=200)
    basis: str = Field(max_length=128)
    reason: str = Field(max_length=300)


def terms(text):
    result = set()
    for token in re.findall(
        r"[a-z0-9]+(?:[._-][a-z0-9]+)*|[\u3400-\u9fff]+", text.casefold()
    ):
        if token[0].isascii():
            if len(token) > 1:
                result.add(token)
        else:
            result.update(token[i : i + 2] for i in range(len(token) - 1))
    return result


def retrieve(store, project, messages):
    query = terms(" ".join(m["text"] for m in messages))

    def score(row):
        s = json.loads(row[0])
        values = [redact(s[k]) for k in ("name", "change")] + [
            redact(tag) for tag in s["tags"][:4]
        ]
        overlap = query & terms(" ".join(values))
        weight = sum(3 if term.isascii() else 1 for term in overlap)
        return (
            weight,
            s["revision"],
            s["id"],
            {
                "id": s["id"],
                "name": values[0],
                "change": values[1],
                "tags": values[2:],
                "updated": s["revision"],
            },
        )

    with store.open() as db:
        rows = db.execute(
            """SELECT r.summary FROM records r JOIN local_projects p ON r.source=p.source WHERE p.name=?""",
            (project,),
        )
        top = heapq.nlargest(6, map(score, rows))
    return [item for i, (weight, _, _, item) in enumerate(top) if weight or i < 2]


def timestamp(ms):
    return datetime.fromtimestamp(ms // 1000, timezone.utc).isoformat()


def grounded(match, candidates, evidence):
    if not any(match.clue in q.quote for q in evidence):
        return False
    owners = [
        c["id"]
        for c in candidates
        if any(match.basis in text for text in [c["name"], c["change"], *c["tags"]])
    ]
    return owners == [match.experiment] and match.basis not in ("[redacted]", "[link]")
