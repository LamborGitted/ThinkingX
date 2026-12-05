"""跨模块的 v1 数据契约。线上的 JSON 字段与 Python 字段同名。"""
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, HttpUrl, StringConstraints, model_validator


class WireModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Source(WireModel):
    id: str
    provider: Literal["fixture", "zhihu"]
    title: str
    author: str | None
    url: HttpUrl | None
    text: str = Field(min_length=1)
    text_scope: Literal["excerpt", "full_text"]

    @model_validator(mode="after")
    def require_live_link(self) -> Self:
        if self.provider == "zhihu" and not self.url:
            raise ValueError("知乎材料需要原文链接")
        return self


class Node(WireModel):
    id: str
    kind: Literal["question", "claim", "premise", "evidence", "counterexample", "user_belief"]
    text: str
    basis: Literal["user_input", "source", "inference"]
    source_ids: list[str]
    needs_review: bool

    @model_validator(mode="after")
    def require_citation(self) -> Self:
        if self.basis == "source" and not self.source_ids:
            raise ValueError("来源概括至少需要一条引用")
        return self


class Edge(WireModel):
    id: str
    origin: str
    target: str
    kind: Literal["addresses", "supports", "rebuts", "qualifies", "depends_on"]


class Message(WireModel):
    text: str
    node_id: str | None
    condition_version: int


DialogueText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class SubmitDialogue(WireModel):
    node_id: str | None = None
    message: DialogueText = Field(max_length=4000)
    condition_version: int = Field(ge=1)
    graph_version: int = Field(ge=1)


class DialogueCitation(WireModel):
    model_config = ConfigDict(revalidate_instances="always")

    source_id: DialogueText
    quote: DialogueText


class DialogueReply(WireModel):
    model_config = ConfigDict(revalidate_instances="always")

    reply: DialogueText
    intent: Literal["explain", "compare", "research"]
    citations: list[DialogueCitation]
    research_goal: DialogueText | None = None

    @model_validator(mode="after")
    def require_research_goal(self) -> Self:
        if self.intent == "research" and self.research_goal is None:
            raise ValueError("补查意图需要研究目标")
        return self


class DialogueTurn(WireModel):
    id: str
    created_at: AwareDatetime
    request: SubmitDialogue
    response: DialogueReply


class ErrorResponse(WireModel):
    # FastAPI uses a list for request validation errors and a string for service errors.
    detail: str | list[dict[str, object]]


class TaskResult(WireModel):
    summary: str
    added_nodes: int = Field(ge=0)
    added_edges: int = Field(ge=0)
    added_sources: int = Field(ge=0)
    review_reasons: list[str] = Field(default_factory=list)
    finish_reason: str | None = None


TaskPhase = Literal["queued", "searching", "extracting", "linking", "reviewing", "saving", "completed"]


class Task(WireModel):
    id: str
    query: str
    detail: str | None = None
    status: Literal["queued", "running", "completed", "cancelled", "failed"]
    condition_version: int = Field(ge=1)
    trigger: Literal["proactive"] | None = None
    phase: TaskPhase | None = None
    progress: int = Field(default=0, ge=0, le=100)
    result: TaskResult | None = None


class CardAction(WireModel):
    id: str
    label: str
    kind: Literal["ask", "conditions", "research"]


class NextStepCard(WireModel):
    id: str
    kind: Literal["follow-up", "condition", "discovery"]
    eyebrow: str
    title: str
    body: str
    actions: list[CardAction]
    node_id: str | None = None
    ask: str | None = None
    query: str | None = None


class Exploration(WireModel):
    id: str
    question: str
    conditions: dict[str, str]
    condition_version: int = Field(ge=1)
    graph_version: int = Field(ge=1)
    sources: list[Source]
    nodes: list[Node]
    edges: list[Edge]
    task: Task | None
    messages: list[Message] = Field(default_factory=list)
    dialogues: list[DialogueTurn] = Field(default_factory=list)
    next_step_cards: list[NextStepCard] | None = None


class GraphPatch(WireModel):
    exploration_id: str
    task_id: str
    condition_version: int = Field(ge=1)
    base_graph_version: int = Field(ge=1)
    add_sources: list[Source]
    add_nodes: list[Node]
    add_edges: list[Edge]
    attach_sources: dict[str, list[str]] = Field(default_factory=dict)
    review_node_ids: list[str]
    reason: str
    summary: str | None = None
    review_reasons: list[str] = Field(default_factory=list)


class CreateExploration(WireModel):
    question: str = Field(min_length=1, max_length=2000)
    conditions: dict[str, str] = Field(default_factory=dict)


class ChangeConditions(WireModel):
    conditions: dict[str, str]
    base_condition_version: int = Field(ge=1)


class SubmitMessage(WireModel):
    text: str = Field(min_length=1, max_length=4000)
    node_id: str | None = None


class StartResearch(WireModel):
    query: str = Field(min_length=1, max_length=2000)
    base_condition_version: int = Field(ge=1)


ProactiveRequestId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]


class StartProactiveResearch(WireModel):
    request_id: ProactiveRequestId
    base_condition_version: int = Field(ge=1)
    base_graph_version: int = Field(ge=1)


class ProactiveResearchStatus(WireModel):
    accepted: bool
    exploration: Exploration
