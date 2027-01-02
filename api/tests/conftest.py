import pytest
from fastapi.testclient import TestClient

from api.main import app


@pytest.fixture(scope="session", autouse=True)
def started_app():
    """Run the startup of the API, which creates the tables."""
    with TestClient(app):
        yield


@pytest.fixture(autouse=True)
def no_rate_limit_left():
    """Every test comes from the same address: each one starts with a full allowance."""
    app.state.limiter.reset()
