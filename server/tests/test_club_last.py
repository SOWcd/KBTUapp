"""Club event history and event ratings."""
from __future__ import annotations

import pytest

from kbtu import logic
from helpers import env, ev_row, login, new_club, tma  # noqa: F401  (env is a fixture)


PRES, FAN = 20, 30


def test_past_events_are_only_in_club_history(env, con):
    c, _ = env
    pres = login(c, PRES, "pres")
    login(c, FAN, "fan")
    org = new_club(con, "Crystal", True, pres["id"])
    now = logic.core.now()
    ev_row(con, 1, org, start=now - 26 * 86400, title="November Workshop")
    ev_row(con, 2, org, start=now - 40 * 86400, title="Old")
    ev_row(con, 3, org, start=now - 2 * 86400, title="Team only", visibility="members")

    fan = tma(FAN)
    card = next(o for o in c.get("/api/orgs", headers=fan).json() if o["id"] == org)
    page = c.get(f"/api/orgs/{org}", headers=fan).json()
    for summary in (card, page):
        assert summary["upcoming"] == 0 and "last" not in summary
    assert c.get(f"/api/events?org={org}", headers=fan).json() == []
    assert [e["title"] for e in c.get(f"/api/events/past?org={org}", headers=fan).json()] == ["November Workshop", "Old"]
    assert c.get(f"/api/events/past?org={org}", headers=tma(PRES)).json()[0]["title"] == "Team only"


@pytest.mark.parametrize("kind", ["club", "school"])
def test_org_event_rating(env, con, kind):
    c, cfg = env
    voters = [login(c, uid, name)["id"] for uid, name in [(20, "pres"), (30, "fan"), (40, "mate"), (50, "guest")]]
    org = logic.create_org(con, None, "Crystal", "CR", "crown_3d", True, kind=kind)
    logic.set_role(con, None, voters[0], org, "president", "test")
    now = logic.core.now()

    def event(scores, *, days=10, visibility="public", school=None, status="published", hidden=None):
        start = now - days * 86400
        eid = con.execute("""INSERT INTO events (org_id, status, title, place, starts_at, emoji, visibility, school, hidden_at,
            created_by, created_at, updated_at) VALUES (?, ?, 'Rating', 'Atrium', ?, 'crown_3d', ?, ?, ?, ?, 0, 0)""",
                          (org, status, start, visibility, school, hidden, voters[0])).lastrowid
        public_after = start + logic.core.NO_END + logic.organizing.RATE_FOR if visibility == "public" and school is None else None
        con.executemany("""INSERT INTO event_ratings (event_id, user_id, score, comment, created_at, public_after)
            VALUES (?, ?, ?, 'Private', 0, ?)""", [(eid, uid, score, public_after) for uid, score in zip(voters, scores)])
        return eid

    event([1, 1])
    event([1, 1, 1], days=1)  # still open, even with three votes
    restricted = event([1, 1, 1], visibility="members")
    con.execute("UPDATE events SET visibility = 'public' WHERE id = ?", (restricted,))
    event([1, 1, 1], school="site")
    event([1, 1, 1], status="cancelled")
    event([1, 1, 1], hidden=now)
    page = f"/api/orgs/{org}"
    assert c.get(page, headers=tma(FAN)).json()["eventRating"] is None
    event([3, 4, 5])
    event([5, 5, 5, 5])
    for headers in (tma(PRES), tma(FAN), tma(60)):
        result = c.get(page, headers=headers).json()
        assert result["eventRating"] == 4.6  # weight each vote equally across qualifying events
        assert "Private" not in str(result)
    assert next(o for o in c.get("/api/orgs", headers=tma(FAN)).json() if o["id"] == org)["eventRating"] == 4.6
