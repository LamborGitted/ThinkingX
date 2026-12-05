from contextlib import ExitStack

import pytest
from fastapi.testclient import TestClient

from apps.api.main import app


@pytest.fixture
def restart_api():
    """Start a test API after shutting down its previous lifespan."""
    with ExitStack() as lifespan:
        def restart():
            lifespan.close()
            return lifespan.enter_context(TestClient(app))

        yield restart
