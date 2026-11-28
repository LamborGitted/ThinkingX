import asyncio
import json
from pathlib import Path

from httpx import ASGITransport, AsyncClient

from apps.api.main import app
from apps.api.sources.fixture import EXAMPLES, FixtureSearch
from contracts.models import Exploration, GraphPatch
from research.example import ExampleEngine

async def get(path: str):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        return await client.get(path)


def test_web_and_service_share_snapshot():
    response = asyncio.run(get("/api/v1/demo"))
    assert response.status_code == 200
    assert response.json() == json.loads((EXAMPLES / "exploration.json").read_text())
    snapshot = Exploration.model_validate(response.json())
    node_ids = {n.id for n in snapshot.nodes}
    source_ids = {s.id for s in snapshot.sources}
    assert all(set(n.source_ids) <= source_ids for n in snapshot.nodes)
    assert all({e.origin, e.target} <= node_ids for e in snapshot.edges)


def test_patch_matches_task_and_resolves_evidence():
    snapshot = Exploration.model_validate(asyncio.run(get("/api/v1/demo")).json())
    response = asyncio.run(get("/api/v1/demo/patch"))
    assert response.status_code == 200
    patch = GraphPatch.model_validate(response.json())
    assert patch.exploration_id == snapshot.id
    assert patch.condition_version == snapshot.condition_version == snapshot.task.condition_version
    assert patch.task_id == snapshot.task.id
    assert patch.base_graph_version == snapshot.graph_version
    assert len(patch.add_sources) == len(patch.add_nodes) == 1
    assert patch.add_nodes[0].source_ids == [patch.add_sources[0].id]


def test_unknown_query_returns_empty_patch():
    snapshot = Exploration.model_validate_json((EXAMPLES / "exploration.json").read_bytes())
    task = snapshot.task.model_copy(update={"query": "其他议题"})
    patch = asyncio.run(ExampleEngine().propose(snapshot, task, FixtureSearch(), lambda: False))
    assert not patch.add_nodes and not patch.add_sources


def test_committed_contract_matches_api():
    path = Path(__file__).resolve().parents[1] / "contracts/openapi.json"
    assert json.loads(path.read_text()) == app.openapi()
