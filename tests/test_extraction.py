import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest

from contracts.models import Source
from research.extract import ChatCompletionsModel, ExtractionError, extract_points, quote_mismatch_feedback


MATERIAL = Source(
    id="fixture:extraction",
    provider="fixture",
    title="解题心得",
    author=None,
    url=None,
    text="我先自己做题，\n卡住时只向 AI 要提示。",
    text_scope="excerpt",
)


def point(*, source_id: str = MATERIAL.id, quote: str = "我先自己做题， 卡住时只向 AI 要提示。"):
    return {
        "kind": "claim",
        "basis": "source",
        "text": "作者在独立尝试后才向 AI 要提示。",
        "citations": [{"source_id": source_id, "quote": quote}],
    }


@pytest.mark.parametrize("reasoning_effort", ["", "none"])
def test_model_request_returns_source_and_inference_nodes(reasoning_effort: str):
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-key"
        body = json.loads(request.content)
        assert body["model"] == "test-model"
        assert body["response_format"] == {"type": "json_object"}
        assert body.get("reasoning_effort", "") == reasoning_effort
        assert json.loads(body["messages"][1]["content"])["sources"][0]["id"] == MATERIAL.id
        content = json.dumps({
            "points": [
                point(),
                {"kind": "premise", "basis": "inference", "text": "可能更适合熟悉的题目。", "citations": []},
            ],
        })
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            model = ChatCompletionsModel(
                client, "https://model.test/v1", "test-key", "test-model",
                reasoning_effort=reasoning_effort,
            )
            return await extract_points([MATERIAL], model)

    claim, inference = asyncio.run(run())
    assert claim.basis == "source"
    assert claim.source_ids == [MATERIAL.id]
    assert inference.basis == "inference"
    assert inference.needs_review


@pytest.mark.parametrize("invalid", [
    "incomplete JSON",
    json.dumps({"points": [point(source_id="fixture:unknown")]}),
    json.dumps({"points": [point(quote="这句话没有出现在材料中")]}),
    json.dumps({"points": [{**point(), "citations": []}]}),
])
def test_retries_invalid_format_or_citation_once(invalid: str):
    model = AsyncMock(side_effect=[invalid, json.dumps({"points": [point()]})])
    nodes = asyncio.run(extract_points([MATERIAL], model))
    assert len(nodes) == 1
    assert model.await_count == 2


TYPO_MATERIAL = Source(
    id="fixture:typo",
    provider="fixture",
    title="混合文字材料",
    author=None,
    url=None,
    text="请用苏格라底式对话，先自己尝试。",
    text_scope="excerpt",
)


def test_retry_shows_previous_output_and_hints_at_the_exact_mismatch():
    invalid = json.dumps({
        "points": [point(
            source_id=TYPO_MATERIAL.id,
            quote="请用苏格拉底式对话，先自己尝试。",
        )],
    })
    valid = json.dumps({
        "points": [point(
            source_id=TYPO_MATERIAL.id,
            quote="请用苏格라底式对话，先自己尝试。",
        )],
    })
    model = AsyncMock(side_effect=[invalid, valid])

    nodes = asyncio.run(extract_points([TYPO_MATERIAL], model))

    assert len(nodes) == 1
    assert model.await_count == 2
    retry_messages = model.await_args_list[1].args[0]
    assert retry_messages[-2] == {"role": "assistant", "content": invalid}
    feedback = retry_messages[-1]["content"]
    assert TYPO_MATERIAL.id in feedback
    assert "苏格라底" in feedback
    assert "逐字" in feedback
    assert "错别字" in feedback


def test_exhausted_retries_return_clear_error():
    model = AsyncMock(return_value="incomplete JSON")
    with pytest.raises(ExtractionError, match="连续两次校验失败"):
        asyncio.run(extract_points([MATERIAL], model))
    assert model.await_count == 2


def test_quote_feedback_finds_the_mismatch_inside_a_long_source():
    source_text = "前文与引文无关。" * 80 + "请用苏格라底式对话。"
    feedback = quote_mismatch_feedback("fixture:typo", "请用苏格拉底式对话。", source_text)
    assert "苏格라底" in feedback
    assert "前文与引文无关。" * 5 not in feedback


def test_no_materials_skips_model_call():
    model = AsyncMock()
    assert asyncio.run(extract_points([], model)) == []
    model.assert_not_awaited()
