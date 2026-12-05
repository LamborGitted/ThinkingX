import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from apps.api import explorations, store
from apps.api.main import app, demo
from contracts.models import GraphPatch, Node, Source
from contracts.ports import SearchError
from research.conditions import ConditionImpact, ReviewItem, SearchDirection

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
def api(tmp_path, monkeypatch, restart_api):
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
        yield restart_api()
    finally:
        app.dependency_overrides.pop(explorations.client)


def test_database_owner_rejects_second_start_before_recovering_tasks(tmp_path, monkeypatch):
    monkeypatch.setenv("PRISM_DB_PATH", str(tmp_path / "prism.db"))
    saved = demo()
    assert saved.task is not None
    saved.task.status = "running"
    path = f"{PATH}/{saved.id}"

    with TestClient(app) as first:
        store.save_new(saved)
        with pytest.raises(RuntimeError, match="数据库已有 Prism API 在使用"):
            with TestClient(app):
                pytest.fail("A second API must not start with the same database")
        assert first.get(path).json()["task"]["status"] == "running"

    with TestClient(app) as restarted:
        task = restarted.get(path).json()["task"]
        assert task["status"] == "failed"
        assert "服务重启中断了补查" in task["detail"]


def test_create_restore_message_and_concurrent_conditions(api, restart_api):
    r = api.post(PATH, json={"question": "  怎样学习？  ", "conditions": {"目标": "理解"}})
    assert r.status_code == 201
    saved = r.json()
    path = f"{PATH}/{saved['id']}"
    assert saved["question"] == "怎样学习？"
    assert any(n["source_ids"] == [saved["sources"][0]["id"]] for n in saved["nodes"])
    assert saved["edges"]
    assert api.get(path).json() == saved
    cards = saved["next_step_cards"]
    assert {card["node_id"] for card in cards if card["kind"] == "follow-up"} == {n["id"] for n in saved["nodes"]}
    assert "目标「理解」" in next(card["body"] for card in cards if card["kind"] == "condition")
    node = saved["nodes"][-1]["id"]
    assert api.post(path + "/messages", json={"text": "为什么？", "node_id": node}).status_code == 200
    assert api.post(path + "/messages", json={"text": "？", "node_id": "unknown"}).status_code == 422

    def edit(value):
        return api.post(path + "/conditions", json={"conditions": {"目标": value}, "base_condition_version": 1})

    with ThreadPoolExecutor(2) as pool:
        accepted, conflict = sorted(pool.map(edit, ["A", "B"]), key=lambda response: response.status_code)
    assert accepted.status_code == 200 and conflict.status_code == 409
    assert conflict.headers["X-Prism-Conflict"] == "condition_version"
    restored = restart_api().get(path).json()
    assert restored["messages"] == [{"text": "为什么？", "node_id": node, "condition_version": 1}]
    assert restored["condition_version"] == 2
    assert restored["nodes"] == saved["nodes"]
    condition_card = next(card for card in restored["next_step_cards"] if card["kind"] == "condition")
    assert condition_card["id"] == "conditions-2"
    assert "仍可沿用" in condition_card["body"]


def test_old_snapshot_can_read_next_step_cards_without_a_schema_migration(api):
    saved = api.post(PATH, json={"question": "怎样学习？"}).json()
    old_snapshot = {key: value for key, value in saved.items() if key != "next_step_cards"}
    with store.connection() as db:
        db.execute("UPDATE explorations SET snapshot = ? WHERE id = ?", (json.dumps(old_snapshot), saved["id"]))
    assert api.get(f"{PATH}/{saved['id']}").json() == saved


def test_first_condition_is_saved_for_an_exploration_created_without_conditions(api):
    saved = api.post(PATH, json={"question": "怎样学习？"}).json()
    assert saved["conditions"] == {}
    card = next(card for card in saved["next_step_cards"] if card["kind"] == "condition")
    assert "尚未设置条件" in card["body"]

    path = f"{PATH}/{saved['id']}"
    response = api.post(path + "/conditions", json={
        "conditions": {"适用人群": "高一学生"}, "base_condition_version": saved["condition_version"],
    })
    assert response.status_code == 200
    reloaded = api.get(path).json()
    assert reloaded == response.json()
    assert reloaded["conditions"] == {"适用人群": "高一学生"}
    assert reloaded["condition_version"] == saved["condition_version"] + 1
    adopted = next(card for card in reloaded["next_step_cards"] if card["kind"] == "condition")
    assert "适用人群「高一学生」" in adopted["body"]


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
    assert final["next_step_cards"] == saved["next_step_cards"]


def test_proactive_uses_the_current_search_direction_and_replays_after_completion(api, monkeypatch, restart_api):
    saved = api.post(PATH, json={"question": "怎样学习？"}).json()
    path = f"{PATH}/{saved['id']}"
    direction = "考前限时复盘 提示时机"
    excerpt = "考前先独立限时复盘，卡住后再查看漏掉的步骤。"
    material = MATERIAL.model_copy(update={"text": excerpt})

    async def respond(messages):
        data = json.loads(messages[1]["content"])
        if "changes" in data:
            return json.dumps({
                "applicable_node_ids": [point["id"] for point in data["points"]],
                "review": [],
                "search_directions": [{"query": direction, "reason": "核对当前目标"}],
            })
        if "candidates" in data:
            return json.dumps({"add_node_ids": [data["candidates"][0]["id"]], "links": []})
        return json.dumps({
            "points": [{
                "kind": "premise", "basis": "source", "text": excerpt,
                "citations": [{"source_id": material.id, "quote": excerpt}],
            }],
        })

    calls = []

    async def fetch_material(query, *, limit):
        calls.append((query, limit))
        return [material]

    monkeypatch.setattr(explorations, "model_for", lambda _: respond)
    monkeypatch.setattr(explorations, "source_search", lambda _: SimpleNamespace(search=fetch_material))
    changed = api.post(path + "/conditions", json={
        "conditions": {"学习目标": "考前查漏补缺"}, "base_condition_version": saved["condition_version"],
    })
    assert changed.status_code == 200
    current = changed.json()
    payload = {
        "request_id": uuid4().hex, "base_condition_version": current["condition_version"],
        "base_graph_version": current["graph_version"],
    }
    assert calls == [] and current["task"] is None
    status_path = path + "/tasks/proactive/" + payload["request_id"]
    unknown = api.get(status_path)
    assert unknown.status_code == 200 and unknown.headers["Cache-Control"] == "no-store"
    assert unknown.json() == {"accepted": False, "exploration": current}
    response = api.post(path + "/tasks/proactive", json=payload)
    assert response.status_code == 202
    task = response.json()["task"]
    assert task["status"] == "running" and task["trigger"] == "proactive" and task["query"] == direction

    restarted = restart_api()
    completed = restarted.get(path).json()
    assert completed["task"]["status"] == "completed"
    assert completed["task"]["phase"] == "completed" and completed["task"]["progress"] == 100
    result = completed["task"]["result"]
    assert result["added_nodes"] == 1 and result["added_sources"] == 1
    assert result["summary"].startswith("本轮")
    assert result["finish_reason"] == completed["task"]["detail"]
    assert completed["graph_version"] == current["graph_version"] + 1
    assert completed["nodes"][-1]["text"] == excerpt
    assert completed["sources"][-1]["id"] == material.id
    assert restarted.get(status_path).json() == {"accepted": True, "exploration": completed}
    discovery = next(card for card in completed["next_step_cards"] if card["kind"] == "discovery")
    assert excerpt in discovery["body"]
    replay = restarted.post(path + "/tasks/proactive", json=payload)
    assert replay.status_code == 202 and replay.json() == completed
    assert calls == [(direction, 4)]

    new_request = {**payload, "request_id": uuid4().hex, "base_graph_version": completed["graph_version"]}
    next_task = restarted.post(path + "/tasks/proactive", json=new_request).json()["task"]
    assert next_task["id"] != task["id"]
    later = restarted.get(status_path).json()
    assert later["accepted"] and later["exploration"]["task"]["id"] == next_task["id"]
    other = restarted.get(path + "/tasks/proactive/" + uuid4().hex).json()
    assert not other["accepted"] and other["exploration"] == later["exploration"]
    assert restarted.post(path + "/tasks/proactive", json=payload).json()["task"]["id"] == next_task["id"]
    assert calls == [(direction, 4), (direction, 4)]


def test_proactive_coalesces_concurrent_starts_and_can_be_stopped(api, monkeypatch):
    saved = api.post(PATH, json={"question": "怎样学习？", "conditions": {"目标": "独立解题"}}).json()
    path = f"{PATH}/{saved['id']}"
    point = next(node for node in saved["nodes"] if node["basis"] == "source")

    def mark_review(snapshot):
        next(node for node in snapshot.nodes if node.id == point["id"]).needs_review = True
        snapshot.graph_version += 1

    current = store.update(saved["id"], mark_review)
    entered, release = threading.Event(), threading.Event()
    searches = []

    async def slow(query, *, limit):
        searches.append(query)
        entered.set()
        assert await asyncio.to_thread(release.wait, 8)
        return [MATERIAL]

    monkeypatch.setattr(explorations, "source_search", lambda _: SimpleNamespace(search=slow))
    payload = {
        "request_id": uuid4().hex, "base_condition_version": current.condition_version,
        "base_graph_version": current.graph_version,
    }
    second_click = {**payload, "request_id": uuid4().hex}
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(api.post, path + "/tasks/proactive", json=payload)
        try:
            assert entered.wait(8)
            task = api.get(path).json()["task"]
            assert task["status"] == "running"
            assert task["phase"] == "searching" and task["progress"] == 15
            assert point["text"] in task["query"] and "独立解题" in task["query"]
            for duplicate in (payload, second_click):
                response = api.post(path + "/tasks/proactive", json=duplicate)
                assert response.status_code == 202 and response.json()["task"] == task
                checked = api.get(path + "/tasks/proactive/" + duplicate["request_id"]).json()
                assert checked["accepted"] and checked["exploration"]["task"] == task
            stopped = api.post(f"{path}/tasks/{task['id']}/stop")
            assert stopped.status_code == 200 and stopped.json()["task"]["status"] == "cancelled"
        finally:
            release.set()
        assert first.result().status_code == 202

    final = api.get(path).json()
    assert final["graph_version"] == current.graph_version and final["sources"] == saved["sources"]
    assert final["task"]["status"] == "cancelled"
    assert api.post(path + "/tasks/proactive", json=second_click).json() == final
    assert searches == [task["query"]]


def test_proactive_rejects_stale_context_and_preserves_a_running_manual_task(api, monkeypatch):
    saved = api.post(PATH, json={"question": "怎样学习？"}).json()
    path = f"{PATH}/{saved['id']}"
    payload = {
        "request_id": uuid4().hex, "base_condition_version": saved["condition_version"],
        "base_graph_version": saved["graph_version"],
    }
    for field in ("condition_version", "graph_version"):
        key = f"base_{field}"
        rejected = api.post(path + "/tasks/proactive", json={**payload, key: payload[key] + 1})
        assert rejected.status_code == 409 and rejected.headers["X-Prism-Conflict"] == field
    assert api.get(path).json()["task"] is None

    entered, release = threading.Event(), threading.Event()

    async def slow(query, *, limit):
        entered.set()
        assert await asyncio.to_thread(release.wait, 8)
        return []

    monkeypatch.setattr(explorations, "source_search", lambda _: SimpleNamespace(search=slow))
    manual = {"query": "手动补查目标", "base_condition_version": saved["condition_version"]}
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(api.post, path + "/tasks", json=manual)
        try:
            assert entered.wait(8)
            rejected = api.post(path + "/tasks/proactive", json=payload)
            assert rejected.status_code == 409 and "停止当前任务" in rejected.json()["detail"]
            assert "X-Prism-Conflict" not in rejected.headers
            assert api.get(path).json()["task"]["query"] == manual["query"]
        finally:
            release.set()
        assert first.result().status_code == 202

    accepted = api.post(path + "/tasks/proactive", json=payload)
    assert accepted.status_code == 202
    assert saved["question"] in accepted.json()["task"]["query"]
    completed = api.get(path).json()
    assert completed["task"]["status"] == "completed" and "没有返回材料" in completed["task"]["detail"]
    assert completed["graph_version"] == saved["graph_version"]


def test_proactive_documents_version_and_handled_task_conflicts(api):
    paths = api.get("/openapi.json").json()["paths"]
    conflict = paths[PATH + "/{exploration_id}/tasks/proactive"]["post"]["responses"]["409"]
    assert conflict["content"]["application/json"]["schema"] == {"$ref": "#/components/schemas/ErrorResponse"}
    assert conflict["headers"]["X-Prism-Conflict"]["schema"]["enum"] == ["condition_version", "graph_version"]
    assert "仅在" in conflict["headers"]["X-Prism-Conflict"]["description"]


@pytest.mark.parametrize("second_failure", [None, 429, 504])
def test_conditions_guide_research_and_persist_new_evidence(api, monkeypatch, second_failure, restart_api):
    saved = api.post(PATH, json={"question": "怎样学习？"}).json()
    path = f"{PATH}/{saved['id']}"
    point = next(node for node in saved["nodes"] if node["basis"] == "source")
    searches = []
    followup = "限时复盘 提示步骤"
    excerpt = "考前先独立限时复盘，卡住后再查看漏掉的步骤。"
    material = MATERIAL.model_copy(update={"text": excerpt})

    async def found(query, *, limit):
        searches.append((query, limit))
        if second_failure:
            if query == followup:
                raise SearchError(second_failure, "知乎限流" if second_failure == 429 else "知乎搜索超时")
            return [material]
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
    assert store.load_condition_analysis(saved["id"], 1) is None
    assert store.load_condition_analysis(saved["id"], 2).impact.search_directions[0].query == followup
    question_card = next(card for card in updated["next_step_cards"] if card["node_id"] == point["id"])
    assert question_card["body"] == "原依据未覆盖限时复盘。"
    assert point["text"] in question_card["ask"]
    condition_card = next(card for card in updated["next_step_cards"] if card["kind"] == "condition")
    assert "考前查漏补缺" in condition_card["body"] and "限时复盘" in condition_card["body"]
    assert api.post(path + "/tasks", json={"query": "补查", "base_condition_version": 1}).status_code == 409
    restarted = restart_api()
    assert restarted.post(path + "/tasks", json={"query": "补查", "base_condition_version": 2}).status_code == 202
    after = restarted.get(path).json()
    assert searches == [("补查", 4), (followup, 3 if second_failure else 4)]
    assert after["task"]["status"] == "completed"
    assert "原依据未覆盖限时复盘" in after["task"]["detail"]
    if second_failure:
        assert "第 2 次检索失败" in after["task"]["detail"]
        assert ("限流" if second_failure == 429 else "超时") in after["task"]["detail"]
    assert after["graph_version"] == updated["graph_version"] + 1
    assert after["sources"][-1]["id"] == material.id
    assert after["nodes"][-1]["source_ids"] == [material.id]
    assert after["edges"][-1]["origin"] == after["nodes"][-1]["id"]
    assert after["edges"][-1]["target"] == point["id"]
    discovery = next(card for card in after["next_step_cards"] if card["kind"] == "discovery")
    assert discovery["node_id"] == after["nodes"][-1]["id"]
    assert "1 个观点" in discovery["title"] and "1 条材料" in discovery["title"]
    assert excerpt == after["nodes"][-1]["text"]
    assert excerpt in discovery["body"] and excerpt in discovery["ask"]
    assert excerpt in discovery["query"] and "考前查漏补缺" in discovery["query"]
    assert {action["kind"] for action in discovery["actions"]} == {"ask", "research"}
    assert restarted.get(path).json()["next_step_cards"] == after["next_step_cards"]


def test_condition_review_flags_clear_after_model_recovers(api, monkeypatch, restart_api):
    saved = api.post(PATH, json={"question": "怎样学习？", "conditions": {"目标": "理解"}}).json()
    path = f"{PATH}/{saved['id']}"
    original = next(node for node in saved["nodes"] if node["basis"] == "source")
    inference = Node(id="inference", kind="premise", text="尚待验证的推断", basis="inference", source_ids=[], needs_review=True)

    def add_inference(snapshot):
        snapshot.nodes.append(inference)
        snapshot.graph_version += 1

    before = store.update(saved["id"], add_inference)
    monkeypatch.delenv("PRISM_MODEL_NAME")

    response = api.post(path + "/conditions", json={"conditions": {"目标": "复盘"}, "base_condition_version": 1})

    assert response.status_code == 200
    updated = response.json()
    assert updated["conditions"] == {"目标": "复盘"}
    assert updated["graph_version"] == before.graph_version + 1
    assert {n["id"] for n in updated["nodes"] if n["needs_review"]} == {original["id"], inference.id}
    analysis = store.load_condition_analysis(saved["id"], 2)
    assert analysis.condition_review_ids == {original["id"]}
    assert not analysis.impact.search_directions

    monkeypatch.setenv("PRISM_MODEL_NAME", "test")
    restarted = restart_api()
    restored = restarted.post(path + "/conditions", json={"conditions": {"目标": "理解"}, "base_condition_version": 2})
    assert restored.status_code == 200
    assert restarted.get(path).json() == restored.json()
    result = restored.json()
    assert result["conditions"] == {"目标": "理解"}
    assert result["condition_version"] == 3
    assert result["graph_version"] == updated["graph_version"] + 1
    assert result["nodes"] == [node.model_dump() for node in before.nodes]
    assert not store.load_condition_analysis(saved["id"], 3).condition_review_ids


def test_legacy_condition_analysis_preserves_flags_with_unknown_origin(api):
    saved = api.post(PATH, json={"question": "怎样学习？"}).json()
    source_node = next(node for node in saved["nodes"] if node["basis"] == "source")
    impact = ConditionImpact(applicable_node_ids=[], review=[ReviewItem(node_id=source_node["id"], reason="原有标记")],
                             search_directions=[SearchDirection(query="原有查询", reason="核对材料")])

    def mark_legacy_node(snapshot):
        next(node for node in snapshot.nodes if node.id == source_node["id"]).needs_review = True

    store.update(saved["id"], mark_legacy_node)
    with store.connection() as db:
        db.execute("INSERT INTO condition_impacts VALUES (?, ?, ?)", (saved["id"], 1, impact.model_dump_json()))
    assert store.load_condition_analysis(saved["id"], 1).impact == impact

    result = api.post(f"{PATH}/{saved['id']}/conditions", json={"conditions": {"目标": "理解"}, "base_condition_version": 1})
    assert result.status_code == 200
    assert next(node for node in result.json()["nodes"] if node["id"] == source_node["id"])["needs_review"]
    assert result.json()["graph_version"] == saved["graph_version"]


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
    assert all(card["kind"] != "discovery" for card in after["next_step_cards"])


def test_first_search_failure_marks_task_failed_without_changing_graph(api, monkeypatch):
    saved = api.post(PATH, json={"question": "怎样学习？"}).json()
    path = f"{PATH}/{saved['id']}"
    queries = []

    async def fail_search(query, *, limit):
        queries.append(query)
        raise SearchError(429, "知乎限流")

    monkeypatch.setattr(explorations, "source_search", lambda _: SimpleNamespace(search=fail_search))
    monkeypatch.setattr(explorations, "model_for", lambda _: pytest.fail("search never produced any material"))
    assert api.post(path + "/tasks", json={"query": "补查", "base_condition_version": 1}).status_code == 202
    after = api.get(path).json()
    assert queries == ["补查"]
    assert after["task"]["status"] == "failed"
    assert after["task"]["detail"] == "知乎限流"
    for key in ("graph_version", "nodes", "edges", "sources"):
        assert after[key] == saved[key]


def test_cancel_during_second_failed_search_never_uses_first_material(api, monkeypatch):
    saved = api.post(PATH, json={"question": "怎样学习？"}).json()
    path = f"{PATH}/{saved['id']}"
    impact = ConditionImpact(applicable_node_ids=[], review=[], search_directions=[SearchDirection(query="次选", reason="补查")])
    store.update(saved["id"], lambda _: None, analysis=store.StoredConditionAnalysis(impact=impact, condition_review_ids=set()))
    entered, release = threading.Event(), threading.Event()

    async def slow(query, *, limit):
        if query == "补查":
            return [MATERIAL]
        assert query == "次选"
        entered.set()
        assert await asyncio.to_thread(release.wait, 5)
        raise SearchError(504, "知乎搜索超时")

    monkeypatch.setattr(explorations, "source_search", lambda _: SimpleNamespace(search=slow))
    monkeypatch.setattr(explorations, "model_for", lambda _: pytest.fail("cancelled research skipped the model"))
    with ThreadPoolExecutor(1) as pool:
        start = pool.submit(api.post, path + "/tasks", json={"query": "补查", "base_condition_version": 1})
        try:
            assert entered.wait(5)
            task = api.get(path).json()["task"]
            assert api.post(f"{path}/tasks/{task['id']}/stop").json()["task"]["status"] == "cancelled"
        finally:
            release.set()
        assert start.result().status_code == 202
    after = api.get(path).json()
    assert after["task"]["status"] == "cancelled"
    for key in ("graph_version", "nodes", "edges", "sources"):
        assert after[key] == saved[key]


def test_independent_citation_reuses_original_node_and_repeat_has_no_changes(api, monkeypatch, restart_api):
    saved = api.post(PATH, json={"question": "怎样学习？"}).json()
    path = f"{PATH}/{saved['id']}"
    point = next(node for node in saved["nodes"] if node["basis"] == "source")
    corroboration = MATERIAL.model_copy(update={"title": "高中生的独立复盘实录"})
    searches, extractions = [], []

    async def search_again(query, *, limit):
        searches.append(query)
        return [corroboration, corroboration]

    async def extract_once(messages):
        data = json.loads(messages[1]["content"])
        assert [source["id"] for source in data["sources"]] == [MATERIAL.id]
        extractions.append(data)
        return json.dumps({"points": [{
            "kind": point["kind"], "basis": point["basis"], "text": point["text"],
            "citations": [{"source_id": MATERIAL.id, "quote": MATERIAL.text}],
        }]})

    monkeypatch.setattr(explorations, "source_search", lambda _: SimpleNamespace(search=search_again))
    monkeypatch.setattr(explorations, "model_for", lambda _: extract_once)
    body = {"query": "核对证据", "base_condition_version": 1}
    assert api.post(path + "/tasks", json=body).status_code == 202
    after = api.get(path).json()
    assert after["task"]["status"] == "completed"
    assert "为 1 条已有观点补充来源" in after["task"]["detail"]
    assert after["graph_version"] == saved["graph_version"] + 1
    assert after["edges"] == saved["edges"]
    updated = {**point, "source_ids": [*point["source_ids"], MATERIAL.id]}
    assert after["nodes"] == [updated if node == point else node for node in saved["nodes"]]
    assert after["sources"] == [*saved["sources"], corroboration.model_dump(mode="json")]
    card = next(card for card in after["next_step_cards"] if card["kind"] == "discovery")
    assert card["node_id"] == point["id"]
    assert "1 条材料" in card["title"] and "个观点" not in card["title"]
    assert f"《{corroboration.title}》" in card["body"] and point["text"] in card["body"]
    assert point["text"] in card["ask"] and point["text"] in card["query"]
    assert any(action["label"] == "追问这条观点" for action in card["actions"])
    restarted = restart_api()
    assert restarted.get(path).json()["next_step_cards"] == after["next_step_cards"]

    assert restarted.post(path + "/tasks", json=body).status_code == 202
    repeated = restarted.get(path).json()
    assert searches == ["核对证据", "核对证据"] and len(extractions) == 1
    assert repeated["task"]["status"] == "completed"
    assert "均已存在" in repeated["task"]["detail"]
    assert all(card["kind"] != "discovery" for card in repeated["next_step_cards"])
    for key in ("graph_version", "nodes", "edges", "sources"):
        assert repeated[key] == after[key]


def test_research_finishing_during_condition_analysis_returns_graph_conflict(api, monkeypatch):
    saved = api.post(PATH, json={"question": "怎样学习？"}).json()
    path = f"{PATH}/{saved['id']}"
    point_id = next(node["id"] for node in saved["nodes"] if node["basis"] == "source")
    entered, release = threading.Event(), threading.Event()

    async def pending_analysis(messages):
        entered.set()
        assert await asyncio.to_thread(release.wait, 5)
        return json.dumps(model_reply(messages))

    async def add_citation(self, snapshot, task, search, cancelled, progress=None):
        return GraphPatch(
            exploration_id=snapshot.id, task_id=task.id, condition_version=task.condition_version,
            base_graph_version=snapshot.graph_version, add_sources=[MATERIAL], add_nodes=[], add_edges=[],
            attach_sources={point_id: [MATERIAL.id]}, review_node_ids=[], reason="补充来源",
        )

    monkeypatch.setattr(explorations, "model_for", lambda _: pending_analysis)
    monkeypatch.setattr(explorations.SupplementResearch, "propose", add_citation)
    edit = {"conditions": {"目标": "理解"}, "base_condition_version": 1}
    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(api.post, path + "/conditions", json=edit)
        try:
            assert entered.wait(5)
            assert api.post(path + "/tasks", json={"query": "补查", "base_condition_version": 1}).status_code == 202
        finally:
            release.set()
        conflict = pending.result()
    assert conflict.status_code == 409
    assert conflict.headers["X-Prism-Conflict"] == "graph_version"
    current = api.get(path).json()
    assert current["task"]["status"] == "completed"
    assert current["graph_version"] == saved["graph_version"] + 1
    assert current["conditions"] == saved["conditions"] and current["condition_version"] == 1
    assert store.load_condition_analysis(saved["id"], 1) is None
    retry = api.post(path + "/conditions", json=edit)
    assert retry.status_code == 200
    assert retry.json()["condition_version"] == 2
    assert retry.json()["graph_version"] == current["graph_version"]


@pytest.mark.parametrize("problem", ["node_reference", "attachment_reference", "stale_graph"])
def test_invalid_patch_leaves_graph_intact(api, monkeypatch, problem):
    saved = api.post(PATH, json={"question": "怎样学习？"}).json()
    path = f"{PATH}/{saved['id']}"
    point_id = next(node["id"] for node in saved["nodes"] if node["basis"] == "source")

    async def invalid_patch(self, snapshot, task, search, cancelled, progress=None):
        return GraphPatch(
            exploration_id=snapshot.id, task_id=task.id, condition_version=task.condition_version,
            base_graph_version=snapshot.graph_version + (problem == "stale_graph"),
            add_sources=[MATERIAL], add_edges=[], review_node_ids=[point_id],
            attach_sources={point_id: [MATERIAL.id, "missing-source"] if problem == "attachment_reference" else [MATERIAL.id]},
            add_nodes=[Node(id="new-evidence", kind="evidence", basis="source", text="待验证的新观点",
                            source_ids=["missing-source" if problem == "node_reference" else MATERIAL.id],
                            needs_review=False)], reason="invalid patch",
        )

    monkeypatch.setattr(explorations.SupplementResearch, "propose", invalid_patch)
    assert api.post(path + "/tasks", json={"query": "补查", "base_condition_version": 1}).status_code == 202
    after = api.get(path).json()
    assert after["task"]["status"] == "failed"
    assert ("版本不匹配" if problem == "stale_graph" else "引用了无效") in after["task"]["detail"]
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
