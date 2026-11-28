from collections.abc import Callable
from typing import Protocol

from .models import Exploration, GraphPatch, Source, Task


class SourceSearch(Protocol):
    async def search(self, query: str, *, limit: int) -> list[Source]: ...


class ResearchEngine(Protocol):
    async def propose(
        self, snapshot: Exploration, task: Task, search: SourceSearch,
        cancelled: Callable[[], bool],
    ) -> GraphPatch: ...
