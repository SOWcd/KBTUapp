from kbtu import db, logic
from helpers import delete_now, env, login, tma  # noqa: F401

PATH = "/api/me/career-people"


def _pick(c, tg, selected, consent=logic.career_people.CONSENT):
    return c.put(PATH, headers=tma(tg), json={"selected": selected, "consent": consent})


def _people(c, tg):
    r = c.get(PATH, headers=tma(tg))
    assert r.status_code == 200 and "no-store" in r.headers["cache-control"]
    return r.json()["people"]


def _shown(c, tg):
    return [entry["person"]["id"] for entry in _people(c, tg)]


def test_only_matching_verified_students_who_agreed(env):
    c, cfg = env
    ann, ben, cat = (login(c, n, name) for n, name in ((10, "ann"), (11, "ben"), (12, "cat")))
    con = db.connect(cfg.db_path)
    with db.tx(con):
        con.execute("UPDATE students SET school = 'BS' WHERE user_id = ?", (cat["id"],))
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
    assert {"id", "name", "avatar", "birthdayToday"} <= set(card["person"]) <= {"id", "name", "avatar", "birthdayToday", "i18n"}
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
        con.execute("UPDATE students SET school = 'BS' WHERE user_id = ?", (ben["id"],))
    for tg in (10, 11):
        assert _pick(c, tg, ["site-data-science"]).is_success
    assert _pick(c, 12, ["site-games"]).is_success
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


def test_school_fallback_fills_only_spare_slots(env):
    c, cfg = env
    viewer = login(c, 10, "viewer")
    school_tgs = range(11, 14)
    match_tgs = range(14, 14 + logic.career_people.SHOWN)
    schoolmates = [login(c, tg, f"schoolmate{tg}")["id"] for tg in school_tgs]
    matches = [login(c, tg, f"match{tg}")["id"] for tg in match_tgs]
    con = db.connect(cfg.db_path)
    with db.tx(con):
        con.execute("UPDATE students SET school = '  School of Information  Technology and Engineering ' WHERE user_id = ?", (viewer["id"],))
    tracks = ["site-data-science", "bs-finance"]
    assert _pick(c, 10, tracks).is_success
    for tg in school_tgs:
        assert _pick(c, tg, ["site-games"]).is_success
    for tg in match_tgs:
        assert _pick(c, tg, tracks if tg == match_tgs[-1] else tracks[:1]).is_success

    assert _shown(c, 10) == [matches[-1], *matches[:-1]]
    for tg in match_tgs[:2]:
        assert _pick(c, tg, []).is_success
    people = _people(c, 10)
    assert [entry["person"]["id"] for entry in people] == [matches[-1], *matches[2:-1], *schoolmates[:2]]
    assert [entry["matches"] for entry in people[-2:]] == [[], []]


def test_school_fallback_requires_current_consent_and_eligibility(env):
    c, cfg = env
    names = ("viewer", "schoolmate", "noconsent", "oldconsent", "blocked", "blocker", "banned", "closed", "deleting", "manual", "other")
    users = {name: login(c, tg, name)["id"] for tg, name in enumerate(names, 10)}
    for tg, name in enumerate(names, 10):
        if name not in ("viewer", "noconsent"):
            assert _pick(c, tg, ["site-games"]).is_success
    con = db.connect(cfg.db_path)
    with db.tx(con):
        con.execute("UPDATE career_people SET version = 'career_people1' WHERE user_id = ?", (users["oldconsent"],))
        con.executemany("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, 0)",
                        [(users["viewer"], users["blocked"]), (users["blocker"], users["viewer"])])
        con.execute("UPDATE users SET banned_at = 1 WHERE id = ?", (users["banned"],))
        con.execute("UPDATE users SET can_friend = 0 WHERE id = ?", (users["closed"],))
        con.execute("UPDATE users SET delete_at = ? WHERE id = ?", (logic.now() + 86400, users["deleting"]))
        con.execute("UPDATE students SET manual = 1 WHERE user_id = ?", (users["manual"],))
        con.execute("UPDATE students SET school = 'BS' WHERE user_id = ?", (users["other"],))

    assert _shown(c, 10) == []
    assert _pick(c, 10, ["site-data-science"]).is_success
    assert _shown(c, 10) == [users["schoolmate"]]


def test_programme_only_consent_keeps_matches_without_schoolmates(env):
    c, cfg = env
    names = ("viewer", "oldmatch", "oldschoolmate", "schoolmate")
    users = {name: login(c, tg, name)["id"] for tg, name in enumerate(names, 10)}
    assert _pick(c, 10, ["site-data-science"]).is_success
    assert _pick(c, 11, ["site-data-science"]).is_success
    assert _pick(c, 12, ["site-games"]).is_success
    assert _pick(c, 13, ["bs-finance"]).is_success
    con = db.connect(cfg.db_path)
    with db.tx(con):
        con.execute("UPDATE career_people SET version = ? WHERE user_id IN (?, ?)",
                    (logic.career_people.PROGRAMME_ONLY, users["oldmatch"], users["oldschoolmate"]))

    # The old consent still counts for shared programmes, never for the same-school fill-up.
    assert _shown(c, 10) == [users["oldmatch"], users["schoolmate"]]
    assert _shown(c, 11) == [users["viewer"]]
    old = c.get(PATH, headers=tma(12)).json()
    assert old["active"] is True and old["current"] is False and old["people"] == []
    # Agreeing to the current text again opens the fill-up both ways.
    assert _pick(c, 12, ["site-games"]).json()["current"] is True
    assert _shown(c, 12) == [users["viewer"], users["schoolmate"]]
    assert _shown(c, 10) == [users["oldmatch"], users["oldschoolmate"], users["schoolmate"]]
