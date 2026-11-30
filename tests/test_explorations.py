import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from apps.api import explorations, store
from apps.api.main import app
from contracts.models import GraphPatch, Node, Source

PATH = "/api/v1/explorations"
MATERIAL = Source(id="s1", provider="zhihu", title="学习", author=None, url="https://www.zhihu.com/",
                  text="先自己尝试，再看提示。", text_scope="excerpt")


def model_reply(messages):
    data = json.loads(messages[1]["content"])
    if "changes" in data:
        review = [{"node_id": p["id"], "reason": "原有观点仍需复查。"} for p in data["points"] if p["needs_review"]]
        return {
            "applicable_node_ids": [p["id"] for p in data["points"] if not p["needs_review"]],
            "review": review,
            "search_directions": [{"query": "学习提示的适用条件", "reason": "核对证据范围。"}] if review else [],
        }
    if "points" in data:
        return {"dimensions": [{"question": "什么时候看提示？", "groups": [[p["id"]] for p in data["points"]],
                                "gap": None}], "relationships": []}
    return {"points": [{"kind": "claim", "basis": "source", "text": MATERIAL.text,
                        "citations": [{"source_id": MATERIAL.id, "quote": MATERIAL.text}]}]}


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("PRISM_DB_PATH", str(tmp_path / "prism.db"))
    monkeypatch.setenv("ZHIHU_ACCESS_SECRET", "test")
    monkeypatch.setenv("PRISM_MODEL_BASE_URL", "https://model.test/v1")
    monkeypatch.setenv("PRISM_MODEL_API_KEY", "test")
    monkeypatch.setenv("PRISM_MODEL_NAME", "test")

    def upstream(request):
        if request.method == "GET":
            item = {"ContentID": "1", "ContentType": "answer", "Title": MATERIAL.title,
                    "Url": str(MATERIAL.url), "ContentText": MATERIAL.text}
            return httpx.Response(200, json={"Code": 0, "Data": {"Items": [item]}})
        messages = json.loads(request.content)["messages"]
        reply = model_reply(messages)
        if "points" in reply:
            reply["points"][0]["citations"][0]["source_id"] = "zhihu:answer:1"
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(reply)}}]})

    async def http():
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as client:
            yield client

    app.dependency_overrides[explorations.client] = http
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.pop(explorations.client)


def test_create_restore_message_and_concurrent_conditions(api):
    r = api.post(PATH, json={"question": "  怎样学习？  ", "conditions": {"目标": "理解"}})
    assert r.status_code == 201
    saved = r.json()
    path = f"{PATH}/{saved['id']}"
    assert saved["question"] == "怎样学习？"
    assert any(n["source_ids"] == [saved["sources"][0]["id"]] for n in saved["nodes"])
    assert saved["edges"]
    assert api.get(path).json() == saved
    node = saved["nodes"][-1]["id"]
    assert api.post(path + "/messages", json={"text": "为什么？", "node_id": node}).status_code == 200
    assert api.post(path + "/messages", json={"text": "？", "node_id": "unknown"}).status_code == 422

    def edit(value):
        return api.post(path + "/conditions", json={"conditions": {"目标": value}, "base_condition_version": 1})

    with ThreadPoolExecutor(2) as pool:
        assert sorted(r.status_code for r in pool.map(edit, ["A", "B"])) == [200, 409]
    with TestClient(app) as restarted:
        restored = restarted.get(path).json()
    assert restored["messages"] == [{"text": "为什么？", "node_id": node, "condition_version": 1}]
    assert restored["condition_version"] == 2
    assert restored["nodes"] == saved["nodes"]


def test_empty_search_and_failed_create(api, monkeypatch):
    async def empty(http, query):
        return []
    monkeypatch.setattr(explorations, "search", empty)
    monkeypatch.delenv("PRISM_MODEL_NAME")
    saved = api.post(PATH, json={"question": "空结果"}).json()
    assert saved["sources"] == [] and any(n["needs_review"] for n in saved["nodes"])
    async def found(http, query):
        return [MATERIAL]
    monkeypatch.setattr(explorations, "search", found)
    assert api.post(PATH, json={"question": "如何学习？"}).status_code == 503
    with store.connection() as db:
        assert db.execute("SELECT COUNT(*) FROM explorations").fetchone()[0] == 1


def test_stop_prevents_late_write(api, monkeypatch):
    saved = api.post(PATH, json={"question": "怎样学习？"}).json()
    path = f"{PATH}/{saved['id']}"
    entered, release = threading.Event(), threading.Event()

    async def slow(query, *, limit):
        entered.set()
        assert await asyncio.to_thread(release.wait, 5)
        return [MATERIAL]

    monkeypatch.setattr(explorations, "source_search", lambda _: SimpleNamespace(search=slow))
    body = {"query": "补充材料", "base_condition_version": 1}
    with ThreadPoolExecutor(1) as pool:
        start = pool.submit(api.post, path + "/tasks", json=body)
        try:
            assert entered.wait(5)
            task = api.get(path).json()["task"]
            assert api.post(path + "/tasks", json=body).json()["task"]["id"] == task["id"]
            assert api.post(path + "/tasks/" + task["id"] + "/stop").json()["task"]["status"] == "cancelled"
        finally:
            release.set()
        assert start.result().status_code == 202
    final = api.get(path).json()
    assert final["task"]["status"] == "cancelled"
    assert final["graph_version"] == saved["graph_version"]


def test_conditions_guide_research_and_persist_new_evidence(api, monkeypatch):
    saved = api.post(PATH, json={"question": "怎样学习？"}).json()
    path = f"{PATH}/{saved['id']}"
    point = next(node for node in saved["nodes"] if node["basis"] == "source")
    searches = []
    followup = "限时复盘 提示步骤"
    excerpt = "考前先独立限时复盘，卡住后再查看漏掉的步骤。"
    material = MATERIAL.model_copy(update={"text": excerpt})

    async def found(query, *, limit):
        searches.append((query, limit))
        return [material] if query == followup else []

    async def respond(messages):
        data = json.loads(messages[1]["content"])
        if "changes" in data:
            assert data["changes"] == {"目标": {"before": None, "after": "考前查漏补缺"}}
            return json.dumps({
                "applicable_node_ids": [item["id"] for item in data["points"] if item["id"] != point["id"]],
                "review": [{"node_id": point["id"], "reason": "原依据未覆盖限时复盘。"}],
                "search_directions": [{"query": followup, "reason": "查考前限时场景。"}],
            })
        if "candidates" in data:
            new_id = data["candidates"][0]["id"]
            return json.dumps({"add_node_ids": [new_id], "links": [
                {"kind": "qualifies", "origin": new_id, "target": point["id"]},
            ]})
        return json.dumps({"points": [{"kind": "premise", "basis": "source", "text": excerpt,
                        "citations": [{"source_id": material.id, "quote": excerpt}]}]})

    monkeypatch.setattr(explorations, "source_search", lambda _: SimpleNamespace(search=found))
    monkeypatch.setattr(explorations, "model_for", lambda _: respond)
    changed = api.post(path + "/conditions", json={"conditions": {"目标": "考前查漏补缺"}, "base_condition_version": 1})
    assert changed.status_code == 200
    updated = changed.json()
    assert updated["condition_version"] == 2
    assert updated["graph_version"] == saved["graph_version"] + 1
    assert next(node for node in updated["nodes"] if node["id"] == point["id"])["needs_review"]
    assert store.load_condition_impact(saved["id"], 1) is None
    assert store.load_condition_impact(saved["id"], 2).search_directions[0].query == followup
    assert api.post(path + "/tasks", json={"query": "补查", "base_condition_version": 1}).status_code == 409
    with TestClient(app) as restarted:
        assert restarted.post(path + "/tasks", json={"query": "补查", "base_condition_version": 2}).status_code == 202
        after = restarted.get(path).json()
    assert searches == [("补查", 4), (followup, 4)]
    assert after["task"]["status"] == "completed"
    assert "原依据未覆盖限时复盘" in after["task"]["detail"]
    assert after["graph_version"] == updated["graph_version"] + 1
    assert after["sources"][-1]["id"] == material.id
    assert after["nodes"][-1]["source_ids"] == [material.id]
    assert after["edges"][-1]["origin"] == after["nodes"][-1]["id"]
    assert after["edges"][-1]["target"] == point["id"]


def test_conditions_without_model_preserve_edit_and_mark_review(api, monkeypatch):
    saved = api.post(PATH, json={"question": "怎样学习？"}).json()
    path = f"{PATH}/{saved['id']}"
    monkeypatch.delenv("PRISM_MODEL_NAME")

    response = api.post(path + "/conditions", json={"conditions": {"目标": "复盘"}, "base_condition_version": 1})

    assert response.status_code == 200
    updated = response.json()
    assert updated["conditions"] == {"目标": "复盘"}
    assert any(n["basis"] == "source" and n["needs_review"] for n in updated["nodes"])
    impact = store.load_condition_impact(saved["id"], 2)
    assert impact.review and not impact.search_directions


def test_research_without_new_material_completes_without_graph_changes(api, monkeypatch):
    saved = api.post(PATH, json={"question": "怎样学习？"}).json()
    path = f"{PATH}/{saved['id']}"

    async def duplicates(query, *, limit):
        return [Source.model_validate(source) for source in saved["sources"]]

    monkeypatch.setattr(explorations, "source_search", lambda _: SimpleNamespace(search=duplicates))
    monkeypatch.delenv("PRISM_MODEL_NAME")
    assert api.post(path + "/tasks", json={"query": "补查", "base_condition_version": 1}).status_code == 202
    after = api.get(path).json()
    assert after["task"]["status"] == "completed"
    assert "均已存在" in after["task"]["detail"]
    for key in ("graph_version", "nodes", "edges", "sources"):
        assert after[key] == saved[key]


def test_patch_with_invalid_reference_leaves_graph_intact(api, monkeypatch):
    saved = api.post(PATH, json={"question": "怎样学习？"}).json()
    path = f"{PATH}/{saved['id']}"

    async def invalid_patch(self, snapshot, task, search, cancelled):
        return GraphPatch(
            exploration_id=snapshot.id, task_id=task.id, condition_version=task.condition_version,
            base_graph_version=snapshot.graph_version, add_sources=[MATERIAL], add_edges=[], review_node_ids=[],
            add_nodes=[Node(id="new-evidence", kind="evidence", basis="source", text="待验证的新观点",
                            source_ids=["missing-source"], needs_review=False)], reason="invalid patch",
        )

    monkeypatch.setattr(explorations.SupplementResearch, "propose", invalid_patch)
    assert api.post(path + "/tasks", json={"query": "补查", "base_condition_version": 1}).status_code == 202
    after = api.get(path).json()
    assert after["task"]["status"] == "failed"
    assert "引用了无效" in after["task"]["detail"]
    for key in ("graph_version", "nodes", "edges", "sources"):
        assert after[key] == saved[key]


@pytest.mark.parametrize("cancel", ["stop", "change_conditions"])
def test_cancel_during_invalid_model_reply_skips_retry(api, monkeypatch, cancel):
    saved = api.post(PATH, json={"question": "怎样学习？"}).json()
    path = f"{PATH}/{saved['id']}"
    entered, release = threading.Event(), threading.Event()
    calls = []

    async def found(query, *, limit):
        return [MATERIAL]

    async def respond(messages):
        if "changes" in json.loads(messages[1]["content"]):
            return json.dumps(model_reply(messages))
        calls.append(messages)
        entered.set()
        assert await asyncio.to_thread(release.wait, 5)
        return "invalid JSON"

    monkeypatch.setattr(explorations, "source_search", lambda _: SimpleNamespace(search=found))
    monkeypatch.setattr(explorations, "model_for", lambda _: respond)
    with ThreadPoolExecutor(1) as pool:
        start = pool.submit(api.post, path + "/tasks", json={"query": "补查", "base_condition_version": 1})
        try:
            assert entered.wait(5)
            if cancel == "stop":
                task_id = api.get(path).json()["task"]["id"]
                result = api.post(f"{path}/tasks/{task_id}/stop")
            else:
                result = api.post(path + "/conditions", json={"conditions": {"目标": "理解"}, "base_condition_version": 1})
            assert result.json()["task"]["status"] == "cancelled"
        finally:
            release.set()
        assert start.result().status_code == 202
    assert len(calls) == 1
    latest = api.get(path).json()
    assert latest["task"]["status"] == "cancelled"
    for key in ("graph_version", "nodes", "edges", "sources"):
        assert latest[key] == saved[key]
