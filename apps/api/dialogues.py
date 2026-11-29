"""对话接口负责版本校验、B04 调用和问答保存。"""
import logging
from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError

from contracts.models import (
    DialogueReply, DialogueTurn, ErrorResponse, Exploration, SubmitDialogue,
)
from contracts.ports import DialogueEngine
from research.dialogue import ModelDialogueEngine, validate_research_goal
from research.extract import ChatCompletionsModel, ExtractionError, InvalidModelOutput
from . import store
from .explorations import client

router = APIRouter(prefix="/api/v1/explorations")
log = logging.getLogger(__name__)


async def get_dialogue_engine(
    http: Annotated[httpx.AsyncClient, Depends(client)],
) -> DialogueEngine | None:
    try:
        model = ChatCompletionsModel.from_environment(http)
    except ExtractionError:
        return None
    return ModelDialogueEngine(model)


def check_context(snapshot: Exploration, request: SubmitDialogue) -> None:
    if snapshot.condition_version != request.condition_version:
        raise HTTPException(409, "条件已更新，请重新载入探索后再提问")
    if snapshot.graph_version != request.graph_version:
        raise HTTPException(409, "地图已更新，请重新载入探索后再提问")
    if request.node_id is not None and all(node.id != request.node_id for node in snapshot.nodes):
        raise HTTPException(422, "所选节点不存在")


def check_citations(snapshot: Exploration, reply: DialogueReply) -> None:
    texts = {source.id: " ".join(source.text.split()) for source in snapshot.sources}
    for citation in reply.citations:
        if citation.source_id not in texts or " ".join(citation.quote.split()) not in texts[citation.source_id]:
            raise HTTPException(502, "对话引擎返回的引用编号或原句与材料不符")


@router.post(
    "/{exploration_id}/dialogues",
    response_model=DialogueReply,
    summary="围绕探索或节点对话，并保存完整问答",
    responses={
        404: {"model": ErrorResponse, "description": "探索不存在"},
        409: {"model": ErrorResponse, "description": "条件或地图版本已变化；本次问答未保存"},
        422: {"model": ErrorResponse, "description": "请求格式错误、空消息或所选节点不存在"},
        502: {"model": ErrorResponse, "description": "B04 调用失败或结果不符合契约；本次问答未保存"},
        503: {"model": ErrorResponse, "description": "未配置对话模型，本次问答未保存"},
    },
)
async def submit_dialogue(
    exploration_id: str,
    body: SubmitDialogue,
    engine: Annotated[DialogueEngine | None, Depends(get_dialogue_engine)],
) -> DialogueReply:
    snapshot = store.load(exploration_id)
    check_context(snapshot, body)
    if engine is None:
        raise HTTPException(503, "B04 对话引擎未配置，请检查服务端模型配置")

    # B may call remote models. Never hold a database transaction while awaiting it.
    try:
        result = await engine.respond(snapshot.model_copy(deep=True), body.model_copy(deep=True))
    except Exception:
        log.exception("Dialogue engine failed for exploration %s", exploration_id)
        raise HTTPException(502, "对话引擎处理失败，请稍后重试") from None

    def save(latest: Exploration) -> None:
        # Re-read and check under the same write transaction as the history append.
        check_context(latest, body)
        try:
            reply = DialogueReply.model_validate(result)
            validate_research_goal(reply, body.condition_version)
        except (ValidationError, InvalidModelOutput):
            raise HTTPException(502, "对话引擎返回的结果不符合契约") from None
        check_citations(latest, reply)
        latest.dialogues.append(DialogueTurn(
            id=uuid4().hex, created_at=datetime.now(UTC), request=body, response=reply,
        ))

    saved = store.update(exploration_id, save)
    return saved.dialogues[-1].response
