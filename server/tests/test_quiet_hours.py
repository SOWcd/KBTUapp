"""Automatic, non-urgent notices (outbox.QUIET) wait out 23:00-09:00 Almaty and the hour after an owner's broadcast;
reminders, door alerts and the like go on time."""
from kbtu import db, logic, outbox
from test_core import env  # noqa: F401  (env: the fixture)

DAY = logic.core.day_start(2_000_000_000)  # an Almaty midnight
H = 3600
REAL = outbox.QUIET


def test_night():
    night = logic.core.night
    assert night(DAY + 9 * H) == 0 and night(DAY + 22 * H + 3599) == 0
    assert night(DAY + 23 * H) == DAY + 33 * H and night(DAY + 9 * H - 1) == DAY + 9 * H and night(DAY) == DAY + 9 * H


def _world(env, monkeypatch):
    _, cfg = env
    monkeypatch.setattr(outbox, "QUIET", REAL)
    con = db.connect(cfg.db_path)
    con.execute("INSERT INTO users (tg_id, lang, can_dm, role, created_at, seen_at) VALUES (7, 'en', 1, 'user', 0, 0)")
    uid = con.execute("SELECT id FROM users WHERE tg_id = 7").fetchone()[0]

    def take(kind, t):
        """Queue `kind` due now, hand it to the postman at `t`: its send_after after (held, or taken: t + LEASE)."""
        monkeypatch.setattr(outbox, "now", lambda: t)
        con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after) VALUES (?, ?, ?, ?)", (uid, kind, f"q:{t}", t))
        m = next(m for m in outbox._due(con) if m["kind"] == kind)
        outbox._take(con, m, forum_channel=True)
        return con.execute("SELECT send_after FROM bot_outbox WHERE id = ?", (m["id"],)).fetchone()[0]
    return con, uid, take


def test_quiet_kinds_wait_for_morning(env, monkeypatch):
    con, _, take = _world(env, monkeypatch)
    late = DAY + 23 * H + 1800
    assert take("fch_hot", late) == DAY + 33 * H            # 23:30: at 09:00
    assert take("new_event", DAY + 3 * H) == DAY + 9 * H     # 03:00: the same morning
    for kind in ("rate", "broadcast", "photo_report", "probation_passed",  # "how was it?", a club's post to all clubs
                 "santa_drawn", "round_iv_nudge", "saved_tomorrow"):  # a midnight Santa draw, a late nudge, a sweep after downtime
        assert take(kind, late) == DAY + 33 * H
    for kind in ("remind_2h", "door_open", "app_broadcast"):  # time-critical, or the owner's own: on time
        assert take(kind, late) == late + outbox.LEASE
    assert take("friend_new", DAY + 12 * H) == DAY + 12 * H + outbox.LEASE   # daytime: on time
    con.close()


def test_an_hour_after_a_broadcast(env, monkeypatch):
    con, uid, take = _world(env, monkeypatch)
    noon = DAY + 12 * H
    con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after, sent_at) VALUES (?, 'app_broadcast', 'b1', ?, ?)",
                (uid, noon, noon))
    assert take("fch_hot", noon + 600) == noon + H          # 10 minutes after the broadcast reached them
    assert take("remind_2h", noon + 600) == noon + 600 + outbox.LEASE
    assert take("fch_hot", noon + H + 1) == noon + H + 1 + outbox.LEASE   # the hour is over
    con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after) VALUES (?, 'app_broadcast', 'b2', ?)", (uid, noon + 2 * H + 9999))
    assert take("achievement", noon + 2 * H) == noon + 3 * H  # a broadcast still queued for them counts as going now
    con.close()
