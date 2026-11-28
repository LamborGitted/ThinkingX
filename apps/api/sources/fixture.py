from pathlib import Path

from contracts.models import Source

EXAMPLES = Path(__file__).resolve().parents[3] / "contracts" / "examples"


class FixtureSearch:
    """固定演示查询，便于独立联调和检查空结果。"""

    async def search(self, query: str, *, limit: int) -> list[Source]:
        if query != "独立解题时，学生怎样使用提示？" or limit < 1:
            return []
        return [Source.model_validate_json((EXAMPLES / "supplement.json").read_bytes())]
