from pathlib import Path

from tests.conftest import FAKE_SOURCES, PASSWORD, login, parse_sse

LONG_MD = b"# Title\n\nSome body text that is long enough to pass the minimum length check."


def upload(client, headers, name="notes.md", data=LONG_MD):
    return client.post("/admin/documents", headers=headers,
                       files={"file": (name, data)})


# ---- auth routes ----

def test_login_returns_token_and_role(client):
    resp = client.post("/auth/login", json={"username": "root", "password": PASSWORD})
    assert resp.status_code == 200
    assert resp.json()["role"] == "admin"
    assert resp.json()["access_token"]


def test_login_rejects_wrong_password_and_unknown_user(client):
    bad_pw = client.post("/auth/login", json={"username": "root", "password": "nope"})
    no_user = client.post("/auth/login", json={"username": "ghost", "password": PASSWORD})
    assert bad_pw.status_code == 401
    assert no_user.status_code == 401


def test_me_requires_a_token_and_returns_the_user(client):
    assert client.get("/auth/me").status_code == 401
    me = client.get("/auth/me", headers=login(client, "alice")).json()
    assert me["username"] == "alice" and me["role"] == "user"


# ---- admin routes ----

def test_admin_routes_reject_anonymous_and_regular_users(client):
    assert client.get("/admin/documents").status_code == 401
    assert client.get("/admin/documents", headers=login(client, "alice")).status_code == 403
    assert upload(client, login(client, "alice")).status_code == 403


def test_upload_converts_chunks_and_indexes(client):
    resp = upload(client, login(client, "root"))
    doc = resp.json()["document"]
    assert resp.json()["result"] == "created"
    assert doc["status"] == "ready" and doc["chunk_count"] >= 1
    assert client.vectors["reindexed"] == [(doc["id"], doc["chunk_count"])]


def test_uploading_identical_content_is_a_duplicate(client):
    headers = login(client, "root")
    first = upload(client, headers).json()["document"]
    again = upload(client, headers, name="copy.md").json()
    assert again["result"] == "duplicate"
    assert again["document"]["id"] == first["id"]
    assert len(client.vectors["reindexed"]) == 1  # nothing re-embedded


def test_uploading_same_filename_with_new_content_replaces(client):
    headers = login(client, "root")
    first = upload(client, headers).json()["document"]
    second = upload(client, headers, data=LONG_MD + b" Extra sentence added.").json()
    assert second["result"] == "replaced"
    assert second["document"]["id"] == first["id"]
    assert len(client.get("/admin/documents", headers=headers).json()) == 1


def test_upload_with_no_extractable_text_is_marked_failed(client):
    doc = upload(client, login(client, "root"), data=b"tiny").json()["document"]
    assert doc["status"] == "failed"
    assert "No extractable text" in doc["error"]
    assert client.vectors["reindexed"] == []


def test_delete_removes_record_vectors_and_files(client, tmp_path):
    headers = login(client, "root")
    doc_id = upload(client, headers).json()["document"]["id"]
    assert list((tmp_path / "raw").glob(f"{doc_id}.*"))
    assert (tmp_path / "kb" / f"{doc_id}.md").exists()

    assert client.delete(f"/admin/documents/{doc_id}", headers=headers).status_code == 200
    assert client.get("/admin/documents", headers=headers).json() == []
    assert client.vectors["deleted"] == [doc_id]
    assert not list(Path(tmp_path / "raw").glob(f"{doc_id}.*"))
    assert not (tmp_path / "kb" / f"{doc_id}.md").exists()


def test_deleting_unknown_document_is_404(client):
    resp = client.delete("/admin/documents/nope", headers=login(client, "root"))
    assert resp.status_code == 404


# ---- chat ----

def chat(client, headers, question, session_id=None):
    body = {"question": question}
    if session_id:
        body["session_id"] = session_id
    return client.post("/chat", headers=headers, json=body)


def test_chat_requires_login(client, fake_llm):
    assert client.post("/chat", json={"question": "hi"}).status_code == 401


def test_chat_streams_meta_sources_tokens_then_done(client, fake_llm):
    resp = chat(client, login(client, "alice"), "How many leave days?")
    events = parse_sse(resp.text)
    types = [e["type"] for e in events if isinstance(e, dict)]
    assert types[0] == "meta"
    assert types.index("sources") < types.index("token")
    assert "".join(e["token"] for e in events
                   if isinstance(e, dict) and e["type"] == "token") == "Hello world"
    assert events[-1] == "[DONE]"
    sources = next(e for e in events if isinstance(e, dict) and e["type"] == "sources")
    assert sources["sources"] == FAKE_SOURCES


def test_first_message_is_not_rewritten(client, fake_llm):
    chat(client, login(client, "alice"), "How many leave days?")
    assert fake_llm["rewrite"] == []
    assert fake_llm["answer"][0] == ("How many leave days?", 4, "How many leave days?")


def test_history_is_saved_with_sources(client, fake_llm):
    headers = login(client, "alice")
    session_id = parse_sse(chat(client, headers, "How many leave days?").text)[0]["session_id"]
    session = client.get(f"/sessions/{session_id}", headers=headers).json()
    assert [m["role"] for m in session["messages"]] == ["user", "assistant"]
    assert session["messages"][0]["content"] == "How many leave days?"
    assert session["messages"][1]["content"] == "Hello world"
    assert session["messages"][1]["sources"] == FAKE_SOURCES


def test_follow_up_is_rewritten_using_history(client, fake_llm):
    headers = login(client, "alice")
    session_id = parse_sse(chat(client, headers, "How many leave days?").text)[0]["session_id"]
    resp = chat(client, headers, "And for sick leave?", session_id)

    history, question = fake_llm["rewrite"][0]
    assert question == "And for sick leave?"
    assert [m["content"] for m in history] == ["How many leave days?", "Hello world"]
    assert fake_llm["answer"][1][2] == "rewritten: And for sick leave?"
    assert any(e.get("type") == "rewritten" for e in parse_sse(resp.text)
               if isinstance(e, dict))


def test_sessions_are_private_to_their_owner(client, fake_llm):
    alice, bob = login(client, "alice"), login(client, "bob")
    session_id = parse_sse(chat(client, alice, "How many leave days?").text)[0]["session_id"]

    assert [s["id"] for s in client.get("/sessions", headers=alice).json()] == [session_id]
    assert client.get("/sessions", headers=bob).json() == []
    assert client.get(f"/sessions/{session_id}", headers=bob).status_code == 404
    assert chat(client, bob, "hello", session_id).status_code == 404


# ---- input limits ----

def test_oversized_upload_is_rejected(client, monkeypatch):
    from app.api import routes_admin
    monkeypatch.setattr(routes_admin, "MAX_UPLOAD_BYTES", 10)
    resp = upload(client, login(client, "root"))
    assert resp.status_code == 413
    assert client.get("/admin/documents", headers=login(client, "root")).json() == []


def test_chat_rejects_out_of_range_k_and_empty_question(client, fake_llm):
    headers = login(client, "alice")
    for body in ({"question": "hi", "k": 0}, {"question": "hi", "k": 1000},
                 {"question": ""}):
        assert client.post("/chat", headers=headers, json=body).status_code == 422
    assert fake_llm["answer"] == []
