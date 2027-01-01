"""The anonymous New Year pen pal (logic/penpal.py): off by default (every route a 404, /api/me says so); 18+ verified
students only, never staff; the hourly batch needs four waiting and never pairs friends, blocks or past pairs; a pair
sees masks, never ids; links, handles and phone numbers are cut; leave, report and a ban all show the other side
"left"; leaving and deleting the account take my words; the season's sweep keeps only open reports."""
from __future__ import annotations

import calendar
import dataclasses

from fastapi.testclient import TestClient

from kbtu import app, db, logic, outbox
from kbtu.logic import penpal
from helpers import delete_now, env, login, set_clock, tma, uid_of  # noqa: F401  (env is a fixture)

T = calendar.timegm((2026, 12, 10, 20, 30, 0)) - 5 * 3600  # Dec 10, 20:30 Almaty: the day's batch is due
JOIN = {"consent": penpal.CONSENT, "adult": True}
PEOPLE = range(10, 22)  # twelve students


def _on(c, cfg, monkeypatch, at=T):
    """The app with ENABLE_PENPAL=1, at `at`."""
    if monkeypatch:
        clock(monkeypatch, at)
    return TestClient(app.create(dataclasses.replace(cfg, enable_penpal=True))), db.connect(cfg.db_path)


def clock(monkeypatch, at):
    set_clock(monkeypatch, lambda: at)
    monkeypatch.setattr(penpal, "now", lambda: at)


def _state(c, tg):
    return c.get("/api/penpal", headers=tma(tg)).json()


def _join(c, tg):
    return c.post("/api/penpal/join", headers=tma(tg), json=JOIN)


def _crowd(c, con, tgs=PEOPLE):
    for tg in tgs:
        login(c, tg, f"s{tg}")
        assert _join(c, tg).status_code == 200
    con.execute("DELETE FROM meta WHERE key = 'penpal_hour'")
    return penpal.pair_hour(con)


def _mate(con, tg):
    """The tg of tg's live pair (read from the database: the API never says)."""
    me = uid_of(con, tg)
    r = con.execute("SELECT a, b FROM penpal_pairs WHERE (a = ? OR b = ?) AND ended_at IS NULL", (me, me)).fetchone()
    other = r[1] if r[0] == me else r[0]
    return con.execute("SELECT tg_id FROM users WHERE id = ?", (other,)).fetchone()[0]


def test_off_switch(env):
    c, cfg = env
    login(c, 10, "ali")
    assert "penpal" in c.get("/api/me", headers=tma(10)).json()["off"]
    for method, path in (("get", "/api/penpal"), ("post", "/api/penpal/join"), ("post", "/api/penpal/msgs"),
                         ("post", "/api/penpal/leave"), ("post", "/api/penpal/report")):
        assert getattr(c, method)(path, headers=tma(10), **({"json": {}} if method == "post" else {})).status_code == 404, path
    c, con = _on(c, cfg, None, None)
    assert "penpal" in c.get("/api/me", headers=tma(10)).json()["off"]  # no pair: no row
    assert c.get("/api/penpal", headers=tma(10)).status_code == 200
    login(c, 11, "bota")
    con.execute("INSERT INTO penpal_pairs (a, b, a_mask, b_mask, created_at) VALUES (?, ?, 0, 7, 1)", (uid_of(con, 10), uid_of(con, 11)))
    con.commit()
    assert "penpal" not in c.get("/api/me", headers=tma(10)).json().get("off", [])  # a running chat keeps its way in


def test_who_may_join(env, monkeypatch):
    c, cfg = env
    c, con = _on(c, cfg, monkeypatch)
    c.get("/api/me", headers=tma(30))  # signed in with Telegram only
    assert _join(c, 30).status_code == 403
    login(c, 10, "ali")
    assert c.post("/api/penpal/join", headers=tma(10), json={"consent": penpal.CONSENT}).status_code == 400  # no "I am 18"
    assert c.post("/api/penpal/join", headers=tma(10), json={"consent": "old", "adult": True}).status_code == 400
    con.execute("UPDATE users SET birth_date = '2009-12-11' WHERE tg_id = 10")  # 18 tomorrow
    r = _join(c, 10)
    assert r.status_code == 403 and r.json()["message"] == "young"
    assert _state(c, 10)["why"] == "young"
    con.execute("UPDATE users SET birth_date = '2008-12-10' WHERE tg_id = 10")  # 18 today
    assert _join(c, 10).json()["waiting"] > T
    for tg, setup in ((12, "UPDATE students SET manual = 1 WHERE user_id = (SELECT id FROM users WHERE tg_id = 12)"),
                      (13, "UPDATE students SET student_id = 'staff13' WHERE user_id = (SELECT id FROM users WHERE tg_id = 13)")):
        login(c, tg, f"s{tg}")
        con.execute(setup)
        r = _join(c, tg)
        assert r.status_code == 403 and r.json()["message"] == "staff", tg
    st = _state(c, 10)
    assert st["consent"] and st["joinsLeft"] == 1


def test_pairing_rules(env, monkeypatch):
    c, cfg = env
    c, con = _on(c, cfg, monkeypatch)
    for tg in PEOPLE[:3]:
        login(c, tg, f"s{tg}")
        _join(c, tg)
    assert penpal.pair_hour(con) == 0  # three waiting: no batch
    assert _state(c, 10)["waiting"]
    for tg in PEOPLE[3:9]:
        login(c, tg, f"s{tg}")
        _join(c, tg)
    login(c, 30, "late")
    _join(c, 30)
    con.execute("DELETE FROM meta WHERE key = 'penpal_hour'")
    clock(monkeypatch, T - 11 * 3600)  # 09:30: not yet
    assert penpal.pair_hour(con) == 0
    clock(monkeypatch, T)
    # friends and a block (one way) are never paired: 10-11 friends, 12 blocked 13
    a, b = sorted((uid_of(con, 10), uid_of(con, 11)))
    con.execute("INSERT INTO friendships (a, b, created_at) VALUES (?, ?, 0)", (a, b))
    con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, 0)", (uid_of(con, 13), uid_of(con, 12)))
    made = penpal.pair_hour(con)
    assert made >= 4  # greedy over a random order: the last two may be the friends
    assert penpal.pair_hour(con) == 0  # once an hour
    pairs = {frozenset(r) for r in con.execute("SELECT a, b FROM penpal_pairs")}
    assert len(pairs) == made and frozenset((a, b)) not in pairs and frozenset((uid_of(con, 12), uid_of(con, 13))) not in pairs
    con.execute("UPDATE penpal_people SET waiting_since = NULL")  # whoever is left over: out of the way
    me = next(tg for tg in PEOPLE[:9] if "pair" in _state(c, tg))  # a random order: anyone may be left over
    st = _state(c, me)["pair"]
    assert st["me"] != st["other"] and set(st) == {"me", "other", "at", "ended", "msgs"}  # masks, never an id
    assert con.execute("SELECT COUNT(*) FROM penpal_never").fetchone()[0] == made
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'penpal_paired'").fetchone()[0] == 2 * made
    # nobody is paired again with a past pair: the two leave, rejoin, and next day's batch keeps them apart
    m = _mate(con, me)
    c.post("/api/penpal/leave", headers=tma(me))
    assert _state(c, m)["pair"]["ended"] == "left"
    assert penpal._never(con, uid_of(con, me), uid_of(con, m))


def test_messages_scrub_caps_and_masks(env, monkeypatch):
    c, cfg = env
    c, con = _on(c, cfg, monkeypatch)
    _crowd(c, con)
    m = _mate(con, 10)
    r = c.post("/api/penpal/msgs", headers=tma(10), json={"text": "hi  https://x.com/a t.me/me @nick me@mail.kz +7 701 123 45 67 in 2025"})
    assert r.json()["text"] == "hi ••• ••• ••• ••• ••• in 2025"
    assert c.post("/api/penpal/msgs", headers=tma(10), json={"text": "@only"}).status_code == 400  # nothing left but cuts
    assert c.post("/api/penpal/msgs", headers=tma(10), json={"text": "x" * 501}).status_code == 400
    assert c.post("/api/penpal/msgs", headers=tma(10), json={"text": "a" * 999_000 + "@"}).status_code == 400  # refused before the regex
    other = _state(c, m)["pair"]
    assert [x["mine"] for x in other["msgs"]] == [False] and "nick" not in str(other)
    assert all(set(x) == {"id", "mine", "text", "at"} for x in other["msgs"])  # never who wrote it
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'penpal_msg' AND user_id = ?", (uid_of(con, m),)).fetchone()[0] == 1
    for _ in range(penpal.MSG_MIN - 1):
        c.post("/api/penpal/msgs", headers=tma(10), json={"text": "again"})
    assert c.post("/api/penpal/msgs", headers=tma(10), json={"text": "one more"}).status_code == 429  # a minute's cap
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'penpal_msg'").fetchone()[0] == 1  # once an hour per pair
    stranger = next(tg for tg in PEOPLE if tg not in (10, m))
    assert all(x["text"] != "again" for x in _state(c, stranger)["pair"]["msgs"])


def test_leave_and_rejoin(env, monkeypatch):
    c, cfg = env
    c, con = _on(c, cfg, monkeypatch)
    _crowd(c, con)
    m = _mate(con, 10)
    c.post("/api/penpal/msgs", headers=tma(10), json={"text": "hello"})
    c.post("/api/penpal/msgs", headers=tma(m), json={"text": "hey"})
    assert c.post("/api/penpal/join", headers=tma(10), json=JOIN).status_code == 409  # one pair at a time
    push = con.execute("SELECT *, 'ru' AS lang FROM bot_outbox WHERE kind = 'penpal_msg' AND user_id = ?", (uid_of(con, m),)).fetchone()
    text, _, start = outbox._render(con, push)
    assert start == "pp" and "hello" not in text  # a template, never the words
    st = c.post("/api/penpal/leave", headers=tma(10)).json()
    assert "pair" not in st and st["joinsLeft"] == 1
    assert con.execute("SELECT COUNT(*) FROM penpal_msgs").fetchone()[0] == 0  # the pair's words go with the leave
    left = _state(c, m)
    assert left["pair"]["ended"] == "left" and left["pair"]["msgs"] == [] and left["joinsLeft"] == 2  # a free rejoin
    assert c.post("/api/penpal/msgs", headers=tma(m), json={"text": "still there?"}).status_code == 409
    assert outbox._render(con, push) is None  # the pair ended: the push goes quiet
    assert _join(c, m).json()["waiting"]
    assert _join(c, 10).json()["waiting"]
    assert c.post("/api/penpal/leave", headers=tma(10)).json()["joinsLeft"] == 1  # out of the queue unpaired: the join comes back
    con.execute("UPDATE penpal_people SET joins = 2 WHERE user_id = ?", (uid_of(con, 10),))
    assert _join(c, 10).json()["message"] == "penpal_joins"


def test_report_ban_and_staff_view(env, monkeypatch):
    c, cfg = env
    c, con = _on(c, cfg, monkeypatch)
    _crowd(c, con)
    login(c, 40, "mod")
    con.execute("UPDATE users SET role = 'moderator' WHERE tg_id = 40")
    m = _mate(con, 10)
    c.post("/api/penpal/msgs", headers=tma(m), json={"text": "rude words"})
    c.post("/api/penpal/msgs", headers=tma(10), json={"text": "stop"})
    assert c.get("/api/admin/penpal-reports", headers=tma(10)).status_code == 403
    st = c.post("/api/penpal/report", headers=tma(10)).json()
    assert st["pair"]["ended"] == "reported" and st["pair"]["msgs"] == []
    assert _state(c, m)["pair"]["ended"] == "left"  # the same words as a leave
    assert c.post("/api/penpal/msgs", headers=tma(m), json={"text": "?"}).status_code == 409
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'penpal_reported' AND user_id = ?", (uid_of(con, 40),)).fetchone()[0] == 1
    reps = c.get("/api/admin/penpal-reports", headers=tma(40)).json()
    assert len(reps) == 1 and [x["text"] for x in reps[0]["msgs"]] == ["rude words", "stop"]
    r = reps[0]
    side = "a" if r["a"]["person"]["id"] == uid_of(con, m) else "b"
    assert r["by"] != side
    assert con.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'penpal_report_read'").fetchone()[0] == 1
    c.get("/api/admin/penpal-reports", headers=tma(40))
    assert con.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'penpal_report_read'").fetchone()[0] == 1  # once per staff member
    assert c.post(f"/api/admin/penpal-reports/{r['id']}/ban", headers=tma(40), json={"side": side, "on": True}).status_code == 204
    assert c.get("/api/admin/penpal-reports", headers=tma(40)).json()[0][side]["banned"]
    assert _join(c, m).json()["message"] == "banned"
    c.post(f"/api/admin/penpal-reports/{r['id']}/ban", headers=tma(40), json={"side": side, "on": False})  # the undo
    assert _state(c, m).get("why") is None
    assert c.post(f"/api/admin/penpal-reports/{r['id']}/done", headers=tma(40)).status_code == 204
    assert c.get("/api/admin/penpal-reports", headers=tma(40)).json() == []
    assert {a for (a,) in con.execute("SELECT action FROM audit_log WHERE action LIKE 'penpal%'")} == {
        "penpal_report_read", "penpal_ban", "penpal_unban", "penpal_report_done"}
    assert "rude" not in str(con.execute("SELECT data FROM audit_log").fetchall())
    assert _join(c, 10).status_code == 200 and _join(c, m).status_code == 200  # both got a pair back
    assert c.post(f"/api/admin/penpal-reports/{r['id']}/ban", headers=tma(40), json={"side": side, "on": True}).status_code == 404  # no new ban from a handled one
    assert c.post(f"/api/admin/penpal-reports/{r['id']}/ban", headers=tma(40), json={"side": side, "on": False}).status_code == 204  # its undo still works


def test_reports_dont_reroll_partners(env, monkeypatch):
    c, cfg = env
    c, con = _on(c, cfg, monkeypatch)
    _crowd(c, con)
    me = uid_of(con, 10)
    assert c.post("/api/penpal/report", headers=tma(10)).status_code == 200
    assert c.post("/api/penpal/report", headers=tma(10)).status_code == 409  # an ended pair: nothing to report
    assert _state(c, 10)["joinsLeft"] == 2  # the first report gave the pair back
    _join(c, 10)
    login(c, 50, "new")
    other = uid_of(con, 50)
    con.execute("UPDATE penpal_people SET waiting_since = NULL WHERE user_id = ?", (me,))
    con.execute("INSERT INTO penpal_pairs (a, b, a_mask, b_mask, created_at) VALUES (?, ?, 0, 1, ?)", (me, other, T))
    c.post("/api/penpal/report", headers=tma(10))
    assert _state(c, 10)["joinsLeft"] == 1  # the second one did not


def test_ban_ends_a_live_pair(env, monkeypatch):
    c, cfg = env
    c, con = _on(c, cfg, monkeypatch)
    _crowd(c, con)
    login(c, 40, "mod")
    con.execute("UPDATE users SET role = 'moderator' WHERE tg_id = 40")
    m = _mate(con, 10)
    c.post("/api/penpal/report", headers=tma(10))
    pid = c.get("/api/admin/penpal-reports", headers=tma(40)).json()[0]["id"]
    _join(c, m)  # rejoined and paired anew (written in: a batch needs ten)
    login(c, 50, "new")
    con.execute("UPDATE penpal_people SET waiting_since = NULL WHERE user_id = ?", (uid_of(con, m),))
    con.execute("INSERT INTO penpal_pairs (a, b, a_mask, b_mask, created_at) VALUES (?, ?, 0, 1, ?)", (uid_of(con, m), uid_of(con, 50), T))
    new = 50
    side = "a" if con.execute("SELECT a FROM penpal_pairs WHERE id = ?", (pid,)).fetchone()[0] == uid_of(con, m) else "b"
    c.post(f"/api/admin/penpal-reports/{pid}/ban", headers=tma(40), json={"side": side, "on": True})
    assert _state(c, new)["pair"]["ended"] == "left"


def test_app_ban_ends_a_live_pair(env, monkeypatch):
    """A platform ban (Admin) stops the banned side writing: their pair ends for the other side as a leave, with a pair back."""
    c, cfg = env
    c, con = _on(c, cfg, monkeypatch)
    _crowd(c, con)
    from kbtu.logic.core import Viewer
    login(c, 40, "boss")
    con.execute("UPDATE users SET role = 'admin' WHERE tg_id = 40")
    m = _mate(con, 10)
    logic.set_ban(con, Viewer(uid_of(con, 40), "admin", True), uid_of(con, 10), True, "spam and abuse")
    st = _state(c, m)
    assert st["pair"]["ended"] == "left" and st["joinsLeft"] == 2


def test_account_deletion(env, monkeypatch):
    c, cfg = env
    c, con = _on(c, cfg, monkeypatch)
    _crowd(c, con)
    m = _mate(con, 10)
    c.post("/api/penpal/msgs", headers=tma(10), json={"text": "mine"})
    c.post("/api/penpal/msgs", headers=tma(m), json={"text": "theirs"})
    delete_now(c, cfg, tma(10))
    con = db.connect(cfg.db_path)
    assert con.execute("SELECT COUNT(*) FROM penpal_msgs").fetchone()[0] == 0
    assert _state(c, m)["pair"]["ended"] == "left"


def test_deletion_keeps_the_others_words_in_a_report(env, monkeypatch):
    c, cfg = env
    c, con = _on(c, cfg, monkeypatch)
    _crowd(c, con)
    m = _mate(con, 10)
    c.post("/api/penpal/msgs", headers=tma(10), json={"text": "mine"})
    c.post("/api/penpal/msgs", headers=tma(m), json={"text": "theirs"})
    c.post("/api/penpal/report", headers=tma(m))
    delete_now(c, cfg, tma(10))
    con = db.connect(cfg.db_path)
    assert [t for (t,) in con.execute("SELECT text FROM penpal_msgs")] == ["theirs"]


def test_season_sweep(env, monkeypatch):
    c, cfg = env
    c, con = _on(c, cfg, monkeypatch)
    _crowd(c, con)
    for tg in PEOPLE:
        c.post("/api/penpal/msgs", headers=tma(tg), json={"text": f"from {tg}"})
    c.post("/api/penpal/report", headers=tma(10))
    penpal.forget(con)
    assert con.execute("SELECT COUNT(*) FROM penpal_msgs").fetchone()[0] == 12  # before Jan 7 nothing goes
    clock(monkeypatch, penpal.SEASON_END + 60)
    assert _join(c, 30).status_code in (403, 409)  # closed (30 is no student: refused either way)
    penpal.forget(con)
    assert con.execute("SELECT COUNT(*) FROM penpal_pairs").fetchone()[0] == 1  # the open report
    assert con.execute("SELECT COUNT(*) FROM penpal_msgs").fetchone()[0] == 2
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind IN ('penpal_paired', 'penpal_msg')").fetchone()[0] == 0  # who talked to whom
    for t in ("penpal_people", "penpal_never", "penpal_sends"):
        assert con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0, t
    clock(monkeypatch, penpal.SEASON_END + penpal.REPORT_MAX + 86400)
    penpal.forget(con)
    assert con.execute("SELECT COUNT(*) FROM penpal_pairs").fetchone()[0] == 0


def test_scrub():
    for raw, out in (("see www.site.com now", "see ••• now"), ("tg: t . me/abc", "tg: •••"), ("8 701 123 4567", "•••"),
                     ("year 2026, room 305", "year 2026, room 305"), ("call 1234567", "call •••"), ("ok", "ok"),
                     ("8 - 707 - 123 - 45 - 67", "•••"), ("8/707/123/45/67", "•••"), ("8_707_123_45_67", "•••"), ("@ durov", "•••"), ("t me/durov", "•••")):
        assert penpal.scrub(raw) == out, raw
    assert logic.penpal is penpal


def test_hourly_schedule_and_four_waiters(env, monkeypatch):
    c, cfg = env
    start = T - (10 * 3600 + 30 * 60)  # 10:00 Almaty
    c, con = _on(c, cfg, monkeypatch, start - 1)
    for tg in PEOPLE[:3]:
        login(c, tg, f"s{tg}")
        _join(c, tg)
    assert _state(c, 10)["waiting"] == start
    assert penpal.pair_hour(con) == 0
    clock(monkeypatch, start)
    assert penpal.pair_hour(con) == 0  # fewer than four, this hour is consumed
    login(c, 13, "s13")
    _join(c, 13)
    assert penpal.pair_hour(con) == 0
    assert _state(c, 10)["waiting"] == start + 3600
    clock(monkeypatch, start + 3600)
    assert penpal.pair_hour(con) == 2
    for tg in PEOPLE[4:8]:
        login(c, tg, f"s{tg}")
        _join(c, tg)
    assert penpal.pair_hour(con) == 0  # another worker/restart cannot repeat the hour
    clock(monkeypatch, start + 2 * 3600)
    assert penpal.pair_hour(con) == 2
    for tg in PEOPLE[8:]:
        login(c, tg, f"s{tg}")
        _join(c, tg)
    clock(monkeypatch, start + 12 * 3600)  # inclusive 22:00 batch
    assert penpal.pair_hour(con) == 2
    clock(monkeypatch, start + 13 * 3600)  # 23:00, no late batch
    assert penpal.pair_hour(con) == 0
    assert penpal._next_batch() == start + penpal.DAY
    clock(monkeypatch, penpal.PAIR_UNTIL + 10 * 3600)
    assert penpal.pair_hour(con) == 0
    assert _join(c, 10).status_code == 409


def test_next_batch_boundaries(monkeypatch):
    day = (T + penpal.TZ) // penpal.DAY * penpal.DAY - penpal.TZ
    for hour, minute, expected in ((0, 0, 10), (9, 59, 10), (10, 0, 11), (10, 59, 11),
                                   (21, 59, 22), (22, 0, 34), (23, 59, 34)):
        clock(monkeypatch, day + hour * 3600 + minute * 60)
        assert penpal._next_batch() == day + expected * 3600


def test_a_moderator_never_sees_his_own_pairs_report(env, monkeypatch):
    """A moderator who is a student plays like anyone; a report of his own pair goes to the other staff only: its list
    would unmask his partner, and he must not close it or lift a ban in it himself."""
    c, cfg = env
    c, con = _on(c, cfg, monkeypatch)
    _crowd(c, con)
    login(c, 40, "mod")
    con.execute("UPDATE users SET role = 'moderator' WHERE tg_id IN (10, 40)")
    m = _mate(con, 10)
    assert c.post("/api/penpal/report", headers=tma(m)).status_code == 200
    assert c.get("/api/admin/penpal-reports", headers=tma(10)).json() == []
    assert c.get("/api/admin/inbox", headers=tma(10)).json()["penpal"] == 0
    pid = c.get("/api/admin/penpal-reports", headers=tma(40)).json()[0]["id"]
    assert c.get("/api/admin/inbox", headers=tma(40)).json()["penpal"] == 1
    for side in ("a", "b"):
        assert c.post(f"/api/admin/penpal-reports/{pid}/ban", headers=tma(10), json={"side": side, "on": False}).status_code == 404
    assert c.post(f"/api/admin/penpal-reports/{pid}/done", headers=tma(10)).status_code == 404
    assert c.post(f"/api/admin/penpal-reports/{pid}/done", headers=tma(40)).status_code == 204
