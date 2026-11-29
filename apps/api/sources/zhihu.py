"""知乎开放平台站内搜索。调用方拥有 HTTP 客户端的生命周期。"""
from html import unescape
import re
from time import time

import httpx
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, ValidationError

from contracts.models import Source


SEARCH_URL = "https://developer.zhihu.com/api/v1/content/zhihu_search"


class SearchError(Exception):
    """可向调用方展示的错误，不含上游原始请求与响应。"""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class SearchItem(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    ContentID: str = Field(min_length=1)
    ContentType: str = Field(min_length=1)
    Title: str = Field(min_length=1)
    Url: HttpUrl
    ContentText: str
    AuthorName: str | None = None


def plain_text(value: str) -> str:
    return unescape(re.sub(r"</?em>", "", value, flags=re.IGNORECASE)).strip()


def source_from_item(raw: object) -> Source:
    item = SearchItem.model_validate(raw)
    return Source(
        id=f"zhihu:{item.ContentType.lower()}:{item.ContentID}",
        provider="zhihu", title=plain_text(item.Title), url=item.Url,
        author=item.AuthorName or None, text=plain_text(item.ContentText), text_scope="excerpt",
    )


class ZhihuSearch:
    def __init__(self, client: httpx.AsyncClient, secret: str):
        self.client = client
        self._secret = secret.strip()

    async def search(self, query: str, *, limit: int) -> list[Source]:
        query = query.strip()
        if not query or limit < 1:
            raise SearchError(422, "请输入查询词，结果数量至少为 1")
        if not self._secret:
            raise SearchError(503, "服务端尚未配置 ZHIHU_ACCESS_SECRET")
        count = min(limit, 10)
        try:
            response = await self.client.get(
                SEARCH_URL,
                params={"Query": query, "Count": count},
                headers={
                    "Authorization": f"Bearer {self._secret}",
                    "X-Request-Timestamp": str(int(time())),
                    "Content-Type": "application/json",
                },
                follow_redirects=False, timeout=10.0,
            )
        except httpx.TimeoutException as exc:
            raise SearchError(504, "知乎搜索超时") from exc
        except httpx.RequestError as exc:
            raise SearchError(502, "无法连接知乎搜索") from exc

        if response.status_code in (401, 403):
            raise SearchError(503, "知乎鉴权失败，请检查服务端密钥与权限")
        if response.status_code == 429:
            raise SearchError(429, "知乎搜索达到限额，请稍后再试")
        if not response.is_success:
            raise SearchError(502, "知乎搜索服务返回异常状态")
        try:
            payload = response.json()
        except ValueError as exc:
            raise SearchError(502, "知乎搜索响应不是有效 JSON") from exc
        if not isinstance(payload, dict):
            raise SearchError(502, "知乎搜索响应格式异常")
        code = payload.get("Code")
        if code == 20001:
            raise SearchError(503, "知乎鉴权失败，请检查服务端密钥与权限")
        if code == 30001:
            raise SearchError(429, "知乎搜索达到限额，请稍后再试")
        if code == 30002:
            raise SearchError(429, "知乎搜索配额已用尽，请在额度恢复后重试")
        if code == 10001:
            raise SearchError(422, "知乎拒绝了查询参数")
        if type(code) is not int or code != 0:
            raise SearchError(502, "知乎搜索未成功")

        data = payload.get("Data")
        items = data.get("Items") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise SearchError(502, "知乎搜索响应缺少 Items")
        sources: dict[str, Source] = {}
        for raw in items:
            try:
                source = source_from_item(raw)
            except ValidationError:
                continue
            sources.setdefault(source.id, source)
            if len(sources) == count:
                break
        if items and not sources:
            raise SearchError(502, "知乎返回的材料缺少可用的摘要、链接或标识")
        return list(sources.values())
