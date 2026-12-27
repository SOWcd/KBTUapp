"""Friends and referrals."""
from __future__ import annotations

import re
import time

import pytest

from kbtu import admin, db, logic
from kbtu.logic import daily, evextras, Viewer
from kbtu.logic.account import CONSENT, signin
from helpers import api_code, delete_now, env, ev_row, it_club, login, racing, set_clock, tma  # noqa: F401  (env: the fixture)


def test_reverse_request_supersedes_quiet_decline(env, con):
    c, _ = env
    a, b = login(c, 31, "ali")["id"], login(c, 32, "zhan")["id"]
    A, B = tma(31), tma(32)
    assert c.post("/api/friends/requests", headers=A, json={"userId": b}).status_code == 200
    assert c.post(f"/api/friends/requests/{a}/decline", headers=B).status_code == 200
    assert c.get(f"/api/users/{b}", headers=A).json()["friendship"] == "requested"
    assert c.post("/api/friends/requests", headers=B, json={"userId": a}).status_code == 200
    assert con.execute("SELECT 1 FROM friend_requests WHERE from_id = ? AND to_id = ?", (a, b)).fetchone() is None
    con.execute("INSERT INTO friend_requests (from_id, to_id, status, created_at, decided_at) VALUES (?, ?, 'declined', ?, ?)", (a, b, int(time.time()), int(time.time())))  # older contradictory rows
    assert c.get(f"/api/users/{b}", headers=A).json()["friendship"] == "incoming"
    pending = c.get("/api/friends", headers=A).json()
    assert [r["person"]["id"] for r in pending["incoming"]] == [b] and pending["outgoing"] == []
    accepted = c.post(f"/api/friends/requests/{b}/accept", headers=A).json()
    assert [r["person"]["id"] for r in accepted["friends"]] == [b] and accepted["outgoing"] == []
    code = con.execute("SELECT link_code FROM users WHERE id = ?", (b,)).fetchone()[0]
    assert c.post(f"/api/invite/{code}", headers=A).json()["friendship"] == "friends"
    assert c.delete(f"/api/friends/{b}", headers=A).status_code == 204
    assert c.get(f"/api/users/{b}", headers=A).json()["friendship"] == "none"
    assert c.post("/api/friends/requests", headers=A, json={"userId": b}).status_code == 200
    assert [r["person"]["id"] for r in c.get("/api/friends", headers=B).json()["incoming"]] == [a]
    assert c.post(f"/api/friends/requests/{a}/decline", headers=B).status_code == 200
    assert c.get(f"/api/users/{b}", headers=A).json()["friendship"] == "requested"
    assert [r["person"]["id"] for r in c.get("/api/friends", headers=A).json()["outgoing"]] == [b]


def test_friends(env, con):
    """Friends: a request and its answer, a mutual ask that settles itself, a quiet decline that keeps
    looking pending, a one-time link (the first one wins), where friends go (only if they allow it), unfriend."""
    c, cfg = env
    ali, zhan, dana = login(c, 31, "ali"), login(c, 32, "zhan"), login(c, 33, "dana")
    A, Z, D = tma(31, "Ali"), tma(32, "Zhan"), tma(33, "Dana")
    con.execute("UPDATE users SET tg_username = 'zhan_k' WHERE tg_id = 32")
    found = c.get("/api/friends/find?username=@ZHAN_K", headers=A).json()                 # @username, any case
    assert found["person"]["id"] == zhan["id"] and found["friendship"] == "none"
    assert [tuple(r) for r in con.execute("SELECT viewer_id, user_id FROM profile_views")] == [(ali["id"], zhan["id"])]  # a stranger's name: counted
    assert c.get("/api/friends/find?username=nobody_here", headers=A).status_code == 404
    assert c.post("/api/friends/requests", headers=A, json={"userId": zhan["id"]}).json()["friendship"] == "requested"
    assert c.get(f"/api/users/{ali['id']}", headers=Z).json()["friendship"] == "incoming"
    assert c.get("/api/me", headers=Z).json()["counters"]["friendRequests"] == 1
    out = c.post(f"/api/friends/requests/{ali['id']}/accept", headers=Z).json()
    assert [(x["person"]["id"], x["fullName"]) for x in out["friends"]] == [(ali["id"], "Ali Testov")]
    assert c.get(f"/api/users/{zhan['id']}", headers=A).json()["friendship"] == "friends"
    assert [r[0] for r in con.execute("SELECT kind FROM bot_outbox ORDER BY id")] == ["friend_request", "friend_new"]
    # a quiet decline: Dana keeps seeing "requested", and asking again changes nothing
    c.post("/api/friends/requests", headers=D, json={"userId": ali["id"]})
    assert c.post(f"/api/friends/requests/{dana['id']}/decline", headers=A).json()["incoming"] == []
    assert c.get(f"/api/users/{ali['id']}", headers=D).json()["friendship"] == "requested"
    assert c.post("/api/friends/requests", headers=D, json={"userId": ali["id"]}).json()["friendship"] == "requested"
    assert c.get("/api/friends", headers=A).json()["incoming"] == []
    # taking it back after the quiet decline: gone from my list for good (it came back on the next load), the 30 days still
    # held: asking again shows "requested" to me and tells Ali nothing
    assert [r["person"]["id"] for r in c.get("/api/friends", headers=D).json()["outgoing"]] == [ali["id"]]
    assert c.delete(f"/api/friends/requests/{ali['id']}", headers=D).status_code == 204
    assert c.get("/api/friends", headers=D).json()["outgoing"] == [] and c.get(f"/api/users/{ali['id']}", headers=D).json()["friendship"] == "none"
    assert c.post("/api/friends/requests", headers=D, json={"userId": ali["id"]}).json()["friendship"] == "requested"
    assert c.get("/api/friends", headers=A).json()["incoming"] == [] and len(c.get("/api/friends", headers=D).json()["outgoing"]) == 1
    # asking someone who already asked me is the answer
    c.post("/api/friends/requests", headers=Z, json={"userId": dana["id"]})
    assert c.post("/api/friends/requests", headers=D, json={"userId": zhan["id"]}).json()["friendship"] == "friends"
    # where friends go: only those who let friends see it
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 0)")
    ev_row(con, 7)
    assert c.post("/api/events/7/registration", headers=Z).status_code == 200
    going = c.get("/api/friends", headers=A).json()["going"]
    assert [(e["id"], [p["id"] for p in e["friends"]]) for e in going] == [(7, [zhan["id"]])]
    # a team-only event Zhan goes to (Zhan is in the club, Ali isn't) shows on neither Ali's feed nor Zhan's card for Ali
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, 'member', 0)", (zhan["id"],))
    ev_row(con, 8, visibility="members", title="Team retro")
    assert c.post("/api/events/8/registration", headers=Z).status_code == 200
    assert [e["id"] for e in c.get("/api/friends", headers=A).json()["going"]] == [7]
    assert [e["id"] for e in c.get(f"/api/users/{zhan['id']}", headers=A).json()["going"]] == [7]
    c.patch("/api/me", headers=Z, json={"showGoing": False})
    assert c.get("/api/friends", headers=A).json()["going"] == []
    assert c.delete(f"/api/friends/{zhan['id']}", headers=A).status_code == 204                # quietly
    assert c.get(f"/api/users/{zhan['id']}", headers=A).json()["friendship"] == "none"


def test_can_friend_off(env, con):
    """"Can add me as a friend" off (owner, Nov 2): no new requests to me (no bot message either), the card and the
    @username search say so; a request already waiting stays mine to accept, and my own asks still work."""
    c, cfg = env
    ali, zhan, dana = login(c, 51, "ali"), login(c, 52, "zhan"), login(c, 53, "dana")
    A, Z, D = tma(51, "Ali"), tma(52, "Zhan"), tma(53, "Dana")
    assert c.get("/api/me", headers=Z).json()["settings"]["canFriend"] is True       # on by default
    assert "closed" not in c.get(f"/api/users/{zhan['id']}", headers=A).json()
    c.post("/api/friends/requests", headers=D, json={"userId": zhan["id"]})          # asked before the switch
    assert c.patch("/api/me", headers=Z, json={"canFriend": False}).json()["settings"]["canFriend"] is False
    assert c.get(f"/api/users/{zhan['id']}", headers=A).json()["closed"] is True
    con.execute("UPDATE users SET tg_username = 'zhan_k' WHERE tg_id = 52")
    assert c.get("/api/friends/find?username=zhan_k", headers=A).json()["closed"] is True
    r = c.post("/api/friends/requests", headers=A, json={"userId": zhan["id"]})
    assert r.status_code == 409 and r.json()["error"] == "closed"
    assert [r[0] for r in con.execute("SELECT kind FROM bot_outbox")] == ["friend_request"]  # Dana's only
    assert "closed" not in c.get(f"/api/users/{zhan['id']}", headers=D).json()     # Dana waits: "requested"
    assert c.post(f"/api/friends/requests/{dana['id']}/accept", headers=Z).status_code == 200
    assert c.post("/api/friends/requests", headers=Z, json={"userId": ali["id"]}).json()["friendship"] == "requested"
    assert c.post("/api/friends/requests", headers=A, json={"userId": zhan["id"]}).json()["friendship"] == "friends"  # the answer to mine


def test_referrals(env, con):
    """Invite links: r_<badge code>, never a user ID; the first link wins, only before the KBTU
    sign-in; it counts once the invitee is confirmed by Microsoft; "Recruiter" at 3; gone with the account."""
    c, cfg = env
    ann = login(c, 100, "ann")
    code = ann["referrals"]["code"]
    assert ann["referrals"] == {"count": 0, "opens": 0, "code": code} and len(code) == 10
    other = login(c, 101, "ole")["referrals"]["code"]
    refer = lambda tg, cd: c.post("/api/referral", headers=tma(tg), json={"code": cd}).status_code  # noqa: E731
    assert refer(100, code) == 204 and con.execute("SELECT referred_by FROM users WHERE tg_id = 100").fetchone()[0] is None  # not myself
    assert refer(101, code) == 204 and con.execute("SELECT referred_by FROM users WHERE tg_id = 101").fetchone()[0] is None  # signed in already
    assert refer(102, "nope") == 400
    for tg in (102, 103, 104, 105):
        c.get("/api/me", headers=tma(tg))
        assert refer(tg, code) == 204
    assert refer(102, other) == 204                                                     # the first link wins
    assert con.execute("SELECT COUNT(*) FROM users WHERE referred_by = ?", (ann["id"],)).fetchone()[0] == 4
    assert c.get("/api/me", headers=tma(100)).json()["referrals"]["count"] == 0          # Telegram accounts alone count nothing
    def confirm(tg):  # typed in, then Microsoft (app.py's two steps)
        uid = con.execute("SELECT id FROM users WHERE tg_id = ?", (tg,)).fetchone()[0]
        con.execute("""INSERT INTO students (user_id, student_id, first_name, last_name, course, consent_version, consent_at, manual, synced_at, verified_at)
            VALUES (?, ?, 'X', 'Testov', 1, '1', 0, 1, 0, 0)""", (uid, f"25B{tg:06d}"))
        logic.ms_link(con, uid, {"oid": f"o{tg}", "email": f"x{tg}@kbtu.kz", "first": "X", "last": "Testov"})
    for tg in (102, 103):
        confirm(tg)
    assert c.get("/api/me", headers=tma(100)).json()["referrals"]["count"] == 2
    assert con.execute("SELECT level FROM achievement_levels WHERE user_id = ? AND code = 'referral'", (ann["id"],)).fetchone()[0] == 1
    assert con.execute("SELECT 1 FROM bot_outbox WHERE user_id = ? AND ref = 'ach:referral:1'", (ann["id"],)).fetchone()
    confirm(104)
    assert con.execute("SELECT level FROM achievement_levels WHERE user_id = ? AND code = 'referral'", (ann["id"],)).fetchone()[0] == 2
    assert con.execute("SELECT 1 FROM bot_outbox WHERE user_id = ? AND ref = 'ach:referral:2'", (ann["id"],)).fetchone()
    delete_now(c, cfg, tma(103))                                                         # one of them leaves: no longer counted
    assert c.get("/api/me", headers=tma(100)).json()["referrals"]["count"] == 2


def test_link_opens_and_brought(env, con, monkeypatch):
    """A shared link's opens: once per opener per link per day (signed in or not; my own never), at most
    LINKS_A_DAY links from one opener a day, again the next day; brought: only who signed in with KBTU. Both in my
    /api/me, and the link in the Admin stats; the pairs go with the night, the counts stay."""
    from kbtu.logic.account.signin import LINKS_A_DAY, forget_opens
    c, cfg = env
    ann, ole = login(c, 300, "ann"), login(c, 301, "ole")
    code = ann["referrals"]["code"]
    share = logic.seats.ev_ref(ann["id"])                                              # her event cards' code
    refer = lambda tg, cd, link: c.post("/api/referral", headers=tma(tg), json={"code": cd, "link": link}).status_code  # noqa: E731
    opens = lambda: c.get("/api/me", headers=tma(300)).json()["referrals"]["opens"]  # noqa: E731
    t = [logic.now()]
    set_clock(monkeypatch, lambda: t[0])
    for _ in range(3):                                                                 # tapped again and again: one
        assert refer(301, code, "r") == 204
    assert refer(300, code, "r") == 204 and opens() == 1                                # my own: nothing
    assert refer(301, share, "ev_7") == 204 and refer(301, share, "ev_8") == 204 and opens() == 3  # another link: counts
    assert refer(301, share, "<script>") == 204 and opens() == 4                     # an odd link: one key, still an open
    for e in range(9, 9 + LINKS_A_DAY):                                                # cycling every event's card
        refer(301, share, f"ev_{e}")
    assert opens() == LINKS_A_DAY
    c.get("/api/me", headers=tma(302))                                                  # a guest's open counts too
    assert refer(302, code, "r") == 204 and opens() == LINKS_A_DAY + 1
    t[0] += 86400                                                                      # the next day: once more
    forget_opens(con)
    assert con.execute("SELECT COUNT(*) FROM link_opens").fetchone()[0] == 0
    assert refer(301, code, "r") == 204 and refer(301, code, "r") == 204 and opens() == LINKS_A_DAY + 2
    # brought: the guest (302) came by Ann's link, counts once signed in with KBTU; Ole (signed in already) never
    assert c.get("/api/me", headers=tma(300)).json()["referrals"]["count"] == 0
    uid = con.execute("SELECT id FROM users WHERE tg_id = 302").fetchone()[0]
    con.execute("""INSERT INTO students (user_id, student_id, first_name, last_name, course, consent_version, consent_at, manual, synced_at, verified_at)
        VALUES (?, '25B000302', 'X', 'Testov', 1, '1', 0, 1, 0, 0)""", (uid,))
    logic.ms_link(con, uid, {"oid": "o302", "email": "x302@kbtu.kz", "first": "X", "last": "Testov"})
    assert c.get("/api/me", headers=tma(300)).json()["referrals"]["count"] == 1
    # the Admin stats: each link and its counts, nobody who came by it
    assert c.get("/api/admin/stats", headers=tma(301)).status_code == 403
    con.execute("UPDATE users SET role = 'admin' WHERE id = ?", (ole["id"],))
    links = lambda: c.get("/api/admin/stats", headers=tma(301)).json()["links"]  # noqa: E731
    assert links() == []                                                               # nothing until the night counts it
    daily.links_night(con)
    row, = links()
    assert row.pop("person")["id"] == ann["id"]
    assert row == {"id": ann["id"], **dict.fromkeys(("name", "opens", "signed", "back", "week", "events", "clubs", "forum"))}  # one came: no number at all
    delete_now(c, cfg, tma(300))                                                       # gone with the account, at once
    assert con.execute("SELECT link_opens FROM users WHERE id = ?", (ann["id"],)).fetchone()[0] == 0
    assert links() == []


def test_the_code_says_which_link_it_was(env, con):
    """One person adds one open a day to a named link, a personal one or a QR, whatever kind the request claims."""
    c, _ = env
    ann, code = login(c, 330, "ann"), signin.named_link(con, "Poster")
    login(c, 331, "ole")
    opens = lambda uid: con.execute("SELECT link_opens FROM users WHERE id = ?", (uid,)).fetchone()[0]  # noqa: E731
    def claim(cd):
        for link in ("l", "r", "u", "fp", "ev_1", "ev_2", "aw_x", ""):
            assert c.post("/api/referral", headers=tma(331), json={"code": cd, "link": link}).status_code == 204
    claim(code)
    assert opens(con.execute("SELECT user_id FROM named_links").fetchone()[0]) == 1
    claim(ann["referrals"]["code"])
    assert opens(ann["id"]) == 1
    claim(f"{ann['id']}_{logic._qr_code(con, ann['id'])}")
    assert opens(ann["id"]) == 2                                                       # her QR is another link
    assert {r[0] for r in con.execute("SELECT link FROM link_opens")} == {"l", "r", "u"}


def test_a_banned_persons_link_is_dead(env, con):
    """None of a banned person's codes takes an open or a newcomer, and their link leaves the table at once."""
    c, _ = env
    ann, boss = login(c, 340, "ann"), login(c, 341, "boss")
    con.execute("UPDATE users SET role = 'admin' WHERE id = ?", (boss["id"],))
    links = lambda: c.get("/api/admin/stats", headers=tma(341)).json()["links"]  # noqa: E731
    codes = {"r": ann["referrals"]["code"], "u": f"{ann['id']}_{logic._qr_code(con, ann['id'])}", "ev_1": logic.seats.ev_ref(ann["id"])}
    c.get("/api/me", headers=tma(342))
    def tap():
        for link, code in codes.items():
            assert c.post("/api/referral", headers=tma(342), json={"code": code, "link": link}).status_code == 204
        return tuple(con.execute("SELECT (SELECT link_opens FROM users WHERE id = ?), referred_by FROM users WHERE tg_id = 342", (ann["id"],)).fetchone())
    con.execute("UPDATE users SET banned_at = 1 WHERE id = ?", (ann["id"],))
    assert tap() == (0, None)
    con.execute("UPDATE users SET banned_at = NULL WHERE id = ?", (ann["id"],))
    assert tap() == (3, ann["id"])
    daily.links_night(con)
    assert [r["id"] for r in links()] == [ann["id"]]
    con.execute("UPDATE users SET banned_at = 1 WHERE id = ?", (ann["id"],))
    assert links() == []
    daily.links_night(con)
    con.execute("UPDATE users SET banned_at = NULL WHERE id = ?", (ann["id"],))
    assert links() == []                                                               # the night left it out too


def test_named_links(env, con, monkeypatch, capsys):
    """`admin invite-link`: a link of its own for a contact or a place, counted by a student's link's rules (the first
    link wins, once, only before the KBTU sign-in), and what those who came by it did: counted by night, in whole fives,
    no number at all under five people, the Forum's only what stands under a name; a deleted account leaves every count."""
    c, cfg = env
    monkeypatch.setattr(admin.config, "load", lambda: cfg)
    def made(name):
        admin.main(["invite-link", name])
        return capsys.readouterr().out.strip()
    url = made("Poster, 1st floor")
    code = re.fullmatch(rf"https://t\.me/{cfg.bot_username}\?startapp=l_([A-Z2-7]{{10}})", url)[1]
    assert made("  Poster,  1st floor ") == url != made("A channel")                    # the same name: the same link
    with pytest.raises(SystemExit):
        made(" ")
    pid = con.execute("SELECT user_id FROM named_links WHERE code = ?", (code,)).fetchone()[0]
    opens = lambda: con.execute("SELECT link_opens FROM users WHERE id = ?", (pid,)).fetchone()[0]  # noqa: E731
    t = [logic.now()]
    set_clock(monkeypatch, lambda: t[0])
    ann, boss = login(c, 400, "ann"), login(c, 401, "boss")
    con.execute("UPDATE users SET role = 'admin' WHERE id = ?", (boss["id"],))
    mine = ann["referrals"]["code"]
    refer = lambda tg, cd, link="l": c.post("/api/referral", headers=tma(tg), json={"code": cd, "link": link}).status_code  # noqa: E731
    KEYS = ("opens", "signed", "back", "week", "events", "clubs", "forum")
    def seen():
        links = {r["name"]: r for r in c.get("/api/admin/stats", headers=tma(401)).json()["links"]}
        assert links["A channel"]["person"] is None and [links["A channel"][k] for k in KEYS] == [None] * 7
        return [links["Poster, 1st floor"][k] for k in KEYS]
    def night():
        daily.links_night(con)
        return seen()
    assert night() == [None] * 7                                                       # listed before its first open
    assert c.get(f"/api/invite/{code}", headers=tma(400)).status_code == 404            # nobody's card, nobody's friend
    people = range(410, 416)
    for tg in people:
        c.get("/api/me", headers=tma(tg))
        assert refer(tg, code) == refer(tg, code) == refer(tg, mine, "r") == 204       # twice, then Ann's: the first link wins
    c.get("/api/me", headers=tma(420))
    assert refer(420, mine, "r") == refer(420, code) == 204                             # Ann's first: hers
    assert refer(400, code) == 204                                                     # signed in already: an open alone
    assert opens() == 8 and night() == [None] * 7                                      # eight opens, nobody signed in: no number
    ids = [login(c, tg, f"p{tg}")["id"] for tg in people]
    login(c, 420, "eve")
    con.execute("UPDATE students SET consent_version = ?", (CONSENT,))
    assert seen() == [None] * 7                                                        # nothing moves before the night
    assert night() == [5, 5, None, 5, None, None, None]                                # eight and six, in whole fives
    assert c.get("/api/me", headers=tma(400)).json()["referrals"]["count"] == 1
    # what they did: seats and check-ins (one person has both), a club, a later day; the fifth brings the number, by night
    it_club(con, ann["id"], *[(u, "member") for u in ids[:5]])
    ev_row(con, by=ann["id"])
    con.executemany("INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at) VALUES (1, ?, ?, ?, 0, 0)",
                    [(ids[0], "going", "a"), (ids[1], "going", "b"), (ids[2], "going", "c"), (ids[5], "cancelled", "d")])
    con.execute("INSERT INTO qr_sessions (id, title, pin_hash, created_at) VALUES (1, 'x', 'x', 0)")
    con.executemany("INSERT INTO qr_marks (session_id, user_id, scanned_at, done_at) VALUES (1, ?, 0, ?)", [(ids[0], 1), (ids[3], 1), (ids[4], None)])
    con.executemany("UPDATE users SET seen_at = seen_at + 86400 WHERE id = ?", [(u,) for u in ids[:5]])
    assert seen() == [5, 5, None, 5, None, None, None]
    assert night() == [5, 5, 5, 5, None, 5, None]                                      # four at events
    con.execute("UPDATE qr_marks SET done_at = 1")
    assert night() == [5, 5, 5, 5, 5, 5, None]
    con.execute("INSERT INTO org_flags (org_id, guests_private) VALUES (1, 1)")         # its guests and members are nobody's to see
    con.execute("UPDATE orgs SET members_hidden = 1 WHERE id = 1")
    assert night() == [5, 5, 5, 5, None, None, None]
    # the Forum: four stand there under their names; the fifth reacted, wrote masked, or wrote what is not out: not a word
    n = iter(range(1, 99))
    def post(uid, anon=0, status="live", tg=True):
        return con.execute("INSERT INTO fchan_posts (user_id, body, anon, status, tg_msg, created_at) VALUES (?, 'Hello', ?, ?, ?, 0)",
                           (uid, anon, status, next(n) if tg else None)).lastrowid
    def reply(uid, anon=0, tg=True):
        rid = con.execute("INSERT INTO fchan_replies (post_id, body, status, tg_msg, created_at) VALUES (?, 'Hello', 'live', ?, 0)", (top, next(n) if tg else None)).lastrowid
        con.execute("INSERT INTO fchan_signed (reply_id, user_id, anon) VALUES (?, ?, ?)", (rid, uid, anon))
    top = post(ann["id"])
    for u in ids[:2]:
        post(u)
    reply(ids[2])
    con.execute("INSERT INTO fchan_comments (msg_id, post_id, user_id, at) VALUES (1, ?, ?, 0)", (top, ids[3]))
    con.executemany("INSERT INTO fchan_hearts (post_id, user_id) VALUES (?, ?)", [(top, u) for u in ids])
    post(ids[4], anon=1), post(ids[4], status="held"), post(ids[4], tg=False), reply(ids[4], anon=1), reply(ids[4], tg=False)
    con.execute("INSERT INTO fchan_comments (msg_id, post_id, user_id, at, photo_hidden) VALUES (2, ?, ?, 0, 1)", (top, ids[4]))
    assert night()[-1] is None
    reply(ids[4])
    assert night()[-1] == 5
    # a sign-in by a named link gives nobody a medal or a message; the link's row never enters the app's counts
    con.execute("UPDATE students SET manual = 1 WHERE user_id = ?", (ids[5],))
    logic.ms_link(con, ids[5], {"oid": "o415", "email": "x415@kbtu.kz", "first": "X", "last": "Testov"})
    assert not con.execute("SELECT 1 FROM achievement_levels WHERE user_id = ? UNION SELECT 1 FROM bot_outbox WHERE user_id = ?", (pid, pid)).fetchone()
    assert c.get("/api/admin/stats", headers=tma(401)).json()["users"] == 9
    # who leaves takes their open along: today's, on record still, and the one they came by, its record gone by night
    delete_now(c, cfg, tma(410))
    assert opens() == 7
    t[0] += 86400
    signin.forget_opens(con)
    delete_now(c, cfg, tma(411))
    assert opens() == 6
    assert con.execute("SELECT COUNT(*) FROM users WHERE id IN (?, ?) AND referred_by IS NOT NULL", (ids[0], ids[1])).fetchone()[0] == 0
    assert night() == [None] * 7                                                       # four are left


def test_my_invite_stats_are_private_totals(env, con, monkeypatch):
    """The invite sheet's preloaded totals belong to me; opens and new KBTU sign-ins are separate."""
    c, cfg = env
    at = logic.now()
    set_clock(monkeypatch, lambda: at)
    ann, bob = login(c, 310, "ann"), login(c, 311, "bob")
    A, B, G = tma(310), tma(311), tma(312)
    code, other = ann["referrals"]["code"], bob["referrals"]["code"]
    assert ann["referrals"] == {"count": 0, "opens": 0, "code": code}
    guest = c.get("/api/me", headers=G).json()
    assert guest["referrals"] is None

    # Self-opens add nothing; an existing student and a newcomer each add one open, even on repeat.
    for headers in (A, B, G, G):
        assert c.post("/api/referral", headers=headers, json={"code": code, "link": "r"}).status_code == 204
    assert c.get("/api/me", headers=A).json()["referrals"] == {"count": 0, "opens": 2, "code": code}
    assert c.get("/api/me", headers=B).json()["referrals"] == {"count": 0, "opens": 0, "code": other}

    # A manually entered profile is still not a new signed-in student. The first inviter keeps the credit.
    con.execute("""INSERT INTO students (user_id, student_id, first_name, last_name, course, consent_version,
        consent_at, manual, synced_at, verified_at) VALUES (?, '25B000312', 'X', 'Testov', 1, '1', 0, 1, 0, 0)""",
                (guest["id"],))
    assert c.post("/api/referral", headers=G, json={"code": other, "link": "r"}).status_code == 204
    assert c.get("/api/me", headers=A).json()["referrals"] == {"count": 0, "opens": 2, "code": code}
    logic.ms_link(con, guest["id"], {"oid": "o312", "email": "x312@kbtu.kz", "first": "X", "last": "Testov"})
    assert c.get("/api/me", headers=A).json()["referrals"] == {"count": 1, "opens": 2, "code": code}
    assert c.get("/api/me", headers=B).json()["referrals"] == {"count": 0, "opens": 1, "code": other}

    # Another user's id cannot select their totals; public profiles and invites expose no referrals payload or open totals.
    assert c.get(f"/api/me?userId={ann['id']}", headers=B).json()["referrals"] == {"count": 0, "opens": 1, "code": other}
    for path in (f"/api/users/{ann['id']}", f"/api/invite/{code}"):
        response = c.get(path, headers=B)
        assert response.status_code == 200
        assert not {"referrals", "opens", "link_opens", "referred_by"} & response.json().keys()


def test_invite_link_adds_friend(env, con):
    """One invite link (Nov 2): r_<link code> opens the inviter's card; opening adds nobody, one tap on its button
    makes friends at once (no request); my own link, friends already, a quiet decline and the day's limit; a newcomer
    still counts as the inviter's referral."""
    c, cfg = env
    ann, bob = login(c, 200, "ann"), login(c, 201, "bob")
    A, B = tma(200, "Ann"), tma(201, "Bob")
    code = ann["referrals"]["code"]
    card = c.get(f"/api/invite/{code}", headers=B).json()
    assert card["person"]["id"] == ann["id"] and card["friendship"] == "none"
    assert card["registered"] is True
    c.post("/api/referral", headers=B, json={"code": code})
    assert c.get(f"/api/users/{ann['id']}", headers=B).json()["friendship"] == "none"          # opening adds nobody
    assert c.get(f"/api/invite/{code}", headers=A).json()["friendship"] == "self"
    assert c.post(f"/api/invite/{code}", headers=A).status_code == 400                         # my own link
    assert c.get("/api/invite/AAAAAAAAAA", headers=B).status_code == 404
    since = int(time.time()) - 5
    added = c.post(f"/api/invite/{code}", headers=B).json()
    assert added["friendship"] == "friends" and added["created"] is True
    assert c.get("/api/me", headers=A).json()["referrals"]["count"] == 0                       # Bob was registered already
    assert c.get(f"/api/users/{bob['id']}", headers=A).json()["friendship"] == "friends"
    assert con.execute("SELECT kind FROM bot_outbox WHERE user_id = ?", (ann["id"],)).fetchone()[0] == "friend_new"
    assert c.get(f"/api/friends/joined?since={since}", headers=A).json()["usedBy"]["id"] == bob["id"]  # her QR sheet celebrates
    assert c.get(f"/api/invite/{code}", headers=B).json()["friendship"] == "friends"
    again = c.post(f"/api/invite/{code}", headers=B).json()
    assert again["friendship"] == "friends" and again["created"] is False
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE user_id = ?", (ann["id"],)).fetchone()[0] == 1
    # a guest sees whose link it is; the tap needs the KBTU sign-in; their referral is noted as before
    guest = c.get(f"/api/invite/{code}", headers=tma(202)).json()
    assert guest["friendship"] == "none" and guest["registered"] is False
    assert c.post(f"/api/invite/{code}", headers=tma(202)).json()["error"] == "need_student"
    assert c.post("/api/referral", headers=tma(202), json={"code": code}).status_code == 204
    assert con.execute("SELECT referred_by FROM users WHERE tg_id = 202").fetchone()[0] == ann["id"]
    login(c, 202, "eve")
    assert c.post(f"/api/invite/{code}", headers=tma(202)).json()["created"] is True
    assert c.get("/api/me", headers=A).json()["referrals"]["count"] == 1
    # a request Ann quietly declined holds: her link doesn't get around it
    cat = login(c, 203, "cat")
    C = tma(203, "Cat")
    c.post("/api/friends/requests", headers=C, json={"userId": ann["id"]})
    c.post(f"/api/friends/requests/{cat['id']}/decline", headers=A)
    declined = c.post(f"/api/invite/{code}", headers=C).json()
    assert declined["friendship"] == "requested" and declined["created"] is False
    assert c.get(f"/api/users/{ann['id']}", headers=C).json()["friendship"] == "requested"
    # the day's limit: a stranger can't collect posted links for friends' full names
    now = int(time.time())
    con.executemany("INSERT INTO users (tg_id, created_at, seen_at) VALUES (?, 0, 0)", [(900 + i,) for i in range(logic.profiles.FRIEND_ASKS_A_DAY)])
    con.execute("INSERT INTO friendships (a, b, created_at) SELECT ?, id, ? FROM users WHERE tg_id >= 900", (bob["id"], now))
    dan = login(c, 204, "dan")["referrals"]["code"]
    assert c.post(f"/api/invite/{dan}", headers=B).json()["error"] == "rate_limited"


def test_referral_by_profile_qr(env, con):
    """The profile QR (u_<id>_<badge code>) is an invite link too: a newcomer counts once; a student already signed
    in, myself, a wrong code or a code under another ID count nothing."""
    c, cfg = env
    ann, ole = login(c, 100, "ann"), login(c, 101, "ole")
    qr = ann["qr"]
    refer = lambda tg, cd: c.post("/api/referral", headers=tma(tg), json={"code": cd}).status_code  # noqa: E731
    by = lambda tg: con.execute("SELECT referred_by FROM users WHERE tg_id = ?", (tg,)).fetchone()[0]  # noqa: E731
    assert refer(100, qr) == 204 and by(100) is None                                    # not myself
    assert refer(101, qr) == 204 and by(101) is None                                    # signed in already
    c.get("/api/me", headers=tma(102))
    assert refer(102, f"{ole['id']}_{qr.split('_')[1]}") == 204 and by(102) is None     # the code is Ann's, not Ole's
    assert refer(102, f"{ann['id']}_AAAAAAAAAA") == 204 and by(102) is None
    assert refer(102, qr) == 204 and by(102) == ann["id"]
    assert refer(102, ole["qr"]) == 204 and refer(102, qr) == 204 and by(102) == ann["id"]  # the first wins, never twice
    uid = con.execute("SELECT id FROM users WHERE tg_id = 102").fetchone()[0]
    con.execute("""INSERT INTO students (user_id, student_id, first_name, last_name, course, consent_version, consent_at, manual, synced_at, verified_at)
        VALUES (?, '25B000102', 'X', 'Testov', 1, '1', 0, 1, 0, 0)""", (uid,))
    logic.ms_link(con, uid, {"oid": "o102", "email": "x102@kbtu.kz", "first": "X", "last": "Testov"})
    assert c.get("/api/me", headers=tma(100)).json()["referrals"]["count"] == 1


def test_block_from_a_profile(env):
    """Block on anyone's card (the stores' UGC rule): friends no more, pending requests gone both ways, no new request
    either way (it looks like requests are off), the card says so to me alone; Unblock lets a request through again."""
    c, cfg = env
    ali, zhan, dana = login(c, 41, "ali"), login(c, 42, "zhan"), login(c, 43, "dana")
    A, Z, D = tma(41, "Ali"), tma(42, "Zhan"), tma(43, "Dana")
    c.post("/api/friends/requests", headers=A, json={"userId": zhan["id"]})
    c.post(f"/api/friends/requests/{ali['id']}/accept", headers=Z)
    c.post("/api/friends/requests", headers=D, json={"userId": ali["id"]})
    assert c.post("/api/forum/blocks", headers=A, json={"user": zhan["id"], "on": True}).status_code == 204
    assert c.post("/api/forum/blocks", headers=A, json={"user": dana["id"], "on": True}).status_code == 204
    assert c.post("/api/forum/blocks", headers=A, json={"user": 999999, "on": True}).status_code == 404
    mine = c.get("/api/friends", headers=A).json()
    assert mine["friends"] == [] and mine["incoming"] == []
    card = c.get(f"/api/users/{zhan['id']}", headers=A).json()
    assert card["friendship"] == "none" and card["blocked"] and card["closed"]
    theirs = c.get(f"/api/users/{ali['id']}", headers=Z).json()
    assert theirs["closed"] and "blocked" not in theirs  # they see requests closed, never that they were blocked
    assert c.post("/api/friends/requests", headers=Z, json={"userId": ali["id"]}).json()["error"] == "closed"
    assert c.post("/api/friends/requests", headers=A, json={"userId": zhan["id"]}).json()["error"] == "closed"
    assert c.post("/api/forum/blocks", headers=A, json={"user": zhan["id"], "on": False}).status_code == 204
    assert "blocked" not in c.get(f"/api/users/{zhan['id']}", headers=A).json()
    assert c.post("/api/friends/requests", headers=Z, json={"userId": ali["id"]}).json()["friendship"] == "requested"


def test_invite_friend_cap_counted_under_the_lock(env, monkeypatch):
    c, cfg = env
    pres, ali, f1, f2 = login(c, 20, "pres"), login(c, 21, "ali"), login(c, 22, "fff"), login(c, 23, "ggg")
    con = db.connect(cfg.db_path)
    it_club(con, pres["id"])
    ev_row(con, 1, start=int(time.time()) + 86400)
    con.execute("INSERT INTO friendships (a, b, created_at) VALUES (?, ?, 0)", tuple(sorted((ali["id"], f1["id"]))))
    monkeypatch.setattr(evextras, "INVITES_A_DAY", 1)
    racing(monkeypatch, evextras, lambda con: con.execute(
        "INSERT INTO friend_invites (from_id, to_id, event_id, created_at) VALUES (?, ?, 1, ?)", (ali["id"], f2["id"], logic.now())))
    assert api_code(logic.invite_friend, con, Viewer(ali["id"], "user", True), 1, f1["id"]) == "rate_limited"
    assert con.execute("SELECT COUNT(*) FROM friend_invites").fetchone()[0] == 1


def test_friend_answer_sent_twice(env, con):
    """An answer resent after its reply was lost on a bad network: the same outcome, not an error; another answer
    to a settled request still is one."""
    c, cfg = env
    ali, zhan, dana = login(c, 31, "ali"), login(c, 32, "zhan"), login(c, 33, "dana")
    A, Z, D = tma(31, "Ali"), tma(32, "Zhan"), tma(33, "Dana")
    c.post("/api/friends/requests", headers=A, json={"userId": zhan["id"]})
    first = c.post(f"/api/friends/requests/{ali['id']}/accept", headers=Z).json()
    again = c.post(f"/api/friends/requests/{ali['id']}/accept", headers=Z)
    assert again.status_code == 200 and again.json()["friends"] == first["friends"]
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'friend_new'").fetchone()[0] == 1
    assert c.post(f"/api/friends/requests/{ali['id']}/decline", headers=Z).status_code == 404
    c.post("/api/friends/requests", headers=D, json={"userId": ali["id"]})
    assert c.post(f"/api/friends/requests/{dana['id']}/decline", headers=A).status_code == 200
    assert c.post(f"/api/friends/requests/{dana['id']}/decline", headers=A).status_code == 200
    assert c.post(f"/api/friends/requests/{dana['id']}/accept", headers=A).status_code == 404
    c.delete(f"/api/friends/{zhan['id']}", headers=A)  # unfriended since: an old accept doesn't bring the friendship back
    assert c.post(f"/api/friends/requests/{ali['id']}/accept", headers=Z).status_code == 404
