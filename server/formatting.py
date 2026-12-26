"""Pure data conversions for timeline, lineage and search."""

import json
from urllib.parse import urlsplit
from uuid import UUID, uuid5


def validate_link(patch):
    if "tracking_url" not in patch:
        return
    value = patch["tracking_url"]
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 4000
        or "\\" in value
        or any(c.isspace() or not c.isprintable() for c in value)
    ):
        raise ValueError("Expected a tracking URL without whitespace")
    url = urlsplit(value)
    if (
        url.scheme not in ("https", "http")
        or not url.hostname
        or url.username is not None
    ):
        raise ValueError("Expected HTTP(S) URL without credentials")
    if url.port == 0:
        raise ValueError("Invalid URL port")


def brief(node):
    return {
        k: node.get(k)
        for k in (
            "id",
            "name",
            "parent_id",
            "motivation",
            "hypothesis",
            "changes",
            "status",
            "verdict",
            "conclusion",
            "tags",
            "archived",
            "commit",
            "tracking_url",
            "job_id",
            "origin",
        )
    } | {"report_count": len(node["reports"])}


def summary_row(node, uid):
    changes = node.get("changes", [])
    return {
        "id": node["id"],
        "uuid": uid,
        "parent_id": node["parent_id"],
        "origin": node.get("origin"),
        "name": node["name"][:128],
        "commit": node["commit"],
        "weights": node.get("weights"),
        "config": {},
        "status": node.get("status", "planned"),
        "verdict": node.get("verdict"),
        "archived": node.get("archived", False),
        "tags": [tag[:64] for tag in node.get("tags", [])[:10]],
        "change": changes[0][:120] if changes else "",
        "revision": node["events"][-1]["time"] if node["events"] else "",
    }


def detail_row(node, project):
    uid = uuid5(UUID(project), node["id"]).hex
    return {k: v for k, v in node.items() if k not in ("config", "runs")} | {
        "uuid": uid,
        "project_id": project,
    }


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def assemble(project, results):
    status, ids, nodes, relations = {}, {}, [], []
    for host, (state, data) in results:
        status[host] = {"state": state, "fetched": data and data["fetched"]}
        if not data:
            continue
        for row in data["nodes"]:
            uid = row["uuid"]
            if uid != uuid5(UUID(data["project_id"]), row["id"]).hex or uid in ids:
                raise ValueError("Invalid or duplicated experiment UUID")
            prefix = host + "/"
            ids[uid] = prefix + row["id"]
            node = dict(
                row,
                id=ids[uid],
                host=host,
                parent_id=prefix + row["parent_id"] if row["parent_id"] else None,
            )
            nodes.append(node)
            if row.get("weights"):
                relations.append(
                    {
                        "type": "weights",
                        "source_id": prefix + row["weights"],
                        "target_id": node["id"],
                    }
                )
    for node in nodes:
        if node.get("origin"):
            node["parent_id"] = ids.get(node["origin"]["uuid"])
            node["missing_parent"] = node["parent_id"] is None
    return {
        "project_id": project,
        "hosts": status,
        "nodes": nodes,
        "relations": relations,
    }
