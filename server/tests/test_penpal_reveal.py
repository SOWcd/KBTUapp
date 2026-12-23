"""The pen pal's reveal (logic/penpal.py vote, _reveal): off until REVEAL; from VOTE_FROM each side of a live pair answers
and may change it until REVEAL_AT; from then both see the other's @username only if both said yes and nobody left,
reported or was banned; no answer means never; answers after the deadline are refused; the season's sweep wipes them."""
from __future__ import annotations

from kbtu.logic import penpal
from helpers import env, tma, uid_of  # noqa: F401  (env is a fixture)
from test_penpal import _crowd, _mate, _on, _state, clock

OPEN = penpal.VOTE_FROM + 60


def _pairs(c, cfg, monkeypatch, n=1):
    """n live pairs with usernames, the reveal on, the question open. Returns (client, con, [(x, y), ...])."""
    c, con = _on(c, cfg, monkeypatch)
    people = range(10, 10 + max(4, 2 * n))
    assert _crowd(c, con, people) == len(people) // 2
    monkeypatch.setattr(penpal, "REVEAL", True)
    for tg in people:
        con.execute("UPDATE users SET tg_username = ? WHERE tg_id = ?", (f"user{tg}", tg))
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
    return c.post("/api/penpal/reveal", headers=tma(tg), json={"yes": yes})


def _after(monkeypatch, c, tg):
    clock(monkeypatch, penpal.REVEAL_AT)
    return _state(c, tg)["pair"]["reveal"]


def test_off_by_default_and_before_the_day(env, monkeypatch):
    c, cfg = env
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
    con.execute("UPDATE users SET tg_username = NULL WHERE tg_id = ?", (y,))
    assert _state(c, y)["pair"]["reveal"]["handle"] is False
    _vote(c, x, True), _vote(c, y, True)
    assert _after(monkeypatch, c, x)["other"] == ""
    assert _state(c, y)["pair"]["reveal"]["other"] == f"user{x}"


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
    for (x, y), end in zip(pairs, ("ban", "report", "leave")):
        _vote(c, x, True), _vote(c, y, True)
        if end == "ban":
            con.execute("INSERT INTO penpal_bans (user_id, at) VALUES (?, ?)", (uid_of(con, y), OPEN))
        else:
            assert c.post(f"/api/penpal/{end}", headers=tma(y)).status_code == 200
    clock(monkeypatch, penpal.REVEAL_AT)
    for (x, y), end in zip(pairs, ("ban", "report", "leave")):
        for tg in (x, y):
            p = _state(c, tg).get("pair")
            assert not p or "other" not in p.get("reveal", {}), (end, tg)


def test_an_ended_pair_may_not_vote(env, monkeypatch):
    c, cfg = env
    c, con, x, y = _pair(c, cfg, monkeypatch)
    c.post("/api/penpal/leave", headers=tma(y))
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
    c, con, x, y = _pair(c, cfg, monkeypatch)
    assert penpal.reveal_round(con) == 0  # REVEAL_NOTICE off
    monkeypatch.setattr(penpal, "REVEAL_NOTICE", True)
    assert penpal.reveal_round(con) == 4 and penpal.reveal_round(con) == 0
    me = uid_of(con, x)
    pid = con.execute("SELECT id FROM penpal_pairs WHERE ? IN (a, b)", (me,)).fetchone()[0]
    assert con.execute("SELECT ref FROM bot_outbox WHERE kind = 'penpal_reveal' AND user_id = ?", (me,)).fetchone()[0] == f"prv:{pid}"
    assert penpal.pushable(con, me, "penpal_reveal", pid)
    clock(monkeypatch, penpal.REVEAL_AT)
    assert not penpal.pushable(con, me, "penpal_reveal", pid)  # the question closed: the notice is dropped
