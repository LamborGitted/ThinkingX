import os
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query

from contracts.models import Exploration, GraphPatch, Source
from contracts.ports import SearchError
from research.example import ExampleEngine
from .dialogues import router as dialogues_router
from .explorations import router
from .store import own_database, recover_interrupted_tasks
from .sources.fixture import EXAMPLES, FixtureSearch
from .sources.zhihu import ZhihuSearch

@asynccontextmanager
async def lifespan(app: FastAPI):
    with own_database():
        recover_interrupted_tasks()
        yield


app = FastAPI(lifespan=lifespan, title="Prism · 认知棱镜", version="0.1.0")
app.include_router(router)
app.include_router(dialogues_router)


@app.get("/healthz")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/v1/demo", response_model=Exploration, response_model_exclude_unset=True)
def demo() -> Exploration:
    return Exploration.model_validate_json((EXAMPLES / "exploration.json").read_bytes())


@app.get("/api/v1/demo/patch", response_model=GraphPatch)
async def demo_patch() -> GraphPatch:
    snapshot = demo()
    assert snapshot.task is not None, "联调样例缺少任务"
    return await ExampleEngine().propose(snapshot, snapshot.task, FixtureSearch(), lambda: False)


async def zhihu_search() -> AsyncIterator[ZhihuSearch]:
    async with httpx.AsyncClient() as client:
        yield ZhihuSearch(client, os.getenv("ZHIHU_ACCESS_SECRET", ""))


@app.get("/api/v1/sources/zhihu", response_model=list[Source], summary="检索知乎站内材料")
async def search_sources(
    search: Annotated[ZhihuSearch, Depends(zhihu_search)],
    query: Annotated[str, Query(min_length=1)],
    limit: Annotated[int, Query(ge=1, le=10)] = 5,
) -> list[Source]:
    try:
        return await search.search(query, limit=limit)
    except SearchError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
