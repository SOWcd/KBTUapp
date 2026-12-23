"""A club's word on a member (logic/marks.py): who may mark, who sees it, that a hidden mark leaks nowhere (order
included), that other clubs see nothing without the member's yes, that a finished round reads nothing, and that
leaving, a deleted club and a deleted account take the rows."""
from __future__ import annotations

import re

from helpers import delete_now, env, login, tma, uid_of  # noqa: F401  (env is a fixture)


def _setup(c, con):
    """Club 1 "Debate" (tg 20 President, 21 Head, 22 Vice, 23 Member Ali, 24 Member); club 2 "Open Mic" (tg 30
    President, 31 Member) reads applications; tg 40 a student in no club."""
    for tg in (20, 21, 22, 23, 24, 30, 31, 40):
        login(c, tg, f"p{tg}")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, abbr, emoji, created_at, recruiting) VALUES (1, 'debate', 'club', 'Debate Club', 'DC', 'DEB', 'crown_3d', 0, 1)")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at, recruiting) VALUES (2, 'openmic', 'club', 'Open Mic', 'OM', 'crown_3d', 0, 1)")
    for oid, tg, role in ((1, 20, "president"), (1, 21, "head"), (1, 22, "vice"), (1, 23, "member"), (1, 24, "member"), (2, 30, "president"), (2, 31, "member")):
        con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, ?, 0)", (oid, uid_of(con, tg), role))
    return uid_of(con, 23)


def _url(ali, q=""):
    return f"/api/orgs/1/members/{ali}/marks" + (f"/{q}" if q else "")


def _say(c, tg, yes):
    assert c.patch("/api/me/marks", headers=tma(tg), json={"shown": yes}).json()["shown"] is yes


def _mine(c, tg):
    return [(m["org"]["id"], m["quality"], m["hidden"]) for m in c.get("/api/me/marks", headers=tma(tg)).json()["marks"]]


def test_who_may_mark(env, con):
    c, _ = env
    ali = _setup(c, con)
    for tg in (20, 21, 22):  # President, Head, Vice
        assert c.put(_url(ali, "responsible"), headers=tma(tg)).json() == {"marks": ["responsible"]}
    for tg in (23, 24, 30, 40):  # himself, a plain member, another club's President, a stranger
        assert c.put(_url(ali, "punctual"), headers=tma(tg)).status_code == 403
        assert c.get(_url(ali), headers=tma(tg)).status_code == 403
    assert c.put(f"/api/orgs/1/members/{uid_of(con, 20)}/marks/punctual", headers=tma(20)).status_code == 403  # never oneself
    assert c.put(f"/api/orgs/1/members/{uid_of(con, 31)}/marks/punctual", headers=tma(20)).status_code == 404  # not in the club
    assert c.put(_url(ali, "kind words"), headers=tma(20)).status_code == 400                                # the fixed list only
    assert c.put(_url(ali, "punctual"), headers=tma(99)).status_code == 401                                   # a guest
    assert c.delete(_url(ali, "responsible"), headers=tma(21)).json() == {"marks": []}                       # a Head takes it back
    assert con.execute("SELECT COUNT(*) FROM member_marks").fetchone()[0] == 0


def test_who_sees_and_hidden_leaks_nowhere(env, con):
    c, _ = env
    ali = _setup(c, con)
    for q in ("responsible", "languages", "punctual"):
        c.put(_url(ali, q), headers=tma(20))
    # his own list: every mark with its club, in the list's order; he hides one
    assert _mine(c, 23) == [(1, "responsible", False), (1, "punctual", False), (1, "languages", False)]
    assert c.patch("/api/me/marks", headers=tma(23), json={"org": 1, "quality": "punctual", "hidden": True}).json()["marks"][1]["hidden"] is True
    _say(c, 23, True)
    assert c.patch("/api/me/marks", headers=tma(24), json={"org": 1, "quality": "punctual", "hidden": True}).status_code == 404  # only one's own
    # no application: Open Mic sees nothing of him anywhere
    assert c.get("/api/orgs/2/join-requests", headers=tma(30)).json() == []
    # he applies to Open Mic: its Roster reads the club's word, the hidden one left out, and no names
    assert c.post("/api/orgs/2/join-requests", headers=tma(23), json={}).status_code == 200
    [r] = c.get("/api/orgs/2/join-requests", headers=tma(30)).json()
    assert r["notes"] == [{"org": 1, "club": "DEB", "marks": ["responsible", "languages"]}]   # exactly these keys: no who, no count
    # the same in a recruitment round's board
    con.execute("INSERT INTO rounds (id, org_id, title, closes_at, created_at) VALUES (1, 2, 'r', 9999999999, 0)")
    con.execute("INSERT INTO round_apps (round_id, user_id, departments, answers, created_at, updated_at) VALUES (1, ?, '[]', '{}', 0, 0)", (ali,))
    [a] = c.get("/api/rounds/1/apps", headers=tma(30)).json()
    assert a["notes"] == r["notes"]
    # the club that marked sees what it gave, unflagged: nothing says he hid one
    assert c.get(_url(ali), headers=tma(21)).json() == {"marks": ["responsible", "punctual", "languages"]}
    # a Head of Debate who also reads Open Mic's applications: Debate's line is left out there, or the gap would tell
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (2, ?, 'vice', 0)", (uid_of(con, 21),))
    assert c.get("/api/orgs/2/join-requests", headers=tma(21)).json()[0]["notes"] == []
    assert c.get("/api/rounds/1/apps", headers=tma(21)).json()[0]["notes"] == []
    # every GET route, as Open Mic's President, its member, a stranger and nobody: the hidden mark nowhere
    shown = []
    for who in (tma(30), tma(31), tma(40), {}):
        for route in c.app.routes:
            if "GET" not in getattr(route, "methods", ()) or not route.path.startswith("/api/"):
                continue
            if set(re.findall(r"{(\w+)}", route.path)) - {"oid", "uid", "rid"}:
                continue
            for oid in ("1", "2"):
                path = route.path.replace("{oid}", oid).replace("{uid}", str(ali)).replace("{rid}", "1")
                try:
                    body = c.get(path, headers=who).text
                except Exception:  # noqa: BLE001  a route this made-up call breaks names nothing
                    continue
                assert '"punctual"' not in body, path
                if '"responsible"' in body:
                    shown.append(path)
    assert set(shown) == {"/api/orgs/2/join-requests", "/api/rounds/1/apps"}, shown   # the sweep reached the shown ones, and only those
    # all hidden: no line, no club, no count
    for q in ("responsible", "languages"):
        assert c.patch("/api/me/marks", headers=tma(23), json={"org": 1, "quality": q, "hidden": True}).status_code == 200
    assert c.get("/api/orgs/2/join-requests", headers=tma(30)).json()[0]["notes"] == []
    assert c.get("/api/rounds/1/apps", headers=tma(30)).json()[0]["notes"] == []
    assert c.patch("/api/me/marks", headers=tma(23), json={"org": 1, "quality": ["x"], "hidden": True}).status_code == 400
    # taken back, a mark is in no list, hidden or not; a hidden one given again is still hidden
    c.delete(_url(ali, "languages"), headers=tma(20))
    assert c.delete(_url(ali, "punctual"), headers=tma(20)).json() == {"marks": ["responsible"]}
    assert _mine(c, 23) == [(1, "responsible", True)]
    c.patch("/api/me/marks", headers=tma(23), json={"org": 1, "quality": "responsible", "hidden": False})
    c.put(_url(ali, "languages"), headers=tma(20))
    assert c.get("/api/orgs/2/join-requests", headers=tma(30)).json()[0]["notes"] == [{"org": 1, "club": "DEB", "marks": ["responsible"]}]
    # a club the admin hid shows nothing either
    con.execute("UPDATE orgs SET status = 'hidden' WHERE id = 1")
    assert c.get("/api/orgs/2/join-requests", headers=tma(30)).json()[0]["notes"] == []


def test_remarking_hidden_or_not_answers_the_same(env, con):
    """Ali hides "punctual", the other member hides nothing; the club takes back and gives again the same marks in the
    same order: every answer it gets is the same for both, and their lists keep the list's order."""
    c, _ = env
    ali = _setup(c, con)
    other = uid_of(con, 24)
    steps = [("put", "languages"), ("put", "punctual"), ("put", "responsible"), ("hide", "punctual"),
             ("delete", "punctual"), ("delete", "languages"), ("put", "punctual"), ("put", "languages")]
    for verb, q in steps:
        if verb == "hide":
            assert c.patch("/api/me/marks", headers=tma(23), json={"org": 1, "quality": q, "hidden": True}).status_code == 200
            continue
        answers = [getattr(c, verb)(_url(uid, q), headers=tma(20)).json() for uid in (ali, other)]
        assert answers[0] == answers[1], (verb, q)
        assert answers[0]["marks"] == sorted(answers[0]["marks"], key=["responsible", "punctual", "teamwork", "initiative", "organised", "creative", "people", "languages"].index)
    assert c.get(_url(ali), headers=tma(21)).json() == c.get(_url(other), headers=tma(21)).json() == {"marks": ["responsible", "punctual", "languages"]}
    assert _mine(c, 23) == [(1, "responsible", False), (1, "punctual", True), (1, "languages", False)]   # given again: still hidden
    assert _mine(c, 24) == [(1, "responsible", False), (1, "punctual", False), (1, "languages", False)]
    # taken back: in nobody's list, and no switch for it
    assert c.delete(_url(ali, "punctual"), headers=tma(20)).status_code == 200
    assert _mine(c, 23) == [(1, "responsible", False), (1, "languages", False)]
    assert c.patch("/api/me/marks", headers=tma(23), json={"org": 1, "quality": "punctual", "hidden": False}).status_code == 404


def test_other_clubs_need_his_yes(env, con):
    """Not asked, "no", withdrawn: Open Mic reads no line (the same as for a person with no marks) and Debate reads the
    same marks in every state; his yes alone shows them."""
    c, _ = env
    ali = _setup(c, con)
    for q in ("responsible", "languages"):
        c.put(_url(ali, q), headers=tma(20))
    assert c.post("/api/orgs/2/join-requests", headers=tma(23), json={}).status_code == 200
    assert c.post("/api/orgs/2/join-requests", headers=tma(24), json={}).status_code == 200   # no marks at all
    con.execute("INSERT INTO rounds (id, org_id, title, closes_at, created_at) VALUES (1, 2, 'r', 9999999999, 0)")
    con.execute("INSERT INTO round_apps (round_id, user_id, departments, answers, created_at, updated_at) VALUES (1, ?, '[]', '{}', 0, 0)", (ali,))

    def seen():
        inbox = {r["person"]["id"]: r["notes"] for r in c.get("/api/orgs/2/join-requests", headers=tma(30)).json()}
        [a] = c.get("/api/rounds/1/apps", headers=tma(30)).json()
        assert c.get(_url(ali), headers=tma(21)).json() == {"marks": ["responsible", "languages"]}   # Debate: the same always
        assert "shown" not in c.get(_url(ali), headers=tma(21)).text
        assert inbox[other] == []
        return inbox[ali], a["notes"]
    other = uid_of(con, 24)
    line = [{"org": 1, "club": "DEB", "marks": ["responsible", "languages"]}]
    assert c.get("/api/me/marks", headers=tma(23)).json()["shown"] is None
    assert seen() == ([], [])            # never asked
    _say(c, 23, False)
    assert seen() == ([], [])            # "no"
    _say(c, 23, True)
    assert seen() == (line, line)        # yes
    _say(c, 23, False)
    assert seen() == ([], [])            # withdrawn in Settings
    for bad in ({"shown": 1}, {"shown": True, "org": 1}):
        assert c.patch("/api/me/marks", headers=tma(23), json=bad).status_code == 400
    # a reworded ask is a new version: an old yes shows nothing and asks again
    con.execute("UPDATE mark_consents SET version = 'marks0', yes = 1")
    assert c.get("/api/me/marks", headers=tma(23)).json()["shown"] is None
    assert seen() == ([], [])


def test_done_round_reads_nothing(env, con):
    """A rejected applicant goes on collecting marks: the finished round's team reads none of them."""
    c, _ = env
    ali = _setup(c, con)
    _say(c, 23, True)
    con.execute("INSERT INTO rounds (id, org_id, title, closes_at, created_at, status) VALUES (1, 2, 'r', 9999999999, 0, 'done')")
    con.execute("INSERT INTO round_apps (round_id, user_id, departments, answers, created_at, updated_at, stage) VALUES (1, ?, '[]', '{}', 0, 0, 'no')", (ali,))
    c.put(_url(ali, "teamwork"), headers=tma(20))
    [a] = c.get("/api/rounds/1/apps", headers=tma(30)).json()
    assert a["notes"] == []
    con.execute("UPDATE rounds SET status = 'closed'")
    assert c.get("/api/rounds/1/apps", headers=tma(30)).json()[0]["notes"] == [{"org": 1, "club": "DEB", "marks": ["teamwork"]}]


def test_rows_go(env, con):
    c, cfg = env
    ali = _setup(c, con)
    bota = uid_of(con, 24)
    for uid in (ali, bota):
        c.put(f"/api/orgs/1/members/{uid}/marks/teamwork", headers=tma(20))
    count = lambda uid: con.execute("SELECT COUNT(*) FROM member_marks WHERE user_id = ?", (uid,)).fetchone()[0]  # noqa: E731
    # leaving the club takes its marks
    con.execute("DELETE FROM org_members WHERE org_id = 1 AND user_id = ?", (bota,))
    assert count(bota) == 0 and count(ali) == 1
    # the marker's account goes: the mark stays the club's word, without him
    delete_now(c, cfg, tma(20))
    assert con.execute("SELECT by_id FROM member_marks WHERE user_id = ?", (ali,)).fetchone()[0] is None
    # the member's account goes: his marks and his answer go
    _say(c, 23, True)
    delete_now(c, cfg, tma(23))
    assert count(ali) == 0
    assert con.execute("SELECT COUNT(*) FROM mark_consents WHERE user_id = ?", (ali,)).fetchone()[0] == 0
    # a deleted club takes its own (the President's own delete_org empties org_members first: the trigger above)
    con.execute("INSERT INTO member_marks (org_id, user_id, quality, created_at) VALUES (2, ?, 'creative', 0)", (uid_of(con, 31),))
    con.execute("DELETE FROM orgs WHERE id = 2")
    assert con.execute("SELECT COUNT(*) FROM member_marks").fetchone()[0] == 0
