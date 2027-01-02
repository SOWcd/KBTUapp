"""No notice about an event that is over, however late it goes (held for the morning, behind a queue, its end moved
earlier), and no "a seat opened up" to someone who left before it went."""
import time

from kbtu import db, logic, outbox
from helpers import env, ev_row, it_club, login, set_clock, tma  # noqa: F401  (env: the fixture)


def _queued(con, kind):
    return logic.rows(con, "SELECT b.*, u.tg_id, u.lang, u.can_dm FROM bot_outbox b JOIN users u ON u.id = b.user_id WHERE b.kind = ?", kind)[0]


def _setup(env):
    c, cfg = env
    con = db.connect(cfg.db_path)
    pres, ali, bob = login(c, 20, "pres"), login(c, 10, "ali"), login(c, 11, "bob")
    it_club(con, pres["id"])
    start = int(time.time()) + 3600
    ev_row(con, seats=1, start=start, ends=start + 3600, by=pres["id"])
    con.execute("INSERT INTO subscriptions (user_id, org_id, created_at) VALUES (?, 1, 0)", (bob["id"],))
    logic.notify(con, bob["id"], "new_event", "event:1")
    assert c.post("/api/events/1/registration", headers=tma(10), json={}).json()["my"]["status"] == "going"
    assert c.post("/api/events/1/registration", headers=tma(11), json={}).json()["my"]["status"] == "waitlist"
    assert c.delete("/api/events/1/registration", headers=tma(10)).status_code == 200  # bob gets the seat
    return c, con, start


def test_a_freed_seat_goes_quiet_once_they_left(env):
    c, con, _ = _setup(env)
    m = _queued(con, "seat_free")
    assert outbox._render(con, m) is not None
    assert c.delete("/api/events/1/registration", headers=tma(11)).status_code == 200
    assert outbox._render(con, m) is None


def test_nothing_about_an_event_already_over(env, monkeypatch):
    _, con, start = _setup(env)
    held = [_queued(con, "seat_free"), _queued(con, "new_event")]
    assert all(outbox._render(con, m) is not None for m in held)
    set_clock(monkeypatch, lambda: start + 3601)  # the morning after a night event
    assert all(outbox._render(con, m) is None for m in held)


def test_nothing_once_its_end_moved_earlier(env):
    _, con, _ = _setup(env)
    held = [_queued(con, "seat_free"), _queued(con, "new_event")]
    con.execute("UPDATE events SET starts_at = ?, ends_at = ? WHERE id = 1", (int(time.time()) - 7200, int(time.time()) - 60))
    assert all(outbox._render(con, m) is None for m in held)
