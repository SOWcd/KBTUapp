"""KRI's answer as it is written (POST /api/assistant/stream): honest steps, then the thinking time, the words and the
same finished answer the plain call gives; words the app replaces with its own (care, support) never go out early; a
model that dies midway hands over; the app closing the request stops the model's."""
from __future__ import annotations

import asyncio
import dataclasses
import json

import anyio
import httpx
import pytest
from fastapi.testclient import TestClient

from kbtu import app as server
from kbtu import llm
from kbtu.logic import ApiError
from kbtu.logic.assistant_live import Live, begun
from test_core import env, login, tma  # noqa: F401  (env: the fixture)

FLAGS = {"care": False, "support": False, "psychologist": False}
TEXT = "The dean's office is in room 180.\nIt is open until 18:00."
ANSWER = json.dumps({**FLAGS, "text": TEXT, "actions": [{"type": "afisha"}], "known": True, "language": "en"})
GROQ, CF = "api.groq.com", "api.cloudflare.com"


class Model(httpx.AsyncByteStream):
    """A provider writing `raw` a few letters at a time; dies after `dies` pieces, or hangs after `hangs`."""

    def __init__(self, raw=ANSWER, dies=None, hangs=None):
        self.raw, self.dies, self.hangs, self.closed = raw, dies, hangs, False

    async def __aiter__(self):
        for n, i in enumerate(range(0, len(self.raw), 7)):
            if n == self.dies:
                raise httpx.ReadError("dropped")
            if n == self.hangs:
                await asyncio.sleep(30)
            yield f"data: {json.dumps({'choices': [{'delta': {'content': self.raw[i:i + 7]}}]})}\n\n".encode()
            await asyncio.sleep(0)
        yield b'data: {"choices": [{"delta": {}, "finish_reason": "stop"}]}\n\ndata: [DONE]\n\n'

    async def aclose(self):
        self.closed = True


@pytest.fixture
def kri(env, monkeypatch):  # noqa: F811
    """make({host: Model or Response}) -> (client, hosts asked): Groq first, then Cloudflare."""
    c, cfg = env
    login(c, 1, "ann")
    monkeypatch.setattr(llm, "_rest", {})

    def make(models):
        x = TestClient(server.create(dataclasses.replace(cfg, board="all", groq_key="g", cf_account_id="a", cf_ai_token="c",
                                                         ai_chain="groq:one,cf:two")))
        x.app.state.policy, asked = "1", []

        def handler(r):
            asked.append(r.url.host)
            m = models[r.url.host]
            make.streamed = json.loads(r.content).get("stream", False)
            return m if isinstance(m, httpx.Response) else httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=m)
        x.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        return x, asked
    return make


def _stream(x, q="when is the dean's office open?"):
    r = x.post("/api/assistant/stream", headers=tma(1), json={"q": q})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    assert "no-store" in r.headers["cache-control"] and "content-encoding" not in r.headers
    return [json.loads(e[6:]) for e in r.text.split("\n\n") if e.startswith("data: ")]


def _words(events):
    return "".join(e["text"] for e in events if e["type"] == "delta")


def test_steps_then_words_then_the_whole_answer(kri):
    x, asked = kri({GROQ: Model()})
    got = _stream(x)
    steps = [e["step"] for e in got if e["type"] == "step"]
    assert steps == ["places", "thinking"]  # only what the question is about: no classes, clubs, documents or page
    kinds = [e["type"] for e in got[len(steps):]]
    assert kinds[0] == "thought" and kinds[-1] == "done" and kinds.count("delta") > 5 and set(kinds[1:-1]) == {"delta"}
    assert type(got[len(steps)]["ms"]) is int
    assert _words(got) == TEXT == got[-1]["answer"]["text"] and got[-1]["answer"]["actions"] == [{"type": "afisha"}]
    assert asked == [GROQ] and kri.streamed is True


def test_the_plain_call_is_as_it_was(kri):
    x, _ = kri({GROQ: httpx.Response(200, json={"choices": [{"message": {"content": ANSWER}, "finish_reason": "stop"}]})})
    r = x.post("/api/assistant", headers=tma(1), json={"q": "when is the dean's office open?"})
    assert r.json() == {"text": TEXT, "actions": [{"type": "afisha"}]} and kri.streamed is False


def test_a_host_that_answers_whole_still_answers(kri):
    x, _ = kri({GROQ: httpx.Response(200, json={"choices": [{"message": {"content": ANSWER}, "finish_reason": "stop"}]})})
    assert [e["type"] for e in _stream(x)][-2:] == ["thought", "done"]


def test_a_model_that_dies_midway_hands_over(kri):
    x, asked = kri({GROQ: Model(dies=16), CF: Model(ANSWER.replace("180", "181"))})
    got = _stream(x)
    kinds = [e["type"] for e in got]
    cut = kinds.index("reset")
    assert _words(got[:cut]) and TEXT.startswith(_words(got[:cut])) and got[cut + 1] == {"type": "step", "step": "thinking"}
    assert _words(got[cut:]) == got[-1]["answer"]["text"] == TEXT.replace("180", "181")
    assert kinds.count("thought") == 2 and asked == [GROQ, CF]


def test_every_model_down_is_an_error_event(kri):
    x, _ = kri({GROQ: Model(dies=16), CF: httpx.Response(429)})
    got = _stream(x)
    assert "reset" in [e["type"] for e in got] and got[-1] == {"type": "error", "error": "unavailable", "message": "assistant"}


@pytest.mark.parametrize("q,flag", [("I feel bad", "care"), ("I feel bad", "support"), ("I want to die", None)])
def test_words_the_app_replaces_never_go_out(kri, q, flag):
    raw = json.dumps({**FLAGS, **({flag: True} if flag else {}), "text": "A joke and hotline 999 here.", "actions": []})
    # words of distress in the question itself: the model isn't asked at all, the card comes at once
    whole = httpx.Response(200, json={"choices": [{"message": {"content": raw}, "finish_reason": "stop"}]})
    got = _stream(kri({GROQ: Model(raw) if flag else whole})[0], q)
    assert getattr(kri, "streamed", None) is (True if flag else None)
    assert not _words(got) and "joke" not in json.dumps(got) and got[-1]["type"] == "done"
    assert got[-1]["answer"].get("support" if flag == "support" else "care") is True


def test_refusals_come_before_the_stream(kri, con):
    x, asked = kri({GROQ: Model()})
    post = lambda q: x.post("/api/assistant/stream", headers=tma(1), json={"q": q})  # noqa: E731
    assert post("").status_code == 400
    _stream(x)
    assert con.execute("SELECT COUNT(*) FROM assist_uses").fetchone()[0] == 1  # one use, as the plain call
    con.execute("INSERT INTO assist_uses (user_id, at) SELECT user_id, at FROM assist_uses, (SELECT 1 FROM sqlite_master LIMIT 29)")
    r = post("when is the dean's office open?")
    assert r.status_code == 429 and r.json()["error"] == "rate_limited" and asked == [GROQ]
    con.close()


def test_closing_the_request_stops_the_model(kri):
    """The stop button: the app closes the request mid-answer; the provider's stream is closed, nothing is asked again and
    the request ends at once (the model would have hung for 30 s)."""
    model = Model(hangs=16)
    x, asked = kri({GROQ: model})
    body = json.dumps({"q": "when is the dean's office open?"}).encode()
    head = {**tma(1), "content-type": "application/json", "content-length": str(len(body))}
    scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1", "method": "POST", "scheme": "http",
             "path": "/api/assistant/stream", "raw_path": b"/api/assistant/stream", "query_string": b"", "root_path": "",
             "headers": [(k.lower().encode(), v.encode()) for k, v in head.items()], "client": ("1.1.1.1", 1), "server": ("testserver", 80)}

    async def go():
        speaking, sent, asks = asyncio.Event(), [], iter([{"type": "http.request", "body": body, "more_body": False}])

        async def receive():
            if (m := next(asks, None)) is None:
                await speaking.wait()
                return {"type": "http.disconnect"}
            return m

        async def send(m):
            sent.append(m.get("body", b""))
            if b'"delta"' in sent[-1]:
                speaking.set()
        async with asyncio.timeout(5):
            await x.app(scope, receive, send)
        left = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        return b"".join(sent), left
    sent, left = asyncio.run(go())
    assert b'"delta"' in sent and b'"done"' not in sent and b'"error"' not in sent
    assert model.closed and asked == [GROQ] and not left


def test_the_link_that_speaks_speaks_alone(monkeypatch):
    """Two links racing: the first one shown is the answer, however fast the other would finish; the other is dropped."""
    links = [llm.Link(p, "m", p, f"https://{p}.example/v1", "t") for p in ("groq", "cf")]
    monkeypatch.setattr(llm, "links", lambda cfg, chain=None: links)
    monkeypatch.setattr(llm, "_rest", {})
    monkeypatch.setattr(llm, "HEDGE", 0.01)

    class Slow(Model):
        async def __aiter__(self):
            await asyncio.sleep(0.05)
            async for x in super().__aiter__():
                yield x
                await asyncio.sleep(0.01)
    quiet, loud = Model(hangs=0), Slow("one two three four five six")
    heard = []

    async def go():
        streams = {"groq.example": quiet, "cf.example": loud}
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda r: httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=streams[r.url.host]))) as http:
            # a link that speaks is not cut by the time a silent one gets
            return await llm.chat(None, http, [], race=True, exhaustive=True, timeout=0.08, live=lambda t: heard.append(t) or True)
    assert asyncio.run(go()) == ("one two three four five six", "cf:m")
    assert quiet.closed and None not in heard and heard[-1] == "one two three four five six"


def test_what_of_a_half_written_answer_shows():
    head = json.dumps(FLAGS)[:-1] + ', "text": "'
    show = lambda s, facts="": begun(head + s, facts)  # noqa: E731
    assert show("The offi") == "The" and show('The office."') == "The office." and show("") == ""
    assert show("Line one.\\nLine tw") == "Line one.\nLine" and show("Smile \\ud83d") == "Smile"
    assert show("Call 8 727 357 42") == "Call"                                  # a phone is judged when whole
    assert show("Hi.\\nCall 8 727 357 42 42 now ") == "Hi."                      # not in the facts: its line is out
    assert "357" in show("Hi.\\nCall 8 727 357 42 42 now ", "Office: 8 727 357 42 42")
    assert begun('{"text": "Hello there "', "") == ""                            # the flags aren't known yet
    assert begun('{"care": false, "support": false, "text": "Hello there "', "") == ""
    assert begun("not json", "") == ""


def test_real_connections_are_kept_after_an_answer_and_closed_by_a_stop(monkeypatch):
    """Over real sockets (a mock transport has no connection pool): a finished answer leaves its connection for the next
    one; a stop, while a link speaks or while several are still silent, leaves none open."""
    monkeypatch.setattr(llm, "_rest", {})
    monkeypatch.setattr(llm, "HEDGE", 0.01)
    opened = []

    async def provider(reader, writer):
        opened.append(1)
        try:
            while head := await reader.readuntil(b"\r\n\r\n"):
                size = next(int(x.split(b":")[1]) for x in head.lower().split(b"\r\n") if x.startswith(b"content-length"))
                await reader.readexactly(size)
                say = lambda s: writer.write(f"{len(s):x}\r\n{s}\r\n".encode())  # noqa: E731
                writer.write(b"HTTP/1.1 200 OK\r\ncontent-type: text/event-stream\r\ntransfer-encoding: chunked\r\n\r\n")
                if b"/silent" not in head:
                    say('data: {"choices": [{"delta": {"content": "hello"}}]}\n\n')
                if b"/whole" in head:
                    say("data: [DONE]\n\n")
                    say("")
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()

    async def go():
        async with await asyncio.start_server(provider, "127.0.0.1", 0) as srv, httpx.AsyncClient(trust_env=False) as http:
            port, pool = srv.sockets[0].getsockname()[1], http._transport._pool

            def ask(path):
                links = [llm.Link(p, "m", p, f"http://127.0.0.1:{port}/{path}", "t") for p in ("groq", "cf", "munito")]
                monkeypatch.setattr(llm, "links", lambda cfg, chain=None: links)
                return llm.chat(None, http, [], race=True, exhaustive=True, timeout=5, live=lambda t: True)
            for _ in range(3):
                assert (await ask("whole"))[0] == "hello"
            assert len(opened) == len(pool.connections) == 1
            for path in ("speaks", "silent"):
                for _ in range(5):
                    with anyio.move_on_after(0.1) as scope:
                        await ask(path)
                    assert scope.cancelled_caught
                assert not [x for x in pool.connections if not x.is_idle()]
    asyncio.run(go())


def test_a_moved_account_gets_no_more_words():
    """A recovery moved the account to another Telegram mid-answer: refused at the next word, not only at the end."""
    sent, moved = [], []

    def allowed():
        if moved:
            raise ApiError("forbidden", "web_login")
    live = Live(sent.append, allowed)
    head = json.dumps(FLAGS)[:-1] + ', "text": "'
    assert live.hear(head + "One two ") and sent[-1] == {"type": "delta", "text": "One two"}
    moved.append(1)
    with pytest.raises(ApiError):
        live.hear(head + "One two three ")
    assert sent[-1]["text"] == "One two"
