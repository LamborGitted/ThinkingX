import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from apps.api import dialogues, explorations, store
from apps.api.main import app
from apps.api.sources.fixture import EXAMPLES
from contracts.models import DialogueCitation, DialogueReply, Exploration
from research.dialogue import actionable_unsupported
from research.dialogue_context import CONTEXT_CHAR_LIMIT

EXAMPLE = json.loads((EXAMPLES / "dialogue.json").read_text(encoding="utf-8"))
SNAPSHOT = Exploration.model_validate_json((EXAMPLES / "exploration.json").read_bytes())
PATH = f"/api/v1/explorations/{SNAPSHOT.id}"


def test_reviewer_explanations_are_not_treated_as_unsupported_claims():
    claims = [
        "回答把作者经验扩大成了普遍效果。",
        "这一条不算 unsupported，因为回答明确标注了二手转述。",
        "这不是 unsupported 的结论。",
        "回答写出“只能说明个案”，不列为 unsupported。",
    ]

    assert actionable_unsupported(claims) == ["回答把作者经验扩大成了普遍效果。"]


@pytest.fixture
def api(tmp_path, monkeypatch, restart_api):
    monkeypatch.setenv("PRISM_DB_PATH", str(tmp_path / "prism.db"))
    engine = SimpleNamespace(respond=AsyncMock(return_value=DialogueReply.model_validate(EXAMPLE["response"])))
    app.dependency_overrides[dialogues.get_dialogue_engine] = lambda: engine
    try:
        client = restart_api()
        store.save_new(SNAPSHOT.model_copy(update={"task": None}))
        yield client, engine
    finally:
        app.dependency_overrides.pop(dialogues.get_dialogue_engine, None)


@pytest.mark.parametrize("node_id", ["p1", None])
def test_dialogue_round_trip_context_and_persistent_history(api, node_id, restart_api):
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
    assert restart_api().get(PATH).json() == after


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


def test_unconfigured_b_returns_503_without_partial_history(api, monkeypatch):
    monkeypatch.delenv("PRISM_MODEL_API_KEY", raising=False)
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
    {**EXAMPLE["response"], "research_goal": "这是解释，不应有补查目标"},
    {**EXAMPLE["response"], "intent": "research", "research_goal": "查" * 2001},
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


@pytest.fixture
def model_api(api, monkeypatch):
    client, _ = api
    app.dependency_overrides.pop(dialogues.get_dialogue_engine)
    monkeypatch.setenv("PRISM_MODEL_BASE_URL", "https://model.invalid/v1")
    monkeypatch.setenv("PRISM_MODEL_API_KEY", "test-only")
    monkeypatch.setenv("PRISM_MODEL_NAME", "fixture-model")
    monkeypatch.delenv("PRISM_MODEL_REASONING_EFFORT", raising=False)

    def script_model(*replies):
        responses = iter(replies)
        received = []

        def handle(request):
            assert request.url == "https://model.invalid/v1/chat/completions"
            assert request.headers["Authorization"] == "Bearer test-only"
            payload = json.loads(request.content)
            assert payload["model"] == "fixture-model"
            assert payload["response_format"] == {"type": "json_object"}
            received.append(payload["messages"])
            content = json.dumps(next(responses), ensure_ascii=False)
            return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

        async def model_client():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
                yield http

        app.dependency_overrides[dialogues.client] = model_client
        app.dependency_overrides[explorations.client] = model_client
        return received

    try:
        yield client, script_model
    finally:
        app.dependency_overrides.pop(dialogues.client, None)
        app.dependency_overrides.pop(explorations.client, None)


SUPPORTED = {"unsupported_claims": []}


def test_default_b04_answers_with_context_and_saves_all_three_intents(model_api, restart_api):
    client, script_model = model_api
    explain = EXAMPLE["response"]
    compare = {
        **explain, "intent": "compare",
        "reply": "材料支持做完题后的复盘，独立解出下一题需要另外的证据。",
    }
    research = {
        "reply": "需要补查独立解题表现。", "intent": "research",
        "citations": [], "research_goal": "高中生用 AI 提示复盘后独立解新题的表现",
    }
    calls = script_model(explain, SUPPORTED, compare, SUPPORTED, research, SUPPORTED)
    assert client.post(PATH + "/messages", json={"text": "之前在讨论复盘"}).status_code == 200
    requests = [
        {**EXAMPLE["request"], "message": "这里为什么不适用？"},
        {**EXAMPLE["request"], "node_id": None, "message": "比较复盘和独立解新题"},
        {**EXAMPLE["request"], "message": "补查一下刚才说的证据缺口"},
    ]

    for request, expected in zip(requests, (explain, compare, research), strict=True):
        response = client.post(PATH + "/dialogues", json=request)
        assert response.status_code == 200
        assert response.json() == expected

    first = json.loads(calls[0][1]["content"])
    assert {key: first[key] for key in requests[0]} == requests[0]
    assert first["question"] == SNAPSHOT.question
    assert first["conditions"] == SNAPSHOT.conditions
    assert {node["id"]: node for node in first["nodes"]} == {
        node.id: node.model_dump() for node in SNAPSHOT.nodes
    }
    assert {edge["id"]: edge for edge in first["edges"]} == {
        edge.id: edge.model_dump() for edge in SNAPSHOT.edges
    }
    assert first["sources"][0]["text"] == SNAPSHOT.sources[0].text
    assert first["messages"][0]["text"] == "之前在讨论复盘"
    assert first["dialogues"] == []
    last = json.loads(calls[4][1]["content"])
    assert last["dialogues"] == [
        {"request": requests[0], "response": explain},
        {"request": requests[1], "response": compare},
    ]

    saved = restart_api().get(PATH).json()
    assert [turn["response"] for turn in saved["dialogues"]] == [explain, compare, research]
    assert saved["task"] is None


@pytest.mark.parametrize("recover", [True, False])
def test_default_b04_retries_unverified_quotes_and_never_saves_failed_reply(model_api, recover):
    client, script_model = model_api
    bad_quote = {
        **EXAMPLE["response"],
        "citations": [{"source_id": "fixture:notes-01", "quote": "材料没有这段话"}],
    }
    unknown_source = {
        **EXAMPLE["response"],
        "citations": [{"source_id": "missing", "quote": bad_quote["citations"][0]["quote"]}],
    }
    replies = [EXAMPLE["response"], SUPPORTED] if recover else [unknown_source]
    calls = script_model(bad_quote, *replies)
    response = client.post(PATH + "/dialogues", json=EXAMPLE["request"])
    assert response.status_code == (200 if recover else 502)
    assert len(calls) == (3 if recover else 2)
    assert "引用编号或原句" in calls[1][-1]["content"]
    saved = client.get(PATH).json()["dialogues"]
    assert [turn["response"] for turn in saved] == ([EXAMPLE["response"]] if recover else [])


def test_dialogue_citation_retry_names_the_source_and_shows_the_bad_quote(model_api):
    client, script_model = model_api
    bad_quote = {
        **EXAMPLE["response"],
        "citations": [{"source_id": "fixture:notes-01", "quote": "材料没有这段话"}],
    }
    calls = script_model(bad_quote, bad_quote)

    response = client.post(PATH + "/dialogues", json=EXAMPLE["request"])

    assert response.status_code == 502
    retry = calls[1][-1]["content"]
    assert "fixture:notes-01" in retry
    assert "材料没有这段话" in retry
    assert "逐字" in retry
    assert calls[1][-2]["role"] == "assistant"
    assert "材料没有这段话" in calls[1][-2]["content"]


@pytest.mark.parametrize(("intent", "goal"), [
    ("research", None),
    ("research", " \n "),
    ("research", "查" * 2001),
    ("explain", "查独立解题表现"),
    ("compare", "查独立解题表现"),
])
def test_default_b04_retries_invalid_goals_without_saving(model_api, intent, goal):
    client, script_model = model_api
    invalid = {**EXAMPLE["response"], "intent": intent, "research_goal": goal}
    calls = script_model(invalid, invalid)

    response = client.post(PATH + "/dialogues", json=EXAMPLE["request"])

    assert response.status_code == 502
    assert len(calls) == 2
    assert "上次输出校验失败" in calls[1][-1]["content"]
    assert client.get(PATH).json()["dialogues"] == []


def test_default_b04_returns_trimmed_goal_that_the_tasks_endpoint_accepts(model_api, monkeypatch):
    client, script_model = model_api
    goal = "高中生独立解题" + "查" * (2000 - len("高中生独立解题"))
    research = {
        "reply": "需要补查独立解题表现。", "intent": "research",
        "citations": [], "research_goal": f"  {goal} \n",
    }
    calls = script_model(research, SUPPORTED)
    monkeypatch.setattr(explorations, "research", AsyncMock())

    response = client.post(PATH + "/dialogues", json=EXAMPLE["request"])

    assert response.status_code == 200
    assert response.json()["research_goal"] == goal
    review = json.loads(calls[1][1]["content"])
    assert review["citations"] == []
    task = client.post(PATH + "/tasks", json={
        "query": response.json()["research_goal"],
        "base_condition_version": SNAPSHOT.condition_version,
    })
    assert task.status_code == 202
    assert task.json()["task"]["query"] == goal


@pytest.mark.parametrize("recover", [True, False])
def test_real_quote_cannot_support_an_invented_effect(model_api, recover):
    client, script_model = model_api
    inflated = {
        **EXAMPLE["response"], "reply": "这段材料证明独立解题成绩翻倍。",
    }
    rejected = {"unsupported_claims": ["引用只描述错题复盘，没有测量独立解题成绩。"]}
    corrected = EXAMPLE["response"] if recover else inflated
    calls = script_model(inflated, rejected, corrected, SUPPORTED if recover else rejected)

    response = client.post(PATH + "/dialogues", json=EXAMPLE["request"])

    assert response.status_code == (200 if recover else 502)
    assert len(calls) == 4
    review = json.loads(calls[1][1]["content"])
    assert review["reply"] == inflated["reply"]
    citation = review["citations"][0]
    assert citation["source_id"] == inflated["citations"][0]["source_id"]
    assert citation["quote"] == inflated["citations"][0]["quote"]
    assert citation["passages"] == [SNAPSHOT.sources[0].text]
    correction = calls[2][-1]["content"]
    assert "缺少引用支持" in correction
    assert inflated["reply"] in correction
    assert rejected["unsupported_claims"][0] in correction
    saved = client.get(PATH).json()["dialogues"]
    assert [turn["response"] for turn in saved] == ([EXAMPLE["response"]] if recover else [])


def test_default_b04_keeps_selected_node_and_its_evidence_in_large_snapshot(model_api):
    client, script_model = model_api
    calls = script_model(EXAMPLE["response"], SUPPORTED)

    def enlarge(snapshot):
        noise = '无关材料的引号"和换行\n' * 900
        original_source = snapshot.sources[0]
        unrelated_sources = [
            original_source.model_copy(update={"id": f"noise{index}", "text": noise})
            for index in range(45)
        ]
        unrelated_nodes = [
            snapshot.nodes[1].model_copy(update={
                "id": f"noise-node{index}", "source_ids": [source.id], "text": noise,
            })
            for index, source in enumerate(unrelated_sources)
        ]
        snapshot.nodes[:0] = unrelated_nodes
        snapshot.sources[:0] = unrelated_sources

    store.update(SNAPSHOT.id, enlarge)
    request = {**EXAMPLE["request"], "message": "这里为什么不适用？"}

    response = client.post(PATH + "/dialogues", json=request)

    assert response.status_code == 200
    serialized = calls[0][1]["content"]
    assert len(serialized) <= CONTEXT_CHAR_LIMIT
    context = json.loads(serialized)
    assert context["question"] == SNAPSHOT.question
    assert context["message"] == request["message"]
    assert context["conditions"] == SNAPSHOT.conditions
    assert context["node_id"] == request["node_id"]
    assert context["nodes"][0] == SNAPSHOT.nodes[-1].model_dump()
    assert context["sources"][0]["id"] == SNAPSHOT.sources[0].id
    assert context["sources"][0]["text"] == SNAPSHOT.sources[0].text
    assert any(edge["id"] == "e2" for edge in context["edges"])
    assert len(context["sources"]) < 46
    assert len(context["nodes"]) < 48


def test_reviewer_sees_distinct_contexts_for_the_same_fragment(model_api):
    client, script_model = model_api
    quote = "独立解题成绩翻倍"
    positive_text = "报告讨论的是本组学生。原作者明确确认独立解题成绩翻倍。结论只覆盖该组。"
    negative_text = "报告讨论的是同一组学生。原作者明确否认独立解题成绩翻倍。对照数据未见提升。"
    positive = SNAPSHOT.sources[0].model_copy(update={"id": "fixture:positive", "text": positive_text})
    negative = SNAPSHOT.sources[0].model_copy(update={"id": "fixture:negative", "text": negative_text})
    store.update(SNAPSHOT.id, lambda snapshot: snapshot.sources.extend([positive, negative]))
    mistaken = {
        **EXAMPLE["response"], "reply": "两份材料都证实独立解题成绩翻倍。",
        "citations": [{"source_id": source.id, "quote": quote} for source in (positive, negative)],
    }
    rejected = {"unsupported_claims": ["否定成绩翻倍的材料不能支持两份材料都证实翻倍"]}
    calls = script_model(mistaken, rejected, mistaken, rejected)

    response = client.post(PATH + "/dialogues", json=EXAMPLE["request"])

    assert response.status_code == 502
    assert len(calls) == 4
    serialized = calls[1][1]["content"]
    assert len(serialized) <= CONTEXT_CHAR_LIMIT
    citations = json.loads(serialized)["citations"]
    assert [citation["quote"] for citation in citations] == [quote, quote]
    assert {citation["source_id"]: citation["passages"] for citation in citations} == {
        positive.id: [positive_text],
        negative.id: [negative_text],
    }
    assert client.get(PATH).json()["dialogues"] == []


def test_selected_source_keeps_relevant_quote_beyond_5000_characters(model_api):
    client, script_model = model_api
    original = SNAPSHOT.sources[0]
    prefix = "这段目录只列出采访时间地点。" * 420
    quote = "撤去提示后，学生独立解出了四道新题。"
    text = prefix + "\n\n" + "研究员另外记录了无提示环节。" + quote + "仅观察了这一组学生。"
    assert text.index(quote) > 5000

    def add_long_source(snapshot):
        snapshot.nodes[-1].text = "撤去提示后的独立解题表现如何？"
        snapshot.sources[0] = original.model_copy(update={"text": text, "text_scope": "full_text"})

    store.update(SNAPSHOT.id, add_long_source)
    answer = {
        **EXAMPLE["response"], "reply": "撤去提示后，这组学生独立解出了四道新题。",
        "citations": [{"source_id": original.id, "quote": quote}],
    }
    calls = script_model(answer, SUPPORTED)
    request = {**EXAMPLE["request"], "message": "这里的独立解题表现是怎样的？"}

    response = client.post(PATH + "/dialogues", json=request)

    assert response.status_code == 200
    assert response.json() == answer
    serialized = calls[0][1]["content"]
    assert len(serialized) <= CONTEXT_CHAR_LIMIT
    source = json.loads(serialized)["sources"][0]
    assert source["id"] == original.id
    assert source["text_scope"] == "excerpt"
    assert quote in source["text"]
    reviewed = json.loads(calls[1][1]["content"])["citations"][0]
    assert reviewed["text_scope"] == "full_text"
    assert reviewed["passages"] == ["研究员另外记录了无提示环节。" + quote + "仅观察了这一组学生。"]
    assert client.get(PATH).json()["dialogues"][0]["response"] == answer


def test_condition_budget_keeps_late_restriction_and_marks_incomplete_context(model_api):
    client, script_model = model_api
    conditions = {f"背景{index}": "材料" * 444 for index in range(4)}
    assert len(json.dumps(conditions, ensure_ascii=False)) <= 3600
    conditions["工具限制"] = "禁止使用 AI"
    assert len(json.dumps(conditions, ensure_ascii=False)) > 3600

    store.update(SNAPSHOT.id, lambda snapshot: setattr(snapshot, "conditions", conditions))
    mistaken = {**EXAMPLE["response"], "reply": "综合全部条件，这个 AI 方法一定适用。"}
    rejected = {"unsupported_claims": ["条件不完整且可见条件禁止使用 AI，无法断言一定适用"]}
    calls = script_model(mistaken, rejected, mistaken, rejected)

    response = client.post(PATH + "/dialogues", json={
        **EXAMPLE["request"], "message": "这里的 AI 方法是否适用？",
    })

    assert response.status_code == 502
    assert len(calls) == 4
    generation, review = (json.loads(call[1]["content"]) for call in calls[:2])
    assert generation["conditions"]["工具限制"] == "禁止使用 AI"
    assert generation["condition_status"]["truncated"] > 0
    assert review["conditions"] == generation["conditions"]
    assert review["condition_status"] == generation["condition_status"]
    assert client.get(PATH).json()["dialogues"] == []


def test_followup_keeps_latest_question_and_answer_when_history_needs_truncation(model_api):
    client, script_model = model_api
    earliest = {**EXAMPLE["response"], "reply": "较早一轮关注错题本。"}
    latest_message = "最新一轮的问题是怎样记录复盘步骤？" + "补充背景" * 850 + "还要单独看独立解题表现。"
    latest = {
        **EXAMPLE["response"],
        "reply": "最新一轮先谈提示复盘。" + "背景说明" * 1000 + "总结是分开记录提示和独立作答。",
    }
    followup = {**EXAMPLE["response"], "reply": "刚才谈的是提示复盘和独立作答分开记录。"}
    calls = script_model(earliest, SUPPORTED, latest, SUPPORTED, followup, SUPPORTED)

    for message in ("之前关注哪项内容？", latest_message, "刚才说的是什么？"):
        response = client.post(PATH + "/dialogues", json={**EXAMPLE["request"], "message": message})
        assert response.status_code == 200

    serialized = calls[4][1]["content"]
    assert len(serialized) <= CONTEXT_CHAR_LIMIT
    generation = json.loads(serialized)
    assert generation["message"] == "刚才说的是什么？"
    earlier_turn, latest_turn = generation["dialogues"]
    assert earlier_turn["response"] == earliest
    assert latest_turn["truncated"] is True
    assert "最新一轮的问题" in latest_turn["request"]["message"]
    assert "单独看独立解题表现" in latest_turn["request"]["message"]
    assert "最新一轮先谈提示复盘" in latest_turn["response"]["reply"]
    assert "分开记录提示和独立作答" in latest_turn["response"]["reply"]


def test_quote_context_above_review_budget_retries_without_saving(model_api):
    client, script_model = model_api
    quote = "这里记录了独立解题表现。"
    original = SNAPSHOT.sources[0]
    long_text = ("x" * CONTEXT_CHAR_LIMIT) + quote
    store.update(SNAPSHOT.id, lambda snapshot: setattr(snapshot.sources[0], "text", long_text))
    answer = {
        **EXAMPLE["response"], "reply": "材料记录了独立解题表现。",
        "citations": [{"source_id": original.id, "quote": quote}],
    }
    calls = script_model(answer, answer)

    response = client.post(PATH + "/dialogues", json={**EXAMPLE["request"], "message": quote})

    assert response.status_code == 502
    assert len(calls) == 2
    assert "原文语境超出审核预算" in calls[1][-1]["content"]
    assert client.get(PATH).json()["dialogues"] == []


def test_same_comparison_uses_late_evidence_with_or_without_a_selected_node(model_api):
    client, script_model = model_api
    original = SNAPSHOT.sources[0]
    quote = "用提示小组独立完成三题，全程不用提示小组独立完成两题。"
    prefix = ("这段只记录采访时间地点。" * 500)[:5893] + "。"
    text = prefix + quote
    assert text.index(quote) == 5894

    def add_comparison_source(snapshot):
        snapshot.question = "使用提示和不用提示时，独立解题表现有什么差别？"
        snapshot.nodes[-1].text = "用提示和全程不用提示时的独立解题表现有什么差别？"
        snapshot.sources[0] = original.model_copy(update={"text": text})

    store.update(SNAPSHOT.id, add_comparison_source)
    comparison = {
        **EXAMPLE["response"],
        "intent": "compare",
        "reply": "在这份记录中，用提示小组独立完成三题，全程不用提示小组完成两题。",
        "citations": [{"source_id": original.id, "quote": quote}],
    }
    calls = script_model(comparison, SUPPORTED, comparison, SUPPORTED)
    message = "对照用提示与全程不用提示的小组，两组各自独立完成了几道题？"
    for node_id in ("p1", None):
        response = client.post(PATH + "/dialogues", json={
            **EXAMPLE["request"], "node_id": node_id, "message": message,
        })
        assert response.status_code == 200
        assert response.json() == comparison

    assert len(calls) == 4
    for call_index, node_id in ((0, "p1"), (2, None)):
        serialized = calls[call_index][1]["content"]
        assert len(serialized) <= CONTEXT_CHAR_LIMIT
        generation = json.loads(serialized)
        assert generation["node_id"] == node_id
        assert generation["message"] == message
        assert any(source["id"] == original.id and quote in source["text"] for source in generation["sources"])
    assert [turn["response"] for turn in client.get(PATH).json()["dialogues"]] == [comparison, comparison]


def test_reviewer_keeps_confirmation_and_retraction_at_paragraph_start(model_api):
    client, script_model = model_api
    quote = "初稿的结论是独立解题成绩翻倍。"
    shared_text = "下面抄录原报告的讨论段。统计表按同一口径整理。" + quote + "样本均来自同一所学校。"
    confirmed = "发布说明确认了这个结论。" + shared_text
    retracted = "发布说明撤回了这个结论。" + shared_text
    before = "前一段是调查日期。"
    after = "后一段是作者介绍。"
    sources = [
        SNAPSHOT.sources[0].model_copy(update={
            "id": source_id, "text": "\n\n".join((before, paragraph, after)),
        })
        for source_id, paragraph in (("fixture:confirmed", confirmed), ("fixture:retracted", retracted))
    ]
    store.update(SNAPSHOT.id, lambda snapshot: snapshot.sources.extend(sources))
    mistaken = {
        **EXAMPLE["response"], "reply": "两份材料都确认独立解题成绩翻倍。",
        "citations": [{"source_id": source.id, "quote": quote} for source in sources],
    }
    rejected = {"unsupported_claims": ["第二份材料在段首撤回了初稿结论。"]}
    calls = script_model(mistaken, rejected, mistaken, rejected)

    response = client.post(PATH + "/dialogues", json=EXAMPLE["request"])

    assert response.status_code == 502
    assert len(calls) == 4
    for index in (1, 3):
        serialized = calls[index][1]["content"]
        assert len(serialized) <= CONTEXT_CHAR_LIMIT
        review = json.loads(serialized)
        assert [citation["quote"] for citation in review["citations"]] == [quote, quote]
        assert [citation["passages"] for citation in review["citations"]] == [[confirmed], [retracted]]
        assert [citation["context_incomplete"] for citation in review["citations"]] == [False, False]
    assert client.get(PATH).json()["dialogues"] == []


def test_reviewer_marks_incomplete_paragraph_when_only_local_context_fits(model_api):
    client, script_model = model_api
    original = SNAPSHOT.sources[0]
    quote = "这里记录了独立解题表现。"
    local = "旁边另列采集日期。" + quote + "这里只覆盖同一组学生。"
    store.update(
        SNAPSHOT.id, lambda snapshot: setattr(snapshot.sources[0], "text", "x" * CONTEXT_CHAR_LIMIT + "。" + local),
    )
    answer = {
        **EXAMPLE["response"], "reply": "材料的可见片段记录了这一组学生的独立解题表现。",
        "citations": [{"source_id": original.id, "quote": quote}],
    }
    calls = script_model(answer, SUPPORTED)

    response = client.post(PATH + "/dialogues", json={**EXAMPLE["request"], "message": quote})

    assert response.status_code == 200
    serialized = calls[1][1]["content"]
    assert len(serialized) <= CONTEXT_CHAR_LIMIT
    evidence = json.loads(serialized)["citations"][0]
    assert evidence["context_incomplete"] is True
    assert evidence["passages"] == [local]


def test_truncated_permission_is_identified_by_field_in_generation_and_review(model_api):
    client, script_model = model_api
    rule = "允许使用 AI。" + "这是练习阶段说明。" * 130 + "计分阶段禁止使用 AI。"
    conditions = {
        "工具规则": rule,
        "题型": "独立解题",
        **{f"背景{index}": "背景资料" * (350 + index) for index in range(4)},
    }
    script_model({
        "applicable_node_ids": [],
        "review": [{"node_id": node.id, "reason": "适用范围待核对。"} for node in SNAPSHOT.nodes if node.kind != "question"],
        "search_directions": [{"query": "计分阶段 AI 使用规则", "reason": "补充计分阶段的规则。"}],
    })
    changed = client.post(PATH + "/conditions", json={
        "conditions": conditions, "base_condition_version": SNAPSHOT.condition_version,
    })
    assert changed.status_code == 200
    assert changed.json()["conditions"]["工具规则"].endswith("计分阶段禁止使用 AI。")
    mistaken = {
        **EXAMPLE["response"], "reply": "计分阶段允许使用 AI。", "citations": [],
    }
    corrected = {
        **mistaken, "reply": "「工具规则」只看到了前缀，无法据此确认计分阶段是否允许使用 AI。",
    }
    rejected = {"unsupported_claims": ["工具规则已截断，前缀许可不足以判断计分阶段。"]}
    calls = script_model(mistaken, rejected, corrected, SUPPORTED)

    response = client.post(PATH + "/dialogues", json={
        **EXAMPLE["request"],
        "condition_version": changed.json()["condition_version"],
        "graph_version": changed.json()["graph_version"],
        "message": "计分阶段允许使用 AI 吗？",
    })

    assert response.status_code == 200
    assert response.json() == corrected
    assert len(calls) == 4
    generation, review = (json.loads(call[1]["content"]) for call in calls[:2])
    visible_rule = generation["conditions"]["工具规则"]
    assert visible_rule.startswith("允许使用 AI。")
    assert "计分阶段禁止使用 AI" not in visible_rule
    assert generation["condition_status"]["fields"]["工具规则"] == "truncated"
    assert generation["condition_status"]["fields"]["背景3"] == "omitted"
    assert "背景3" not in generation["conditions"]
    assert generation["conditions"] == review["conditions"]
    assert generation["condition_status"] == review["condition_status"]
    assert [turn["response"] for turn in client.get(PATH).json()["dialogues"]] == [corrected]


@pytest.mark.parametrize("target_first", [True, False])
def test_topic_question_prioritizes_relevant_source_before_budget(model_api, target_first):
    client, script_model = model_api
    original = SNAPSHOT.sources[0]
    noise = [
        original.model_copy(update={"id": f"noise{i}", "text": "访谈记录日期。" * 210})
        for i in range(18)
    ]
    quote = "提示组和对照组的独立解题正确率分别为六成和七成。"
    target = original.model_copy(update={"id": "comparison", "text": "观察统计。" * 285 + quote})
    sources = [target, *noise] if target_first else [*noise, target]
    store.update(SNAPSHOT.id, lambda snapshot: snapshot.sources.extend(sources))
    answer = {
        "reply": quote, "intent": "compare",
        "citations": [{"source_id": target.id, "quote": quote}],
    }
    calls = script_model(answer, SUPPORTED)
    response = client.post(PATH + "/dialogues", json={
        **EXAMPLE["request"], "node_id": None, "message": "比较提示组和对照组的独立解题正确率",
    })
    assert response.status_code == 200
    context = json.loads(calls[0][1]["content"])
    assert context["sources"][0]["id"] == target.id
    assert len(context["sources"]) < len(sources)
