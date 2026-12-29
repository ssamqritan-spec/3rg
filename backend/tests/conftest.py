import os
import sys
import tempfile
from pathlib import Path

os.environ["DATABASE_URL"] = f"sqlite:///{Path(tempfile.mkdtemp()).as_posix()}/test.db"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import chat_service


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(chat_service, "stream_chat", lambda messages: iter(["Hello ", "there"]))
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        yield c
