"""Shared fixtures: the API runs against a temp database and temp folders,
with Chroma and Ollama replaced by fakes, so tests are offline and never touch
data/app.db or the real index."""
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import routes_admin, routes_chat
from app.api.main import app
from app.auth import hash_password
from app.db import Base, get_db
from app.models import User

PASSWORD = "pw"
FAKE_SOURCES = [{"text": "Leave is 20 days.", "heading": "Policy > Leave",
                 "doc_id": "d1", "distance": 0.1}]


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}",
                           connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False)

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    # chat saves the assistant reply from a background session, not get_db
    monkeypatch.setattr(routes_chat, "SessionLocal", Session)
    monkeypatch.setattr(routes_admin, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(routes_admin, "KB_DIR", tmp_path / "kb")

    vectors = {"reindexed": [], "deleted": []}
    monkeypatch.setattr(
        routes_admin, "reindex_document",
        lambda doc_id, chunks: vectors["reindexed"].append((doc_id, len(chunks))))
    monkeypatch.setattr(routes_admin, "delete_document",
                        lambda doc_id: vectors["deleted"].append(doc_id))

    with Session() as db:
        for name, role in [("root", "admin"), ("alice", "user"), ("bob", "user")]:
            db.add(User(username=name, role=role,
                        password_hash=hash_password(PASSWORD)))
        db.commit()

    test_client = TestClient(app)
    test_client.vectors = vectors
    yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def fake_llm(monkeypatch):
    """Replace retrieval+generation and query rewriting; record how they're called."""
    calls = {"answer": [], "rewrite": []}

    def fake_answer_stream(question, k=4, search_question=None):
        calls["answer"].append((question, k, search_question))

        def tokens():  # a real generator, like the one answer_stream returns
            yield "Hello"
            yield " world"

        return FAKE_SOURCES, tokens()

    def fake_rewrite(history, question):
        calls["rewrite"].append((history, question))
        return f"rewritten: {question}"

    monkeypatch.setattr(routes_chat, "answer_stream", fake_answer_stream)
    monkeypatch.setattr(routes_chat, "rewrite_question", fake_rewrite)
    return calls


def login(client: TestClient, username: str) -> dict:
    resp = client.post("/auth/login",
                       json={"username": username, "password": PASSWORD})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def parse_sse(text: str) -> list:
    """SSE body -> list of event dicts, with the literal '[DONE]' kept as a string."""
    events = []
    for line in text.splitlines():
        if line.startswith("data: "):
            body = line[len("data: "):]
            events.append(body if body == "[DONE]" else json.loads(body))
    return events
