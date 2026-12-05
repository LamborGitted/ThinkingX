import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from contracts.models import Exploration, GraphPatch, Source, Task
from research.conditions import ConditionImpact, ReviewItem, SearchDirection, analyze_condition_change
from research.extract import ExtractionError
from research.followup import MAX_NEW_SOURCES, MAX_SEARCHES, SupplementResearch, search_new_sources


EXAMPLE = Path(__file__).resolve().parents[1] / "contracts" / "examples" / "exploration.json"


def snapshot() -> Exploration:
    return Exploration.model_validate_json(EXAMPLE.read_bytes())


def new_source(index: int) -> Source:
    return Source(
        id=f"fixture:followup-{index}", provider="fixture", title="考前复盘",
        author=None, url=None, text="考前先限时重做错题，再对照提示定位遗漏步骤。",
        text_scope="excerpt",
    )


def test_condition_changes_compare_old_and_new_and_keep_original_review():
    initial = snapshot()
    new_values = {"学习目标": "考前查漏补缺", "时间": "30 分钟"}
    valid = {
        "applicable_node_ids": ["c1"],
        "review": [{"node_id": "p1", "reason": "独立解题的长期目标换成考前短期复盘。"}],
        "search_directions": [{"query": "高中生 考前 AI 错题复盘", "reason": "补查有限复习时间内的学习方法。"}],
    }
    invalid = {**valid, "applicable_node_ids": ["c1", "p1"], "review": []}
    model = AsyncMock(side_effect=[json.dumps(invalid), json.dumps(valid)])
    impact = asyncio.run(analyze_condition_change(initial, new_values, model))
    assert impact.review[0].node_id == "p1"
    assert impact.search_directions[0].query == "高中生 考前 AI 错题复盘"
    payload = json.loads(model.await_args_list[0].args[0][1]["content"])
    assert payload["changes"] == {
        "学习目标": {"before": "独立解题", "after": "考前查漏补缺"},
        "使用方式": {"before": "先尝试，再看提示", "after": None},
        "时间": {"before": None, "after": "30 分钟"},
    }
    assert {point["id"] for point in payload["points"]} == {"c1", "p1"}
    assert model.await_count == 2


def test_condition_comparison_skips_model_if_unchanged():
    initial = snapshot()
    model = AsyncMock()
    impact = asyncio.run(analyze_condition_change(initial, dict(initial.conditions), model))
    assert impact == ConditionImpact(applicable_node_ids=[], review=[], search_directions=[])
    model.assert_not_awaited()


def test_condition_analysis_receives_cited_scope_found_only_in_source_text():
    initial = snapshot()
    scope = "此方法仅在高一学生连续训练四周、独立做完题再看提示时验证过。"
    cited = initial.sources[0]
    cited.text = "这段记录没有提供试验细节。" * 260 + cited.text + scope
    initial.sources.append(new_source(1))
    conditions = {**initial.conditions, "学习目标": "连续训练四周后的解题能力", "人群": "初中生"}

    async def model(messages):
        payload = json.loads(messages[1]["content"])
        assert all(scope not in point["text"] for point in payload["points"])
        assert payload["points"][0]["source_ids"] == [cited.id]
        assert [source["id"] for source in payload["sources"]] == [cited.id]
        assert scope in payload["sources"][0]["text"]
        assert len(payload["sources"][0]["text"]) < len(cited.text)
        return json.dumps({
            "applicable_node_ids": [],
            "review": [
                {"node_id": "c1", "reason": "原文只验证了高一人群，初中生需要复查。"},
                {"node_id": "p1", "reason": "原推断尚待验证。"},
            ],
            "search_directions": [{"query": "初中生 独立解题 提示", "reason": "补齐初中人群的证据。"}],
        })

    result = asyncio.run(analyze_condition_change(initial, conditions, model))
    assert result.review[0].reason == "原文只验证了高一人群，初中生需要复查。"


def test_research_preserves_patch_versions_and_adds_only_cited_sources():
    initial = snapshot()
    task = Task(id="followup", query="考前 AI 错题复盘", status="running", condition_version=initial.condition_version)
    new = new_source(1)
    unused = new_source(2)
    search = SimpleNamespace(search=AsyncMock(side_effect=[[initial.sources[0], new], [new, unused]]))
    impact = ConditionImpact(
        applicable_node_ids=["c1"],
        review=[ReviewItem(node_id="p1", reason="需要复查短期条件。")],
        search_directions=[
            SearchDirection(query=task.query, reason="优先验证考前错题。"),
            SearchDirection(query="高中 限时错题复盘", reason="补查限时效果。"),
        ],
    )

    async def model(messages):
        payload = json.loads(messages[1]["content"])
        if "candidates" not in payload:
            return json.dumps({"points": [{
                "kind": "evidence", "basis": "source", "text": "有学习者先限时重做错题，再用提示定位遗漏。",
                "citations": [{"source_id": new.id, "quote": new.text}],
            }]})
        node_id = payload["candidates"][0]["id"]
        return json.dumps({
            "add_node_ids": [node_id],
            "links": [
                {"origin": node_id, "target": "c1", "kind": "supports"},
                {"origin": "c1", "target": node_id, "kind": "supports"},
                {"origin": node_id, "target": "unknown", "kind": "qualifies"},
                {"origin": "c1", "target": "q1", "kind": "addresses"},
            ],
        })

    events = []
    patch = asyncio.run(SupplementResearch(model, impact=impact).propose(
        initial, task, search, lambda: False,
        progress=lambda phase, percent, message: events.append((phase, percent, message)),
    ))
    assert GraphPatch.model_validate_json(patch.model_dump_json()) == patch
    assert patch.exploration_id == initial.id
    assert patch.task_id == task.id
    assert patch.condition_version == task.condition_version
    assert patch.base_graph_version == initial.graph_version
    assert patch.add_sources == [new]
    assert patch.add_nodes[0].source_ids == [new.id]
    assert len(patch.add_edges) == 1
    assert patch.add_edges[0].origin == patch.add_nodes[0].id
    assert patch.add_edges[0].target == "c1"
    assert patch.review_node_ids == ["p1"]
    assert "需要复查短期条件" in patch.reason
    assert patch.summary == "本轮新增 1 条观点、1 条关系"
    assert patch.review_reasons == ["需要复查短期条件。"]
    assert [event[0] for event in events] == ["searching", "extracting", "linking", "saving"]
    assert events[-1][1] == 92
    assert [call.args[0] for call in search.search.await_args_list] == [task.query, "高中 限时错题复盘"]
    assert search.search.await_count == MAX_SEARCHES


def test_matching_new_candidates_combine_citations_before_addition():
    initial = snapshot()
    task = Task(id="followup", query="考前复盘", status="running", condition_version=initial.condition_version)
    sources = [new_source(1), new_source(2)]
    search = SimpleNamespace(search=AsyncMock(return_value=sources))

    async def model(messages):
        payload = json.loads(messages[1]["content"])
        if "candidates" in payload:
            candidate, = payload["candidates"]
            assert candidate["source_ids"] == [source.id for source in sources]
            return json.dumps({"add_node_ids": [candidate["id"]], "links": []})
        return json.dumps({"points": [
            {"kind": "evidence", "basis": "source", "text": source.text,
             "citations": [{"source_id": source.id, "quote": source.text}]}
            for source in sources
        ]})

    patch = asyncio.run(SupplementResearch(model).propose(initial, task, search, lambda: False))
    assert patch.add_sources == sources
    node, = patch.add_nodes
    assert node.source_ids == [source.id for source in sources]
    assert not patch.attach_sources


@pytest.mark.parametrize("duplicate", [False, True])
def test_empty_and_repeat_searches_are_distinguishable(duplicate):
    initial = snapshot()
    search = SimpleNamespace(search=AsyncMock(return_value=initial.sources if duplicate else []))
    model = AsyncMock()
    task = Task(id="empty", query="空结果", status="running", condition_version=initial.condition_version)
    patch = asyncio.run(SupplementResearch(model).propose(initial, task, search, lambda: False))
    assert not patch.add_sources and not patch.add_nodes and not patch.add_edges
    assert ("均已存在" if duplicate else "没有返回材料") in patch.reason
    model.assert_not_awaited()


def test_new_source_budget_is_enforced_even_if_adapter_returns_too_many():
    search = SimpleNamespace(search=AsyncMock(return_value=[new_source(i) for i in range(MAX_NEW_SOURCES + 2)]))
    found, reason = asyncio.run(search_new_sources(search, ["one", "two", "three"], set(), lambda: False))
    assert len(found) == MAX_NEW_SOURCES
    assert "达到本轮检索预算" in reason
    search.search.assert_awaited_once_with("one", limit=MAX_NEW_SOURCES)


def test_stale_task_never_reaches_search():
    initial = snapshot()
    search = SimpleNamespace(search=AsyncMock())
    task = Task(id="stale", query="已过期", status="running", condition_version=initial.condition_version + 1)
    with pytest.raises(ExtractionError, match="条件版本已过期"):
        asyncio.run(SupplementResearch(AsyncMock()).propose(initial, task, search, lambda: False))
    search.search.assert_not_awaited()


def test_cancellation_after_search_never_reaches_model():
    initial = snapshot()
    search = SimpleNamespace(search=AsyncMock(return_value=[new_source(1)]))
    model = AsyncMock()
    task = Task(id="cancel", query="已取消", status="running", condition_version=initial.condition_version)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(SupplementResearch(model).propose(initial, task, search, lambda: search.search.await_count > 0))
    model.assert_not_awaited()
