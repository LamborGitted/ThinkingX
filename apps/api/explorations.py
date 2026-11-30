"""Exploration HTTP operations; upstream work takes place outside SQLite transactions."""
import logging
import os
from collections.abc import AsyncIterator
from typing import Annotated
from uuid import uuid4

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from contracts.models import (
    ChangeConditions, CreateExploration, Edge, Exploration, Message,
    Source, StartResearch, SubmitMessage, Task,
)
from research.extract import ChatCompletionsModel, ExtractionError, extract_points
from research.initial_map import build_initial_map
from . import store
from .sources.zhihu import SearchError, ZhihuSearch

router = APIRouter(prefix="/api/v1/explorations")
log = logging.getLogger(__name__)


async def client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient() as http:
        yield http


def clean(text: str) -> str:
    if not text.strip():
        raise HTTPException(422, "文本不能为空")
    return text.strip()


def conditions(values: dict[str, str]) -> dict[str, str]:
    return {clean(key): clean(value) for key, value in values.items()}


def model_for(http: httpx.AsyncClient) -> ChatCompletionsModel:
    try:
        return ChatCompletionsModel.from_environment(http)
    except ExtractionError as exc:
        raise HTTPException(503, str(exc)) from exc


async def search(http: httpx.AsyncClient, query: str) -> list[Source]:
    adapter = ZhihuSearch(http, os.getenv("ZHIHU_ACCESS_SECRET", ""))
    try:
        return await adapter.search(query, limit=5)
    except SearchError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.post("", status_code=201)
async def create(body: CreateExploration, http: Annotated[httpx.AsyncClient, Depends(client)]) -> Exploration:
    question = clean(body.question)
    adopted = conditions(body.conditions)
    sources = await search(http, question)
    model = model_for(http) if sources else None
    try:
        points = await extract_points(sources, model, question=question) if model else []
        snapshot = await build_initial_map(uuid4().hex, question, sources, points, model, conditions=adopted)
    except ExtractionError as exc:
        raise HTTPException(502, str(exc)) from exc
    store.save_new(snapshot)
    return snapshot


@router.get("/{exploration_id}")
def get(exploration_id: str) -> Exploration:
    return store.load(exploration_id)


def check_version(snapshot: Exploration, expected: int) -> None:
    if snapshot.condition_version != expected:
        raise HTTPException(409, "条件已更新，请重新载入探索")


def active(task: Task | None) -> bool:
    return task is not None and task.status in ("running", "queued")


@router.post("/{exploration_id}/conditions")
def change_conditions(exploration_id: str, body: ChangeConditions) -> Exploration:
    adopted = conditions(body.conditions)

    def change(snapshot: Exploration) -> None:
        check_version(snapshot, body.base_condition_version)
        if adopted != snapshot.conditions:
            snapshot.conditions = adopted
            snapshot.condition_version += 1
            if snapshot.task and active(snapshot.task):
                snapshot.task.status = "cancelled"
                snapshot.task.detail = "条件已变化，请按新条件开始补查。"

    return store.update(exploration_id, change)


@router.post("/{exploration_id}/messages")
def submit_message(exploration_id: str, body: SubmitMessage) -> Exploration:
    text = clean(body.text)

    def change(snapshot: Exploration) -> None:
        if body.node_id is not None and all(node.id != body.node_id for node in snapshot.nodes):
            raise HTTPException(422, "所选节点不存在")
        snapshot.messages.append(Message(text=text, node_id=body.node_id, condition_version=snapshot.condition_version))

    return store.update(exploration_id, change)


class ResearchCancelled(Exception):
    """The persisted task was stopped or replaced between model calls."""


async def research(exploration_id: str, task_id: str) -> None:
    def current(snapshot: Exploration) -> bool:
        return bool(snapshot.task and snapshot.task.id == task_id and active(snapshot.task)
                    and snapshot.condition_version == snapshot.task.condition_version)

    snapshot = store.load(exploration_id)
    if not snapshot.task or not current(snapshot):
        return
    try:
        async with httpx.AsyncClient() as http:
            found = await search(http, snapshot.task.query)
            seen = {source.id for source in snapshot.sources}
            sources = [s for s in found if s.id not in seen]
            if not current(store.load(exploration_id)):
                return
            points = []
            if sources:
                context = (
                    f"研究问题：{snapshot.question}\n当前条件：{snapshot.conditions}\n"
                    f"本次补查：{snapshot.task.query}"
                )
                model = model_for(http)

                async def call_if_current(messages: list[dict[str, str]]) -> str:
                    if not current(store.load(exploration_id)):
                        raise ResearchCancelled
                    return await model(messages)

                points = await extract_points(sources, call_if_current, question=context)

        def finish(latest: Exploration) -> None:
            if not latest.task or not current(latest):
                return
            if latest.graph_version != snapshot.graph_version:
                latest.task.status = "failed"
                latest.task.detail = "地图已更新，请重新补查。"
                return
            root = next(n for n in latest.nodes if n.kind == "question" and n.basis == "user_input")
            latest.sources.extend(sources)
            existing = {node.id for node in latest.nodes}
            additions = [point for point in points if point.id not in existing]
            latest.nodes.extend(additions)
            for point in additions:
                latest.edges.append(Edge(id=uuid4().hex, origin=point.id, target=root.id, kind="addresses"))
            if sources:
                latest.graph_version += 1
            latest.task.status = "completed"
            latest.task.detail = f"新增 {len(sources)} 条材料、{len(additions)} 个观点。"

        store.update(exploration_id, finish)
    except ResearchCancelled:
        return
    except Exception as exc:
        if isinstance(exc, HTTPException):
            detail = str(exc.detail)
        elif isinstance(exc, ExtractionError):
            detail = str(exc)
        else:
            detail = "补查失败"
            log.exception("Research failed: %s", task_id)

        def fail(latest: Exploration) -> None:
            if latest.task and current(latest):
                latest.task.status = "failed"
                latest.task.detail = detail

        store.update(exploration_id, fail)


@router.post("/{exploration_id}/tasks", status_code=202)
def start(exploration_id: str, body: StartResearch, background: BackgroundTasks) -> Exploration:
    query = clean(body.query)
    task_id = uuid4().hex

    def change(snapshot: Exploration) -> None:
        check_version(snapshot, body.base_condition_version)
        if active(snapshot.task):
            if snapshot.task and snapshot.task.query == query:
                return
            raise HTTPException(409, "请先停止当前任务")
        snapshot.task = Task(id=task_id, query=query, condition_version=snapshot.condition_version, status="running")

    snapshot = store.update(exploration_id, change)
    if snapshot.task and snapshot.task.id == task_id:
        background.add_task(research, exploration_id, task_id)
    return snapshot


@router.post("/{exploration_id}/tasks/{task_id}/stop")
def stop(exploration_id: str, task_id: str) -> Exploration:
    def change(snapshot: Exploration) -> None:
        if not snapshot.task or snapshot.task.id != task_id:
            raise HTTPException(404, "未找到当前研究任务")
        if active(snapshot.task):
            snapshot.task.status = "cancelled"
            snapshot.task.detail = "已停止补查"

    return store.update(exploration_id, change)
