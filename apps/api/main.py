from fastapi import FastAPI

from contracts.models import Exploration, GraphPatch
from research.example import ExampleEngine
from .sources.fixture import EXAMPLES, FixtureSearch

app = FastAPI(title="Prism · 认知棱镜", version="0.1.0")


@app.get("/healthz")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/v1/demo", response_model=Exploration)
def demo() -> Exploration:
    return Exploration.model_validate_json((EXAMPLES / "exploration.json").read_bytes())


@app.get("/api/v1/demo/patch", response_model=GraphPatch)
async def demo_patch() -> GraphPatch:
    snapshot = demo()
    assert snapshot.task is not None, "联调样例缺少任务"
    return await ExampleEngine().propose(snapshot, snapshot.task, FixtureSearch(), lambda: False)
