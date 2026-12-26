"""Nobody sees or changes what they no longer may: a signed download link follows its asker's rights, hidden clubs stay
hidden in profiles, an admin's removal leaves nothing behind, a block stops contacts, and a right lost a moment ago is
lost under the write lock too."""
from __future__ import annotations

import json

import pytest

from kbtu import app, casting_slots, checkin, logic, outbox
from kbtu.logic import ApiError, Viewer, account, newsfeed, penpal, santa, seats
from helpers import delete_now, env, ev_row, it_club, login, new_club, racing, tma, uid_of  # noqa: F401  (env is a fixture)


def _shown(con, tg, kind):
    """What the bot would send tg now for its last message of this kind; None: nothing."""
    m = con.execute("SELECT *, 'ru' AS lang FROM bot_outbox WHERE kind = ? AND user_id = ? ORDER BY id DESC", (kind, uid_of(con, tg))).fetchone()
    return outbox._render(con, m)


@pytest.mark.parametrize("lost", ["reviewer", "member", "ban"])
def test_document_links_follow_the_askers_rights(env, monkeypatch, lost):
    from test_ako import HEAD, MEMBER, _jpeg, _new, _setup
    c, cfg, con, oid, _ = _setup(env, monkeypatch)
    tok = _new(c, oid)
    c.patch("/api/ako/a", headers={"X-Ako": tok}, json={"consent": True})
    fid = c.post("/api/ako/a/files?doc=cv", headers={"X-Ako": tok}, content=_jpeg()).json()["id"]
    aid = con.execute("SELECT id FROM ako_apps").fetchone()[0]
    links = [c.get(p, headers=tma(MEMBER)).json()["url"] for p in (f"/api/orgs/{oid}/ako/files/{fid}/link", f"/api/orgs/{oid}/ako/apps/{aid}/link")]
    head = c.get(f"/api/orgs/{oid}/ako/files/{fid}/link", headers=tma(HEAD)).json()["url"]
    assert all(c.get(u).status_code == 200 for u in links)
    me, boss = uid_of(con, MEMBER), uid_of(con, HEAD)
    assert c.get(links[0].replace(f"u={me}&", f"u={boss}&")).status_code == 404  # the asker is signed too
    if lost == "reviewer":
        con.execute("DELETE FROM ako_reviewers WHERE user_id = ?", (me,))
    elif lost == "member":
        con.execute("DELETE FROM org_members WHERE user_id = ?", (me,))
    else:
        con.execute("UPDATE users SET banned_at = 1 WHERE id = ?", (me,))
    assert all(c.get(u).status_code == 403 for u in links)
    assert c.get(head).status_code == 200


@pytest.mark.parametrize("lost", ["demoted", "removed", "ban"])
def test_checkin_list_link_follows_the_askers_rights(env, con, lost):
    c, _ = env
    login(c, 30, "vice"), login(c, 31, "pres")
    it_club(con, uid_of(con, 31), (uid_of(con, 30), "vice"))
    sid = checkin.new(con, "Meeting", [], 1)
    url = c.post(f"/api/screens/{sid}/csv", headers=tma(30)).json()["url"]
    assert c.get(url).status_code == 200
    con.execute({"demoted": "UPDATE org_members SET role = 'member' WHERE user_id = ?", "removed": "DELETE FROM org_members WHERE user_id = ?",
                 "ban": "UPDATE users SET banned_at = 1 WHERE id = ?"}[lost], (uid_of(con, 30),))
    assert c.get(url).status_code == 403


def test_certificate_links_follow_the_askers_rights(env, con):
    from kbtu.logic import certs
    c, _ = env
    login(c, 1, "pres"), login(c, 2, "vice")
    vice = uid_of(con, 2)
    it_club(con, uid_of(con, 1), (vice, "vice"))
    r, key, exp = {"id": 3, "org_id": 1, "at": 0}, b"k", str(logic.now() + 60)
    con.execute("INSERT INTO ako_programs (org_id, key, kind, info) VALUES (1, 'x', 'short', '{}')")
    sig = certs._sig(key, certs._bound("z", r), int(exp), vice)
    certs._check_signature(con, "z", r, exp, sig, key, vice)
    con.execute("DELETE FROM org_members WHERE user_id = ?", (vice,))
    with pytest.raises(ApiError) as e:
        certs._check_signature(con, "z", r, exp, sig, key, vice)
    assert e.value.code == "forbidden"


def test_a_club_that_hides_its_members_hides_them_in_profiles(env, con):
    c, _ = env
    for tg, name in ((1, "ann"), (2, "bob"), (3, "cat"), (4, "mod")):
        login(c, tg, name)
    ann, bob, cat = (uid_of(con, t) for t in (1, 2, 3))
    hidden, was = new_club(con, "Secret", False, cat, (ann, "member")), new_club(con, "Before", False, cat)
    con.execute("UPDATE orgs SET members_hidden = 1 WHERE id IN (?, ?)", (hidden, was))
    con.execute("INSERT INTO org_history (org_id, user_id, role, since, until) VALUES (?, ?, 'member', 0, 200000)", (was, ann))
    con.execute("INSERT INTO friendships (a, b, created_at) VALUES (?, ?, 0)", (min(ann, bob), max(ann, bob)))
    con.execute("UPDATE users SET role = 'moderator' WHERE tg_id = 4")

    def seen(tg):
        p = c.get(f"/api/users/{ann}", headers=tma(tg)).json()
        return {x["org"]["id"] for x in p["clubs"]}, {x["org"]["id"] for x in p["past"]}
    assert seen(2) == (set(), set())                 # a friend, in neither
    assert seen(1) == ({hidden}, {was})              # my own page stays whole
    assert seen(3) == ({hidden}, {was})              # the clubs' own people
    con.execute("UPDATE orgs SET members_hidden = 0 WHERE id = ?", (hidden,))
    assert seen(2) == ({hidden}, set())


def test_a_guest_sees_a_club_without_its_leaders(env, con):
    c, _ = env
    login(c, 1, "pres"), login(c, 2, "stu")
    it_club(con, uid_of(con, 1))
    assert [x["role"] for x in c.get("/api/orgs/1", headers=tma(2)).json()["leaders"]] == ["president"]
    assert c.get("/api/orgs/1", headers=tma(77)).json()["leaders"] == []


def test_an_admins_removal_takes_tags_and_requests(env, con):
    c, _ = env
    login(c, 1, "pres"), login(c, 2, "ann")
    ann = uid_of(con, 2)
    it_club(con, uid_of(con, 1), (ann, "member"))
    con.execute("INSERT INTO org_tags (id, org_id, name, color, department, created_at) VALUES (5, 1, 'SMM', '#3B6BFF', 1, 0)")
    con.execute("INSERT INTO member_tags (tag_id, user_id) VALUES (5, ?)", (ann,))
    con.execute("INSERT INTO removal_requests (org_id, user_id, by_id, ban, note, created_at) VALUES (1, ?, ?, 0, '', 0)", (ann, uid_of(con, 1)))
    logic.set_role(con, None, ann, 1, "none", "test")
    assert not con.execute("SELECT 1 FROM org_members WHERE user_id = ?", (ann,)).fetchone()
    assert not con.execute("SELECT 1 FROM member_tags").fetchone()
    assert con.execute("SELECT status FROM removal_requests").fetchone()[0] == "done"


def test_rights_lost_a_moment_ago_are_lost_under_the_lock(env, con, monkeypatch):
    """Two requests at once: the removal commits while the removed one's write waits for the lock."""
    c, _ = env
    login(c, 1, "pres"), login(c, 2, "vice")
    vice = uid_of(con, 2)
    it_club(con, uid_of(con, 1), (vice, "vice"), official=1)
    con.execute("UPDATE orgs SET top_at = 1 WHERE id = 1")
    pid = con.execute("INSERT INTO posts (org_id, author_id, audience, title, body, created_at) VALUES (1, ?, 'public', 'Hello', 'words', 0)", (vice,)).lastrowid
    con.execute("INSERT INTO rounds (id, org_id, title, closes_at, created_at) VALUES (7, 1, 'r', 9999999999, 1)")
    con.execute("INSERT INTO round_slots (id, round_id, starts_at, minutes) VALUES (5, 7, 9999999000, 15)")
    con.execute("INSERT INTO short_links (slug, org_id, kind, created_by, created_at) VALUES ('it-link', 1, 'club', ?, 0)", (vice,))
    v = Viewer(vice, "user", True)
    writes = [(newsfeed, lambda: newsfeed.create_post(con, v, 1, {"title": "News of the club", "body": "words"})),
              (newsfeed, lambda: newsfeed.update_post(con, v, pid, {"body": "changed"})),
              (newsfeed, lambda: newsfeed.hide_post(con, v, pid)),
              (logic.teams_roles, lambda: logic.teams.save_tag(con, v, 1, {"name": "New", "color": "#3B6BFF"})),
              (logic.clubs, lambda: logic.clubs.update_org(con, v, 1, {"description": "changed"})),
              (logic.clubs_setup, lambda: logic.clubs.add_link(con, v, 1, {"slug": "it-new", "kind": "club"})),
              (logic.clubs_setup, lambda: logic.clubs.drop_link(con, v, "it-link")),
              (casting_slots, lambda: casting_slots.drop_slot(con, v, 5))]
    for i, (module, write) in enumerate(writes):
        with monkeypatch.context() as m:
            racing(m, module, lambda x: x.execute("DELETE FROM org_members WHERE user_id = ?", (vice,)))
            with pytest.raises(ApiError) as e:
                write()
            assert e.value.code == "forbidden", i
        con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, 'vice', 0)", (vice,))
    assert con.execute("SELECT body FROM posts").fetchall()[0][0] == "words" and con.execute("SELECT COUNT(*) FROM posts").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM short_links").fetchone()[0] == 1 and con.execute("SELECT COUNT(*) FROM round_slots").fetchone()[0] == 1


def test_block_works_with_the_forum_off(env, con):
    import dataclasses

    from fastapi.testclient import TestClient
    _, cfg = env
    c = TestClient(app.create(dataclasses.replace(cfg, enable_forum=False)))
    login(c, 1, "ann"), login(c, 2, "bob")
    bob = uid_of(con, 2)
    assert c.post("/api/forum/blocks", headers=tma(1), json={"user": bob, "on": True}).status_code == 404
    assert c.post("/api/blocks", headers=tma(1), json={"user": bob, "on": True}).status_code == 204
    assert con.execute("SELECT blocked_id FROM blocks").fetchone()[0] == bob
    assert c.post("/api/blocks", headers=tma(1), json={"user": bob, "on": False}).status_code == 204
    assert not con.execute("SELECT 1 FROM blocks").fetchone()


def _contact(con, a, b, status="pending", ask=None):
    return con.execute("INSERT INTO contacts (from_id, to_id, ask_id, status, created_at, token) VALUES (?, ?, ?, ?, 0, 'aaaa')", (a, b, ask, status)).lastrowid


def test_a_block_takes_back_shared_contacts(env, con):
    c, _ = env
    login(c, 1, "ann"), login(c, 2, "bob")
    ann, bob = uid_of(con, 1), uid_of(con, 2)
    cid = _contact(con, bob, ann)
    assert logic.decide_contact(con, ann, cid, True, "aaaa") == "accepted"
    vb = Viewer(bob, "user", True)
    assert logic.contacts(con, vb)[0]["telegram"] and _shown(con, 2, "contact_ok")
    logic.block(con, Viewer(ann, "user", True), bob)
    assert logic.contacts(con, vb) == [] and _shown(con, 2, "contact_ok") is None  # still queued: never sent
    logic.block(con, Viewer(ann, "user", True), bob, False)
    assert logic.contacts(con, vb) == []  # an unblock gives nothing back, but a new offer can be made
    _contact(con, bob, ann)


def test_a_pending_offer_can_be_made_anew_after_an_unblock(env, con):
    c, _ = env
    login(c, 1, "ann"), login(c, 2, "bob")
    ann, bob = Viewer(uid_of(con, 1), "user", True), Viewer(uid_of(con, 2), "user", True)
    con.execute("UPDATE users SET open_projects = 1 WHERE id = ?", (ann.id,))
    logic.contact(con, bob, to=ann.id)
    logic.block(con, ann, bob.id)
    logic.block(con, ann, bob.id, False)
    assert logic.contacts(con, ann) == []
    logic.contact(con, bob, to=ann.id)
    assert [x["status"] for x in logic.contacts(con, ann)] == ["pending"] == [x["status"] for x in logic.contacts(con, bob)]


@pytest.mark.parametrize("why", ["banned", "hidden"])
def test_an_offer_dies_with_a_ban_or_a_taken_down_request(env, con, why):
    c, _ = env
    login(c, 1, "ann"), login(c, 2, "bob")
    ann, bob = uid_of(con, 1), uid_of(con, 2)
    ask = con.execute("INSERT INTO asks (user_id, kind, title, body, status, created_at, expires_at) VALUES (?, 'project', 'Help', '', 'live', 0, 9999999999)", (ann,)).lastrowid
    cid = _contact(con, bob, ann, ask=ask)
    seats.notify(con, ann, "contact_ask", f"ct:{cid}:aaaa")
    assert _shown(con, 1, "contact_ask")
    both = [Viewer(ann, "user", True), Viewer(bob, "user", True)]
    assert [len(logic.contacts(con, v)) for v in both] == [1, 1]
    con.execute("UPDATE users SET banned_at = 1 WHERE id = ?" if why == "banned" else "UPDATE asks SET status = 'hidden' WHERE id = ?", (bob if why == "banned" else ask,))
    assert _shown(con, 1, "contact_ask") is None
    assert [logic.contacts(con, v) for v in both] == [[], []]  # nor in the app's list: its Accept would be refused
    assert logic.decide_contact(con, ann, cid, True, "aaaa") is None
    assert con.execute("SELECT status FROM contacts").fetchone()[0] == "pending"
    assert logic.decide_contact(con, ann, cid, False, "aaaa") == "declined"  # a no always works


def test_friends_order_never_tells_where_a_hidden_one_goes(env, con):
    c, _ = env
    for tg, name in ((1, "ann"), (2, "bob"), (3, "cat")):
        login(c, tg, name)
    ann, bob, cat = (uid_of(con, t) for t in (1, 2, 3))
    con.execute("INSERT INTO friendships (a, b, created_at) VALUES (?, ?, 10), (?, ?, 20)", (ann, bob, ann, cat))
    it_club(con, cat)
    ev_row(con)
    con.executemany("INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at) VALUES (1, ?, 'going', ?, 0, 0)", [(ann, "A1"), (bob, "B1")])
    order = lambda: [f["person"]["id"] for f in c.get("/api/friends", headers=tma(1)).json()["friends"]]  # noqa: E731
    assert order() == [bob, cat]
    con.execute("UPDATE users SET show_going = 0 WHERE id = ?", (bob,))
    assert order() == [cat, bob]


def test_a_banned_persons_invite_link_is_gone(env, con):
    c, _ = env
    code = login(c, 1, "ann")["referrals"]["code"]
    login(c, 2, "bob")
    con.execute("UPDATE users SET banned_at = 1 WHERE tg_id = 1")
    assert c.post(f"/api/invite/{code}", headers=tma(2)).status_code == 404
    assert not con.execute("SELECT 1 FROM friendships").fetchone()


def test_a_deleted_accounts_profile_reports_close(env, con):
    c, cfg = env
    login(c, 1, "ann"), login(c, 2, "bob")
    ann = uid_of(con, 1)
    con.execute("INSERT INTO reports (target, target_id, reporter_id, reason, status, created_at) VALUES ('user', ?, ?, 'insult', 'open', 0)", (ann, uid_of(con, 2)))
    delete_now(c, cfg, tma(1))
    assert con.execute("SELECT status, resolved_at IS NOT NULL FROM reports").fetchone()[:] == ("actioned", 1)


def test_friend_notices_go_with_their_reason(env, con):
    c, _ = env
    login(c, 1, "ann"), login(c, 2, "bob")
    ann, bob = uid_of(con, 1), uid_of(con, 2)
    c.post("/api/friends/requests", headers=tma(1), json={"userId": bob})
    assert _shown(con, 2, "friend_request")
    con.execute("UPDATE users SET delete_at = 1 WHERE id = ?", (ann,))
    assert _shown(con, 2, "friend_request") is None
    con.execute("UPDATE users SET delete_at = NULL WHERE id = ?", (ann,))
    con.execute("INSERT INTO friendships (a, b, created_at) VALUES (?, ?, 0)", (ann, bob))
    it_club(con, ann)
    ev_row(con)
    seats.notify(con, bob, "friend_invite", f"fi:1:{ann}")
    assert _shown(con, 2, "friend_invite")
    con.execute("UPDATE events SET hidden_at = 1")
    assert _shown(con, 2, "friend_invite") is None


# ---------------------------------------------------------------- the pen pal and Secret Santa

@pytest.mark.parametrize("why", ["delete", "young", "staff", "block"])
def test_reveal_shows_nobody_who_was_out_by_the_day(env, monkeypatch, why):
    from test_penpal_reveal import _after, _h, _pair, _state, _vote
    c, cfg = env
    c, con, x, y = _pair(c, cfg, monkeypatch)
    _vote(c, x, True), _vote(c, y, True)
    if why == "delete":
        account.ask_delete(con, Viewer(uid_of(con, y), "user", True))
    elif why == "young":
        for born in ("2012-01-01", None):  # taking the birthday away doesn't bring the yes back
            assert c.patch("/api/me", headers=_h(y), json={"birthDate": born, "birthDateConsent": True}).status_code == 200
    elif why == "staff":
        con.execute("UPDATE students SET consent_version = 'staff' WHERE user_id = ?", (uid_of(con, y),))
    else:
        logic.block(con, Viewer(uid_of(con, y), "user", True), uid_of(con, x))
    if why in ("delete", "staff"):  # who is out may still take the yes back, never give one
        assert _vote(c, y, True).status_code == 409
    assert "other" not in _after(monkeypatch, c, x)
    assert "other" not in _state(c, y)["pair"]["reveal"]


def test_a_yes_can_be_taken_back_while_leaving(env, monkeypatch):
    from test_penpal_reveal import _pair, _vote
    c, cfg = env
    c, con, x, _ = _pair(c, cfg, monkeypatch)
    _vote(c, x, True)
    account.ask_delete(con, Viewer(uid_of(con, x), "user", True))
    assert _vote(c, x, False).json()["pair"]["reveal"]["mine"] is False


def test_a_deletion_after_the_day_takes_nothing_back(env, monkeypatch):
    from test_penpal_reveal import _after, _pair, _state, _vote, clock
    c, cfg = env
    c, con, x, y = _pair(c, cfg, monkeypatch)
    _vote(c, x, True), _vote(c, y, True)
    assert _after(monkeypatch, c, x)["other"] == f"user{y}"
    clock(monkeypatch, penpal.REVEAL_AT + 60)
    account.ask_delete(con, Viewer(uid_of(con, y), "user", True))
    logic.block(con, Viewer(uid_of(con, y), "user", True), uid_of(con, x))
    assert _state(c, x)["pair"]["reveal"]["other"] == f"user{y}"


def test_stop_waiting_never_ends_a_new_pair(env, monkeypatch):
    from test_penpal import _crowd, _on
    c, cfg = env
    c, con = _on(c, cfg, monkeypatch)
    _crowd(c, con, range(10, 14))  # paired while the waiting screen was still up
    r = c.post("/api/penpal/leave", headers=tma(10), json={"waiting": True}).json()
    assert r["pair"]["ended"] is None and con.execute("SELECT COUNT(*) FROM penpal_pairs WHERE ended_at IS NULL").fetchone()[0] == 2
    assert c.post("/api/penpal/leave", headers=tma(10)).status_code == 200  # Leave, an app opened before: no body
    assert con.execute("SELECT COUNT(*) FROM penpal_pairs WHERE ended_at IS NULL").fetchone()[0] == 1


def test_a_reported_moderator_hears_nothing(env, monkeypatch):
    from test_penpal import _crowd, _mate, _on
    c, cfg = env
    c, con = _on(c, cfg, monkeypatch)
    _crowd(c, con, range(10, 14))
    mod = _mate(con, 10)
    login(c, 30, "other")
    con.execute("UPDATE users SET role = 'moderator', can_dm = 1 WHERE tg_id IN (?, 30)", (mod,))
    assert c.post("/api/penpal/report", headers=tma(10)).status_code == 200
    assert [r[0] for r in con.execute("SELECT user_id FROM bot_outbox WHERE kind = 'penpal_reported'")] == [uid_of(con, 30)]
    pid = con.execute("SELECT id FROM penpal_pairs WHERE reported_at IS NOT NULL").fetchone()[0]
    seats.notify(con, uid_of(con, mod), "penpal_reported", f"ppr:{pid}")  # the owner's fallback (notify_staff) could still queue one
    assert _shown(con, mod, "penpal_reported") is None and _shown(con, 30, "penpal_reported")


def test_a_moderator_out_of_the_game_still_reads_no_report_of_it(env):
    from test_santa import PLAYERS, _draw, _game, _gives
    c, cfg = env
    con, eid = _game(c, cfg, 4)
    assert _draw(c, eid).status_code == 200
    gives = _gives(c, con, eid, PLAYERS[:4])
    mod = 10
    a = gives[gives[mod]]  # neither end of the reported pair is the moderator
    assert mod not in (a, gives[mod])
    con.execute("UPDATE users SET role = 'moderator' WHERE tg_id = ?", (mod,))
    con.execute("INSERT INTO santa_msgs (id, event_id, giver_id, to_id, from_giver, created_at) VALUES (-1, ?, ?, ?, 1, 0)", (eid, uid_of(con, gives[mod]), uid_of(con, a)))
    v = Viewer(uid_of(con, mod), "moderator", True)
    assert santa.reports(con, v) == []
    assert c.delete(f"/api/events/{eid}/registration", headers=tma(mod)).status_code == 200
    assert not con.execute("SELECT 1 FROM santa_people WHERE user_id = ?", (v.id,)).fetchone() and santa.reports(con, v) == []
    seats.notify(con, v.id, "santa_reported", "srp:-1")
    assert _shown(con, mod, "santa_reported") is None


# ---------------------------------------------------------------- a club's Studio

def test_a_vice_without_events_is_not_asked_to_decide(env):
    from test_team_ask import _ask, _event, _member, _pings
    from test_team_guests import _club
    c, cfg = env
    con = _club(c, cfg)
    _member(con, 10), _member(con, 11, "vice"), _member(con, 12, "vice")
    con.execute("INSERT INTO org_roles (id, org_id, name, color, level, rights, created_at) VALUES (900, 1, 'PR', '#3B6BFF', 'vice', 'posts', 0)")
    con.execute("UPDATE org_members SET role_id = 900 WHERE user_id = ?", (uid_of(con, 11),))
    eid = _event(c)
    assert _ask(c, eid, 10).status_code == 200
    assert _pings(con, "team_ask", 11) == 0 and _pings(con, "team_ask", 12) == 1
    asks = lambda tg: next(e for e in c.get("/api/orgs/1/events", headers=tma(tg)).json() if e["id"] == eid).get("teamAsks") or 0  # noqa: E731
    assert asks(11) == 0 and asks(12) == 1


def test_the_creators_studio_answers_requests_and_the_chat_filter(env):
    from test_admin_create_event import _org
    from test_admin_full import _full_setup
    c, con, ids = _full_setup(env)
    login(c, 71, "new"), login(c, 72, "old")
    new, old = uid_of(con, 71), uid_of(con, 72)
    con.execute("INSERT INTO join_requests (id, org_id, user_id, status, created_at) VALUES (5, 1, ?, 'pending', 0), (6, 2, ?, 'pending', 0)", (new, new))
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, 'member', 0)", (old,))
    con.execute("INSERT INTO removal_requests (id, org_id, user_id, ban, note, created_at) VALUES (8, 1, ?, 0, '', 0)", (old,))
    assert c.post("/api/join-requests/5/accept", headers=tma(60)).status_code == 403          # nothing lent without the header
    assert c.post("/api/join-requests/6/accept", headers=_org(60)).status_code == 403         # another club's
    assert c.post("/api/join-requests/5/accept", headers=_org(65)).status_code == 403         # another admin
    assert c.post("/api/join-requests/5/accept", headers=_org(60)).status_code == 204
    assert c.post("/api/removals/8", headers=_org(60), json={"approve": True}).status_code == 204
    assert {r[0] for r in con.execute("SELECT user_id FROM org_members WHERE org_id = 1")} >= {new} and not con.execute("SELECT 1 FROM org_members WHERE user_id = ?", (old,)).fetchone()
    # club 2's event invites club 1: answered as club 1's President, only by the invited club
    con.execute("UPDATE events SET starts_at = 9999999999 WHERE id = 2")
    con.execute("INSERT INTO event_cohosts (event_id, org_id, status, created_at) VALUES (2, 1, 'pending', 0)")
    assert c.post("/api/events/2/cohost/answer", headers=_org(60, 2), json={"yes": False}).status_code == 403
    assert c.post("/api/events/2/cohost/answer", headers=_org(60), json={"yes": False}).status_code == 200
    assert con.execute("SELECT status FROM event_cohosts").fetchone()[0] == "declined"
    # the swear filter's report opens in the lent Studio, as the role it is viewed as
    assert c.get("/api/orgs/1/chats/swear", headers=_org(60)).status_code == 200
    assert c.get("/api/orgs/1/chats/swear", headers={**_org(60), "X-Staff-Role": "member"}).status_code == 403
    log = [json.loads(r[0])["do"] for r in con.execute("SELECT data FROM audit_log WHERE action = 'staff_studio'")]
    assert "POST /api/removals/{rid}" in log


def test_the_chat_filter_takes_the_chats_right(env, monkeypatch):
    from test_chatmod import _setup
    c, cfg = env
    con, oid, _, cid, uid = _setup(c, cfg, monkeypatch, on=False)
    v = Viewer(uid(22), "user", True)
    assert logic.chatmod.target(con, v, oid, cid) == -100
    con.execute("INSERT INTO org_roles (id, org_id, name, color, level, rights, created_at) VALUES (900, ?, 'PR', '#3B6BFF', 'vice', 'posts', 0)", (oid,))
    con.execute("UPDATE org_members SET role_id = 900 WHERE user_id = ?", (v.id,))
    with pytest.raises(ApiError):
        logic.chatmod.target(con, v, oid, cid)
