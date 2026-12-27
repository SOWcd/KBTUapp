"""Server audit fixes (Dec 22): a transaction's real error, the pool's size after a burst, a free seat past capped paid
holds, and the Instagram reader's private-account guards."""
from __future__ import annotations

import contextlib
import json
import sqlite3

import pytest

from kbtu import db, instagram_session as igs, tiktok
from kbtu.logic import core, seats
from helpers import env, ev_row, it_club, tma, uid_of  # noqa: F401  (env is a fixture)


def test_a_transaction_sqlite_rolled_back_itself_raises_its_own_error(tmp_path):
    con = db.connect(str(tmp_path / "x.db"))
    with pytest.raises(ValueError):  # not "cannot rollback - no transaction is active"
        with db.tx(con):
            con.execute("ROLLBACK")  # as SQLite does on its own after a disk-full or an interrupt
            raise ValueError
    assert not con.in_transaction


def test_the_pool_keeps_at_most_keep_connections_after_a_burst(tmp_path):
    pool = db.Pool(str(tmp_path / "x.db"), keep=2)
    with contextlib.ExitStack() as burst:
        held = [burst.enter_context(pool.conn()) for _ in range(5)]
    assert pool.idle.qsize() == 2
    with pytest.raises(sqlite3.ProgrammingError):  # the extra ones are closed, not kept
        held[0].execute("SELECT 1")  # given back last (LIFO): past keep


def test_a_free_seat_skips_capped_paid_holds_to_a_free_waitlister(env, con, monkeypatch):
    c, _ = env
    for tg in (1, 2, 3):
        c.get("/api/me", headers=tma(tg))
    pres, payer, free = (uid_of(con, tg) for tg in (1, 2, 3))
    it_club(con, pres)
    ev_row(con, price=2000, seats=1, free_first=1, pay_to_name="Club", pay_phone="+77000000000")
    con.executemany("""INSERT INTO registrations (event_id, user_id, status, ticket_code, waitlisted_at, created_at, updated_at)
        VALUES (1, ?, 'waitlist', ?, ?, 0, 0)""", ((payer, "W1", 1), (free, "W2", 2)))
    monkeypatch.setattr(seats, "_unchecked", lambda con, eid: 10 ** 6)  # unreviewed receipts past the cap: no paid hold
    monkeypatch.setattr(seats, "first_year_free", lambda con, uid: uid == free)  # a first-year's free seat
    seats.promote(con, core.one(con, "SELECT * FROM events WHERE id = 1"))
    got = dict(con.execute("SELECT user_id, status FROM registrations WHERE event_id = 1").fetchall())
    assert got == {payer: "waitlist", free: "going"}
    seats.promote(con, core.one(con, "SELECT * FROM events WHERE id = 1"))  # no seat left: nobody else moves
    assert dict(con.execute("SELECT user_id, status FROM registrations WHERE event_id = 1").fetchall()) == got


def _post(pk="17", user="42", **more) -> dict:
    return {"pk": pk, "code": "AbCdE1", "taken_at": 1000, "user": {"pk": user}, "caption": {"text": "hi"}, **more}


def test_instagram_posts_keep_only_the_public_accounts_own():
    items = [_post("1"), _post("2", is_close_friends=True), _post("3", user="99"),
             {**_post("4"), "user": {"pk": "42", "is_private": True}}, "junk", {"pk": "5"}]
    assert [p["id"] for p in igs.parse_media(items, "42")] == ["1"]


@pytest.mark.parametrize("private", [True, False])
def test_instagram_profile_of_a_private_account_reads_no_feed(monkeypatch, private):
    asked = []
    user = {"username": "club", "pk": "42", "is_private": private}

    def page(dl, path, headers):
        asked.append(path)
        if path == "club/":
            return f'<script>{{"xig_user_by_username": {json.dumps(user)}}}</script>'
        return json.dumps({"status": "ok", "items": [_post("1")]})

    monkeypatch.setattr(tiktok, "_cookies", lambda: ["cookie"])
    monkeypatch.setattr(tiktok, "_signed_in", lambda cookies: contextlib.nullcontext(object()))
    monkeypatch.setattr(igs, "_page", page)
    got = igs._profile("club")
    if private:  # never even asked for the timeline
        assert got == (None, []) and asked == ["club/"]
    else:
        assert got[0] == "42" and [p["id"] for p in got[1]] == ["1"] and len(asked) == 2
