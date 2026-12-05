"""Run the real Prism API with controlled searches for B09 browser tests."""

import asyncio

import uvicorn

from apps.api import explorations
from apps.api.main import app


hold_search = asyncio.Event()


async def empty_initial_search(_http, _query):
    return []


class BrowserSearch:
    async def search(self, query, *, limit):
        if "等待停止" in query:
            await hold_search.wait()
        return []


class BrowserServer(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets)
        if self.started:
            port = self.servers[0].sockets[0].getsockname()[1]
            print(f"B09_READY={port}", flush=True)


if __name__ == "__main__":
    explorations.search = empty_initial_search
    explorations.source_search = lambda _http: BrowserSearch()
    server = BrowserServer(uvicorn.Config(app, host="127.0.0.1", port=0))

    @app.post("/__b09_test/shutdown")
    async def shutdown():
        hold_search.set()
        server.should_exit = True
        return {"shutting_down": True}

    server.run()
