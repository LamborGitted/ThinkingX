# Prism Web

Prism 认知棱镜的前端（Vue 3 + TypeScript + Vite）。本目录的 README 只讲**怎么把界面跑起来**；产品说明、整体架构和行为约定见仓库根目录的 [README.md](../../README.md)。

## 两种运行方式

| 模式 | 命令 | 数据来源 | 需要后端 |
| --- | --- | --- | --- |
| 离线样例 | `npm run dev:fixture` | `contracts/examples/exploration.json` | 不需要 |
| 直接运行（真实链路） | `npm run build && npm run preview` | `http://127.0.0.1:8000` 的 FastAPI | 需要 |

离线样例用于看交互、跑截图和验收；「直接运行」会真正检索知乎、调用模型、写入本地 SQLite。

## 直接运行

### 1. 准备环境

```sh
# 仓库根目录
cp .env.example .env        # Windows: Copy-Item .env.example .env
uv sync --locked --python 3.12
```

`.env` 至少需要：

```dotenv
ZHIHU_ACCESS_SECRET=...            # 知乎站内搜索
PRISM_MODEL_BASE_URL=https://api.deepseek.com/v1
PRISM_MODEL_NAME=deepseek-chat
PRISM_MODEL_API_KEY=...
PRISM_DB_PATH=.local/prism.sqlite3
```

缺 `ZHIHU_ACCESS_SECRET` 时检索返回 503；模型地址不可达时建图返回 502，页面会把原因显示在搜索框下方。

### 2. 启动后端

```sh
uv run --locked --env-file .env uvicorn apps.api.main:app --host 127.0.0.1 --port 8000
```

确认：

```sh
curl http://127.0.0.1:8000/healthz      # {"status":"ok"}
```

### 3. 构建并预览前端

```sh
cd apps/web
npm ci
npm run build
npm run preview                          # http://127.0.0.1:5178/
```

`vite.config.ts` 已给 `preview` 配上 `/api -> http://127.0.0.1:8000` 代理，所以只需要开这一个地址。

![首次进入](../../docs/assets/web/first-run.png)

打开后：

1. 在搜索框输入问题，按回车（或点右侧箭头）；
2. 页面先显示「正在检索知乎材料…」的阶段提示，通常 15–40 秒；
3. 完成后 URL 变成 `/?exploration=<id>`，刷新可恢复；分享这个链接即可让别人打开同一张地图。

![真实建图](../../docs/assets/web/real-map.png)

### 4. 常见问题

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 建图返回 502「无法连接模型接口」 | 模型地址不可达或密钥错误 | 检查 `PRISM_MODEL_BASE_URL` 与网络 |
| 检索返回 503 | 未配置 `ZHIHU_ACCESS_SECRET` | 补 `.env` 后重启后端 |
| 检索返回 429 | 知乎配额或限流 | 等几分钟再试 |
| `Port 5178 is already in use` | 旧的 preview 还在跑 | 关掉旧进程，或换 `--port` |
| 页面还是旧界面 | 浏览器缓存了旧的 `index.html` | 硬刷新；确认 `dist/assets` 里是新文件名 |

> 改动前端后要重新 `npm run build`，`vite preview` 只服务 `dist`，不会热更新。

## 开发与测试

```sh
npm run dev              # 开发模式，/api 代理到 8000
npm run dev:fixture      # 离线样例，不需要后端
npm run build            # vue-tsc + 生产构建
npm run preview          # 预览 dist（API 模式）

npm test                 # Playwright 交互用例
npm run test:unit        # Vitest 布局/导览单测
npm run test:acceptance  # 六步验收 + 截图（fixture）
npm run test:api:check   # 严格验收代码类型检查
PRISM_LIVE=1 npm run test:api  # 自动启动独立服务，调用真实知乎和模型
```

本机没有 Playwright 浏览器缓存时，可以用系统 Chrome：

```sh
PW_CHANNEL=chrome npm test        # Windows PowerShell: $env:PW_CHANNEL="chrome"; npm test
```

## 目录

```
src/App.vue              工作区主组件（地图、条件、追问、任务面板、导览）
src/map/                 布局与边路径纯函数（有 Vitest）
src/onboarding.ts        五步导览的步骤表与存储
src/components/          来源卡、建议卡、导览卡
tests/                   Playwright 交互用例
tests/acceptance/        六步验收与截图
tests-unit/              Vitest 单测
```
