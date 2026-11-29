import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from apps.api import dialogues, store
from apps.api.main import app
from apps.api.sources.fixture import EXAMPLES
from contracts.models import DialogueCitation, DialogueReply, Exploration

EXAMPLE = json.loads((EXAMPLES / "dialogue.json").read_text())
SNAPSHOT = Exploration.model_validate_json((EXAMPLES / "exploration.json").read_bytes())
PATH = f"/api/v1/explorations/{SNAPSHOT.id}"


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("PRISM_DB_PATH", str(tmp_path / "prism.db"))
    engine = SimpleNamespace(respond=AsyncMock(return_value=DialogueReply.model_validate(EXAMPLE["response"])))
    app.dependency_overrides[dialogues.get_dialogue_engine] = lambda: engine
    try:
        with TestClient(app) as client:
            store.save_new(SNAPSHOT.model_copy(update={"task": None}))
            yield client, engine
    finally:
        app.dependency_overrides.pop(dialogues.get_dialogue_engine, None)


@pytest.mark.parametrize("node_id", ["p1", None])
def test_dialogue_round_trip_context_and_persistent_history(api, node_id):
    client, engine = api
    assert client.post(PATH + "/messages", json={"text": "先记一个问题"}).status_code == 200
    before = client.get(PATH).json()
    body = {**EXAMPLE["request"], "node_id": node_id}
    response = client.post(PATH + "/dialogues", json={**body, "message": "  " + body["message"] + "  "})
    assert response.status_code == 200
    assert response.json() == EXAMPLE["response"]

    context, request = engine.respond.await_args.args
    assert context.model_dump(mode="json") == before
    assert request.model_dump() == body
    saved = client.get(PATH).json()
    assert {key: value for key, value in saved.items() if key != "dialogues"} == {
        key: value for key, value in before.items() if key != "dialogues"
    }
    turn = saved["dialogues"][0]
    assert turn["id"]
    assert datetime.fromisoformat(turn["created_at"]).utcoffset() == timedelta(0)
    assert turn["request"] == body
    assert turn["response"] == EXAMPLE["response"]

    assert client.post(PATH + "/dialogues", json={**body, "message": "再解释一下"}).status_code == 200
    second_context = engine.respond.await_args.args[0]
    assert second_context.dialogues[0].model_dump(mode="json") == turn
    after = client.get(PATH).json()
    assert len({item["id"] for item in after["dialogues"]}) == 2
    with TestClient(app) as restarted:
        assert restarted.get(PATH).json() == after


@pytest.mark.parametrize("version", ["condition_version", "graph_version"])
def test_stale_context_is_rejected_before_calling_b(api, version):
    client, engine = api
    before = client.get(PATH).json()
    body = {**EXAMPLE["request"], version: EXAMPLE["request"][version] + 1}
    assert client.post(PATH + "/dialogues", json=body).status_code == 409
    engine.respond.assert_not_awaited()
    assert client.get(PATH).json() == before


@pytest.mark.parametrize("changes", [
    {"node_id": "unknown"},
    {"message": ""},
    {"message": " \n "},
    {"message": "问" * 4001},
    {"condition_version": 0},
    {"graph_version": 0},
    {"unexpected": "field"},
])
def test_invalid_input_does_not_call_b_or_save_history(api, changes):
    client, engine = api
    before = client.get(PATH).json()
    assert client.post(PATH + "/dialogues", json={**EXAMPLE["request"], **changes}).status_code == 422
    engine.respond.assert_not_awaited()
    assert client.get(PATH).json() == before


@pytest.mark.parametrize("field", ["condition_version", "graph_version"])
def test_both_client_versions_are_required(api, field):
    client, engine = api
    body = {key: value for key, value in EXAMPLE["request"].items() if key != field}
    assert client.post(PATH + "/dialogues", json=body).status_code == 422
    engine.respond.assert_not_awaited()


def test_unknown_exploration_does_not_call_b(api):
    client, engine = api
    assert client.post("/api/v1/explorations/unknown/dialogues", json=EXAMPLE["request"]).status_code == 404
    engine.respond.assert_not_awaited()


def test_unconfigured_b_returns_503_without_partial_history(api):
    client, _ = api
    app.dependency_overrides.pop(dialogues.get_dialogue_engine)
    before = client.get(PATH).json()
    response = client.post(PATH + "/dialogues", json=EXAMPLE["request"])
    assert response.status_code == 503
    assert "B04" in response.json()["detail"]
    assert client.get(PATH).json() == before


def test_b_failure_returns_safe_error_and_does_not_save_partial_turn(api):
    client, engine = api
    engine.respond.side_effect = RuntimeError("private upstream details")
    before = client.get(PATH).json()
    response = client.post(PATH + "/dialogues", json=EXAMPLE["request"])
    assert response.status_code == 502
    assert "private" not in response.text
    assert client.get(PATH).json() == before


@pytest.mark.parametrize("result", [
    {"reply": "缺少其它字段"},
    {**EXAMPLE["response"], "reply": "  "},
    {**EXAMPLE["response"], "intent": "unknown"},
    {**EXAMPLE["response"], "intent": "research"},
    {**EXAMPLE["response"], "research_goal": "  "},
    {**EXAMPLE["response"], "citations": [{"source_id": "unknown", "quote": "原句"}]},
    {**EXAMPLE["response"], "citations": [{"source_id": "fixture:notes-01", "quote": "原文里没有这句话"}]},
    DialogueReply.model_construct(reply="需要补查", intent="research", citations=[], research_goal=None),
    DialogueReply.model_construct(
        reply="无效引用", intent="explain", research_goal=None,
        citations=[DialogueCitation.model_construct(source_id="fixture:notes-01", quote=" ")],
    ),
])
def test_invalid_b_output_is_rejected_without_saving(api, result):
    client, engine = api
    engine.respond.return_value = result
    before = client.get(PATH).json()
    response = client.post(PATH + "/dialogues", json=EXAMPLE["request"])
    assert response.status_code == 502
    assert client.get(PATH).json() == before


@pytest.mark.parametrize("intent", ["compare", "research"])
def test_intent_and_research_goal_are_persisted_without_starting_a_task(api, intent):
    client, engine = api
    reply = {**EXAMPLE["response"], "intent": intent, "citations": []}
    if intent == "research":
        reply["research_goal"] = "补查独立解出新题的表现"
    engine.respond.return_value = DialogueReply.model_validate(reply)
    assert client.post(PATH + "/dialogues", json=EXAMPLE["request"]).json() == reply
    saved = client.get(PATH).json()
    assert saved["dialogues"][0]["response"] == reply
    assert saved["task"] is None


@pytest.mark.parametrize("version", ["condition_version", "graph_version"])
def test_context_changed_during_b_call_rejects_late_reply(api, version):
    client, engine = api
    entered, release = threading.Event(), threading.Event()

    async def slow(snapshot, request):
        entered.set()
        assert await asyncio.to_thread(release.wait, 5)
        return DialogueReply.model_validate(EXAMPLE["response"])

    engine.respond.side_effect = slow
    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(client.post, PATH + "/dialogues", json=EXAMPLE["request"])
        try:
            assert entered.wait(5)
            if version == "condition_version":
                changed = client.post(PATH + "/conditions", json={
                    "conditions": {"目标": "理解"}, "base_condition_version": SNAPSHOT.condition_version,
                })
                assert changed.status_code == 200
            else:
                store.update(SNAPSHOT.id, lambda snapshot: setattr(snapshot, version, snapshot.graph_version + 1))
            expected = client.get(PATH).json()
        finally:
            release.set()
        assert pending.result().status_code == 409
    assert client.get(PATH).json() == expected
    assert expected["dialogues"] == []


def test_concurrent_dialogues_append_without_losing_either_turn(api):
    client, engine = api
    both_called = threading.Barrier(2)

    async def respond(snapshot, request):
        await asyncio.to_thread(both_called.wait, 5)
        return DialogueReply(reply="回复：" + request.message, intent="explain", citations=[])

    engine.respond.side_effect = respond

    def submit(message):
        return client.post(PATH + "/dialogues", json={**EXAMPLE["request"], "message": message})

    with ThreadPoolExecutor(2) as pool:
        assert [response.status_code for response in pool.map(submit, ["问题一", "问题二"])] == [200, 200]
    saved = client.get(PATH).json()
    assert {turn["request"]["message"] for turn in saved["dialogues"]} == {"问题一", "问题二"}
    assert len({turn["id"] for turn in saved["dialogues"]}) == 2
    for turn in saved["dialogues"]:
        assert turn["response"]["reply"] == "回复：" + turn["request"]["message"]


def test_engine_cannot_mutate_the_persisted_context_or_request(api):
    client, engine = api
    before = client.get(PATH).json()

    async def respond(snapshot, request):
        snapshot.sources.clear()
        snapshot.nodes.clear()
        request.node_id = "unknown"
        request.graph_version += 1
        return DialogueReply.model_validate(EXAMPLE["response"])

    engine.respond.side_effect = respond
    assert client.post(PATH + "/dialogues", json=EXAMPLE["request"]).status_code == 200
    saved = client.get(PATH).json()
    assert saved["sources"] == before["sources"] and saved["nodes"] == before["nodes"]
    assert saved["dialogues"][0]["request"] == EXAMPLE["request"]


def test_legacy_snapshot_and_messages_survive_new_history_field(api):
    client, _ = api
    legacy = json.loads((EXAMPLES / "exploration.json").read_text())
    legacy["id"] = "legacy"
    legacy["task"] = None
    legacy["messages"] = [{"text": "历史追问", "node_id": "p1", "condition_version": 2}]
    assert "dialogues" not in legacy
    with store.connection() as db:
        db.execute("INSERT INTO explorations VALUES (?, ?)", (legacy["id"], json.dumps(legacy)))
    path = "/api/v1/explorations/legacy"
    restored = client.get(path).json()
    assert restored["dialogues"] == [] and restored["messages"] == legacy["messages"]
    assert client.post(path + "/dialogues", json=EXAMPLE["request"]).status_code == 200
    restored = client.get(path).json()
    assert len(restored["dialogues"]) == 1 and restored["messages"] == legacy["messages"]
