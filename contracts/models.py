"""跨模块的 v1 数据契约。线上的 JSON 字段与 Python 字段同名。"""
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator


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


class Task(WireModel):
    id: str
    query: str
    detail: str | None = None
    status: Literal["queued", "running", "completed", "cancelled", "failed"]
    condition_version: int = Field(ge=1)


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


class GraphPatch(WireModel):
    exploration_id: str
    task_id: str
    condition_version: int = Field(ge=1)
    base_graph_version: int = Field(ge=1)
    add_sources: list[Source]
    add_nodes: list[Node]
    add_edges: list[Edge]
    review_node_ids: list[str]
    reason: str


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
