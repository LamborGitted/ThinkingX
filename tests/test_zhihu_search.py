import asyncio

import httpx
import pytest

from apps.api.main import app, zhihu_search
from apps.api.sources.zhihu import SEARCH_URL, ZhihuSearch


# 按官方字段构造的协议样例，不含实测材料或账号信息。
ITEM = {
    "ContentType": "Answer", "ContentID": "123", "Title": "示例题",
    "Url": "https://www.zhihu.com/answer/123?utm_medium=openapi_platform",
    "ContentText": "练习<em>解题</em> &amp; 复盘", "AuthorName": "",
}


async def call_route(handler, *, query="独立解题", limit=2, secret="test-only"):
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as upstream:
        app.dependency_overrides[zhihu_search] = lambda: ZhihuSearch(upstream, secret)
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as local:
                return await local.get("/api/v1/sources/zhihu", params={"query": query, "limit": limit})
        finally:
            del app.dependency_overrides[zhihu_search]


def test_search_maps_sources_and_deduplicates():
    def upstream(request):
        assert str(request.url).split("?")[0] == SEARCH_URL
        assert request.url.params == httpx.QueryParams(Query="独立解题", Count=2)
        assert request.headers["Authorization"] == "Bearer test-only"
        assert request.headers["X-Request-Timestamp"].isdigit()
        article = dict(ITEM, ContentType="Article", AuthorName="示例作者", Url="https://zhuanlan.zhihu.com/p/123")
        rows = [ITEM, dict(ITEM, Url=ITEM["Url"] + "&utm_source=test"), article]
        return httpx.Response(200, json={"Code": 0, "Data": {"Items": rows}})

    response = asyncio.run(call_route(upstream))
    assert response.status_code == 200
    first, second = response.json()
    assert first == {
        "id": "zhihu:answer:123", "provider": "zhihu", "title": "示例题",
        "author": None, "url": ITEM["Url"], "text": "练习解题 & 复盘", "text_scope": "excerpt",
    }
    assert second["id"] == "zhihu:article:123"
    assert second["author"] == "示例作者"


@pytest.mark.parametrize(("status", "body", "expected"), [
    (200, {"Code": 0, "Data": {"Items": []}}, 200),
    (200, {"Code": 20001, "Data": None}, 503),
    (200, {"Code": 30001}, 429),
    (200, {"Code": 30002, "Message": "quota exceeded"}, 429),
    (429, {}, 429),
    (401, {}, 503),
    (503, {}, 502),
    (200, {"Code": 0, "Data": {}}, 502),
    (200, {"Code": 0, "Data": {"Items": [{"Title": "无出处"}]}}, 502),
])
def test_empty_and_upstream_failures(status, body, expected):
    response = asyncio.run(call_route(lambda _: httpx.Response(status, json=body)))
    assert response.status_code == expected
    if body.get("Code") == 30002:
        assert "配额已用尽" in response.json()["detail"]
    if expected == 200:
        assert response.json() == []
    else:
        assert response.json()["detail"]


@pytest.mark.parametrize(("query", "limit", "secret", "expected"), [
    ("问题", 1, "", 503),
    ("   ", 1, "test-only", 422),
    ("问题", 11, "test-only", 422),
])
def test_local_validation_uses_no_quota(query, limit, secret, expected):
    def unexpected_call(request):
        pytest.fail("本地校验失败仍调用了上游")
    assert asyncio.run(call_route(unexpected_call, query=query, limit=limit, secret=secret)).status_code == expected


def test_timeout():
    def timeout(request):
        raise httpx.ReadTimeout("timeout", request=request)
    assert asyncio.run(call_route(timeout)).status_code == 504
