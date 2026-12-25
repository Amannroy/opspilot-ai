"""Start-up warm-up of the knowledge base (production setting)."""

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app
from app.rag import store


def test_warmup_builds_the_knowledge_base_before_serving(monkeypatch):
    calls = []
    monkeypatch.setattr(store, "get_knowledge_base", lambda: calls.append("built"))
    monkeypatch.setattr(get_settings(), "rag_warmup_on_startup", True)
    with TestClient(create_app()) as client:
        assert calls == ["built"]
        assert client.get("/health").status_code == 200


def test_no_warmup_by_default(monkeypatch):
    calls = []
    monkeypatch.setattr(store, "get_knowledge_base", lambda: calls.append("built"))
    with TestClient(create_app()):
        assert calls == []
