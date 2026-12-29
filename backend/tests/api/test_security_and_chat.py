import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from app.services import chat_service

API = "/api/v1/conversations"


def new(client):
    return client.post(API).json()["id"]


def say(client, cid, text="hi"):
    return client.post(f"{API}/{cid}/messages", json={"content": text})


def history(client, cid):
    return client.get(f"{API}/{cid}/messages").json()


def test_chat_round_trip(client):
    cid = new(client)
    assert say(client, cid, "plan  a launch").text == "Hello there"
    assert [m["role"] for m in history(client, cid)] == ["user", "assistant"]
    assert {"id": cid, "title": "plan a launch"} in client.get(API).json()


def test_foreign_host_is_refused(client):
    assert client.get(API, headers={"host": "evil.example"}).status_code == 400


@pytest.mark.parametrize("headers", [{"origin": "https://evil.example"}, {"origin": "null"},
                                     {"sec-fetch-site": "cross-site"}, {"sec-fetch-site": "same-site"}])
def test_cross_site_writes_are_refused(client, headers):
    cid = new(client)
    assert client.post(API, headers=headers).status_code == 403
    assert client.delete(f"{API}/{cid}", headers=headers).status_code == 403


def test_same_origin_write_is_allowed(client):
    headers = {"origin": "http://127.0.0.1:8000", "sec-fetch-site": "same-origin"}
    assert client.post(API, headers=headers).status_code == 200


def test_security_headers_and_no_docs(client):
    r = client.get("/index.html")
    assert "script-src 'self';" in r.headers["content-security-policy"]
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["cache-control"] == "no-cache"
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_oversized_body(client):
    assert client.post(API, content=b"x" * 200_000).status_code == 413


def test_deleted_chat_never_comes_back(client):
    old = new(client)
    say(client, old, "private")
    client.delete(f"{API}/{old}")
    fresh = new(client)
    assert fresh > old and history(client, fresh) == []


def test_ollama_down_leaves_no_trace(client, monkeypatch):
    def down(messages):
        raise ConnectionError("internal detail")
        yield

    monkeypatch.setattr(chat_service, "stream_chat", down)
    cid = new(client)
    r = say(client, cid)
    assert r.status_code == 502 and "internal detail" not in r.text
    assert history(client, cid) == []
    assert not chat_service._active


def test_interrupted_reply_is_kept_and_marked(client, monkeypatch):
    def half(messages):
        yield "half"
        raise ConnectionError

    monkeypatch.setattr(chat_service, "stream_chat", half)
    cid = new(client)
    assert say(client, cid).text.endswith(chat_service.INTERRUPTED)
    assert history(client, cid)[-1]["content"].startswith("half")


def test_context_is_bounded(client, monkeypatch):
    seen = []
    monkeypatch.setattr(chat_service, "stream_chat", lambda m: (seen.append(m), iter(["ok"]))[1])
    cid = new(client)
    for _ in range(5):
        say(client, cid, "x" * 8000)
    assert seen[-1][0]["role"] == "system" and seen[-1][-1]["role"] == "user"
    assert sum(len(m["content"]) for m in seen[-1][1:]) <= chat_service.MAX_CONTEXT_CHARS


# Property: no input may ever produce a server error or leave a lock behind.
@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(body=st.one_of(
    st.binary(max_size=300),
    st.text(st.characters(), max_size=300).map(lambda s: __import__("json").dumps({"content": s}).encode()),
), cid=st.one_of(st.integers(), st.text(max_size=5).filter(lambda s: s.isalnum())))
def test_fuzz_never_500(client, body, cid):
    r = client.post(f"{API}/{cid}/messages", content=body, headers={"content-type": "application/json"})
    assert r.status_code < 500
    r = client.post(f"{API}/{new(client)}/messages", content=body, headers={"content-type": "application/json"})
    assert r.status_code < 500
    assert not chat_service._active


def test_delete_really_erases_the_messages(client):
    from sqlalchemy import func, select
    from app.database.models.message import Message
    from app.database.session import SessionLocal

    cid = new(client)
    say(client, cid)
    client.delete(f"{API}/{cid}")
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Message).where(Message.conversation_id == cid)) == 0


@pytest.mark.parametrize("raw", [b'{"content":"  \\n "}', b'{"content":"\\ud800"}', b'{"content":""}'])
def test_unusable_messages_are_refused(client, raw):
    r = client.post(f"{API}/{new(client)}/messages", content=raw, headers={"content-type": "application/json"})
    assert r.status_code == 422
