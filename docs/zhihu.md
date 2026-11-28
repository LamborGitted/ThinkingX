# 知乎站内搜索

C 维护服务端适配器。B 通过 `SourceSearch.search(query, limit=…)` 获取材料；A 或联调工具通过 `GET /api/v1/sources/zhihu` 获取同一格式的 `Source[]`。每次有效查询最多请求上游一次，数量为 1–10 条。[官方接口文档](https://developer.zhihu.com/docs?key=zhihu_search)

## 本地调用

1. 登录[知乎开放平台个人中心](https://developer.zhihu.com/profile)，生成 Access Secret。
2. 在仓库根目录的 `.env` 填写 `ZHIHU_ACCESS_SECRET=你的密钥`。首次配置可参考 [.env.example](../.env.example)。密钥只由服务端读取。
3. 启动 FastAPI，在另一终端发起请求。服务已经通过环境变量获得密钥时，可以省略 `--env-file .env`。

```sh
uv run --locked --env-file .env uvicorn apps.api.main:app --reload
```

```sh
curl -G http://127.0.0.1:8000/api/v1/sources/zhihu \
  --data-urlencode 'query=高中生如何使用 AI 辅助学习' --data 'limit=2'
```

成功返回标题、作者、带溯源参数的原文链接和摘要。来源 ID 取自知乎返回的内容类型与 ContentID，同次查询按 ID 去重。摘要统一标记为 `excerpt`，缺少作者时返回 `null`。B 负责核对摘要能否支持提取出的观点。

## 联调记录 · 2026-11-28

使用上述查询经 FastAPI 调用官方接口，收到 HTTP 200、两条材料，作者字段均有值。下表隐去作者、链接跟踪参数并截短摘要，供队友核对映射。

| 返回的来源 ID | 摘要开头 | 原文链接 |
| --- | --- | --- |
| `zhihu:article:-1273358653295134906` | 导读：本文是《AI时代的自学观——高中生自救指南》系列的… | [高中生自救指南（下篇）](https://zhuanlan.zhihu.com/p/2103255673995781042) |
| `zhihu:answer:8286524974697022569` | 高中生怎么利用 AI 高效学习？ | [高中生怎么利用 AI 高效学习？](https://www.zhihu.com/question/14573840856/answer/2102053242276406734) |

原文地址来自搜索响应；此次匿名访问两个原文页面均返回 HTTP 403，全文未核验。另一次省略鉴权头的实测收到上游 HTTP 200，业务响应为 `{"Code":20001,"Message":"Authorization failed","Data":null}`。

| 本地 HTTP 状态 | 含义 |
| --- | --- |
| 200 | 可用材料列表，搜索无匹配时为 `[]`。 |
| 422 | 查询词或请求数量无效。 |
| 429 | 知乎限流。 |
| 502 / 504 | 上游请求或数据异常 / 超时。 |
| 503 | 缺少服务端密钥，或知乎拒绝了服务端凭据。 |

默认页面和 `/api/v1/demo` 系列端点继续读取离线样例，日常开发与 CI 均可在无密钥环境运行。
