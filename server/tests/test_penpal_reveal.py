"""The pen pal's reveal (logic/penpal.py vote, _reveal): off until REVEAL; from VOTE_FROM each side of a live pair answers
and may change it until REVEAL_AT; from then both see the other's @username only if both said yes and nobody left,
reported or was banned; no answer means never; answers after the deadline are refused; the season's sweep wipes them."""
from __future__ import annotations

from kbtu.logic import penpal
from kbtu import auth, logic
from kbtu.logic.core import Viewer
from helpers import BOT, env, login, tma, uid_of  # noqa: F401  (env is a fixture)
from test_penpal import _crowd, _mate, _on, clock

OPEN = penpal.VOTE_FROM + 60


def _h(tg):
    """Signed in with the @username Telegram sends (each request writes it to users.tg_username)."""
    return {"Authorization": "tma " + auth.sign_init_data({"id": tg, "first_name": "Test", "username": f"user{tg}"}, BOT)}


def _state(c, tg, h=_h):
    return c.get("/api/penpal", headers=h(tg)).json()


def _pairs(c, cfg, monkeypatch, n=1):
    """n live pairs with usernames, the reveal on, the question open. Returns (client, con, [(x, y), ...])."""
    c, con = _on(c, cfg, monkeypatch)
    people = range(10, 10 + max(4, 2 * n))
    assert _crowd(c, con, people) == len(people) // 2
    monkeypatch.setattr(penpal, "REVEAL", True)
    pairs, seen = [], set()
    for tg in people:
        if tg not in seen:
            pairs.append((tg, _mate(con, tg)))
            seen |= set(pairs[-1])
    clock(monkeypatch, OPEN)
    return c, con, pairs


def _pair(c, cfg, monkeypatch):
    c, con, pairs = _pairs(c, cfg, monkeypatch)
    return c, con, *pairs[0]


def _vote(c, tg, yes):
    return c.post("/api/penpal/reveal", headers=_h(tg), json={"yes": yes})


def _after(monkeypatch, c, tg):
    clock(monkeypatch, penpal.REVEAL_AT)
    return _state(c, tg)["pair"]["reveal"]


def test_switched_off_and_before_the_day(env, monkeypatch):
    c, cfg = env
    monkeypatch.setattr(penpal, "REVEAL", False)
    c, con = _on(c, cfg, monkeypatch)
    _crowd(c, con, range(10, 14))
    clock(monkeypatch, OPEN)
    assert "reveal" not in _state(c, 10)["pair"]
    assert _vote(c, 10, True).status_code == 409  # closed while REVEAL is off
    monkeypatch.setattr(penpal, "REVEAL", True)
    clock(monkeypatch, penpal.VOTE_FROM - 1)
    assert "reveal" not in _state(c, 10)["pair"]
    assert _vote(c, 10, True).status_code == 409


def test_both_yes_both_see(env, monkeypatch):
    c, cfg = env
    c, con, x, y = _pair(c, cfg, monkeypatch)
    q = _state(c, x)["pair"]["reveal"]
    assert q == {"mine": None, "until": penpal.REVEAL_AT, "handle": True}
    assert _vote(c, x, False).json()["pair"]["reveal"]["mine"] is False
    assert _vote(c, x, True).json()["pair"]["reveal"]["mine"] is True  # changeable
    assert _vote(c, y, True).status_code == 200
    assert "other" not in _state(c, x)["pair"]["reveal"]  # nothing before the deadline
    assert _after(monkeypatch, c, x)["other"] == f"user{y}"
    assert _state(c, y)["pair"]["reveal"]["other"] == f"user{x}"
    assert _vote(c, x, False).status_code == 409  # after the deadline: refused, the answer stands
    assert _state(c, y)["pair"]["reveal"]["other"] == f"user{x}"


def test_yes_without_a_username(env, monkeypatch):
    c, cfg = env
    c, con, x, y = _pair(c, cfg, monkeypatch)
    assert _state(c, y, tma)["pair"]["reveal"]["handle"] is False  # tma: no @username
    _vote(c, x, True)
    assert c.post("/api/penpal/reveal", headers=tma(y), json={"yes": True}).status_code == 200
    assert _after(monkeypatch, c, x)["other"] == ""
    assert _state(c, y, tma)["pair"]["reveal"]["other"] == f"user{x}"


def test_one_no_or_no_answer_shows_nothing(env, monkeypatch):
    c, cfg = env
    c, con, ((x, y), (z, w)) = _pairs(c, cfg, monkeypatch, 2)
    _vote(c, x, True), _vote(c, y, False)
    _vote(c, z, True)  # w never answers
    clock(monkeypatch, penpal.REVEAL_AT)
    for tg in (x, y, z, w):
        assert "other" not in _state(c, tg)["pair"]["reveal"], tg


def test_banned_reported_or_left_shows_nothing(env, monkeypatch):
    c, cfg = env
    c, con, pairs = _pairs(c, cfg, monkeypatch, 3)
    login(c, 40, "boss")
    con.execute("UPDATE users SET role = 'admin' WHERE tg_id = 40")
    for (x, y), end in zip(pairs, ("ban", "report", "leave")):
        _vote(c, x, True), _vote(c, y, True)
        if end == "ban":  # an app ban ends the pair, as a leave
            logic.set_ban(con, Viewer(uid_of(con, 40), "admin", True), uid_of(con, y), True, "spam and abuse")
        else:
            assert c.post(f"/api/penpal/{end}", headers=_h(y)).status_code == 200
    clock(monkeypatch, penpal.REVEAL_AT)
    for (x, y), end in zip(pairs, ("ban", "report", "leave")):
        p = _state(c, x)["pair"]
        assert p["ended"] and "reveal" not in p, end


def test_an_end_after_the_deadline_keeps_the_result(env, monkeypatch):
    """Both said yes: once X has seen Y at the deadline, X leaving can't take X's handle from Y."""
    c, cfg = env
    c, con, x, y = _pair(c, cfg, monkeypatch)
    _vote(c, x, True), _vote(c, y, True)
    assert _after(monkeypatch, c, x)["other"] == f"user{y}"
    clock(monkeypatch, penpal.REVEAL_AT + 60)
    assert c.post("/api/penpal/leave", headers=_h(x)).status_code == 200
    p = _state(c, y)["pair"]
    assert p["ended"] == "left" and p["reveal"]["other"] == f"user{x}"


def test_an_ended_pair_may_not_vote(env, monkeypatch):
    c, cfg = env
    c, con, x, y = _pair(c, cfg, monkeypatch)
    c.post("/api/penpal/leave", headers=_h(y))
    assert _vote(c, x, True).status_code == 409
    assert _vote(c, y, True).status_code == 404  # moved on: no pair
    assert c.post("/api/penpal/reveal", headers=tma(x), json={"yes": "yes"}).status_code == 400


def test_forget_wipes_votes(env, monkeypatch):
    c, cfg = env
    c, con, x, y = _pair(c, cfg, monkeypatch)
    _vote(c, x, True), _vote(c, y, True)
    pid = con.execute("SELECT id FROM penpal_pairs WHERE ended_at IS NULL LIMIT 1").fetchone()[0]
    con.execute("UPDATE penpal_pairs SET reported_by = 'a', reported_at = ?, ended_at = ? WHERE id = ?", (OPEN, OPEN, pid))
    clock(monkeypatch, penpal.SEASON_END + 60)
    penpal.forget(con)
    assert con.execute("SELECT COUNT(*) FROM penpal_pairs WHERE a_reveal IS NOT NULL OR b_reveal IS NOT NULL").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM penpal_pairs").fetchone()[0] >= 1  # the open report stays, its answers gone


def test_the_notice_is_off_then_once(env, monkeypatch):
    c, cfg = env
    c, con, x, y = _pair(c, cfg, monkeypatch)  # with the crowd's other pair: four people
    monkeypatch.setattr(penpal, "REVEAL_NOTICE", False)
    assert penpal.reveal_round(con) == 0
    monkeypatch.setattr(penpal, "REVEAL_NOTICE", True)
    assert penpal.reveal_round(con) == 4 and penpal.reveal_round(con) == 0
    me = uid_of(con, x)
    pid = con.execute("SELECT id FROM penpal_pairs WHERE ? IN (a, b)", (me,)).fetchone()[0]
    assert con.execute("SELECT ref FROM bot_outbox WHERE kind = 'penpal_reveal' AND user_id = ?", (me,)).fetchone()[0] == f"prv:{pid}"
    assert penpal.pushable(con, me, "penpal_reveal", pid)
    clock(monkeypatch, penpal.REVEAL_AT)
    assert not penpal.pushable(con, me, "penpal_reveal", pid)  # the question closed: the notice is dropped
