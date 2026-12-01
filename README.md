# ThinkingX · Prism 认知棱镜

Prism 把知乎材料整理成一张**可以追溯原文的观点地图**：每个观点都标着它来自作者原话、用户输入，还是模型推断；每条关系都带方向与语义。目标不是替用户得出结论，而是让「答案是怎么形成的」变得可见、可检查。

> 当前阶段：普通模式支持输入问题、检索知乎、模型抽取与建图、保存和恢复探索、提交条件、按节点追问，带状态与结果的研究任务面板，以及断线与失败后的重试恢复。fixture 模式保留独立的离线交互样例。

![认知地图：问题、来源、推断三列分层，关系带箭头与图例](docs/assets/a02/desktop-map.png)

## 现在能做什么

- **看地图**：节点按 `basis` 分成「研究问题 / 来源 / 推断」三列，层内按出现顺序排列并垂直居中；补查只追加新槽位，已有卡片不重排。
- **读关系**：5 种关系各有颜色与线型，带箭头与图例——回应、支持、反驳、限定、依赖。
- **查依据**：点卡片，右侧先说明这条观点是「来源概括 / AI 推断 / 你的输入」，再给出标题、作者、原句与原文链接；摘录过长可展开，链接可复制，作者或链接缺失时明确写出「未提供」而不是留白。
- **展开详读**：「展开」打开焦点卡，看到完整文本、相邻关系、同一份来源卡片与待复查标记。
- **改条件**：点顶部条件卡或「条件 v2 · 调整」，用预设或直接输入改学习目标与使用方式。服务端比较新旧条件，把需要核对适用范围的观点标为「待复查」，并为当前条件保存检索建议。旧条件下运行中的任务会停止。两个标签页改同一字段时，面板会并列显示草稿和服务端值。
- **就图追问**：选中观点后在右栏底部提问，回答标注意图（解释 / 比较 / 需补查）并列出引用；点引用跳回来源卡。条件或图谱版本过期会提示重载，未配置模型时明确说明「这条提问没有保存」。
- **局部展开**：折叠任一节点分支（可多分支），被折叠处显示 `+N`，计数变成「1 / 3 个节点」。
- **整理视图**：拖动卡片（100% 缩放时），关系线实时跟随；一键复位；0.35–1.6 倍缩放、Ctrl/⌘+滚轮缩放、「适配全部节点」、空白处拖拽或方向键平移。
- **点关系看两端**：地图上的关系线可点选，也可 Tab 聚焦后按 Enter / 空格；两端卡片会同时描边，底部显示关系类型与两端观点。
- **进入与恢复**：探索 id 在 URL 里，刷新即可读回；载入失败按 404 / 5xx / 断网分别给出页面与重试倒计时，刷新失败时保留已有地图。细节见 [A09 进入与恢复](docs/A09-进入与恢复.md)。
- **增量**：补查回来后，新增节点、关系、材料会被标出，顶部给出「+N 观点 · +M 关系 · +K 材料」摘要；已有卡片位置与当前选择保持不变。细节见 [A07 地图增量展示](docs/A07-增量展示.md)。
- **下一步建议**：地图下方给出三类卡片（继续追问 / 调整条件 / 本轮新发现），按钮直接接到对话输入框、条件面板和补查输入框。当前是本地样例，细节见 [A08 三类卡片](docs/A08-三类卡片.md)。
- **看任务**：任务面板显示补查目标、状态、已运行时长和服务端进展。补查优先搜索用户目标，每轮最多检索两次、收集四条新材料，并可使用当前条件的检索建议。面板会显示新增数量、无新增或失败的原因，停止前需要二次确认。细节见 [A06 任务面板](docs/A06-任务面板.md)。

## 快速开始

需要 Node.js 22.12+ 与 npm；后端需要 [uv](https://docs.astral.sh/uv/) 与 Python 3.12。所有命令在仓库根目录执行。

**只看页面**（不启后端，直接读 `contracts/examples` 里的离线样例）：

```sh
npm --prefix apps/web ci
npm --prefix apps/web run dev:fixture
```

**运行一次真实探索**：按 `.env.example` 在仓库根目录的 `.env` 填写 `ZHIHU_ACCESS_SECRET`、`PRISM_MODEL_BASE_URL`（例如服务商的 API 地址，以 `/v1` 结尾时保留该路径）、`PRISM_MODEL_API_KEY` 和 `PRISM_MODEL_NAME`。模型接口须支持 Chat Completions 的 JSON 输出。

```sh
uv sync --locked
uv run --locked --env-file .env uvicorn apps.api.main:app --reload
```

另开终端执行 `npm --prefix apps/web ci` 和 `npm --prefix apps/web run dev`。打开 Vite 显示的地址，输入问题，点击「生成地图」。服务搜索最多五条知乎材料，校验模型引用后建图。无材料时保存带资料缺口的地图。请求失败会保留输入，可重试。

成功后地址中的 `?exploration=…` 指向这份地图。刷新或重启服务可恢复地图、条件、追问及任务；默认数据库是 `.local/prism.sqlite3`，可用 `PRISM_DB_PATH` 指定。首版使用单个服务进程；服务重启中断的任务标为失败，可手动重试。

**主要接口**（请求与响应可在本机 `/docs` 查看）：

| 方法与路径 | 请求与结果 |
| --- | --- |
| POST `/api/v1/explorations` | 提交 `question` 和可选 `conditions`，返回 201 和已保存的快照 |
| GET `/api/v1/explorations/{id}` | 读取当前快照，未知编号返回 404 |
| POST `/api/v1/explorations/{id}/conditions` | 提交 `conditions` 和 `base_condition_version`，过期返回 409 |
| POST `/api/v1/explorations/{id}/messages` | 提交 `text` 和可选 `node_id`，记录追问及当时条件版本 |
| POST `/api/v1/explorations/{id}/dialogues` | 提交 `node_id`、`message`、`condition_version`、`graph_version`，返回回答、意图、引用及可选研究目标；完整问答保存到快照的 `dialogues`；版本过期返回 409，未配置模型返回 503 |
| POST `/api/v1/explorations/{id}/tasks` | 提交 `query` 和 `base_condition_version`，返回 202，后台执行一次补查 |
| POST `/api/v1/explorations/{id}/tasks/{task_id}/stop` | 停止当前任务，迟到结果无法写入 |

配置模型后，A05 通过 `/dialogues` 提交追问，B04 根据当前地图、条件和来源生成回答。详见 [C05 对话接口](docs/C05-对话接口.md) 和 [A05 就一条观点继续问](docs/A05-对话.md)。

B05 生成可沿用的观点编号、待复查原因和检索方向，并按条件版本保存到 SQLite。模型未配置或暂时不可用时，条件仍可保存，已有观点会标为待复查。B06–B07 生成候选 `GraphPatch`，服务端核对任务、条件和地图版本及引用后再一次性写入。只有实际地图变化才会递增 `graph_version`。

**试真实知乎搜索**：配置 Access Secret 后调用 `GET /api/v1/sources/zhihu`，配置与实测记录见 [docs/zhihu.md](docs/zhihu.md)。

## 仓库结构

```text
apps/web/          Vue 3 + TypeScript + Vite 的前端；地图在 src/App.vue
apps/api/          FastAPI 服务：样例数据、增量 patch、知乎搜索
research/          模型观点抽取、初始地图、对话与示例引擎
contracts/         共享模型与端口：models.py、ports.py、openapi.json、examples/
docs/              任务清单、知乎接入约定、A02–A10 的实现记录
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
npm --prefix apps/web test                      # 15 条交互用例（Playwright）
npm --prefix apps/web run test:unit             # 14 条布局/折叠/差分单测（Vitest）
npm --prefix apps/web run test:acceptance       # 六步验收：起 fixture 服务、断言、截图
npm --prefix apps/web run test:api              # 真实后端冒烟（需先起 uvicorn + dev）
```

前端交互另有浏览器实测（拖动、折叠、键盘、390px 布局），截图见 [docs/assets/a02/](docs/assets/a02/)；来源详情（作者缺失、非法链接、复制回读、移动端换行）见 [docs/assets/a03/](docs/assets/a03/)，细节记在 [A03 来源详情](docs/A03-来源详情.md)；条件编辑（预设选择、提交、空值校验、双标签页冲突、移动端）见 [docs/assets/a04/](docs/assets/a04/)，细节记在 [A04 目标与条件](docs/A04-目标与条件.md)；按节点追问（意图、引用高亮、409/503、窄屏固定输入框）见 [docs/assets/a05/](docs/assets/a05/)，细节记在 [A05 就一条观点继续问](docs/A05-对话.md)；增量标记与位置冻结记在 [A07 地图增量展示](docs/A07-增量展示.md)；任务面板的运行/停止确认/失败/完成见 [docs/assets/a06/](docs/assets/a06/)，细节记在 [A06 任务面板](docs/A06-任务面板.md)；载入骨架、404、断线重连与刷新失败保留地图见 [docs/assets/a09/](docs/assets/a09/)，细节记在 [A09 进入与恢复](docs/A09-进入与恢复.md)；下一步卡片见 [docs/assets/a08/](docs/assets/a08/)，细节记在 [A08 三类卡片](docs/A08-三类卡片.md)。六步验收脚本与逐张截图见 [docs/assets/a10/](docs/assets/a10/)，用法与抓到的三个布局问题记在 [A10 交互验收](docs/A10-交互验收.md)。

## 已知限制

- 对话可提出补查目标。启动补查仍需调用任务接口。完整的多轮研究、进度事件和通用补丁合并仍在任务清单中。
- 关系边可点选、可 Tab 聚焦后按 Enter/空格，两端卡片同时描边；画布支持适配、滚轮缩放与平移；关系线与展开卡支持键盘，弹层内 Tab 被约束在层内。
- 布局、折叠、差分与视图控制已抽到 `src/map/` 并有 Vitest 单测；地图与面板仍在单个 `App.vue`（约 3300 行），历史主题样式待清理。
- 研究任务没有真实阶段与百分比（等契约 R3 的 `Task.stage/progress`），面板只显示状态、前端计时和服务端 `detail` 原文。

## 协作

分工与验收标准见 [docs/tasks.md](docs/tasks.md)，分支、契约同步与合并前检查见 [AGENTS.md](AGENTS.md)。
