import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from contracts.models import Exploration, Node, Source
from research.extract import ExtractionError
from research.initial_map import build_initial_map


def source(source_id: str) -> Source:
    return Source(
        id=source_id, provider="fixture", title="解题复盘", author=None, url=None,
        text="独立尝试后再看提示。", text_scope="excerpt",
    )


def claim(point_id: str, source_id: str) -> Node:
    return Node(
        id=point_id, kind="claim", text="独立尝试卡住后再向 AI 要提示。",
        basis="source", source_ids=[source_id], needs_review=False,
    )


def test_initial_map_merges_claims_and_keeps_qualification_and_gap():
    sources = [source("s1"), source("s2")]
    first = claim("p1", "s1")
    second = claim("p2", "s2").model_copy(update={"needs_review": True})
    counterexample = Node(
        id="p3", kind="counterexample", text="缺少前置概念时，单步提示也可能无法推进。",
        basis="source", source_ids=["s2"], needs_review=False,
    )
    model = AsyncMock(return_value=json.dumps({
        "dimensions": [{
            "question": "什么时候应该给提示？",
            "groups": [["p1", "p2"], ["p3"]],
            "gap": "缺少前置概念时应该提供多长的提示？",
        }],
        "relationships": [
            {"origin": "p3", "target": "p2", "kind": "qualifies"},
            {"origin": "p3", "target": "p1", "kind": "qualifies"},
        ],
    }))

    exploration = asyncio.run(build_initial_map(
        "study", "怎么用 AI 辅助学习？", sources, [first, second, counterexample],
        model, conditions={"目标": "独立解题"},
    ))

    assert Exploration.model_validate_json(exploration.model_dump_json()) == exploration
    assert exploration.conditions == {"目标": "独立解题"}
    assert exploration.condition_version == exploration.graph_version == 1
    assert exploration.sources == sources
    model_input = json.loads(model.await_args.args[0][1]["content"])
    assert model_input["sources"][0]["text"] == sources[0].text
    nodes = {node.id: node for node in exploration.nodes}
    assert list(nodes) == ["initial:question", "initial:dimension:1", "p1", "p3", "initial:gap:1"]
    assert nodes["p1"].text == first.text
    assert nodes["p1"].source_ids == ["s1", "s2"]
    assert nodes["p1"].needs_review
    assert nodes["initial:gap:1"].text.startswith("资料缺口：")
    assert nodes["initial:gap:1"].needs_review
    assert nodes["initial:gap:1"].basis == "inference"
    assert [(edge.origin, edge.target, edge.kind) for edge in exploration.edges] == [
        ("initial:dimension:1", "initial:question", "addresses"),
        ("p1", "initial:dimension:1", "addresses"),
        ("p3", "initial:dimension:1", "addresses"),
        ("initial:gap:1", "initial:dimension:1", "qualifies"),
        ("p3", "p1", "qualifies"),
    ]


@pytest.mark.parametrize(("groups", "relationships"), [
    ([["p1"]], []),
    ([["p1", "p2"], ["p1"]], []),
    ([["p1"], ["p2"]], [{"origin": "p1", "target": "unknown", "kind": "supports"}]),
])
def test_invalid_map_plan_retries_and_returns_error(groups, relationships):
    model = AsyncMock(return_value=json.dumps({
        "dimensions": [{"question": "什么时候应该给提示？", "groups": groups, "gap": None}],
        "relationships": relationships,
    }))
    first = claim("p1", "s1")
    inferred = first.model_copy(update={"id": "p2", "basis": "inference", "needs_review": True})
    with pytest.raises(ExtractionError, match="连续两次校验失败"):
        asyncio.run(build_initial_map("study", "如何用 AI？", [source("s1")], [first, inferred], model))
    assert model.await_count == 2


def test_no_points_exposes_gap_without_calling_model():
    model = AsyncMock()
    exploration = asyncio.run(build_initial_map("empty", "怎么用 AI？", [], [], model))
    assert len(exploration.nodes) == 2
    assert exploration.nodes[1].needs_review
    assert exploration.edges[0].target == exploration.nodes[0].id
    assert not exploration.sources
    model.assert_not_awaited()


@pytest.mark.parametrize("gap", [None, "null", "  NULL  ", "None", "undefined"])
def test_null_like_gap_strings_do_not_create_a_gap_node(gap):
    model = AsyncMock(return_value=json.dumps({
        "dimensions": [{"question": "提示怎么用？", "groups": [["p1"]], "gap": gap}],
        "relationships": [],
    }))
    exploration = asyncio.run(build_initial_map(
        "study", "怎么用 AI？", [source("s1")], [claim("p1", "s1")], model,
    ))
    assert "initial:gap:1" not in {node.id for node in exploration.nodes}
    assert all("资料缺口：null" not in node.text for node in exploration.nodes)


def test_mixed_group_keeps_claim_and_evidence_and_corrects_support_direction():
    first = claim("p1", "s1")
    evidence = Node(
        id="p2", kind="evidence", text="作者在做题卡住后，看单步提示继续解题。",
        basis="source", source_ids=["s1"], needs_review=False,
    )
    model = AsyncMock(return_value=json.dumps({
        "dimensions": [{"question": "提示怎么用？", "groups": [["p1", "p2"]], "gap": None}],
        "relationships": [{"origin": "p1", "target": "p2", "kind": "supports"}],
    }))

    exploration = asyncio.run(build_initial_map("study", "怎么用 AI？", [source("s1")], [first, evidence], model))

    model.assert_awaited_once()
    assert exploration.nodes[-2:] == [first, evidence]
    assert exploration.edges[-1].kind == "supports"
    assert (exploration.edges[-1].origin, exploration.edges[-1].target) == ("p2", "p1")
