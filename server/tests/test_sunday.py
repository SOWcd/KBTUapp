"""The "Sunday at KBTU" award: a Sunday in Almaty, inside the main building, a good fix, its own consent; no coordinates kept."""
from __future__ import annotations

import pytest

from kbtu.logic import sunday
from helpers import env, login, set_clock, tma  # noqa: F401  (env: the fixture)

SUN = 1765054800 + 364 * 86400  # 2026-12-06 02:00 in Almaty: still Saturday in UTC
IN = {"lat": 43.25535, "lon": 76.94315, "acc": 20, "consent": sunday.CONSENT}


def test_the_walls():
    assert sunday.inside(43.25535, 76.94315) and sunday.inside(43.25610, 76.94250)      # the front, a wing
    assert sunday.inside(43.25560, 76.94285)                                             # a courtyard
    assert not sunday.inside(43.25500, 76.94315) and not sunday.inside(43.25600, 76.94280)  # the street, between the wings
    assert not sunday.inside(0, 0)


def test_near_the_walls():
    street = (43.25500, 76.94315)                                                        # some 22 m from the front wall
    assert not sunday.near(*street, 20) and sunday.near(*street, 25)
    assert not sunday.near(43.2540, 76.94315, 50) and not sunday.near(0, 0, 50)


def test_sunday_award(env, con, monkeypatch):
    c, _ = env
    s, H = login(c, 80, "an"), tma(80, "An")
    at = [SUN]
    set_clock(monkeypatch, lambda: at[0])
    post = lambda **x: c.post("/api/me/sunday", headers=H, json={**IN, **x})  # noqa: E731
    err = lambda r: (r.status_code, r.json().get("message"))  # noqa: E731
    at[0] = SUN - 2 * 3600 - 1                                                           # Saturday's last second in Almaty
    assert err(post()) == (409, "sunday")
    at[0] = SUN + 22 * 3600                                                              # Monday 00:00
    assert err(post()) == (409, "sunday")
    at[0] = SUN
    assert err(post(consent=None)) == (403, "geo_consent")
    for bad in ({"lat": "x"}, {"lon": None}, {"lat": True}, {"acc": "1"}):
        assert post(**bad).status_code == 400
    assert not con.execute("SELECT 1 FROM sunday_tries").fetchone()                      # nothing kept without a real try
    assert err(post(acc=51)) == err(post(acc=None)) == err(post(acc=-1)) == (409, "accuracy")
    assert err(post(lat=43.2550)) == (409, "outside")
    assert err(post(lat=43.2540, acc=50)) == (409, "outside")                            # a street away: no error covers it
    assert post(lat=43.2550, acc=30).json()["unlocked"] == [{"code": "sunday", "level": 1}]
    assert post().status_code == 200                                                     # again: a no-op
    assert con.execute("SELECT COUNT(*) FROM achievement_grants WHERE user_id = ? AND code = 'sunday'", (s["id"],)).fetchone()[0] == 1
    row = dict(con.execute("SELECT * FROM sunday_tries").fetchone())
    assert row == {"user_id": s["id"], "consent": sunday.CONSENT, "consent_at": SUN, "day": (SUN + 5 * 3600) // 86400, "tries": 7}
    for _ in range(3):
        post(lat=0)
    assert err(post()) == (429, "sunday")
    at[0] = SUN + 7 * 86400
    assert post().status_code == 200                                                     # another Sunday: counted anew
    assert c.post("/api/me/sunday", headers=tma(81, "Guest"), json=IN).status_code == 401


@pytest.mark.parametrize("day", range(1, 7))
def test_other_days(env, monkeypatch, day):
    c, _ = env
    login(c, 80, "an")
    set_clock(monkeypatch, lambda: SUN + day * 86400)
    assert c.post("/api/me/sunday", headers=tma(80, "An"), json=IN).status_code == 409
