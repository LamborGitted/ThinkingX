# ThinkingX · Prism 认知棱镜

把问题、观点与来源放进同一张认知地图，让用户改变条件后继续补查。当前骨架可离线查看节点与出处、生成一份候选增量，所有材料均为虚构样例。

[协作与合并规则](AGENTS.md) · [知乎接入约定](docs/zhihu.md) · [共享数据样例](contracts/examples/exploration.json)

## 本地启动

从仓库根目录运行。前端使用 Node.js 22.12+ 和 npm，后端使用 uv 与 Python 3.12。

| 开发入口 | 命令 | 验证 |
| --- | --- | --- |
| A 单独开发 | `npm --prefix apps/web ci`，然后 `npm --prefix apps/web run dev:fixture` | 打开终端显示的地址，选择观点查看出处。 |
| B/C 服务 | `uv sync --locked`，然后 `uv run uvicorn apps.api.main:app --reload` | 打开 [接口页](http://127.0.0.1:8000/docs)，试跑两个 demo 请求。 |
| 前后端联调 | 启动上述服务，在另一终端安装前端依赖并运行 `npm --prefix apps/web run dev` | 同一页面改由 FastAPI 提供样例。 |

`GET /api/v1/demo` 返回探索快照；`GET /api/v1/demo/patch` 让样例引擎调用检索适配器，返回待复核增量。两者均为只读联调入口。

## 开工与合并

当前开发分工以[可认领任务与验收标准](docs/tasks.md)为准。参赛方案 HTML 保留早期分工。

| 首批可认领任务 | 交付 |
| --- | --- |
| A01–A02 · 工作区与画布 | 使用共享快照绘制节点与关系，点击观点能找到依据。 |
| B01–B02 · 模型与抽取 | 将一组标准化材料提取为带引用的观点，明确标出推断。 |
| C01–C02 · 契约与知乎验证 | 跑通共享样例，用授权渠道验证一个真实查询，交付脱敏的响应样例。 |

C 负责项目统筹，组织 A、B 一起联调。第一次真实联调以“输入问题 → 检索 → 抽取 → 点回原文”为验收。下一轮再接修改条件、取消任务和增量保存。C 在同一事务内校验任务仍可提交、条件版本与图版本匹配、引用存在，再保存并推送 SSE。SQLite、SSE、模型和真实知乎调用均属后续实现。

合并前运行 `uv run --locked pytest` 和 `npm --prefix apps/web run build`。修改公共模型或 HTTP 路由后，先执行以下命令，再将生成文件随代码提交。

```sh
uv run --locked python -m contracts.export
npm --prefix apps/web run contracts
```
