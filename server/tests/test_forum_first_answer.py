"""A public unanswered post gets one day in sight, without changing masks, frozen pages or seen watermarks."""
import pytest

from kbtu import db, live, logic
from test_core import env, login, set_clock, tma  # noqa: F401
from test_fchannel import setup


@pytest.fixture
def world(env, monkeypatch):
    c, cfg, _, _ = setup(env, monkeypatch)
    users = [login(c, i, name)["id"] for i, name in [(1, "ann"), (2, "bob"), (3, "cat")]]
    clock = [2_000_000_000]
    set_clock(monkeypatch, lambda: clock[0])
    con = db.connect(cfg.db_path)
    yield c, con, users, clock
    con.close()


def post(con, uid, pid, at, **changes):
    fields = dict(id=pid, user_id=uid, body="A synthetic statement without a question mark", status="live",
                  tg_msg=pid, created_at=at - 100000, posted_at=at) | changes
    con.execute(f"INSERT INTO fchan_posts ({', '.join(fields)}) VALUES ({', '.join('?' for _ in fields)})", tuple(fields.values()))


def page(c, who=1, **params):
    res = c.get("/api/forum-posts/feed/page", headers=tma(who), params=params)
    assert res.status_code == 200, res.text
    return res.json()


def ids(got):
    return [p["id"] for p in got["posts"]]


def test_lift_is_public_newest_first_and_ends_at_first_comment(world):
    c, con, users, clock = world
    now = clock[0]
    post(con, users[0], 10, now - 1000)
    post(con, users[1], 20, now - 500, anon=1)
    post(con, users[1], 30, now - 100, comments=2)
    for who in (1, 2, 3):
        for order in ("new", "for_you", "advice"):
            got = page(c, who, order=order)
            assert ids(got) == [20, 10, 30]
            assert got["posts"][0]["person"] is None
            assert got["posts"][0]["at"] == now - 500  # publication, never the author's writing time
    con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, ?)", (users[2], users[1], now))
    got = page(c, 3)
    assert ids(got) == [20, 10]  # signed 30 is blocked, the mask and its lift remain
    assert got["posts"][0]["person"] is None
    # A real Telegram comment updates the public count. Even the signed author's own first comment ends the lift.
    con.execute("INSERT INTO meta (key, value) VALUES ('fchcopy:10', '110'), ('fchcopy:20', '120')")
    logic.fchannel.commented(con, 110, 210, 1)
    assert ids(page(c)) == [20, 30, 10]
    logic.fchannel.commented(con, 120, 220, 3)
    assert ids(page(c)) == [30, 20, 10]


def test_the_teams_signed_words_are_not_an_answer_yet(world):
    c, con, users, clock = world
    now = clock[0]
    con.execute("UPDATE users SET is_founder = 1, role = 'admin' WHERE id = ?", (users[1],))

    def said(rid, pid, uid, **signed):  # a comment from the app that is out in the channel
        con.execute("INSERT INTO fchan_replies (id, post_id, body, status, tg_msg, created_at) VALUES (?, ?, 'words', 'live', ?, ?)", (rid, pid, 900 + rid, now))
        fields = dict(reply_id=rid, user_id=uid) | signed
        con.execute(f"INSERT INTO fchan_signed ({', '.join(fields)}) VALUES ({', '.join('?' for _ in fields)})", tuple(fields.values()))
        con.execute("UPDATE fchan_posts SET comments = comments + 1 WHERE id = ?", (pid,))

    for pid in (10, 20, 30):
        post(con, users[0], pid, now - 100, anon=1)
    post(con, users[2], 40, now, comments=1)
    con.execute("INSERT INTO meta (key, value) VALUES ('fchcopy:10', '110'), ('fchcopy:20', '120'), ('fchcopy:30', '130')")
    said(1, 10, users[1])
    said(2, 20, users[1], anon=1, nick_a=1, nick_n=1)  # the founder's mask counts as anyone's: the order must not tell on it
    assert ids(page(c, 3)) == [30, 10, 40, 20]
    logic.fchannel.commented(con, 130, 230, 2)  # the founder in Telegram
    assert ids(page(c, 3)) == [30, 10, 40, 20]
    logic.fchannel.commented(con, 110, 210, 3)  # a student after the founder
    said(3, 30, users[2])
    assert ids(page(c, 3)) == [40, 30, 20, 10]
    # republished: a new copy, the count from 0; the founder's words under the old copy do not hide a student's answer
    con.execute("UPDATE meta SET value = '1000' WHERE key = 'fchcopy:10'")
    con.execute("UPDATE fchan_posts SET comments = 0 WHERE id = 10")
    assert ids(page(c, 3)) == [10, 40, 30, 20]
    logic.fchannel.commented(con, 1000, 1001, 3)
    assert ids(page(c, 3)) == [40, 30, 20, 10]


def test_lift_ends_at_exactly_24_hours_from_publication(world):
    c, con, users, clock = world
    now = clock[0]
    post(con, users[0], 10, now - 86400 + 1, anon=1)
    post(con, users[0], 20, now, comments=1)
    assert ids(page(c)) == [10, 20]
    clock[0] += 1
    assert ids(page(c)) == [20, 10]


@pytest.mark.parametrize("changes", [
    {"topic": "team"}, {"comments": 1}, {"posted_at": None}, {"posted_at": 2_000_000_001},
])
def test_non_candidates_stay_in_channel_order(world, changes):
    c, con, users, clock = world
    post(con, users[0], 10, clock[0] - 100, **changes)
    post(con, users[0], 20, clock[0], comments=1)
    assert ids(page(c)) == [20, 10]


def test_polls_use_the_public_tally_not_the_voters_and_help_expires(world):
    c, con, users, clock = world
    now = clock[0]
    for pid in (10, 20, 30):
        post(con, users[0], pid, now - 100)
        con.execute("INSERT INTO fchan_polls VALUES (?, '[\"Yes\",\"No\"]', 1, ?)", (pid, now + 86400))
    con.execute("INSERT INTO fchan_tally VALUES (10, 0, 0), (20, 0, 1), (30, 1, 1)")
    con.execute("INSERT INTO fchan_voted VALUES (30, ?)", (users[1],))
    # 20 has no voter row (e.g. account deleted), but still has a vote. Both voted polls stay below.
    post(con, users[0], 40, now - 10, help_until=now)
    post(con, users[0], 50, now - 10, help_until=now + 1)
    post(con, users[0], 60, now, comments=1)
    assert ids(page(c)) == [50, 10, 60, 30, 20]
    clock[0] += 1
    assert ids(page(c)) == [10, 60, 30, 20]
    con.execute("UPDATE fchan_tally SET n = 1 WHERE post_id = 10")
    assert ids(page(c)) == [60, 30, 20, 10]


def test_private_slots_and_minecraft_keep_their_old_places(world):
    c, con, users, clock = world
    now = clock[0]
    post(con, users[0], 10, now - 100)
    post(con, users[0], 20, now - 50, status="hidden")
    post(con, users[0], 30, now, comments=1)
    post(con, users[0], 40, now, status="held", tg_msg=None)
    post(con, users[0], 50, now, tg_msg=0)
    # Private 20 remains between the two public slots, unpublished 40/50 remain at the top.
    assert ids(page(c)) == [50, 40, 10, 20, 30]
    assert ids(page(c, 2)) == [10, 30]
    post(con, users[0], 60, now - 100, topic="mc")
    post(con, users[0], 70, now, topic="mc", comments=1)
    assert ids(page(c, tag="mc")) == [70, 60]
    assert ids(page(c, 2)) == [10, 30]
    con.execute("UPDATE fchan_posts SET tag = 'study' WHERE id IN (10, 30)")
    assert ids(page(c, 2, tag="study")) == [10, 30]


def test_snapshot_has_no_repeat_or_gap_when_lifts_end_or_begin(world, monkeypatch):
    c, con, users, clock = world
    monkeypatch.setattr(logic.fchannel, "FEED_MAX", 2)
    for pid in range(1, 9):
        post(con, users[0], pid, clock[0] - 100, comments=0 if pid in (2, 5, 7) else 1)
    first = page(c, 2)
    assert ids(first) == [7, 5]
    # 5/2 lose their lift by a comment/the clock; 3 becomes unanswered. Frozen positions must not change.
    con.execute("UPDATE fchan_posts SET comments = 1 WHERE id = 5")
    con.execute("UPDATE fchan_posts SET posted_at = ? WHERE id = 2", (clock[0] - 86400,))
    con.execute("UPDATE fchan_posts SET comments = 0 WHERE id = 3")
    assert ids(page(c, 2)) == [7, 3]
    got, cursor = ids(first), first["cursor"]
    while cursor:
        next_page = page(c, 2, cursor=cursor)
        got.extend(ids(next_page))
        cursor = next_page["cursor"]
    assert got == [7, 5, 2, 8, 6, 4, 3, 1]
    assert len(got) == len(set(got)) == 8


def test_lift_does_not_hide_new_publications_or_advance_seen(world):
    c, con, users, clock = world
    post(con, users[0], 10, clock[0] - 100, anon=1)
    post(con, users[0], 20, clock[0], comments=1)
    assert ids(page(c, 2)) == [10, 20]
    path = "/api/forum-posts/visit"
    assert c.get(path, headers=tma(2)).json() == {"seen": 0, "latest": 20}
    assert c.put(path, headers=tma(2), json={"msg": 10}).status_code == 204
    assert c.get(path, headers=tma(2)).json() == {"seen": 10, "latest": 20}
    # The live poll reports the maximum publication, independent of the ranked head.
    assert c.get("/api/live", headers=tma(2)).json()["latest"] == 20
    seq = live.head(con)
    post(con, users[0], 30, clock[0], comments=1)
    assert c.get(f"/api/live?since={seq}", headers=tma(2)).json()["latest"] == 30
    assert ids(page(c, 2)) == [10, 30, 20]
    assert c.put(path, headers=tma(2), json={"msg": 30}).status_code == 204
    assert c.put(path, headers=tma(2), json={"msg": 10}).status_code == 204
    assert c.get(path, headers=tma(2)).json() == {"seen": 30, "latest": 30}
    assert c.get(path, headers=tma(1)).json()["seen"] == 0
