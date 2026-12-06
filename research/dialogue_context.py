"""在可测的 JSON 字符预算内构造 B04 的模型上下文。"""

import json
from bisect import bisect_right
from collections.abc import Iterable
from typing import TypedDict

from contracts.models import DialogueTurn, Exploration, Node, Source, SubmitDialogue
from research.dialogue_evidence import relevance_terms, sentence_ends
from research.extract import ExtractionError


CONTEXT_CHAR_LIMIT = 24_000
HISTORY_LIMIT = 6
TURN_CHAR_LIMIT = 3_600


class DialogueContext(TypedDict):
    node_id: str | None
    message: str
    condition_version: int
    graph_version: int
    question: str
    conditions: dict[str, str]
    condition_status: dict[str, object]
    nodes: list[dict]
    edges: list[dict]
    sources: list[dict]
    dialogues: list[dict]
    messages: list[dict]


def json_size(value: object) -> int:
    return len(json.dumps(value, ensure_ascii=False))


def fit_text(text: str, limit: int) -> str:
    if json_size(text) <= limit:
        return text
    prefixes = range(min(len(text), limit) + 1)
    length = bisect_right(prefixes, limit, key=lambda end: json_size(text[:end])) - 1
    return text[:length]


def pack_conditions(conditions: dict[str, str]) -> tuple[dict[str, str], dict[str, object]]:
    packed: dict[str, str] = {}
    fields: dict[str, str] = {}
    remaining = 3_600 - 2
    # Fit brief constraints before expanding longer background fields.
    for key, value in sorted(conditions.items(), key=lambda pair: sum(map(json_size, pair))):
        overhead = json_size(key) + 2 + (2 if packed else 0)
        limit = min(900, remaining - overhead)
        if limit < min(24, json_size(value)):
            fields[key] = "omitted"
            continue
        excerpt = fit_text(value, limit)
        packed[key] = excerpt
        if excerpt != value:
            fields[key] = "truncated"
        remaining -= overhead + json_size(excerpt)
    return packed, {
        "omitted": sum(state == "omitted" for state in fields.values()),
        "truncated": sum(state == "truncated" for state in fields.values()),
        "fields": fields,
    }


def compact_history_text(text: str, limit: int) -> str:
    if json_size(text) <= limit:
        return text
    head = fit_text(text, (limit + 1) // 2)
    tail = fit_text(text[::-1], limit // 2 + 1)[::-1]
    return head + "…" + tail


def pack_latest_turn(turn: DialogueTurn, limit: int) -> dict | None:
    complete = turn.model_dump(include={"request", "response"})
    if json_size(complete) <= limit:
        return complete

    request = turn.request.model_dump(exclude={"message"})
    if request["node_id"] is not None and json_size(request["node_id"]) > 160:
        request.pop("node_id")
    request["message"] = ""
    response = {"reply": "", "intent": turn.response.intent}
    shortened = {"request": request, "response": response, "truncated": True}
    available = min(limit, 2_400) - json_size(shortened)
    if available < 80:
        return None
    if turn.response.research_goal:
        goal = compact_history_text(turn.response.research_goal, min(280, available // 4))
        response["research_goal"] = goal
        available = min(limit, 2_400) - json_size(shortened)
    question_limit = min(json_size(turn.request.message), available // 3 + 2)
    request["message"] = compact_history_text(turn.request.message, question_limit)
    reply_limit = min(limit, 2_400) - json_size(shortened) + 2
    response["reply"] = compact_history_text(turn.response.reply, reply_limit)
    return shortened


def pack_node(node: Node) -> dict:
    packed = node.model_dump(exclude={"text", "source_ids"})
    packed["text"] = fit_text(node.text, 2_400)
    packed["source_ids"] = [source_id for source_id in node.source_ids if json_size(source_id) <= 160][:8]
    return packed


def relevant_excerpt(text: str, limit: int, node_terms: set[str], question_terms: set[str]) -> str:
    if json_size(text) <= limit:
        return text

    def score(sentence: str) -> int:
        terms = relevance_terms(sentence)
        return 2 * len(terms & node_terms) + len(terms & question_terms)

    ends = [0, *sentence_ends(text)]
    best = max(range(len(ends) - 1), key=lambda index: score(text[ends[index]:ends[index + 1]]))
    start, end = ends[best:best + 2]
    sentence = text[start:end]
    if not score(sentence):
        return fit_text(text, limit)
    if json_size(sentence) > limit:
        windows = (sentence[offset:offset + 640] for offset in range(0, len(sentence), 320))
        return fit_text(max(windows, key=score), limit).strip()

    before = ends[max(0, best - 1)]
    after = ends[min(len(ends) - 1, best + 2)]
    for candidate in (text[before:after], text[start:after], text[before:end]):
        if json_size(candidate) <= limit:
            return candidate.strip()
    return sentence.strip()


def pack_source(
    source: Source, text_limit: int, focus: tuple[set[str], set[str]],
) -> dict:
    text = relevant_excerpt(source.text, text_limit, *focus)
    return {
        "id": source.id,
        "title": fit_text(source.title, 512),
        "text": text,
        "text_scope": source.text_scope if text == source.text else "excerpt",
    }


def build_context(snapshot: Exploration, request: SubmitDialogue) -> DialogueContext:
    selected = next((node for node in snapshot.nodes if node.id == request.node_id), None)
    nearby_ids = {
        edge.target if edge.origin == request.node_id else edge.origin
        for edge in snapshot.edges if request.node_id in (edge.origin, edge.target)
    }
    nearby = [node for node in snapshot.nodes if node.id in nearby_ids and node is not selected]
    sources_by_id = {source.id: source for source in snapshot.sources}
    directly_cited = dict.fromkeys(selected.source_ids if selected else [])
    related = dict.fromkeys(source_id for node in nearby for source_id in node.source_ids)
    question = fit_text(snapshot.question, 3_000)
    message = fit_text(request.message, 6_000)
    topic_terms = relevance_terms(question)
    question_terms = relevance_terms(message)
    selected_terms = relevance_terms(fit_text(selected.text, 2_400)) if selected else set()
    nearby_terms = selected_terms | relevance_terms(" ".join(fit_text(node.text, 2_400) for node in nearby))
    conditions, condition_status = pack_conditions(snapshot.conditions)
    main_nodes: list[dict] = [pack_node(selected)] if selected else []
    materials: list[dict] = []
    edges: list[dict] = []
    turns: list[dict] = []
    messages: list[dict] = []
    context: DialogueContext = {
        "node_id": request.node_id,
        "message": message,
        "condition_version": request.condition_version,
        "graph_version": request.graph_version,
        "question": question,
        "conditions": conditions,
        "condition_status": condition_status,
        "nodes": main_nodes,
        "edges": edges,
        "sources": materials,
        "dialogues": turns,
        "messages": messages,
    }
    remaining = CONTEXT_CHAR_LIMIT - json_size(context)
    if remaining < 0:
        raise ExtractionError("问题、所选节点或条件状态超出对话上下文预算")

    history_reserve = min(1_400, remaining // 4) if snapshot.dialogues else 0

    def include(target: list[dict], items: Iterable[dict], allowance: int, *, reserve: int = 0) -> None:
        nonlocal remaining
        allowance = min(remaining - reserve, allowance)
        for item in items:
            if allowance <= 0:
                break
            cost = json_size(item) + (2 if target else 0)
            if cost <= allowance:
                target.append(item)
                remaining -= cost
                allowance -= cost

    include(materials, (
        pack_source(sources_by_id[source_id], 4_000, (selected_terms, question_terms))
        for source_id in directly_cited if source_id in sources_by_id
    ), 8_800, reserve=history_reserve)
    include(main_nodes, (pack_node(node) for node in nearby), 3_000, reserve=history_reserve)
    include(materials, (
        pack_source(sources_by_id[source_id], 2_400, (nearby_terms, question_terms))
        for source_id in related if source_id in sources_by_id and source_id not in directly_cited
    ), 4_800, reserve=history_reserve)

    focused_node_ids = {node["id"] for node in main_nodes}
    include(edges, (
        edge.model_dump() for edge in snapshot.edges
        if request.node_id in (edge.origin, edge.target)
        and edge.origin in focused_node_ids and edge.target in focused_node_ids
    ), 1_600, reserve=history_reserve)

    if snapshot.dialogues:
        latest = pack_latest_turn(snapshot.dialogues[-1], min(TURN_CHAR_LIMIT, remaining))
        if latest is not None:
            include(turns, [latest], TURN_CHAR_LIMIT)
            include(turns, (
                turn.model_dump(include={"request", "response"})
                for turn in reversed(snapshot.dialogues[-HISTORY_LIMIT:-1])
            ), TURN_CHAR_LIMIT - json_size(latest))
    include(messages, (
        message.model_dump() for message in reversed(snapshot.messages[-HISTORY_LIMIT:])
    ), 1_200)
    turns.reverse()
    messages.reverse()

    kept_node_ids = {node["id"] for node in main_nodes}
    include(main_nodes, (
        pack_node(node) for node in snapshot.nodes if node.id not in kept_node_ids
    ), 4_000)
    kept_node_ids = {node["id"] for node in main_nodes}
    kept_edge_ids = {edge["id"] for edge in edges}
    include(edges, (
        edge.model_dump() for edge in snapshot.edges
        if edge.id not in kept_edge_ids and edge.origin in kept_node_ids and edge.target in kept_node_ids
    ), 2_400)
    kept_source_ids = {source["id"] for source in materials}
    candidates = [source for source in snapshot.sources if source.id not in kept_source_ids]
    if selected is None:
        def relevance(source: Source) -> tuple[int, int]:
            terms = relevance_terms(source.title + " " + source.text)
            return len(terms & question_terms), len(terms & topic_terms)

        candidates.sort(key=relevance, reverse=True)
    include(materials, (
        pack_source(source, 1_600, (question_terms, topic_terms))
        for source in candidates
    ), remaining)
    kept_source_ids = {source["id"] for source in materials}
    for node in main_nodes:
        node["source_ids"] = [source_id for source_id in node["source_ids"] if source_id in kept_source_ids]
    return context
