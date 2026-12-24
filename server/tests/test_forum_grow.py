"""FORUM_GROW (logic/fchannel_hot.py): readers picked without looking at who took part, a weekly cadence, two
win-back tries an absence, the several-posts digest and the fixed 10% holdout. Off, test_forum_hot.py holds."""
from __future__ import annotations

import json

from kbtu import logic, outbox, texts
from test_core import env  # noqa: F401  (env: the fixture)
from test_forum_hot import comment, world

H = logic.fchannel_hot
DAY = 86400


def grown(env, monkeypatch, n=11):
    monkeypatch.setattr(H, "GROW", True)
    monkeypatch.setattr(H.secrets, "randbelow", lambda k: 1)  # nobody in the holdout unless a test puts them there
    con, ids, t = world(env, monkeypatch, n)
    return con, ids[:4], ids[4:], t  # talkers[0] writes the posts, the other three comment


def heat(con, pid, by, t):
    """A fresh post pid by by[0], hot now: the other three comment on it within the hour; everyone seen now."""
    con.execute("INSERT OR IGNORE INTO fchan_posts (id, user_id, body, status, tg_msg, created_at, posted_at) VALUES (?, ?, 'Hot words', 'live', ?, ?, ?)",
                (pid, by[0], 40 + pid, t[0], t[0]))
    for u in by[1:]:
        comment(con, pid, u, t[0])


def tick(con, t, step=300):
    t[0] += step
    H.hot_round(con)


def rows_of(con, uid):
    return [dict(r) for r in con.execute("SELECT * FROM bot_outbox WHERE kind = 'fch_hot' AND user_id = ? ORDER BY id", (uid,))]


def render(con, row):
    return outbox._render(con, {**row, "lang": "ru", "tg_id": 6})


def test_participants_get_it_too_and_the_holdout_none(env, monkeypatch):
    con, talkers, readers, t = grown(env, monkeypatch)
    H.enroll(con)
    held = readers[-1]
    con.execute("UPDATE forum_notice_state SET control = 1 WHERE user_id = ?", (held,))
    heat(con, 1, talkers, t)
    con.execute("INSERT INTO fchan_hearts (post_id, user_id) VALUES (1, ?)", (readers[0],))
    con.execute("""INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after, sent_at)
        VALUES (?, 'fch_reactions', 'fr:1', '{"n": 5}', ?, ?)""", (talkers[0], t[0], t[0]))  # the author heard its reactions
    tick(con, t)
    got = sorted(r[0] for r in con.execute("SELECT user_id FROM bot_outbox WHERE kind = 'fch_hot'"))
    assert got == sorted(talkers + readers[:-1])   # the author (reactions notice or not), commenters, reactors; never the holdout
    row = rows_of(con, talkers[1])[0]
    assert json.loads(row["payload"])["cohort"] == "active"
    text, button, start = render(con, row)
    assert (text, button) == texts.bot_message("ru", "fch_hot") and start == "fh_1_a" and "Hot words" not in text
    assert H.held(con, held) and not H.held(con, readers[0])
    monkeypatch.setattr(H, "GROW", False)
    assert not H.held(con, held)                    # off: the holdout holds nothing


def test_weekly_cadence_and_digest(env, monkeypatch):
    con, talkers, readers, t = grown(env, monkeypatch)
    regular, plain = readers[0], readers[1]
    con.execute("INSERT INTO fchan_posts (id, user_id, body, status, tg_msg, created_at, posted_at) VALUES (9, ?, 'old', 'live', 49, ?, ?)",
                (talkers[0], t[0] - 5 * DAY, t[0] - 5 * DAY))
    comment(con, 9, regular, t[0] - 2 * DAY)        # commented in the last 30 days: a regular
    heat(con, 1, talkers, t)
    tick(con, t)
    assert len(rows_of(con, regular)) == len(rows_of(con, plain)) == 1
    t[0] += DAY
    con.execute("UPDATE users SET seen_at = ?", (t[0],))
    heat(con, 2, talkers, t)                        # post 1 is a day old now: past FRESH
    tick(con, t)
    assert len(rows_of(con, regular)) == 2 and len(rows_of(con, plain)) == 1   # 2 a week for a regular, 1 for the rest
    t[0] += DAY
    con.execute("UPDATE users SET seen_at = ?", (t[0],))
    heat(con, 3, talkers, t)
    tick(con, t)
    assert len(rows_of(con, regular)) == 2
    t[0] += 6 * DAY
    con.execute("UPDATE users SET seen_at = ?", (t[0],))
    heat(con, 4, talkers, t)
    heat(con, 5, talkers, t)
    tick(con, t)
    last = rows_of(con, plain)[-1]
    assert sorted(json.loads(last["payload"])["posts"]) == [4, 5]
    assert render(con, last) == (*texts.bot_message("ru", "fch_hot_digest"), "fh_0_a")
    t[0] += 13 * 3600
    assert render(con, last) is None                # stale by delivery: nothing


def test_winback_two_tries_an_absence(env, monkeypatch):
    con, talkers, readers, t = grown(env, monkeypatch)
    away = readers[0]
    con.execute("UPDATE users SET seen_at = ? WHERE id = ?", (t[0] - 8 * DAY, away))
    heat(con, 1, talkers, t)
    tick(con, t)
    first = rows_of(con, away)
    assert [json.loads(r["payload"])["step"] for r in first] == [1]
    assert render(con, first[0])[2] == "fh_1_w"
    for pid, days in ((2, 1), (3, 2)):              # day 9: that stage is spent; day 11: between the tries
        t[0] += days * DAY
        heat(con, pid, talkers, t)
        tick(con, t)
    assert len(rows_of(con, away)) == 1
    t[0] += 11 * DAY                                # day 22
    heat(con, 4, talkers, t)
    tick(con, t)
    assert [json.loads(r["payload"])["step"] for r in rows_of(con, away)] == [1, 2]
    t[0] += 3 * DAY                                 # day 25: nothing more until they come back
    heat(con, 5, talkers, t)
    tick(con, t)
    assert len(rows_of(con, away)) == 2
    con.execute("UPDATE users SET seen_at = ? WHERE id = ?", (t[0], away))   # back: the queued try is void
    assert render(con, rows_of(con, away)[-1]) is None
    con.execute("UPDATE users SET seen_at = ? WHERE id = ?", (t[0] - 7 * DAY - 600, away))  # away again: a new first try
    heat(con, 6, talkers, t)
    tick(con, t)
    assert json.loads(rows_of(con, away)[-1]["payload"])["step"] == 1
    assert "winback: queued" in H.report(con)       # admin stats-hot reads without error


def test_a_dropped_notice_spends_nothing_and_goes_when_the_post_is_hot_again(env, monkeypatch):
    con, talkers, readers, t = grown(env, monkeypatch)
    heat(con, 1, talkers, t)
    tick(con, t)
    row = rows_of(con, readers[0])[0]
    con.execute("UPDATE bot_outbox SET error = 'gone' WHERE id = ?", (row["id"],))  # cooled before its turn
    tick(con, t)
    again = rows_of(con, readers[0])
    assert [(r["id"], r["error"], r["send_after"]) for r in again] == [(row["id"], None, t[0])]


def test_what_grow_queued_goes_to_nobody_once_it_is_off(env, monkeypatch):
    con, talkers, readers, t = grown(env, monkeypatch)
    heat(con, 1, talkers, t)
    tick(con, t)
    row = rows_of(con, readers[0])[0]
    assert render(con, row)
    monkeypatch.setattr(H, "GROW", False)
    assert render(con, row) is None


def test_a_notice_pushed_to_the_app_is_counted(env, monkeypatch):
    con, talkers, readers, t = grown(env, monkeypatch)
    heat(con, 1, talkers, t)
    tick(con, t)
    outbox._pushed(con, con.execute("SELECT * FROM bot_outbox WHERE kind = 'fch_hot' AND user_id = ?", (readers[0],)).fetchone())
    assert con.execute("SELECT SUM(n) FROM usage_days WHERE key = 'hot.active.sent'").fetchone()[0] == 1


def test_a_round_with_everyone_enrolled_takes_no_lock(env, monkeypatch):
    con, talkers, readers, t = grown(env, monkeypatch)
    tick(con, t)
    calls = []
    monkeypatch.setattr(H, "enroll", lambda c: calls.append(1))
    tick(con, t)
    assert not calls
