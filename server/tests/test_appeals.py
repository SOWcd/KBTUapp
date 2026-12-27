"""The help desk and the old appeals to the Student Government (logic/appeals.py). The desk (ASK): the switch, its
consent on the first send, who reads the queue (a granted right only: not a club's President, not a plain student;
revoked at once), an anonymous author never reaching the desk, the quota, deleting one, retention, deleting the account,
the answer's template message. An old appeal: nobody sends or answers one any more, its author alone reads and deletes it."""
from __future__ import annotations

import dataclasses

import pytest
from fastapi.testclient import TestClient

from kbtu import app as server, db, logic, outbox, texts
from kbtu.logic import appeals, assistant
from test_core import delete_now, login, tma  # noqa: F401
from test_core import env  # noqa: F401  (the fixture)

ANN, BEK, HELPER, PRES = 1, 2, 3, 4
SECRET = "the canteen on floor 2 has had no hot water since Monday"


def _uid(c, tg):
    return c.get("/api/me", headers=tma(tg)).json()["id"]


@pytest.fixture
def ap(env):
    _, cfg = env
    c = TestClient(server.create(dataclasses.replace(cfg, ask="all")))
    con = db.connect(cfg.db_path)
    for tg, name in ((ANN, "ann"), (BEK, "bek"), (HELPER, "sec"), (PRES, "pres")):
        login(c, tg, name)
    appeals.grant(con, None, _uid(c, HELPER), True)
    # a club with its President: a club role gives no access
    org = con.execute("INSERT INTO orgs (slug, kind, name, short, emoji, created_at) VALUES ('studentgovernment', 'club', 'SG', 'S', 'trophy_3d', 0)").lastrowid
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, 'president', 0)", (org, _uid(c, PRES)))
    yield c, cfg, con
    con.close()


def _send(c, tg, text=SECRET, **kw):
    return c.post("/api/ask", headers=tma(tg), json={"text": text, "consent": appeals.ASK_CONSENT, **kw})


def test_staff_pilot(env):
    _, cfg = env
    c = TestClient(server.create(dataclasses.replace(cfg, ask="staff")))
    con = db.connect(cfg.db_path)
    login(c, ANN, "ann"); login(c, HELPER, "sec")
    assert c.get("/api/ask", headers=tma(ANN)).status_code == 404                    # a student: not in the pilot
    appeals.grant(con, None, _uid(c, HELPER), True)
    assert c.get("/api/ask", headers=tma(HELPER)).status_code == 200
    assert c.get("/api/me", headers=tma(HELPER)).json()["ask"] == {"consent": False, "staff": True}
    con.execute("UPDATE users SET role = 'moderator' WHERE id = ?", (_uid(c, ANN),))
    assert c.get("/api/ask", headers=tma(ANN)).status_code == 200                    # staff try it
    con.close()


def test_consent_on_the_first_send(ap):
    c, _, con = ap
    assert c.post("/api/ask", headers=tma(ANN), json={"text": "hi"}).status_code == 403   # not agreed yet
    assert c.get("/api/me", headers=tma(ANN)).json()["ask"]["consent"] is False
    assert _send(c, ANN, "x").status_code == 200                                       # any form, one letter too
    assert c.post("/api/ask", headers=tma(ANN), json={"text": "again"}).status_code == 200  # asked once
    assert con.execute("SELECT version FROM help_consents").fetchone()[0] == appeals.ASK_CONSENT
    assert _send(c, ANN, "y" * (appeals.MAX + 1)).status_code == 400 and _send(c, ANN, "   ").status_code == 400


def test_guest_cannot_send(ap):
    c, _, _ = ap
    c.get("/api/me", headers=tma(77))
    assert _send(c, 77).status_code in (400, 401, 403)  # need_student


def test_rights_and_anonymity(ap):
    c, _, con = ap
    a = _send(c, ANN, anon=True, topic="food").json()
    b = _send(c, BEK, "named one\n" + "z" * 100).json()
    assert a["anon"] and a["status"] == "new" and a["topic"] is None
    for tg in (ANN, PRES):                                                            # a student, a club's President
        assert c.get("/api/help/appeals", headers=tma(tg)).status_code == 403
        assert c.get(f"/api/help/appeals/{a['id']}", headers=tma(tg)).status_code == 403
        assert c.post(f"/api/help/appeals/{a['id']}", headers=tma(tg), json={"status": "work"}).status_code == 403
    q = c.get("/api/help/appeals", headers=tma(HELPER))
    assert q.status_code == 200
    items = {x["id"]: x for x in q.json()["items"]}
    assert "author" not in items[a["id"]] and items[b["id"]]["author"] == "Bek T"     # a named one: the short name only
    assert items[b["id"]]["text"] == "named one" and "answer" not in items[b["id"]]   # a row: the first line only; the whole from detail
    assert "z" * 10 not in q.text
    # when one was written: the Almaty day only (its due keeps the time of day: the day too), a named one's too, or its
    # exact time beside the anonymous one in the queue's order would pin the anonymous one's
    for x in (a, b):
        day = items[x["id"]]["at"]
        assert day == logic.core.day_start(x["at"]) and items[x["id"]]["due"] == logic.core.day_start(x["due"])
    assert c.get(f"/api/help/appeals/{b['id']}", headers=tma(HELPER)).json()["at"] == logic.core.day_start(b["at"])  # the detail alike
    d = c.get(f"/api/help/appeals/{a['id']}", headers=tma(HELPER))
    # nothing of the anonymous author anywhere the desk reads: name, ids, student ID, Telegram
    ann = con.execute("SELECT u.id, u.tg_id FROM users u WHERE tg_id = ?", (ANN,)).fetchone()
    for body in (q.text, d.text):
        assert "Ann" not in body and "24Bann" not in body and f'"userId"' not in body
    assert set(d.json()) == {'id', 'topic', 'text', 'anon', 'status', 'answer', 'at', 'due', 'answeredAt', 'closedAt', 'overdue'}  # no author field at all
    # every look in the audit log, never the words
    acts = [r[0] for r in con.execute("SELECT action FROM audit_log WHERE action LIKE 'help_%'")]
    assert "help_queue" in acts and "help_view" in acts
    assert not con.execute("SELECT 1 FROM audit_log WHERE data LIKE '%canteen%' OR target LIKE ?", (f"user:{ann['id']}",)).fetchone()
    # revoked: at once
    appeals.grant(con, None, _uid(c, HELPER), False)
    assert c.get("/api/help/appeals", headers=tma(HELPER)).status_code == 403
    assert c.get("/api/me", headers=tma(HELPER)).json()["ask"]["staff"] is False
    # the creator's reveal, audited
    from kbtu.logic import fchannel_mod
    before = fchannel_mod.revealed(con)
    p = appeals.reveal(con, _uid(c, BEK), a["id"], "a threat in the text")  # (admin.py passes the creator and his --reason)
    assert p["id"] == ann["id"] and con.execute("SELECT data FROM audit_log WHERE action = 'appeal_reveal' AND target = ?",
                                                (f"appeal:{a['id']}",)).fetchone()[0] == '{"reason": "a threat in the text", "anon": true}'
    assert fchannel_mod.revealed(con) == before + 1  # in the number every student sees


def test_status_answer_overdue_and_message(ap, monkeypatch):
    c, _, con = ap
    noon = appeals._day(logic.core.now()) + 12 * 3600
    monkeypatch.setattr(logic.core, "now", lambda: noon)  # sent at midday: due + 60 below never crosses into the next day
    a = _send(c, ANN).json()
    assert a["due"] == appeals.due(a["at"]) and not a["overdue"]
    act = lambda **b: c.post(f"/api/help/appeals/{a['id']}", headers=tma(HELPER), json=b)  # noqa: E731
    assert act(status="closed").status_code == 400                                   # closing needs an answer
    assert act(status="work").json()["status"] == "work"
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'ask_answer'").fetchone()   # a status alone: no message
    desk_over = appeals._day(a["due"]) + 86400                                        # the desk's flag: the due day over (its time would pin an anonymous one's)
    monkeypatch.setattr(logic.core, "now", lambda: a["due"] + 60)                      # past due, still open: overdue to the author
    assert c.get("/api/ask", headers=tma(ANN)).json()["items"][0]["overdue"] and not act(status="work").json()["overdue"]
    monkeypatch.setattr(logic.core, "now", lambda: desk_over)                            # and to the desk once the day is over
    assert c.get("/api/ask", headers=tma(ANN)).json()["items"][0]["overdue"]
    r = act(status="closed", answer="Fixed on Wednesday").json()
    assert r["status"] == "closed" and r["answer"] == "Fixed on Wednesday" and r["overdue"]   # closing doesn't reset it
    act(status="work"); act(status="closed")
    m = con.execute("SELECT * FROM bot_outbox WHERE kind = 'ask_answer'").fetchall()
    assert len(m) == 1 and m[0]["user_id"] == _uid(c, ANN)                           # once, to the author
    text, button, start = outbox._render(con, {**dict(m[0]), "lang": "en"})
    assert start == f"ask_{a['id']}" and "Fixed" not in text and text == texts.bot_message("en", "ask_answer")[0]
    for mode in ("", "staff"):                                                       # switched off, or the pilot's people only
        monkeypatch.setattr(appeals, "ASK", mode)
        assert outbox._render(con, {**dict(m[0]), "lang": "en"}) is None
    mine = c.get("/api/ask", headers=tma(ANN)).json()["items"][0]
    assert mine["status"] == "closed" and mine["answer"] == "Fixed on Wednesday"
    assert {r[0] for r in con.execute("SELECT action FROM audit_log WHERE action LIKE 'help_%'")} >= {"help_answer", "help_status"}


def test_due_counts_working_days():
    fri = 1762495200  # Fri 2025-11-07 11:00 Almaty
    assert appeals.due(fri) == fri + 7 * 86400   # Mon..Fri next week


def test_quota_retry_and_delete(ap):
    c, _, con = ap
    first = _send(c, ANN, key="k-12345678").json()
    assert _send(c, ANN, key="k-12345678").json()["id"] == first["id"]               # a retry: no twin
    _send(c, ANN, "two"); _send(c, ANN, "three")
    assert _send(c, ANN, "four").status_code == 429
    assert c.delete(f"/api/ask/{first['id']}", headers=tma(BEK)).status_code == 404   # not mine
    assert c.delete(f"/api/ask/{first['id']}", headers=tma(ANN)).status_code == 204
    assert _send(c, ANN, "five").status_code == 429                                  # deleting gives nothing back
    assert not con.execute("SELECT 1 FROM appeals WHERE id = ?", (first["id"],)).fetchone()
    assert all(x["id"] != first["id"] for x in c.get("/api/help/appeals", headers=tma(HELPER)).json()["items"])


def test_retention(ap, monkeypatch):
    c, _, con = ap
    old = _send(c, ANN, "old").json()["id"]
    closed = _send(c, BEK, "closed").json()["id"]
    c.post(f"/api/help/appeals/{closed}", headers=tma(HELPER), json={"status": "closed", "answer": "ok"})
    t = logic.core.now()
    monkeypatch.setattr(logic.core, "now", lambda: t + 91 * 86400)
    appeals.forget(con)
    assert {r[0] for r in con.execute("SELECT id FROM appeals")} == {old}
    monkeypatch.setattr(logic.core, "now", lambda: t + 181 * 86400)
    appeals.forget(con)
    assert not con.execute("SELECT 1 FROM appeals").fetchone() and not con.execute("SELECT 1 FROM appeal_authors").fetchone()


def test_account_deletion_covers_it(ap):
    c, cfg, con = ap
    a = _send(c, ANN, anon=True).json()
    c.post(f"/api/help/appeals/{a['id']}", headers=tma(HELPER), json={"answer": "on it"})
    _send(c, HELPER, "mine as the helper")
    uid, helper = _uid(c, ANN), _uid(c, HELPER)
    con.execute("INSERT INTO appeal_ai_consents (user_id, version, at) VALUES (?, 'apl-ai1', ?)", (uid, logic.now()))  # what the old appeals left
    con.execute("INSERT INTO appeal_consents (user_id, version, at) VALUES (?, 'apl2', ?)", (uid, logic.now()))
    con.execute("INSERT INTO appeal_staff (user_id, at) VALUES (?, ?)", (helper, logic.now()))
    delete_now(c, cfg, tma(ANN))
    delete_now(c, cfg, tma(HELPER))
    for t in ("appeals", "appeal_authors", "appeal_sends", "appeal_consents", "help_consents", "appeal_ai_consents", "appeal_staff", "help_staff"):
        assert not con.execute(f"SELECT 1 FROM {t}").fetchone(), t
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE user_id IN (?, ?) AND kind = 'ask_answer'", (uid, helper)).fetchone()


def test_ids_never_reused(ap):
    """An author deletes the newest appeal; the next one (another student's) gets a new id, so the desk's answer meant for
    the deleted one can't land on it."""
    c, _, con = ap
    gone = _send(c, ANN, anon=True).json()["id"]
    assert c.delete(f"/api/ask/{gone}", headers=tma(ANN)).status_code == 204
    new = _send(c, BEK, anon=True).json()["id"]
    assert new != gone
    assert c.post(f"/api/help/appeals/{gone}", headers=tma(HELPER), json={"answer": "for the deleted one"}).status_code == 404
    assert c.get("/api/ask", headers=tma(BEK)).json()["items"][0]["answer"] is None


def test_staff_pilot_asks_consent_too(env):
    """ASK=staff: the desk's own consent is asked and kept as with ASK=1; /api/me says so honestly."""
    _, cfg = env
    c = TestClient(server.create(dataclasses.replace(cfg, ask="staff")))
    login(c, HELPER, "sec")
    con = db.connect(cfg.db_path)
    appeals.grant(con, None, _uid(c, HELPER), True)
    assert c.get("/api/me", headers=tma(HELPER)).json()["ask"]["consent"] is False
    assert c.post("/api/ask", headers=tma(HELPER), json={"text": "pilot"}).status_code == 403
    assert _send(c, HELPER, "pilot").status_code == 200
    assert c.get("/api/me", headers=tma(HELPER)).json()["ask"]["consent"] is True
    con.close()


# ------------------------------------------------------------ KRI's "Ask a person" and the desk


def test_kri_button_and_switch(ap, monkeypatch):
    c, cfg, con = ap
    # KRI's button: whitelisted only where the help desk is open and the model didn't know
    said = '{"text": "no idea", "actions": [{"type": "ask"}], "known": %s}'
    assert assistant.answer(said % "false", {"ask": True})["actions"] == [{"type": "ask"}]
    assert assistant.answer(said % "true", {"ask": True})["actions"] == []
    assert assistant.answer(said % "false", {"ask": False})["actions"] == []
    assert assistant.answer('{"text": "x", "actions": [{"type": "ask", "url": "evil"}], "known": false}', {"ask": True})["actions"] == [{"type": "ask"}]
    # the helplines alone: no button to a 5-day queue beside them
    said = '{"text": "call", "actions": [{"type": "ask"}, {"type": "news"}], "known": false, "care": true}'
    r = assistant.reply(con, said, {"ask": True}, "ru", "hello")
    assert r.get("care") and {"type": "ask"} not in r["actions"]
    # an old appeal's consent is not the desk's
    assert c.post("/api/ask", headers=tma(ANN), json={"text": "q", "consent": "apl2"}).status_code == 403
    h = _send(c, ANN).json()["id"]
    assert c.delete(f"/api/ask/{h}", headers=tma(ANN)).status_code == 204
    assert {"help_grant", "help_delete"} <= {r[0] for r in con.execute("SELECT action FROM audit_log")}
    # off: no route, nothing in /api/me
    c2 = TestClient(server.create(cfg))
    assert c2.get("/api/ask", headers=tma(ANN)).status_code == 404 and "ask" not in c2.get("/api/me", headers=tma(ANN)).json()
    assert c2.get("/api/help/appeals", headers=tma(HELPER)).status_code == 404


# ------------------------------------------------------------ old appeals to the Student Government


def _old(con, uid, body=SECRET, answer=None, anon=1):
    """One sent while the council's desk was open (no route makes one any more)."""
    t = logic.core.now()
    aid = con.execute("INSERT INTO appeals (topic, body, anon, status, answer, created_at, due_at, answered_at, closed_at)"
                      " VALUES ('food', ?, ?, ?, ?, ?, ?, ?, ?)",
                      (body, anon, "closed" if answer else "new", answer, t, t, answer and t, answer and t)).lastrowid
    con.execute("INSERT INTO appeal_authors (appeal_id, user_id) VALUES (?, ?)", (aid, uid))
    return aid


def test_council_sends_and_queue_are_gone(ap):
    """Nobody sends one or reads the queue, a person who once had the council's right included."""
    c, _, con = ap
    aid = _old(con, _uid(c, ANN))
    con.execute("INSERT INTO appeal_staff (user_id, at) VALUES (?, 0)", (_uid(c, BEK),))
    before = con.execute("SELECT * FROM appeals").fetchall()
    for tg in (ANN, BEK, HELPER):
        for method, path in (("POST", "/api/appeals"), ("POST", "/api/appeals/help"), ("GET", "/api/sg/appeals"),
                             ("GET", f"/api/sg/appeals/{aid}"), ("POST", f"/api/sg/appeals/{aid}"), ("GET", "/api/sg/solved"),
                             ("POST", "/api/sg/solved"), ("DELETE", "/api/sg/solved/1"), ("POST", "/api/sg/solved/1/restore")):
            r = c.request(method, path, headers=tma(tg), json=None if method == "GET" else {"text": "x", "consent": "apl2", "answer": "x", "status": "closed"})
            assert r.status_code in (404, 405) and SECRET not in r.text, (method, path)
    # nor through the help desk
    assert c.get("/api/help/appeals", headers=tma(HELPER)).json()["items"] == []
    assert c.get(f"/api/help/appeals/{aid}", headers=tma(HELPER)).status_code == 404
    assert c.post(f"/api/help/appeals/{aid}", headers=tma(HELPER), json={"answer": "x"}).status_code == 404
    assert [tuple(r) for r in con.execute("SELECT * FROM appeals")] == [tuple(r) for r in before]
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'appeal_answer'").fetchone()


def test_author_reads_and_deletes_an_old_appeal(ap):
    c, _, con = ap
    ann = _uid(c, ANN)
    assert "appeals" not in c.get("/api/me", headers=tma(ANN)).json()                # no appeal: no trace of it
    aid, waiting = _old(con, ann, answer="Fixed on Wednesday"), _old(con, ann, "no answer yet")
    assert c.get("/api/me", headers=tma(ANN)).json()["appeals"] is True
    assert "appeals" not in c.get("/api/me", headers=tma(BEK)).json()
    assert c.get("/api/appeals", headers=tma(BEK)).json()["items"] == []
    items = {x["id"]: x for x in c.get("/api/appeals", headers=tma(ANN)).json()["items"]}
    assert set(items) == {aid, waiting}
    assert items[aid]["text"] == SECRET and items[aid]["answer"] == "Fixed on Wednesday" and items[aid]["status"] == "closed"
    assert items[waiting]["status"] == "new" and not items[waiting]["overdue"]
    # each desk's own route only, its author only
    assert c.get("/api/ask", headers=tma(ANN)).json()["items"] == []
    assert c.delete(f"/api/ask/{aid}", headers=tma(ANN)).status_code == 404
    assert c.delete(f"/api/appeals/{aid}", headers=tma(BEK)).status_code == 404
    asked = _send(c, ANN).json()["id"]
    assert c.delete(f"/api/appeals/{asked}", headers=tma(ANN)).status_code == 404
    # the bot's answer message sent before still opens it, the help desk on or off
    appeals.notify(con, ann, "appeal_answer", f"apl:{aid}")
    m = con.execute("SELECT b.*, 'en' AS lang FROM bot_outbox b WHERE kind = 'appeal_answer'").fetchone()
    assert outbox._render(con, m)[2] == f"apl_{aid}"
    for x in (aid, waiting):
        assert c.delete(f"/api/appeals/{x}", headers=tma(ANN)).status_code == 204
    assert outbox._render(con, m) is None
    assert "appeals" not in c.get("/api/me", headers=tma(ANN)).json()
    assert con.execute("SELECT COUNT(*) FROM appeals").fetchone()[0] == 1            # the question to the help desk stays


def test_old_appeals_expire(ap, monkeypatch):
    """90 days after closing, 180 from sending; a deleted "Solved" entry's words go too."""
    c, _, con = ap
    closed, waiting = _old(con, _uid(c, ANN), answer="ok"), _old(con, _uid(c, BEK))
    t = logic.core.now()
    con.execute("INSERT INTO appeal_solved (raised, changed, created_by, created_at, gone_at) VALUES ('r', 'c', ?, ?, ?)", (_uid(c, ANN), t, t))
    ids = lambda: [r[0] for r in con.execute("SELECT id FROM appeals ORDER BY id")]  # noqa: E731
    appeals.forget(con)
    assert ids() == [closed, waiting] and con.execute("SELECT raised FROM appeal_solved").fetchone()[0] == "r"
    monkeypatch.setattr(logic.core, "now", lambda: t + 91 * 86400)
    appeals.forget(con)
    assert ids() == [waiting] and not con.execute("SELECT 1 FROM appeal_solved").fetchone()
    monkeypatch.setattr(logic.core, "now", lambda: t + 181 * 86400)
    appeals.forget(con)
    assert ids() == [] and not con.execute("SELECT 1 FROM appeal_authors").fetchone()


def test_old_appeals_reveal_and_account_deletion(ap):
    c, cfg, con = ap
    ann = _uid(c, ANN)
    aid = _old(con, ann, answer="ok")
    con.execute("INSERT INTO appeal_solved (raised, changed, created_by, created_at) VALUES ('r', 'c', ?, 0)", (ann,))
    assert appeals.reveal(con, _uid(c, BEK), aid, "a threat in the text")["id"] == ann
    assert con.execute("SELECT 1 FROM audit_log WHERE action = 'appeal_reveal' AND target = ?", (f"appeal:{aid}",)).fetchone()
    delete_now(c, cfg, tma(ANN))
    assert not con.execute("SELECT 1 FROM appeals").fetchone() and not con.execute("SELECT 1 FROM appeal_authors").fetchone()
    assert con.execute("SELECT created_by FROM appeal_solved").fetchone()[0] is None
