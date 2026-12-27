from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from grok_game_helper.bridge import create_app
from grok_game_helper.input_backend import RecordingInputBackend
from grok_game_helper.runtime import create_test_runtime


@pytest.fixture
def backend() -> RecordingInputBackend:
    return RecordingInputBackend()


@pytest.fixture
def runtime(backend: RecordingInputBackend, tmp_path):
    return create_test_runtime(input_backend=backend, root=tmp_path)


@pytest.fixture
def client(runtime) -> TestClient:
    return TestClient(create_app(runtime))


@pytest.fixture
def auth_header(runtime) -> dict[str, str]:
    return {"Authorization": f"Bearer {runtime.token}"}
