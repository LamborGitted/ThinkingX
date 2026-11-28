"""从仓库根目录执行 uv run python -m contracts.export。"""
import json
from pathlib import Path

from apps.api.main import app

if __name__ == "__main__":
    output = Path(__file__).with_name("openapi.json")
    output.write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
