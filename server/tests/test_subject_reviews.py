"""Reviews on a subject's card: forum posts with topic 'sj:<id>' (logic/subjects.py, fchannel_post.reserve)."""
from __future__ import annotations

import asyncio
import dataclasses
import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from kbtu import ai, app as server, db, logic
from test_core import env, login, tma  # noqa: F401  (env: the fixture)
from test_fchannel import CH, G
from test_subjects import CALC, scrape

sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
import subjects as tool  # noqa: E402

TEACHER = "\u0418\u0432\u0430\u043d\u043e\u0432"  # a teacher's surname, Cyrillic


def test_reviews_on_a_subject_card_counted_and_searched(env, tmp_path, monkeypatch):  # noqa: F811
    _, cfg = env
    path = tmp_path / "subjects.json"
    cards = tool.cards(scrape())
    path.write_text(json.dumps({"updated": "x", "subjects": cards}, ensure_ascii=False))
    c = TestClient(server.create(dataclasses.replace(cfg, subjects_file=str(path), forum_channel=CH, tgc_chat=G)))
    monkeypatch.setattr(ai, "screen_post", lambda *a, **k: asyncio.sleep(0, result="ok"))
    for i, name in [(1, "ann"), (2, "bob")]:
        login(c, i, name)
    con = db.connect(cfg.db_path)
    con.execute("UPDATE students SET consent_version = ?", (logic.CONSENT,))
    sid = cards[1]["id"]
    post = lambda body, topic, **kw: c.post("/api/forum-posts", headers=tma(1), json={"body": body, "anon": True, "topic": topic, **kw})  # noqa: E731
    assert post("Hard but fair, attend every lecture", "sj:0000000000").status_code == 400  # no such card
    assert post("Hard but fair, attend every lecture", f"sj:{sid}", help=3).status_code == 400  # a review is words alone
    pid = post(f"{TEACHER} explains well, the exams are fair", f"sj:{sid}").json()["id"]
    body = con.execute("SELECT body, topic FROM fchan_posts WHERE id = ?", (pid,)).fetchone()
    assert body[0].startswith(f"\U0001f4da {CALC}\n\n") and body[1] == f"sj:{sid}"       # the channel reads which subject
    assert c.get("/api/subjects", headers=tma(2)).json()["reviews"] == {}                # not in the channel yet: nobody else's
    assert [r["id"] for r in c.get(f"/api/subjects/{sid}", headers=tma(1)).json()["reviews"]] == [pid]  # mine, on its way
    con.execute("UPDATE fchan_posts SET tg_msg = 70 WHERE id = ?", (pid,))
    card = c.get(f"/api/subjects/{sid}", headers=tma(2)).json()
    assert [r["id"] for r in card["reviews"]] == [pid] and card["reviews"][0]["person"] is None  # anonymous stays so
    assert c.get("/api/subjects", headers=tma(2)).json()["reviews"] == {sid: 1}
    found = lambda q: [r["id"] for r in c.get("/api/subjects/reviews", params={"q": q}, headers=tma(2)).json()]  # noqa: E731
    assert found(TEACHER.lower()) == [pid] and found("Ab") == [] and found("nobody here") == []  # Cyrillic, any case; too short
    con.close()


def test_review_limits_count_the_subject_line_and_an_edit_keeps_it(env, tmp_path, monkeypatch):  # noqa: F811
    from kbtu.logic.fchannel import BODY_MAX
    from kbtu.logic.fchannel_photos import CAPTION_MAX
    from kbtu.logic.fchannel_post import with_head
    head = f"\U0001f4da {CALC}"
    words = "x" * (CAPTION_MAX - 2)  # fits a caption alone, not under the subject line (Telegram's 1024)
    assert with_head(None, words, [1]) == words
    try:
        with_head(head, words, [1])
        raise AssertionError("the line was not counted")
    except logic.ApiError as e:
        assert e.message == "long"
    _, cfg = env
    path = tmp_path / "subjects.json"
    cards = tool.cards(scrape())
    path.write_text(json.dumps({"updated": "x", "subjects": cards}, ensure_ascii=False))
    c = TestClient(server.create(dataclasses.replace(cfg, subjects_file=str(path), forum_channel=CH, tgc_chat=G)))
    monkeypatch.setattr(ai, "screen_post", lambda *a, **k: asyncio.sleep(0, result="ok"))
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    con.execute("UPDATE students SET consent_version = ?", (logic.CONSENT,))
    sid = cards[1]["id"]
    long = " ".join(["word"] * (BODY_MAX // 5))[:BODY_MAX - 1]  # under the limit alone, over it with the line
    r = c.post("/api/forum-posts", headers=tma(1), json={"body": long, "anon": True, "topic": f"sj:{sid}"})
    assert r.status_code == 400 and r.json()["message"] == "long", r.json()
    pid = c.post("/api/forum-posts", headers=tma(1), json={"body": f"{TEACHER} explains well", "anon": True, "topic": f"sj:{sid}"}).json()["id"]
    con.execute("UPDATE fchan_posts SET tg_msg = 70, created_at = created_at - 3600 WHERE id = ?", (pid,))
    edit = lambda body: c.post(f"/api/forum-posts/{pid}/edit", headers=tma(1), json={"body": body})  # noqa: E731
    assert edit(f"{TEACHER} explains well, fair exams").status_code == 200, "the words alone, as the composer sends them"
    got = con.execute("SELECT body FROM fchan_posts WHERE id = ?", (pid,)).fetchone()[0]
    assert got == f"{head}\n\n{TEACHER} explains well, fair exams"  # the line put back, never run through the checks
    con.execute("UPDATE fchan_edits SET created_at = created_at - 3600")
    assert edit(f"{head}\n\n{TEACHER} explains well, fair exams, kind").status_code == 200  # an older app sends it back: no doubling
    got = con.execute("SELECT body FROM fchan_posts WHERE id = ?", (pid,)).fetchone()[0]
    assert got == f"{head}\n\n{TEACHER} explains well, fair exams, kind"
    con.close()


def test_a_refused_review_is_appealed_and_explained_with_the_words_alone(env, tmp_path, monkeypatch):  # noqa: F811
    _, cfg = env
    path = tmp_path / "subjects.json"
    cards = tool.cards(scrape())
    path.write_text(json.dumps({"updated": "x", "subjects": cards}, ensure_ascii=False))
    c = TestClient(server.create(dataclasses.replace(cfg, subjects_file=str(path), forum_channel=CH, tgc_chat=G)))
    monkeypatch.setattr(ai, "screen_post", lambda *a, **k: asyncio.sleep(0, result="ad"))
    seen = []
    monkeypatch.setattr(ai, "explain", lambda cfg, http, text, *a, **k: asyncio.sleep(0, result=seen.append(text)))
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    con.execute("UPDATE students SET consent_version = ?", (logic.CONSENT,))
    sid, words = cards[1]["id"], f"{TEACHER} explains well, the exams are fair"
    r = c.post("/api/forum-posts", headers=tma(1), json={"body": words, "anon": True, "topic": f"sj:{sid}"})
    pid = r.json()["post"]
    assert c.post(f"/api/forum-posts/{pid}/why", headers=tma(1), json={"body": words}).status_code == 200  # as the composer sends it
    assert seen == [f"\U0001f4da {CALC}\n\n{words}"]  # the AI explains what it read
    assert c.post(f"/api/forum-posts/{pid}/appeal", headers=tma(1), json={"body": "other words entirely here"}).status_code == 400
    assert c.post(f"/api/forum-posts/{pid}/appeal", headers=tma(1), json={"body": words}).status_code == 200
    assert tuple(con.execute("SELECT body, status FROM fchan_posts WHERE id = ?", (pid,)).fetchone()) == (f"\U0001f4da {CALC}\n\n{words}", "held")
    con.close()


def test_reviews_hide_with_the_forum_channel_off(env, tmp_path, monkeypatch):  # noqa: F811
    _, cfg = env
    path = tmp_path / "subjects.json"
    cards = tool.cards(scrape())
    path.write_text(json.dumps({"updated": "x", "subjects": cards}, ensure_ascii=False))
    on = TestClient(server.create(dataclasses.replace(cfg, subjects_file=str(path), forum_channel=CH, tgc_chat=G)))
    monkeypatch.setattr(ai, "screen_post", lambda *a, **k: asyncio.sleep(0, result="ok"))
    login(on, 1, "ann")
    login(on, 2, "bob")
    con = db.connect(cfg.db_path)
    con.execute("UPDATE students SET consent_version = ?", (logic.CONSENT,))
    sid = cards[1]["id"]
    pid = on.post("/api/forum-posts", headers=tma(1), json={"body": f"{TEACHER} explains well", "anon": True, "topic": f"sj:{sid}"}).json()["id"]
    con.execute("UPDATE fchan_posts SET tg_msg = 70 WHERE id = ?", (pid,))
    off = TestClient(server.create(dataclasses.replace(cfg, subjects_file=str(path), forum_channel=0)))
    assert on.get("/api/subjects", headers=tma(2)).json()["reviews"] == {sid: 1}
    assert off.get("/api/subjects", headers=tma(2)).json()["reviews"] == {}
    assert off.get(f"/api/subjects/{sid}", headers=tma(2)).json()["reviews"] == []
    assert off.get("/api/subjects/reviews", params={"q": TEACHER}, headers=tma(2)).json() == []
    con.close()
