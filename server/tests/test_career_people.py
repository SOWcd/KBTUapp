from kbtu import db, logic
from helpers import delete_now, env, login, tma  # noqa: F401

PATH = "/api/me/career-people"


def _pick(c, tg, selected, consent=logic.career_people.CONSENT):
    return c.put(PATH, headers=tma(tg), json={"selected": selected, "consent": consent})


def _shown(c, tg):
    r = c.get(PATH, headers=tma(tg))
    assert r.status_code == 200 and "no-store" in r.headers["cache-control"]
    return [entry["person"]["id"] for entry in r.json()["people"]]


def test_only_matching_verified_students_who_agreed(env):
    c, cfg = env
    ann, ben, cat = (login(c, n, name) for n, name in ((10, "ann"), (11, "ben"), (12, "cat")))
    con = db.connect(cfg.db_path)
    assert c.get(PATH, headers=tma(13)).status_code == 401
    assert _pick(c, 10, ["site-data-science"], "career_people1").status_code == 400
    assert _pick(c, 10, [{"role": "site-data-science"}]).status_code == 400
    assert _pick(c, 10, ["site-data-science", "bs-finance"]).json()["people"] == []
    assert _pick(c, 11, ["site-data-science", "bs-marketing"]).json()["people"][0]["person"]["id"] == ann["id"]
    assert _pick(c, 12, ["site-games"]).json()["people"] == []
    assert _shown(c, 10) == [ben["id"]]
    card = c.get(PATH, headers=tma(10)).json()["people"][0]
    assert set(card) == {"person", "school", "course", "matches"}
    assert card["matches"] == ["site-data-science"]
    assert {"id", "name", "avatar"} <= set(card["person"]) <= {"id", "name", "avatar", "i18n"}
    stopped = _pick(c, 11, []).json()
    assert stopped["selected"] == [] and stopped["active"] is False
    assert _shown(c, 10) == []
    assert not con.execute("SELECT 1 FROM career_people WHERE user_id = ?", (ben["id"],)).fetchone()
    assert not con.execute("SELECT 1 FROM career_tracks WHERE user_id = ?", (ben["id"],)).fetchone()

    _pick(c, 12, ["bs-finance", "site-data-science"])
    assert _shown(c, 10) == [cat["id"]]
    delete_now(c, cfg, tma(12))
    assert _shown(c, 10) == []
    assert not con.execute("SELECT 1 FROM career_people WHERE user_id = ?", (cat["id"],)).fetchone()
    assert not con.execute("SELECT 1 FROM career_tracks WHERE user_id = ?", (cat["id"],)).fetchone()


def test_requests_blocks_and_friend_settings_apply(env):
    c, cfg = env
    ann, ben, cat = (login(c, n, name) for n, name in ((10, "ann"), (11, "ben"), (12, "cat")))
    con = db.connect(cfg.db_path)
    with db.tx(con):
        con.execute("UPDATE students SET school = 'SITE' WHERE user_id IN (?, ?)", (ann["id"], cat["id"]))
        con.execute("UPDATE students SET school = 'BS' WHERE user_id = ?", (ben["id"],))
    for tg in (10, 11, 12):
        assert _pick(c, tg, ["site-data-science"]).is_success
    assert _shown(c, 10) == [ben["id"], cat["id"]]
    assert c.post("/api/friends/requests", headers=tma(10), json={"userId": cat["id"]}).is_success
    assert _shown(c, 10) == [ben["id"]] and ann["id"] not in _shown(c, 12)
    assert [row["person"]["id"] for row in c.get("/api/friends", headers=tma(12)).json()["incoming"]] == [ann["id"]]
    assert [row["person"]["id"] for row in c.get("/api/friends", headers=tma(10)).json()["outgoing"]] == [cat["id"]]
    assert c.post(f"/api/friends/requests/{ann['id']}/accept", headers=tma(12)).is_success
    friends = c.get("/api/friends", headers=tma(12)).json()
    assert not friends["incoming"] and [row["person"]["id"] for row in friends["friends"]] == [ann["id"]]
    with db.tx(con):
        con.execute("INSERT INTO blocks(user_id, blocked_id, created_at) VALUES (?, ?, 0)", (ben["id"], ann["id"]))
    assert _shown(c, 10) == [] and ann["id"] not in _shown(c, 11)
    assert c.patch("/api/me", headers=tma(12), json={"canFriend": False}).is_success
    assert _shown(c, 12) == []
    assert _pick(c, 12, []).json()["active"] is False
