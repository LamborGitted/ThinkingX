from collections.abc import Callable
from typing import Protocol

from .models import DialogueReply, Exploration, GraphPatch, Source, SubmitDialogue, Task, TaskPhase


ResearchProgress = Callable[[TaskPhase, int, str], None]


class SearchError(Exception):
    """A source search failure with a displayable message and HTTP status."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class SourceSearch(Protocol):
    async def search(self, query: str, *, limit: int) -> list[Source]: ...


class ResearchEngine(Protocol):
    async def propose(
        self, snapshot: Exploration, task: Task, search: SourceSearch,
        cancelled: Callable[[], bool], progress: ResearchProgress | None = None,
    ) -> GraphPatch: ...


class DialogueEngine(Protocol):
    """B04 returns content; C validates versions/citations and persists the full turn.

    snapshot includes the question, conditions, sources, graph and saved history.
    respond must not save data or start a research task; research_goal is a proposal.
    """

    async def respond(self, snapshot: Exploration, request: SubmitDialogue) -> DialogueReply: ...
