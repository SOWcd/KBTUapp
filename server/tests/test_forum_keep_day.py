"""Another day on top, asked for in the delete confirmation: the author alone, once, while nobody answered."""
import pytest

from kbtu import live, logic
from kbtu.logic import stats
from test_core import env, tma  # noqa: F401
from test_forum_first_answer import ids, page, post, world  # noqa: F401


def keep(c, pid=10, who=1):
    return c.post(f"/api/forum-posts/{pid}/keep", headers=tma(who))


def test_only_the_author_once_until_an_answer(world):
    c, con, users, clock = world
    now = clock[0]
    post(con, users[0], 10, now - 2 * 86400, anon=1)
    post(con, users[1], 20, now, comments=1)
    before = page(c, 2)["posts"][-1]
    assert ids(page(c)) == [20, 10] and page(c)["posts"][-1]["canKeep"] is True
    assert "canKeep" not in before and keep(c, who=2).status_code == 404
    con.execute("UPDATE users SET role = 'admin', is_founder = 1 WHERE id = ?", (users[1],))
    assert keep(c, who=2).status_code == 404          # staff neither
    seq = live.head(con)
    assert keep(c).json() == {"until": now + 86400}
    assert live.head(con) == seq                      # nothing tells of the author's tap
    assert ids(page(c, 2)) == [10, 20] and page(c, 2)["posts"][0] == before  # the order alone, no mark
    assert "canKeep" not in page(c)["posts"][0] and keep(c).status_code == 404
    con.execute("INSERT INTO meta (key, value) VALUES ('fchcopy:10', '110')")
    logic.fchannel.commented(con, 110, 210, 3)
    assert ids(page(c, 2)) == [20, 10]
    assert c.delete("/api/forum-posts/10", headers=tma(1)).status_code == 204
    assert con.execute("SELECT keep_until FROM fchan_posts WHERE id = 10").fetchone()[0] is None


def test_the_day_follows_the_first_and_ends(world):
    c, con, users, clock = world
    post(con, users[0], 10, clock[0] - 60)
    post(con, users[1], 20, clock[0], comments=1)
    until = keep(c).json()["until"]
    assert until == clock[0] - 60 + 2 * 86400
    clock[0] = until - 1
    assert ids(page(c, 2)) == [10, 20]
    clock[0] = until
    assert ids(page(c, 2)) == [20, 10] and keep(c).status_code == 404


@pytest.mark.parametrize("changes", [{"comments": 1}, {"status": "hidden"}, {"status": "held"}, {"tg_msg": None},
                                     {"help_until": 2_000_000_500}, {"topic": "team"}, {"topic": "mc"}])
def test_not_offered(world, changes):
    c, con, users, clock = world
    post(con, users[0], 10, clock[0] - 100, **changes)
    assert keep(c).status_code == 404
    assert not any("canKeep" in p for p in page(c)["posts"])


def test_an_answer_only_the_author_sees_moves_nothing(world):
    c, con, users, clock = world
    post(con, users[0], 10, clock[0] - 60, anon=1)
    post(con, users[1], 20, clock[0], comments=1)
    con.execute("INSERT INTO fchan_private (post_id, user_id, body, anon, created_at, consent) VALUES (10, ?, 'For you', 0, ?, 'test')",
                (users[1], clock[0]))
    assert keep(c).status_code == 404 and "canKeep" not in page(c)["posts"][0]
    assert ids(page(c, 2)) == [10, 20]


def test_reasons_are_totals_of_four_weeks_shown_from_ten(world):
    c, con, users, clock = world
    today = logic.core.day_of(clock[0])
    send = lambda who, n: stats.add(con, users[who], {"forum.drop.recognised": n})  # noqa: E731
    send(0, 4)
    assert [tuple(r) for r in con.execute("SELECT day, key, n FROM usage_days")] == [(today - today % 28, "forum.drop.recognised", 4)]
    assert "why posts were deleted" not in stats.week(con, today + 1)  # a few would point at a post
    send(1, 6)
    assert "recognised 10" in stats.week(con, today + 1)
