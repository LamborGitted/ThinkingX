"""Exploration HTTP operations; upstream work takes place outside SQLite transactions."""
import logging
import os
from collections.abc import AsyncIterator, Collection
from typing import Annotated
from uuid import uuid4

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response

from contracts.models import (
    ChangeConditions, CreateExploration, ErrorResponse, Exploration, GraphPatch, Message,
    ProactiveRequestId, ProactiveResearchStatus, Source, StartProactiveResearch, StartResearch,
    SubmitMessage, Task, TaskPhase, TaskResult,
)
from contracts.ports import SearchError
from research.conditions import ConditionImpact, ReviewItem, analyze_condition_change
from research.extract import ChatCompletionsModel, ExtractionError, extract_points
from research.followup import ResearchCancelled, SupplementResearch, plan_proactive_query
from research.initial_map import build_initial_map
from research.next_steps import build_next_step_cards, discovery_card
from . import store
from .sources.zhihu import ZhihuSearch

router = APIRouter(prefix="/api/v1/explorations")
log = logging.getLogger(__name__)
VERSION_CONFLICT_HEADERS = {
    "X-Prism-Conflict": {
        "description": "仅在条件或地图版本冲突时返回。",
        "schema": {"type": "string", "enum": ["condition_version", "graph_version"]},
    },
}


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


def source_search(http: httpx.AsyncClient) -> ZhihuSearch:
    return ZhihuSearch(http, os.getenv("ZHIHU_ACCESS_SECRET", ""))


async def search(http: httpx.AsyncClient, query: str) -> list[Source]:
    try:
        return await source_search(http).search(query, limit=5)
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
    snapshot.next_step_cards = build_next_step_cards(snapshot)
    store.save_new(snapshot)
    return snapshot


@router.get("/{exploration_id}")
def get(exploration_id: str) -> Exploration:
    return store.load(exploration_id)


def check_version(snapshot: Exploration, expected: int) -> None:
    if snapshot.condition_version != expected:
        raise HTTPException(409, "条件已更新，请重新载入探索", headers={"X-Prism-Conflict": "condition_version"})


def active(task: Task | None) -> bool:
    return task is not None and task.status in ("running", "queued")


@router.post(
    "/{exploration_id}/conditions",
    responses={409: {
        "model": ErrorResponse,
        "description": "条件或地图版本已更新，请读取最新快照后重试。",
        "headers": VERSION_CONFLICT_HEADERS,
    }},
)
async def change_conditions(
    exploration_id: str, body: ChangeConditions, http: Annotated[httpx.AsyncClient, Depends(client)],
) -> Exploration:
    adopted = conditions(body.conditions)
    baseline = store.load(exploration_id)
    check_version(baseline, body.base_condition_version)
    if adopted == baseline.conditions:
        return baseline
    previous = store.load_condition_analysis(exploration_id, baseline.condition_version)
    previous_review_ids = previous.condition_review_ids if previous else set()

    async def call_if_current(messages: list[dict[str, str]]) -> str:
        check_version(store.load(exploration_id), body.base_condition_version)
        try:
            model = model_for(http)
        except HTTPException as exc:
            if exc.status_code != 503:
                raise
            raise ExtractionError(str(exc.detail)) from exc
        return await model(messages)

    try:
        impact = await analyze_condition_change(
            baseline, adopted, call_if_current, condition_review_ids=previous_review_ids,
        )
    except ExtractionError as exc:
        log.warning("Condition analysis unavailable: %s", exc)
        impact = ConditionImpact(
            applicable_node_ids=[],
            review=[
                ReviewItem(node_id=node.id, reason="条件已变化，自动分析暂不可用，请核对原文的适用范围。")
                for node in baseline.nodes if node.kind != "question"
            ],
            search_directions=[],
        )
    review_ids = {item.node_id for item in impact.review}
    intrinsic_review_ids = {node.id for node in baseline.nodes if node.needs_review} - previous_review_ids
    analysis = store.StoredConditionAnalysis(impact=impact, condition_review_ids=review_ids - intrinsic_review_ids)

    def change(snapshot: Exploration) -> None:
        check_version(snapshot, body.base_condition_version)
        if snapshot.graph_version != baseline.graph_version:
            raise HTTPException(
                409, "地图已更新，请基于最新地图重试条件修改。", headers={"X-Prism-Conflict": "graph_version"},
            )
        snapshot.conditions = adopted
        snapshot.condition_version += 1
        if update_review_flags(snapshot, review_ids, previous_review_ids):
            snapshot.graph_version += 1
        if snapshot.task and active(snapshot.task):
            snapshot.task.status = "cancelled"
            snapshot.task.detail = "条件已变化，请按新条件开始补查。"
        snapshot.next_step_cards = build_next_step_cards(snapshot, impact)

    return store.update(exploration_id, change, analysis=analysis)


@router.post("/{exploration_id}/messages")
def submit_message(exploration_id: str, body: SubmitMessage) -> Exploration:
    text = clean(body.text)

    def change(snapshot: Exploration) -> None:
        if body.node_id is not None and all(node.id != body.node_id for node in snapshot.nodes):
            raise HTTPException(422, "所选节点不存在")
        snapshot.messages.append(Message(text=text, node_id=body.node_id, condition_version=snapshot.condition_version))

    return store.update(exploration_id, change)


def update_review_flags(
    snapshot: Exploration, review_ids: set[str], previous_review_ids: Collection[str] = (),
) -> set[str]:
    changed = set()
    for node in snapshot.nodes:
        needs_review = node.id in review_ids or (node.needs_review and node.id not in previous_review_ids)
        if needs_review != node.needs_review:
            node.needs_review = needs_review
            changed.add(node.id)
    return changed


def merge_research_patch(
    snapshot: Exploration, patch: GraphPatch, impact: ConditionImpact | None,
) -> None:
    if not snapshot.task or (
        patch.exploration_id != snapshot.id or patch.task_id != snapshot.task.id
        or patch.condition_version != snapshot.condition_version or patch.base_graph_version != snapshot.graph_version
    ):
        raise ExtractionError("补查增量与当前地图或任务版本不匹配")

    for existing, added in (
        (snapshot.sources, patch.add_sources), (snapshot.nodes, patch.add_nodes), (snapshot.edges, patch.add_edges),
    ):
        ids = {item.id for item in added}
        if len(ids) != len(added) or ids.intersection(item.id for item in existing):
            raise ExtractionError("补查增量包含重复编号")

    existing_nodes = {node.id for node in snapshot.nodes}
    node_ids = existing_nodes | {node.id for node in patch.add_nodes}
    source_ids = {source.id for source in snapshot.sources + patch.add_sources}
    review_ids = set(patch.review_node_ids)
    if (
        not review_ids <= existing_nodes
        or any(not source_ids.issuperset(node.source_ids) for node in patch.add_nodes)
        or not existing_nodes.issuperset(patch.attach_sources)
        or any(not source_ids.issuperset(ids) for ids in patch.attach_sources.values())
        or any(edge.origin == edge.target or {edge.origin, edge.target} - node_ids for edge in patch.add_edges)
    ):
        raise ExtractionError("补查增量引用了无效的材料、观点或关系")

    updated_review_ids = update_review_flags(snapshot, review_ids)
    added_citations: dict[str, list[str]] = {}
    for node in snapshot.nodes:
        additions = [source_id for source_id in dict.fromkeys(patch.attach_sources.get(node.id, []))
                     if source_id not in node.source_ids]
        if additions:
            node.source_ids.extend(additions)
            added_citations[node.id] = additions
    snapshot.sources.extend(patch.add_sources)
    snapshot.nodes.extend(patch.add_nodes)
    snapshot.edges.extend(patch.add_edges)
    if updated_review_ids or added_citations or patch.add_sources or patch.add_nodes or patch.add_edges:
        snapshot.graph_version += 1
    snapshot.task.status = "completed"
    snapshot.task.phase = "completed"
    snapshot.task.progress = 100
    snapshot.task.detail = patch.reason
    review_reasons = patch.review_reasons
    if not review_reasons and impact:
        review_reasons = [review.reason for review in impact.review]
    summary = patch.summary or (
        f"本轮新增 {len(patch.add_nodes)} 条观点、{len(patch.add_edges)} 条关系"
        if patch.add_nodes or patch.add_edges else "本轮没有有效新增"
    )
    snapshot.task.result = TaskResult(
        summary=summary, added_nodes=len(patch.add_nodes), added_edges=len(patch.add_edges),
        added_sources=len(patch.add_sources), review_reasons=review_reasons,
        finish_reason=patch.reason,
    )
    cards = build_next_step_cards(snapshot, impact)
    discovery = discovery_card(snapshot, patch, added_citations=added_citations, updated_review_ids=updated_review_ids)
    if discovery:
        cards.append(discovery)
    snapshot.next_step_cards = cards


async def research(exploration_id: str, task_id: str) -> None:
    def current(snapshot: Exploration) -> bool:
        return bool(snapshot.task and snapshot.task.id == task_id and active(snapshot.task)
                    and snapshot.condition_version == snapshot.task.condition_version)

    snapshot = store.load(exploration_id)
    if not snapshot.task or not current(snapshot):
        return

    def report(phase: TaskPhase, percent: int, message: str) -> None:
        def update(latest: Exploration) -> None:
            if (
                latest.task and latest.task.id == task_id
                and latest.task.condition_version == snapshot.condition_version
                and latest.task.status == "running"
            ):
                latest.task.phase = phase
                latest.task.progress = max(0, min(100, percent))
                latest.task.detail = message

        store.update(exploration_id, update)

    try:
        async with httpx.AsyncClient() as http:
            model = None

            async def call_model(messages: list[dict[str, str]]) -> str:
                nonlocal model
                if model is None:
                    model = model_for(http)
                return await model(messages)

            analysis = store.load_condition_analysis(exploration_id, snapshot.condition_version)
            impact = analysis.impact if analysis else None
            engine = SupplementResearch(call_model, impact=impact)
            patch = await engine.propose(
                snapshot, snapshot.task, source_search(http), lambda: not current(store.load(exploration_id)),
                progress=report,
            )

        def finish(latest: Exploration) -> None:
            if not latest.task or not current(latest):
                return
            if latest.graph_version != snapshot.graph_version:
                latest.task.status = "failed"
                latest.task.phase = None
                latest.task.detail = "地图已更新，请重新补查。"
                return
            merge_research_patch(latest, patch, impact)

        store.update(exploration_id, finish)
    except ResearchCancelled:
        return
    except Exception as exc:
        if isinstance(exc, HTTPException):
            detail = str(exc.detail)
        elif isinstance(exc, (SearchError, ExtractionError)):
            detail = str(exc)
        else:
            detail = "补查失败"
            log.exception("Research failed: %s", task_id)

        def fail(latest: Exploration) -> None:
            if latest.task and current(latest):
                latest.task.status = "failed"
                latest.task.phase = None
                latest.task.detail = detail

        store.update(exploration_id, fail)


def adopt_task(snapshot: Exploration, task: Task) -> None:
    snapshot.task = task
    snapshot.next_step_cards = [card for card in snapshot.next_step_cards or [] if card.kind != "discovery"]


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
        adopt_task(snapshot, Task(
            id=task_id, query=query, condition_version=snapshot.condition_version,
            status="running", phase="queued", progress=0,
        ))

    snapshot = store.update(exploration_id, change)
    if snapshot.task and snapshot.task.id == task_id:
        background.add_task(research, exploration_id, task_id)
    return snapshot


@router.post(
    "/{exploration_id}/tasks/proactive",
    status_code=202,
    responses={409: {
        "model": ErrorResponse,
        "description": "条件或地图版本冲突，或已有手动补查任务。",
        "headers": VERSION_CONFLICT_HEADERS,
    }},
)
def start_proactive(
    exploration_id: str, body: StartProactiveResearch, background: BackgroundTasks,
) -> Exploration:
    task_id = uuid4().hex

    def start(snapshot: Exploration, impact: ConditionImpact | None) -> bool:
        check_version(snapshot, body.base_condition_version)
        if snapshot.graph_version != body.base_graph_version:
            raise HTTPException(
                409, "地图已更新，请重新载入后再主动补查。", headers={"X-Prism-Conflict": "graph_version"},
            )
        task = snapshot.task
        if task and active(task):
            if task.trigger == "proactive":
                return False
            raise HTTPException(409, "请先停止当前任务")
        adopt_task(snapshot, Task(
            id=task_id, query=plan_proactive_query(snapshot, impact), trigger="proactive",
            condition_version=snapshot.condition_version, status="running", phase="queued", progress=0,
        ))
        return True

    snapshot, started = store.start_proactive(exploration_id, body.request_id, start)
    if started:
        background.add_task(research, exploration_id, task_id)
    return snapshot


@router.get("/{exploration_id}/tasks/proactive/{request_id}")
def proactive_status(
    exploration_id: str, request_id: ProactiveRequestId, response: Response,
) -> ProactiveResearchStatus:
    snapshot, accepted = store.load_proactive_status(exploration_id, request_id)
    response.headers["Cache-Control"] = "no-store"
    return ProactiveResearchStatus(accepted=accepted, exploration=snapshot)


@router.post("/{exploration_id}/tasks/{task_id}/stop")
def stop(exploration_id: str, task_id: str) -> Exploration:
    def change(snapshot: Exploration) -> None:
        if not snapshot.task or snapshot.task.id != task_id:
            raise HTTPException(404, "未找到当前研究任务")
        if active(snapshot.task):
            snapshot.task.status = "cancelled"
            snapshot.task.phase = None
            snapshot.task.detail = "已停止补查"

    return store.update(exploration_id, change)
