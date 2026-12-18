"""The assistant's voice input (POST /api/assistant/voice): a recording goes to our own speech-to-text (STT_URL) only
after the student's own yes (assistant.VOICE_YES, kri_voice), capped in size and per minute, and nothing of it is kept."""
from __future__ import annotations

import dataclasses

import httpx
import pytest
from fastapi.testclient import TestClient

from kbtu import app as server
from kbtu import db, logic
from kbtu.routes import help as routes
from test_core import env, login, tma  # noqa: F401  (env: the fixture)

STT = "http://stt.test/"
URL = "/api/assistant/voice"


@pytest.fixture
def voice(env, monkeypatch):
    """make(**cfg) -> (client, bodies the speech-to-text got); a signed-in student, tg id 1."""
    c, cfg = env
    me = login(c, 1, "ann")
    monkeypatch.setattr(routes, "voice_asks", {})

    def make(reply=lambda: httpx.Response(200, json={"text": "where is the dean's office", "duration": 2.1}), **kw):
        x = TestClient(server.create(dataclasses.replace(cfg, **{"board": "all", "stt_url": STT, **kw})))
        got = []

        def handler(r):
            got.append(r.content)
            return reply()
        x.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        return x, got
    make.uid, make.db = me["id"], cfg.db_path
    return make


def test_no_yes_nothing_is_read_then_the_yes_comes_with_the_first_recording(voice):
    x, got = voice()
    assert x.get("/api/me", headers=tma(1)).json()["kriVoice"] is False
    r = x.post(URL, headers=tma(1), content=b"audio")
    assert r.status_code == 403 and r.json()["message"] == "voice_consent" and got == []
    assert x.post(URL + "?consent=nope", headers=tma(1), content=b"audio").status_code == 403 and got == []
    r = x.post(URL + "?consent=kri-v1", headers=tma(1), content=b"audio")
    assert r.json() == {"text": "where is the dean's office"} and got == [b"audio"]
    assert "no-store" in r.headers["cache-control"]
    assert x.get("/api/me", headers=tma(1)).json()["kriVoice"] is True
    assert x.post(URL, headers=tma(1), content=b"more").status_code == 200  # the yes is kept
    # taken back: the next recording is refused unread
    assert x.delete("/api/me/voice", headers=tma(1)).json() == {"yes": False}
    assert x.post(URL, headers=tma(1), content=b"audio").status_code == 403 and len(got) == 2


def test_caps(voice):
    x, got = voice()
    big = b"0" * (logic.assistant.VOICE_BYTES + 1)
    assert x.post(URL + "?consent=kri-v1", headers=tma(1), content=big).status_code == 400 and got == []
    assert x.post(URL, headers=tma(1), content=b"").status_code == 400 and got == []
    for _ in range(logic.assistant.VOICE_A_MINUTE - 2):
        assert x.post(URL, headers=tma(1), content=b"a").status_code == 200
    assert x.post(URL, headers=tma(1), content=b"a").status_code == 429


def test_the_service_down_or_not_audio(voice):
    def down():
        raise httpx.ConnectError("down")
    x, _ = voice(down)
    assert x.post(URL + "?consent=kri-v1", headers=tma(1), content=b"a").status_code == 503
    x, _ = voice(lambda: httpx.Response(500))
    assert x.post(URL, headers=tma(1), content=b"a").status_code == 503
    x, _ = voice(lambda: httpx.Response(400, json={"error": "ffmpeg could not decode audio"}))
    assert x.post(URL, headers=tma(1), content=b"a").status_code == 400
    assert routes.voice_now == []


def test_no_service_no_voice(voice):
    x, got = voice(stt_url="")
    assert "kriVoice" not in x.get("/api/me", headers=tma(1)).json()
    assert x.post(URL + "?consent=kri-v1", headers=tma(1), content=b"a").status_code == 404 and got == []


def test_deleting_the_account_removes_the_yes(voice):
    x, _ = voice()
    assert x.post(URL + "?consent=kri-v1", headers=tma(1), content=b"a").status_code == 200
    con = db.connect(voice.db)
    logic.account.delete_me(con, logic.Viewer(voice.uid, "user", True))
    assert con.execute("SELECT COUNT(*) FROM kri_voice").fetchone()[0] == 0
