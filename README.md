# ThinkingX · Prism 认知棱镜

Prism 把知乎材料整理成可以追溯原文的观点地图。当前能用虚构样例浏览节点、查看摘录、试跑一次地图增量。服务端已接通真实知乎搜索，模型抽取待接入。

## 从哪里开始

| 谁 | 在哪里开发 | 第一份交付 |
| --- | --- | --- |
| A · 界面 | [前端](apps/web/) | 用样例画出节点和关系，点击观点可看到依据（A01–A02）。 |
| B · AI 研究引擎 | [引擎示例](research/example.py) | 接入模型，把一组材料提取成带来源编号的观点（B01–B02）。 |
| C · 服务与统筹 | [服务端](apps/api/) | 向 A、B 提供统一的来源格式和实测样例，组织检索联调（C01–C03）。 |

**第一次联调由 C 组织。** 输入一个问题，C 取回知乎材料，B 提取带引用的观点，A 在页面上展示观点，让用户能点回原文。

[全部任务与验收标准](docs/tasks.md) · [共享数据样例](contracts/examples/exploration.json) · [知乎接入约定](docs/zhihu.md) · [协作与合并](AGENTS.md)

## 本地运行

在仓库根目录执行。前端需要 Node.js 22.12+ 和 npm，后端需要 uv 和 Python 3.12。

**单独看页面**，运行下面两行，打开终端显示的地址。

```sh
npm --prefix apps/web ci
npm --prefix apps/web run dev:fixture
```

**试跑研究引擎**，启动服务，再到[本地接口页](http://127.0.0.1:8000/docs)运行 `GET /api/v1/demo/patch` 查看候选增量。

```sh
uv sync --locked
uv run uvicorn apps.api.main:app --reload
```

**前后端联调**时，保持后端运行，在已安装前端依赖的另一终端执行 `npm --prefix apps/web run dev`。此时页面通过 `GET /api/v1/demo` 读取同一份样例。

**试跑真实知乎搜索**，配置服务端 Access Secret 后调用 `GET /api/v1/sources/zhihu`。[配置、调用示例与实测记录](docs/zhihu.md)
