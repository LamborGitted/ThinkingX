# ThinkingX · Prism 认知棱镜

Prism 把知乎检索材料整理成一张**可核对依据的观点地图**。每个观点都标明它属于来源概括、用户输入还是 AI 推断，每条关系都有方向和含义。你可以查看结论是怎么形成的，并沿来源链接继续核对。

![认知地图：问题、来源、推断三列分层，关系带箭头与图例](docs/assets/a02/desktop-map.png)

> 2026-12-06 严格真实验收 **2/2 通过**，覆盖知乎检索与建图、引用校验、条件变更、取消、两轮补查、发现卡定位、重启恢复和缺密钥错误处理。C09 仍待验证真实空检索和匿名全文访问，C10 仍待队友在空白环境完成交接。[验收结果（PR #26）](https://github.com/LamborGitted/ThinkingX/pull/26) · [C09 验收范围](docs/C09-严格验收与演示.md)

## 快速开始

需要 Node.js 22.12+ 和 npm。以下命令都在仓库根目录执行。

### 离线样例

```sh
npm --prefix apps/web ci
npm --prefix apps/web run dev:fixture
```

打开终端显示的地址，查看样例地图和材料摘录。点「看一次查找示例」可以看看新材料如何加到地图上。

### 真实演示

安装 uv 和 Python 3.12。首次配置时，将 `.env.example` 复制为仓库根目录的 `.env`，填写以下变量。[uv 安装说明](https://docs.astral.sh/uv/)

| 变量 | 说明 |
| --- | --- |
| `ZHIHU_ACCESS_SECRET` | 知乎站内搜索的 Access Secret |
| `PRISM_MODEL_BASE_URL` | 模型接口基础地址，服务商要求 `/v1` 时保留该路径 |
| `PRISM_MODEL_API_KEY` | 模型接口密钥 |
| `PRISM_MODEL_NAME` | 支持 Chat Completions JSON 输出的模型名 |

```sh
uv sync --locked
npm --prefix apps/web ci
npm --prefix apps/web run demo
```

在搜索框输入问题并按回车。Prism 会从知乎找相关材料，整理成一张带出处的观点地图。通常需要几十秒。如果这次没能生成地图，问题会留在搜索框里，可以直接重试。[打开 Prism 演示](http://127.0.0.1:15173/)

演示 API 默认使用 `127.0.0.1:18000`，数据保存在 `.local/demo/prism.sqlite3`。按 Ctrl+C 停止服务。再次启动后，打开保存的 `?exploration=…` 地址可继续查看地图、条件、追问和任务。端口占用时可设置 `PRISM_API_PORT` 和 `PRISM_WEB_PORT` 后重启演示。[本地验证与演示步骤](docs/本地验证.md)

开发模式、生产预览和代理配置见[前端运行说明](apps/web/README.md)。

## 进度

| 开发线 | 已完成 | 进行中 / 未开始 |
| --- | --- | --- |
| A 界面与交互 | A01–A11 已实现，包含动态卡片与首次使用导览 | 主题收敛 |
| B 研究引擎 | B01–B09：抽取、初始地图、对话、条件分析、补查增量、动态卡片、主动补查 | B10 研究质量检查 |
| C 来源与服务 | C01–C05 已有实现，C06 生命周期与 C08 合图保护已有测试 | C07 进度事件、C08 通用化、C09 严格联调、C10 演示交接 |

任务口径与验收标准见 [docs/tasks.md](docs/tasks.md)。

## 现在能做什么

- **看地图**时，可以按「研究问题」「来源观点」「AI 推断」读卡片。点选连线可以查看两端的观点和关系，也可以用 Tab 选中后按 <kbd>Enter</kbd> 或 <kbd>Space</kbd>。
- **查依据**时，右栏会标出观点属于「来源概括」「AI 推断」还是「你的输入」。来源卡会展示材料标题、作者和摘录。点「展开摘录」读更多片段，点「打开来源页」可以到原站核对，原站可能要求登录或付费。
- **展开详读**可以查看完整的观点文字、相关观点和引用材料。
- **改条件**时，点顶部的条件摘要修改学习目标和使用方式，然后点「保存条件」。Prism 会重新检查哪些观点适用，并停止按旧条件进行的查找。如果条件已在别处修改，面板会并列展示「你填写的」和「已保存的」。
- **就图追问**时，选中卡片后点「问这条」。点回答中的引用可以回到来源卡。回答建议继续查找时，点「填到查找框」把建议填入，确认后再点「开始查找」。
- **整理视图**时，可收起或展开选中卡片的分支。卡片过多时，可以点「查看地图全貌」缩放，也可以拖动空白处移动地图。缩放为 100% 时可以拖动单张卡片。
- **进入与恢复**时，刷新原地址可以继续查看已保存的地图。链接失效时可开始新探索，暂时连不上服务时可稍后重试。刷新失败时，已有地图仍可查看。[A09 进入与恢复](docs/A09-进入与恢复.md)
- **新内容**会在地图上标为「新」，上方会汇总新增观点、关系和材料。已有卡片的位置和选中状态会保留。[A07 地图增量展示](docs/A07-增量展示.md)
- **第一次来**可以点右上角「怎么用」打开五步导览，了解如何提问、看地图、核对依据、改条件和找更多材料。最后一步可以点「用我的问题开始」或「先逛逛」。[A11 首次使用引导](docs/A11-首次使用引导-开发计划.md)
- **下一步建议**会给出相关追问、条件调整或进一步查找的方向。刷新后仍可查看当前任务的发现。[A08 / B08 三类卡片](docs/A08-三类卡片.md)
- **查找更多材料**时，可以填入想了解的问题，也可以点「帮我选个方向再查」，让 Prism 按当前学习目标和使用方式选一个问题。进行中可以点「停止补查」。[B09 主动补查](docs/B09-主动补查.md)
- **查看查找进度**时，面板会显示正在查找材料、整理观点、梳理关系或更新地图，以及当前进度。结束后会显示新增数量，或说明没有找到材料、材料已在地图里、没有可补充的观点。有需要核对的观点时，可以展开说明。[A06 任务面板](docs/A06-任务面板.md)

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
- 任务快照用 `Task.phase`、`Task.progress` 和 `Task.result` 表示阶段、百分比和结构化结果。前端会识别旧快照中 `Task.detail` 记录的常见结束原因，并转换成页面提示。
- 版本：`condition_version` 随条件变化递增，`graph_version` 随合图递增，`base_graph_version` 用来拒绝迟到的旧补丁。

改了公共模型或 HTTP 路由，按顺序重新生成并提交：

```sh
uv run --locked python -m contracts.export
npm --prefix apps/web run contracts
```

## 验证

```sh
uv run --locked pytest                          # 受控后端测试，不代表真实上游成功
npm --prefix apps/web run build                 # vue-tsc + vite build
npm --prefix apps/web test                      # Playwright 交互回归，含受控 FastAPI 主动补查
npm --prefix apps/web run test:unit             # 布局、导览等单测
npm --prefix apps/web run test:acceptance        # fixture 六步交互与截图
npm --prefix apps/web run test:api:check         # 真实验收代码类型检查
PRISM_LIVE=1 npm --prefix apps/web run test:api  # 显式开启真实调用；自启隔离服务，失败不跳过
```

页面文案更新合并前通过了 41 项浏览器回归、10 项离线验收和缺密钥场景验收。[页面文案验证（PR #27）](https://github.com/LamborGitted/ThinkingX/pull/27)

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
| P1 | C09 补验真实空检索、匿名原文访问和主动补查 | C 统筹，A/B 复验各自模块 | 上游样本与访问条件 |
| P1 | B10 核对研究输出质量 | B 与 C | 主、备议题的引用、概括和适用范围 |
| P1 | 主题收敛 | A | 需要一次带像素基线的迁移 |
| P1 | C07 进度事件、C08 通用补丁校验 | C | R3 / R7 |
| P2 | C10 队友从空白环境启动并走完核心流程 | C | 演示入口与运行说明 |

## 已知限制

- 每次查找执行一轮。还想继续时，可在发现卡里点「再补一轮」准备下一个问题。
- 关系线可点选、可键盘操作，画布支持适配、滚轮缩放与平移，弹层内 Tab 被约束在层内。
- 地图与面板集中在 `App.vue`。布局、折叠和地图变化由 `src/map/` 中带单测的函数处理，历史主题样式仍待清理。
- 知乎来源 id 有一半是负数（上游 64 位 id 按有符号输出），展示无影响，但不要按数值排序或转 `int32`。

## 协作

分工与验收标准见 [docs/tasks.md](docs/tasks.md)，分支、契约同步与合并前检查见 [AGENTS.md](AGENTS.md)。
