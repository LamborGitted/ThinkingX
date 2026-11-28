# Prism 协作约定

分工、任务编号和验收标准见[任务清单](docs/tasks.md)。C 统筹跨模块依赖、合并顺序和端到端联调。各模块负责人决定内部实现，验证并修复自己的模块。

- **接口变更**由 C 维护[共享模型](contracts/models.py)和[研究引擎调用签名](contracts/ports.py)。先与受影响的队友对齐样例，再同步修改调用方。改动公共模型或 HTTP 路由后，依次运行 `uv run --locked python -m contracts.export` 和 `npm --prefix apps/web run contracts`，提交生成文件。
- **并行开发**时，每个任务使用短分支，写明负责人、目录和验收方式。共享契约先合入，模块实现随后合入；冲突由涉及的负责人一起处理。
- **合并前**运行以下检查，保持主分支能启动离线样例。PR 写清改动、验证结果和对其他模块的影响。

```sh
uv run --locked pytest
npm --prefix apps/web run build
```
