"""使用注入的检索工具演示 B 的交付格式，内容来自样例摘录。"""
from asyncio import CancelledError
from collections.abc import Callable

from contracts.models import Exploration, GraphPatch, Node, Task
from contracts.ports import ResearchProgress, SourceSearch


class ExampleEngine:
    async def propose(
        self, snapshot: Exploration, task: Task, search: SourceSearch,
        cancelled: Callable[[], bool], progress: ResearchProgress | None = None,
    ) -> GraphPatch:
        report = progress or (lambda phase, percent, message: None)
        if cancelled():
            raise CancelledError
        report("searching", 20, "正在检索样例材料…")
        found = await search.search(task.query, limit=1)
        if cancelled():
            raise CancelledError
        seen = {source.id for source in snapshot.sources}
        additions = []
        for source in found:
            if source.id not in seen:
                additions.append(source)
                seen.add(source.id)
        report("saving", 90, "正在写入样例地图…")
        return GraphPatch(
            exploration_id=snapshot.id, task_id=task.id,
            condition_version=task.condition_version, base_graph_version=snapshot.graph_version,
            add_sources=additions,
            add_nodes=[
                Node(id=f"evidence:{source.id}", kind="evidence", text=source.text,
                     basis="source", source_ids=[source.id], needs_review=True)
                for source in additions
            ],
            add_edges=[], review_node_ids=[],
            reason="发现一条待复核的样例摘录。" if additions else "本次检索没有新增材料。",
            summary="发现一条待复核的样例摘录。" if additions else "本次检索没有新增材料。",
        )
