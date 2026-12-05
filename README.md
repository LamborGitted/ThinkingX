# ThinkingX · Prism 认知棱镜

Prism 把知乎材料整理成一张**可以追溯原文的观点地图**：每个观点都标着它来自作者原话、用户输入，还是模型推断；每条关系都带方向与语义。目标不是替用户得出结论，而是让「答案是怎么形成的」变得可见、可检查。

![认知地图：问题、来源、推断三列分层，关系带箭头与图例](docs/assets/a02/desktop-map.png)

> **当前状态**：A 侧交互到 A10，B 侧到 B09，C 侧到 C06。真实链路（知乎检索 → 抽取 → 建图 → 条件 → 追问 → 补查）已有联调记录。主动补查的真实服务复验仍依赖可用的模型接口。

## 进度

| 开发线 | 已完成 | 进行中 / 未开始 |
| --- | --- | --- |
| A 界面与交互 | A01–A10 全部有实现，A08 已接入动态卡片 | 主题收敛 |
| B 研究引擎 | B01–B09：抽取、初始地图、对话、条件分析、补查增量、动态卡片、主动补查 | B10 研究质量检查 |
| C 来源与服务 | C01–C05：知乎检索、探索/条件/对话/任务接口、SQLite 持久化 | C06 收尾、C07 进度事件、C08 通用补丁校验、C09 部署、C10 验收材料 |

任务口径与验收标准见 [docs/tasks.md](docs/tasks.md)。

## 现在能做什么

- **看地图**：节点按 `basis` 分成「研究问题 / 来源 / 推断」三列，层内按出现顺序排槽位并垂直居中；补查只追加新槽位，已有卡片不重排。
- **读关系**：5 种关系各有颜色与线型，带箭头与图例——回应、支持、反驳、限定、依赖。关系线可点选，也可 Tab 聚焦后按 <kbd>Enter</kbd> / <kbd>Space</kbd>，两端卡片同时描边。
- **查依据**：点卡片，右侧先说明这条观点是「来源概括 / AI 推断 / 你的输入」，再给出标题、作者、原句与原文链接；摘录过长可展开，链接可复制，作者或链接缺失时明确写出「未提供」而不是留白。
- **展开详读**：「展开」打开焦点卡，看到完整文本、相邻关系、同一份来源卡片与待复查标记。
- **改条件**：点顶部的条件摘要「条件 v2 · 独立解题 / 先尝试，再看提示」，用预设或直接输入改学习目标与使用方式。服务端按新条件分析适用范围，把需要核对的观点标为「待复查」，并按条件版本保存检索建议；旧条件下运行中的任务会停止。两个标签页改同一字段时，面板并列显示草稿和服务端值。
- **就图追问**：选中观点后在右栏底部提问，回答标注意图（解释 / 比较 / 需补查）并列出引用；点引用跳回来源卡。条件或图谱版本过期会提示重载，未配置模型时明确说明「这条提问没有保存」。
- **局部展开**：折叠任一节点分支（可多分支），被折叠处显示 `+N`，计数变成「1 / 3 个节点」。
- **整理视图**：拖动卡片（100% 缩放时），关系线实时跟随；一键复位；0.35–1.6 倍缩放、Ctrl/⌘+滚轮缩放、「适配全部节点」、空白处拖拽或方向键平移。
- **进入与恢复**：探索 id 在 URL 里，刷新即可读回；载入失败按 404 / 5xx / 断网分别给出页面与重试倒计时，刷新失败时保留已有地图。细节见 [A09 进入与恢复](docs/A09-进入与恢复.md)。
- **增量**：补查回来后，新增节点、关系、材料会被标出，顶部给出「+N 观点 · +M 关系 · +K 材料」摘要；已有卡片位置与当前选择保持不变。细节见 [A07 地图增量展示](docs/A07-增量展示.md)。
- **第一次来**：右上角「怎么用」随时打开五步导览，按页面从上到下——顶部问题栏、三层地图、依据与原文、条件与补查，最后一步「你试试」带你用自己的问题开始；首访一次气泡提示，每次打开都从第 1 步开始。细节见 [A11 首次使用引导](docs/A11-首次使用引导-开发计划.md)。
- **下一步建议**：地图下方的卡片来自当前观点、适用条件和已保存的补查增量。点击可填入追问、打开条件面板或准备下一轮补查。刷新后仍可查看当前任务的发现。细节见 [A08 / B08 三类卡片](docs/A08-三类卡片.md)。
- **主动补查**：点击任务面板的「主动补查一次」，按当前研究选择一个目标并启动一轮。任务可停止，重复请求会去重。细节见 [B09 主动补查](docs/B09-主动补查.md)。
- **看任务**：任务面板显示补查目标、状态、已运行时长和服务端进展。补查优先搜索用户目标，每轮最多检索两次、收集四条新材料，并可使用当前条件的检索建议。面板会显示新增数量、无新增或失败的原因，停止前需要二次确认。细节见 [A06 任务面板](docs/A06-任务面板.md)。

## 快速开始

需要 Node.js 22.12+ 与 npm；后端需要 [uv](https://docs.astral.sh/uv/) 与 Python 3.12。所有命令在仓库根目录执行。

### 只看页面（离线样例，不启后端）

```sh
npm --prefix apps/web ci
npm --prefix apps/web run dev:fixture
```

### 运行一次真实探索

按 `.env.example` 在仓库根目录的 `.env` 填写：

| 变量 | 说明 |
| --- | --- |
| `ZHIHU_ACCESS_SECRET` | 知乎站内搜索的 Access Secret |
| `PRISM_MODEL_BASE_URL` | 模型接口地址，以 `/v1` 结尾时保留该路径 |
| `PRISM_MODEL_API_KEY` | 模型接口密钥 |
| `PRISM_MODEL_NAME` | 模型名，接口须支持 Chat Completions 的 JSON 输出 |

```sh
uv sync --locked
uv run --locked --env-file .env uvicorn apps.api.main:app --reload
```

另开终端：

```sh
npm --prefix apps/web ci
npm --prefix apps/web run dev
```

只想用一个地址展示（真实后端，不走开发服务器）：

```sh
npm --prefix apps/web run build
npm --prefix apps/web run preview   # http://127.0.0.1:5178/
```

`preview` 已把 `/api` 代理到 `127.0.0.1:8000`，前后端同源。前端两种模式的细节、密钥与排错见 [apps/web/README.md](apps/web/README.md)。

打开页面后，在搜索框输入问题按回车（或点右侧箭头）开始。搜索最多五条知乎材料，校验模型引用后建图；无材料时保存带资料缺口的地图。请求失败会保留输入，可重试。

成功后地址中的 `?exploration=…` 指向这份地图。刷新或重启服务可恢复地图、条件、追问及任务；默认数据库是 `.local/prism.sqlite3`，可用 `PRISM_DB_PATH` 指定。首版使用单个服务进程；服务重启中断的任务标为失败，可手动重试。

## 主要接口

请求与响应可在本机 `/docs` 查看。

| 方法与路径 | 请求与结果 |
| --- | --- |
| `POST /api/v1/explorations` | 提交 `question` 和可选 `conditions`，返回 `201` 和已保存的快照 |
| `GET /api/v1/explorations/{id}` | 读取当前快照，未知编号返回 `404` |
| `POST /api/v1/explorations/{id}/conditions` | 提交 `conditions` 和 `base_condition_version`；过期返回 `409`，响应头 `X-Prism-Conflict: condition_version` 或 `graph_version` 说明冲突来源 |
| `POST /api/v1/explorations/{id}/messages` | 提交 `text` 和可选 `node_id`，记录追问及当时条件版本 |
| `POST /api/v1/explorations/{id}/dialogues` | 提交 `node_id`、`message`、`condition_version`、`graph_version`，返回回答、意图、引用及可选研究目标；完整问答保存到快照的 `dialogues` |
| `POST /api/v1/explorations/{id}/tasks` | 提交 `query` 和 `base_condition_version`，返回 `202`，后台执行一次补查 |
| `POST /api/v1/explorations/{id}/tasks/proactive` | 提交当前地图版本、条件版本和请求编号，返回 `202` 与探索快照 |
| `GET /api/v1/explorations/{id}/tasks/proactive/{request_id}` | 只读确认该请求是否已被接受，并返回当前探索快照 |
| `POST /api/v1/explorations/{id}/tasks/{task_id}/stop` | 停止当前任务，迟到结果无法写入 |

- 追问由 B04 根据当前地图、条件和来源生成回答，详见 [C05 对话接口](docs/C05-对话接口.md) 与 [A05 就一条观点继续问](docs/A05-对话.md)。
- B05 生成可沿用的观点编号、待复查原因和检索方向，按条件版本保存到 SQLite；模型不可用时条件仍可保存，已有观点标为待复查。
- B06–B07 生成候选 `GraphPatch`，服务端核对任务、条件和地图版本及引用后再一次性写入；只有实际地图变化才递增 `graph_version`。
- 知乎检索可直接试：`GET /api/v1/sources/zhihu?query=错题本复盘`，配置与实测记录见 [docs/zhihu.md](docs/zhihu.md)。

## 地图是怎么排的

横轴按 `basis` 固定三列，纵轴按层内出现顺序分配槽位——位置只由数据本身决定，同一份数据永远画出同一张图。补查追加在所属列末尾，已有卡片不移动；跨列关系沿两列之间的走廊走线，同一端点的多条边做 fan 偏移，避免穿过卡片。节点多时画布限高并在内部滚动，不把整页撑长；窄屏（≤700px）改成单列纵向布局，按「问题 → 来源 → 推断」重排整列。

配色与线型全部来自节点和关系的语义，改数据不需要改样式：

| 关系 | 颜色 | 线型 |
| --- | --- | --- |
| 回应 `addresses` | 灰蓝 | 虚线 |
| 支持 `supports` | 青绿 | 实线 |
| 反驳 `rebuts` | 珊瑚 | 长点划 |
| 限定 `qualifies` | 土黄 | 短划 |
| 依赖 `depends_on` | 淡紫 | 点线 |

布局、折叠与差分的纯函数在 [`apps/web/src/map/`](apps/web/src/map/)，有 Vitest 单测；适配/缩放/平移也在其中。设计取舍与坐标换算写在 [A02 架构与思路](docs/A02-认知地图-架构与思路.md)。

## 仓库结构

```text
apps/web/          Vue 3 + TypeScript + Vite
  src/App.vue      页面与交互
  src/map/         布局、边路径、折叠、差分（纯函数 + 单测）
  tests/           Playwright：交互、恢复、关系、A10 验收、真实后端冒烟
  tests-unit/      Vitest：布局内核
apps/api/          FastAPI：探索、条件、对话、任务、知乎搜索、SQLite
research/          模型抽取、初始地图、对话引擎、条件分析、补查增量
contracts/         共享模型与端口：models.py、ports.py、openapi.json、examples/
docs/              任务清单、知乎接入、A02–A10 的实现记录与截图、A 系列收尾状态
tests/             契约、交接与后端测试
```

## 数据契约

- [contracts/models.py](contracts/models.py)：`Source`、`Node`、`Edge`、`Exploration`、`GraphPatch` 的字段与硬约束（`basis=source` 必须引用来源，知乎来源必须有链接）。
- [contracts/ports.py](contracts/ports.py)：检索、研究与对话引擎的调用签名；`ResearchEngine.propose` 只返回增量，`GraphPatch.attach_sources` 用于把新材料挂到已有观点。
- 版本：`condition_version` 随条件变化递增，`graph_version` 随合图递增，`base_graph_version` 用来拒绝迟到的旧补丁。

改了公共模型或 HTTP 路由，按顺序重新生成并提交：

```sh
uv run --locked python -m contracts.export
npm --prefix apps/web run contracts
```

## 验证

```sh
uv run --locked pytest                          # 123 条：契约、交接、后端、知乎
npm --prefix apps/web run build                 # vue-tsc + vite build
npm --prefix apps/web test                      # 29 条交互用例（Playwright）
npm --prefix apps/web run test:unit             # 19 条布局/折叠/差分/视图控制单测（Vitest）
npm --prefix apps/web run test:acceptance       # 六步验收：起 fixture 服务、断言、截图
npm --prefix apps/web run test:api              # 真实后端冒烟（需先起 uvicorn + dev）
```

浏览器实测与逐张截图：

| 范围 | 截图 | 说明 |
| --- | --- | --- |
| 地图、折叠、拖动、关系选中 | [docs/assets/a02/](docs/assets/a02/) | [A02 架构与思路](docs/A02-认知地图-架构与思路.md) |
| 来源详情 | [docs/assets/a03/](docs/assets/a03/) | [A03 来源详情](docs/A03-来源详情.md) |
| 条件编辑与冲突 | [docs/assets/a04/](docs/assets/a04/) | [A04 目标与条件](docs/A04-目标与条件.md) |
| 按节点追问 | [docs/assets/a05/](docs/assets/a05/) | [A05 就一条观点继续问](docs/A05-对话.md) |
| 任务面板 | [docs/assets/a06/](docs/assets/a06/) | [A06 任务面板](docs/A06-任务面板.md) |
| 增量与排布 | [docs/assets/a07/](docs/assets/a07/) | [A07 地图增量展示](docs/A07-增量展示.md) |
| 三类卡片 | [docs/assets/a08/](docs/assets/a08/) | [A08 三类卡片](docs/A08-三类卡片.md) |
| 载入、404、断线、空结果 | [docs/assets/a09/](docs/assets/a09/) | [A09 进入与恢复](docs/A09-进入与恢复.md) |
| 六步验收 | [docs/assets/a10/](docs/assets/a10/) | [A10 交互验收](docs/A10-交互验收.md) |

## 接下来

| 优先级 | 事项 | 负责 | 依赖 |
| --- | --- | --- | --- |
| P0 | 模型接口可达（换 base URL 或中转） | C | 外部网络 |
| P0 | `Task.result` / `Task.stage` / `conditions/preview` 契约 | C | 讨论确认 |
| P1 | B08 真实服务联调 | B、C | 模型接口可达 |
| P1 | 主题收敛 | A | 需要一次带像素基线的迁移 |
| P1 | C07 进度事件、C08 通用补丁校验 | C | R3 / R7 |
| P2 | C09 演示环境、C10 验收材料 | C | P0 |

## 已知限制

- 对话可提出补查目标，启动补查仍需调用任务接口；完整的多轮研究、进度事件和通用补丁合并在任务清单中。
- 关系线可点选、可键盘操作，画布支持适配、滚轮缩放与平移，弹层内 Tab 被约束在层内。
- 地图与面板仍在单个 `App.vue`（约 3300 行）；布局、折叠、差分已抽到 `src/map/` 并有单测，历史主题样式尚未清理。
- 研究任务没有真实阶段与百分比（等契约 `Task.stage/progress`），面板只显示状态、前端计时和服务端 `detail` 原文。
- 知乎来源 id 有一半是负数（上游 64 位 id 按有符号输出），展示无影响，但不要按数值排序或转 `int32`。

## 协作

分工与验收标准见 [docs/tasks.md](docs/tasks.md)，分支、契约同步与合并前检查见 [AGENTS.md](AGENTS.md)。
