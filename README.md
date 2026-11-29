# ThinkingX · Prism 认知棱镜

Prism 把知乎材料整理成一张**可以追溯原文的观点地图**：每个观点都标着它来自作者原话、用户输入，还是模型推断；每条关系都带方向与语义。目标不是替用户得出结论，而是让「答案是怎么形成的」变得可见、可检查。

> 当前阶段：A 侧 A01–A04 已完成（认知地图分层布局 + 卡片交互 + 来源详情 + 条件编辑），C 侧已接通真实知乎站内搜索，B 侧提供抽取示例；真实模型抽取与端到端联调仍在进行。

![认知地图：问题、来源、推断三列分层，关系带箭头与图例](docs/assets/a02/desktop-map.png)

## 现在能做什么

- **看地图**：节点按 `basis` 分成「研究问题 / 来源 / 推断」三列，层内按连接关系排序并垂直居中。
- **读关系**：5 种关系各有颜色与线型，带箭头与图例——回应、支持、反驳、限定、依赖。
- **查依据**：点卡片，右侧先说明这条观点是「来源概括 / AI 推断 / 你的输入」，再给出标题、作者、原句与原文链接；摘录过长可展开，链接可复制，作者或链接缺失时明确写出「未提供」而不是留白。
- **展开详读**：「展开」打开焦点卡，看到完整文本、相邻关系、同一份来源卡片与待复查标记。
- **改条件**：点顶部条件卡或「条件 v2 · 调整」，用预设或直接输入改学习目标与使用方式；提交后面板关闭，页面显示服务端采用的 `条件 vN`，任务面板同步到同一版本。
- **局部展开**：折叠任一节点分支（可多分支），被折叠处显示 `+N`，计数变成「1 / 3 个节点」。
- **整理视图**：拖动卡片（100% 缩放时），关系线实时跟随；一键复位；0.7–1.6 倍缩放。
- **增量**：服务端提供只增不改的 `GraphPatch` 示例，用于验证「改条件后补查」的合图流程。

## 快速开始

需要 Node.js 22.12+ 与 npm；后端需要 [uv](https://docs.astral.sh/uv/) 与 Python 3.12。所有命令在仓库根目录执行。

**只看页面**（不启后端，直接读 `contracts/examples` 里的离线样例）：

```sh
npm --prefix apps/web ci
npm --prefix apps/web run dev:fixture
```

**起后端**，再打开 <http://127.0.0.1:8000/docs> 试 `GET /api/v1/demo` 与 `GET /api/v1/demo/patch`：

```sh
uv sync --locked
uv run uvicorn apps.api.main:app --reload
```

**前后端联调**：后端保持运行，另开终端执行 `npm --prefix apps/web run dev`，页面会通过 `GET /api/v1/demo` 读取同一份样例。

**试真实知乎搜索**：配置 Access Secret 后调用 `GET /api/v1/sources/zhihu`，配置与实测记录见 [docs/zhihu.md](docs/zhihu.md)。

## 仓库结构

```text
apps/web/          Vue 3 + TypeScript + Vite 的前端；地图在 src/App.vue
apps/api/          FastAPI 服务：样例数据、增量 patch、知乎搜索
research/          研究引擎示例（ExampleEngine）
contracts/         共享模型与端口：models.py、ports.py、openapi.json、examples/
docs/              任务清单、知乎接入约定、A02–A04 的实现记录
tests/             契约与交接测试
```

## 地图是怎么排的

横轴按 `basis` 固定三列，纵轴按层内顺序排槽位——位置只由数据本身决定，同一份数据永远画出同一张图。层内顺序用重心（barycenter）双向扫掠排序减少交叉；节点多时画布限高并在内部滚动，不把整页撑长。窄屏（≤700px）改成单列纵向布局。

配色与线型全部来自节点和关系的语义，改数据不需要改样式：

| 关系 | 颜色 | 线型 |
| --- | --- | --- |
| 回应 `addresses` | 灰蓝 | 虚线 |
| 支持 `supports` | 青绿 | 实线 |
| 反驳 `rebuts` | 珊瑚 | 长点划 |
| 限定 `qualifies` | 土黄 | 短划 |
| 依赖 `depends_on` | 淡紫 | 点线 |

设计取舍、坐标换算、折叠与增量的语义、已知缺口，都写在 [A02 架构与思路](docs/A02-认知地图-架构与思路.md) 里。

## 数据契约

- [contracts/models.py](contracts/models.py)：`Source`、`Node`、`Edge`、`Exploration`、`GraphPatch` 的字段与硬约束（`basis=source` 必须引用来源，知乎来源必须有链接）。
- [contracts/ports.py](contracts/ports.py)：检索与研究引擎的调用签名，`ResearchEngine.propose(snapshot, task, search, cancelled)` 只返回增量。
- 版本：`condition_version` 随条件变化递增，`graph_version` 随合图递增，`base_graph_version` 用来拒绝迟到的旧补丁。

改了公共模型或 HTTP 路由，按顺序重新生成并提交：

```sh
uv run --locked python -m contracts.export
npm --prefix apps/web run contracts
```

## 验证

```sh
uv run --locked pytest                          # 契约、交接与知乎搜索
npm --prefix apps/web run build                 # vue-tsc + vite build
```

前端交互另有浏览器实测（拖动、折叠、键盘、390px 布局），截图见 [docs/assets/a02/](docs/assets/a02/)；来源详情（作者缺失、非法链接、复制回读、移动端换行）见 [docs/assets/a03/](docs/assets/a03/)，细节记在 [A03 来源详情](docs/A03-来源详情.md)；条件编辑（预设选择、提交、空值校验、移动端）见 [docs/assets/a04/](docs/assets/a04/)，细节与待确认的服务端契约记在 [A04 目标与条件](docs/A04-目标与条件.md)。

## 已知限制

- 真实模型抽取未接入；页面上的观点仍来自离线样例。
- 条件提交的 HTTP 路由（`POST /api/v1/explorations/{id}/conditions`）尚未实现，属 C05；离线样例会在本页按同一语义模拟「服务端采用」，版本号与任务面板都会更新。
- 关系边不可点选，只能通过选中节点高亮相邻边；暂无 fit/pan。
- 地图仍集中在单个 `App.vue`（约 2100 行），布局函数尚未抽成可单测的纯模块，历史主题样式待清理。

## 协作

分工与验收标准见 [docs/tasks.md](docs/tasks.md)，分支、契约同步与合并前检查见 [AGENTS.md](AGENTS.md)。
