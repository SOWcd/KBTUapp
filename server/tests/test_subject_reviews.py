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
