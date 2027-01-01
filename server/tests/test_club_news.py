"""A club's news and meetings: the showcase, posts and their scopes, important posts, meetings and the
leaders' meeting, the club's short links."""
from __future__ import annotations

import time

from kbtu import db, logic
from helpers import env, ev_row, login, tma  # noqa: F401  (env: the fixture)


def test_showcase(env, con):
    """The showcase: up to 6 keys — achievement codes and badges as b<event id> — kept in the order picked;
    junk is dropped; the card's shelf shows only what the person actually has."""
    c, cfg = env
    ali = login(c, 41, "ali")
    A = tma(41, "Ali")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 0)")
    ev_row(con, 9, start=1700000000, badge_name="Hacker")
    con.execute("INSERT INTO registrations (event_id, user_id, status, ticket_code, checked_in_at, created_at, updated_at) VALUES (9, ?, 'going', 'ABC234', 1700000100, 0, 0)", (ali["id"],))
    con.execute("INSERT INTO achievement_grants (user_id, code, created_at) VALUES (?, 'bugs', 0)", (ali["id"],))
    me = c.patch("/api/me", headers=A, json={"showcase": ["b9", "<script>", "bugs", "regular", "b9", 5, "nope"]}).json()
    assert me["showcase"] == ["b9", "bugs", "regular"]                       # known keys, deduped, in order
    card = c.get(f"/api/users/{ali['id']}", headers=A).json()
    assert card["shelf"] == ["b9", "bugs"]                                  # "regular" isn't earned yet
    assert len(c.patch("/api/me", headers=A, json={"showcase": ["bugs"] * 3 + [f"b{i}" for i in range(10)]}).json()["showcase"]) == 6


def test_posts(env, con):
    """News: Head+ write their club's posts; only a broadcast org writes to every club member, and the bot
    tells them; the unread dot counts broadcasts until they're read; a club takes its post down; a photo must be one's own."""
    c, cfg = env
    head, mem, dmp = login(c, 51, "head"), login(c, 52, "mem"), login(c, 53, "dmp")
    H, M, D = tma(51, "Head"), tma(52, "Mem"), tma(53, "Dmp")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 1, 0)")  # posts: official (clubs.stories_open)
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, can_broadcast, created_at) VALUES (2, 'dmp', 'office', 'DMP', 'DM', 'sparkles_3d', 1, 0)")
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, 'head', 0), (1, ?, 'member', 0), (2, ?, 'head', 0)", (head["id"], mem["id"], dmp["id"]))
    post = {"title": "Hackathon teams", "body": "Sign up by Friday", "tag": "recruiting", "pinned": True}
    assert c.post("/api/orgs/1/posts", headers=M, json=post).status_code == 403                  # Head+ only
    assert c.post("/api/orgs/1/posts", headers=H, json={**post, "audience": "clubs"}).status_code == 400   # not a broadcast org
    assert c.post("/api/orgs/1/posts", headers=H, json={**post, "tag": "<b>"}).status_code == 400
    assert c.post("/api/orgs/1/posts", headers=H, json={**post, "photoId": 999}).status_code == 400
    r = c.post("/api/orgs/1/posts", headers=H, json={**post, "title": "https://t.me/+fWvpKlkKId9iMzgy"})
    assert r.status_code == 400 and r.json()["message"] == "link_title"                          # a bare link isn't a title
    p = c.post("/api/orgs/1/posts", headers=H, json=post).json()
    assert p["pinned"] and p["canDelete"] and p["photo"] is None
    assert [x["id"] for x in c.get("/api/posts?scope=subs", headers=M).json()] == [p["id"]]       # a member sees the club's post
    broadcast = {"title": "No more club reports", "audience": "clubs", "createKey": "broadcast-1"}
    b = c.post("/api/orgs/2/posts", headers=D, json=broadcast).json()
    retry = c.post("/api/orgs/2/posts", headers=D, json=broadcast)
    assert retry.status_code == 200 and retry.json()["id"] == b["id"]
    assert [r[0] for r in con.execute("SELECT kind FROM bot_outbox WHERE user_id = ?", (mem["id"],))] == ["broadcast"]
    assert c.get("/api/me", headers=M).json()["counters"]["unreadBroadcasts"] == 1
    assert c.get("/api/me", headers=D).json()["counters"]["unreadBroadcasts"] == 0               # the author has read it
    assert c.post("/api/posts/read", headers=M, json={"ids": [b["id"], "x"]}).status_code == 204
    assert c.get("/api/me", headers=M).json()["counters"]["unreadBroadcasts"] == 0
    # edit and pin (the club's Head+): text changes read "edited", a pin alone doesn't; one pinned post per club
    assert c.patch(f"/api/posts/{p['id']}", headers=M, json={"title": "Mine now"}).status_code == 403
    for bad in ({"title": "x"}, {"tag": "<b>"}, {"photoId": 999}, {"pinned": "yes"}, {}):
        assert c.patch(f"/api/posts/{p['id']}", headers=H, json=bad).status_code == 400, bad
    e = c.patch(f"/api/posts/{p['id']}", headers=H, json={"title": "Hackathon: teams of 4", "tag": None, "photoId": None}).json()
    assert (e["title"], e["tag"], e["body"], e["pinned"], e["canEdit"]) == ("Hackathon: teams of 4", None, "Sign up by Friday", True, True) and e["editedAt"]
    q = c.post("/api/orgs/1/posts", headers=H, json={"title": "Second"}).json()
    assert c.patch(f"/api/posts/{q['id']}", headers=H, json={"pinned": True}).json()["editedAt"] is None
    assert [(x["title"], x["pinned"]) for x in c.get("/api/posts?scope=subs", headers=M).json()] == [("Second", True), ("Hackathon: teams of 4", False)]
    assert c.get("/api/posts?scope=subs", headers=M).json()[0]["canEdit"] is False
    assert c.delete(f"/api/posts/{p['id']}", headers=M).status_code == 403
    assert c.delete(f"/api/posts/{p['id']}", headers=H).status_code == 204
    assert [r[0] for r in con.execute("SELECT target FROM audit_log WHERE action = 'post_hide'")] == [f"post:{p['id']}"]
    assert c.patch(f"/api/posts/{p['id']}", headers=H, json={"title": "Back?"}).status_code == 404
    assert [x["title"] for x in c.get("/api/posts?scope=subs", headers=M).json()] == ["Second"]


def test_post_reactions_visibility(env, con):
    """Reactions respect a post's audience and its club's visibility."""
    c, cfg = env
    pres = login(c, 61, "pres")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at, official) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 0, 1)")
    for pid, aud in ((1, "public"), (3, "clubs")):
        con.execute("INSERT INTO posts (id, org_id, author_id, audience, title, body, created_at) VALUES (?, 1, ?, ?, 'T', 'B', 0)", (pid, pres["id"], aud))
    login(c, 62, "ali")
    react = lambda pid: c.put(f"/api/posts/{pid}/reactions/fire", headers=tma(62)).status_code  # noqa: E731
    assert react(1) == 200 and react(3) == 404             # a members-only broadcast doesn't leak through its reactions
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) SELECT 1, id, 'member', 0 FROM users WHERE tg_id = 62")
    assert react(3) == 200                                 # a club member reacts to it as before
    con.execute("UPDATE orgs SET status = 'hidden' WHERE id = 1")
    assert react(1) == 404                                 # nor a hidden club's post


def test_meetings(env, con):
    """Studio part 2: a meeting the whole club (or a tag) is expected at. Everyone expected hears; "can't" needs a
    reason; Head+ see the answers and who came; the door lists everyone expected and
    lets in someone who came anyway; others don't see it."""
    c, cfg = env
    pres, head, mem, mem2, out = login(c, 80, "pres"), login(c, 81, "head"), login(c, 82, "mem"), login(c, 83, "mem2"), login(c, 84, "out")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 0)")
    con.executemany("INSERT INTO org_members (org_id, user_id, role, joined_at, probation) VALUES (1, ?, ?, 0, ?)",
                    [(pres["id"], "president", 0), (head["id"], "head", 0), (mem["id"], "member", 1), (mem2["id"], "member", 1)])
    con.execute("INSERT INTO org_tags (id, org_id, name, color, created_at) VALUES (5, 1, 'SMM', '#FF4FA3', 0)")
    con.execute("INSERT INTO member_tags (tag_id, user_id) VALUES (5, ?)", (mem2["id"],))
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (2, 'art', 'club', 'Art', 'A', 'art_3d', 0)")
    con.execute("INSERT INTO org_tags (id, org_id, name, color, created_at) VALUES (6, 2, 'Other', '#FF4FA3', 0)")  # another club's tag
    H = tma(81, "Head")
    start = int(time.time()) + 3600
    body = {"title": "Weekly sync", "place": "305", "startsAt": start, "endsAt": start + 3600, "emoji": "laptop_3d", "color": "#3B6BFF",
            "seats": None, "visibility": "members", "meeting": True}
    for bad in ({"visibility": "public"}, {"seats": 10}, {"meetingTag": 6}, {"price": 1000, "payToName": "IT Club", "payPhone": "+77010000000"}):
        assert c.post("/api/orgs/1/events", headers=H, json={**body, **bad}).status_code in (400, 403), bad
    ev = c.post("/api/orgs/1/events", headers=H, json=body).json()
    assert ev["meeting"] is True and ev["meetingTag"] is None
    c.post(f"/api/events/{ev['id']}/publish", headers=H)
    invited = {r[0] for r in con.execute("SELECT user_id FROM bot_outbox WHERE kind = 'meeting_invite'")}
    assert invited == {pres["id"], mem["id"], mem2["id"]}                        # everyone but the one who published
    assert c.get(f"/api/events/{ev['id']}", headers=tma(84)).json()["message"] == "members_only"  # not their club: whose it is
    M, M2 = tma(82, "Mem"), tma(83, "Mem2")
    assert c.post(f"/api/events/{ev['id']}/decline", headers=M, json={}).json()["message"] == "note"   # why, please
    assert c.post(f"/api/events/{ev['id']}/decline", headers=M, json={"note": "Exam  at 6"}).json()["my"]["note"] == "Exam at 6"
    assert c.post(f"/api/events/{ev['id']}/registration", headers=M2, json={}).json()["my"]["status"] == "going"
    assert c.get(f"/api/events/{ev['id']}/meeting", headers=M2).status_code == 403                  # Head+ only
    ans = {a["person"]["id"]: a for a in c.get(f"/api/events/{ev['id']}/meeting", headers=H).json()}
    assert (ans[mem["id"]]["answer"], ans[mem["id"]]["note"]) == ("no", "Exam at 6") and ans[mem2["id"]]["answer"] == "yes"
    assert ans[pres["id"]]["answer"] == "none" and "probation" not in ans[pres["id"]]
    assert ans[mem["id"]]["probation"] and not ans[head["id"]]["probation"]
    door = {d["person"]["id"] for d in c.get(f"/api/events/{ev['id']}/door", headers=H).json()}
    assert door == {pres["id"], head["id"], mem["id"], mem2["id"]}                                    # everyone expected
    # it happens: mem said no but came; mem2 said yes and didn't; the door lets mem in by name
    con.execute("UPDATE events SET starts_at = ?, ends_at = ? WHERE id = ?", (int(time.time()) - 600, int(time.time()) + 600, ev["id"]))
    assert c.post(f"/api/events/{ev['id']}/checkin", headers=H, json={"userId": mem["id"]}).json()["result"] == "ok"
    con.execute("UPDATE events SET starts_at = ?, ends_at = ? WHERE id = ?", (int(time.time()) - 7200, int(time.time()) - 3600, ev["id"]))
    ans = {a["person"]["id"]: a for a in c.get(f"/api/events/{ev['id']}/meeting", headers=H).json()}
    assert ans[mem["id"]]["came"] and not ans[mem2["id"]]["came"]
    assert ans[mem["id"]]["note"] == "Exam at 6"                     # said no (why), came: the reason stays (codex ideas2 3)
    # a tag's meeting expects only the tag's people
    tagged = c.post("/api/orgs/1/events", headers=H, json={"seats": None, **body, "meetingTag": 5, "startsAt": start + 86400, "endsAt": start + 90000}).json()
    c.post(f"/api/events/{tagged['id']}/publish", headers=H)
    assert {r[0] for r in con.execute("SELECT user_id FROM bot_outbox WHERE kind = 'meeting_invite' AND ref = ?", (f"mi:{tagged['id']}",))} == {mem2["id"]}
    assert [a["person"]["id"] for a in c.get(f"/api/events/{tagged['id']}/meeting", headers=H).json()] == [mem2["id"]]


def test_leaders_meeting(env, con):
    """A leaders meeting: only an oversight org makes one; it invites every club's leaders from the chosen role up
    (the bot at once); they answer yes or no; DMP sees the answers per club; nobody else sees the event."""
    c, cfg = env
    dmp, pres, vice, mem = login(c, 80, "dmp"), login(c, 81, "pres"), login(c, 82, "vice"), login(c, 83, "mem")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, can_oversee, created_at) VALUES (9, 'dmp', 'office', 'DMP', 'D', 'trophy_3d', 1, 0)")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 0)")
    con.executemany("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, ?, 0)", [(9, dmp["id"], "head"), (1, pres["id"], "president"), (1, vice["id"], "vice"), (1, mem["id"], "member")])
    D, P, V, M = tma(80, "Dmp"), tma(81, "Pres"), tma(82, "Vice"), tma(83, "Mem")
    body = {"seats": None, "title": "Leaders meeting", "place": "305", "startsAt": int(time.time()) + 86400, "emoji": "trophy_3d", "color": "#3B6BFF",
            "visibility": "leaders", "leadersFrom": "vice"}
    assert c.post("/api/orgs/1/events", headers=P, json=body).status_code == 400              # not an oversight org
    e = c.post("/api/orgs/9/events", headers=D, json=body).json()
    c.post(f"/api/events/{e['id']}/publish", headers=D)
    asked = sorted(r[0] for r in con.execute("SELECT user_id FROM bot_outbox WHERE kind = 'leaders_invite'"))
    assert asked == sorted([pres["id"], vice["id"]])                                             # from Vice up
    assert [x["id"] for x in c.get("/api/events", headers=P).json()] == [e["id"]] and c.get("/api/events", headers=M).json() == []
    c.post(f"/api/events/{e['id']}/registration", headers=P)
    assert c.post(f"/api/events/{e['id']}/decline", headers=V).json()["my"]["status"] == "cancelled"
    answers = c.get(f"/api/events/{e['id']}/leaders", headers=D).json()
    assert [(a["org"]["id"], sorted(p["answer"] for p in a["people"])) for a in answers] == [(1, ["no", "yes"])]
    assert c.get(f"/api/events/{e['id']}/leaders", headers=P).status_code == 403


def test_important_post(env, con):
    """An "Important" post: Vice+ write it; the club's members (not the author) hear it from the bot, one
    such message a day per club at most; other labels message nobody."""
    from kbtu import outbox
    c, cfg = env
    vice, head, mem = login(c, 61, "vice"), login(c, 62, "head"), login(c, 63, "mem")
    V, H = tma(61, "Vice"), tma(62, "Head")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 1, 0)")
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, 'vice', 0), (1, ?, 'head', 0), (1, ?, 'member', 0)",
                (vice["id"], head["id"], mem["id"]))
    con.commit()
    sent = lambda: sorted(r[0] for r in con.execute("SELECT user_id FROM bot_outbox WHERE kind = 'important'"))  # noqa: E731
    post = {"title": "Meeting moved to 305", "body": "", "tag": "important"}
    assert c.post("/api/orgs/1/posts", headers=H, json=post).status_code == 403            # Head can't
    pid = c.post("/api/orgs/1/posts", headers=H, json={**post, "tag": "news"}).json()["id"]
    assert sent() == []                                                                    # a plain post is silent
    assert c.patch(f"/api/posts/{pid}", headers=H, json={"tag": "important"}).status_code == 403
    c.post("/api/orgs/1/posts", headers=V, json=post)
    assert sent() == sorted([head["id"], mem["id"]])
    c.post("/api/orgs/1/posts", headers=V, json={**post, "title": "And again"})
    assert len(sent()) == 2                                                                # once a day per club
    m = con.execute("SELECT b.*, u.lang FROM bot_outbox b JOIN users u ON u.id = b.user_id WHERE b.kind = 'important' AND b.user_id = ?", (mem["id"],)).fetchone()
    text, button, start = outbox._render(con, m)
    assert "IT Club" in text and "Meeting moved to 305" in text and start == "news"


def test_club_short_links(env, con):
    """A5: a club's slug comes from its name (Cyrillic in Latin letters, unique, never the app's own paths); only the
    President changes it; kbtu.sow.kz/<slug> opens the club in the bot."""
    c, cfg = env
    pres, vice = login(c, 90, "pres"), login(c, 91, "vice")
    with db.tx(con):
        a = logic.create_org(con, None, "\u0428\u0430\u0445\u043c\u0430\u0442\u043d\u044b\u0439 \u043a\u043b\u0443\u0431", "SK", "trophy_3d", False)
        b = logic.create_org(con, None, "\u0428\u0430\u0445\u043c\u0430\u0442\u043d\u044b\u0439  \u041a\u043b\u0443\u0431!", "SK", "trophy_3d", False)
        x = logic.create_org(con, None, "API", "A", "trophy_3d", False)
        old = con.execute("INSERT INTO orgs (slug, kind, name, short, emoji, created_at) VALUES ('club7', 'club', 'Open Mic', 'OM', 'trophy_3d', 0)").lastrowid
    slug = lambda oid: con.execute("SELECT slug FROM orgs WHERE id = ?", (oid,)).fetchone()[0]  # noqa: E731
    assert (slug(a), slug(b), slug(x)) == ("shahmatnyiklub", "shahmatnyiklub2", "api2")
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, 'president', 0), (?, ?, 'vice', 0)", (a, pres["id"], a, vice["id"]))
    P = tma(90, "Pres")
    assert c.patch(f"/api/orgs/{a}", headers=tma(91, "Vice"), json={"slug": "chess"}).status_code == 403   # the President's
    assert c.patch(f"/api/orgs/{a}", headers=P, json={"slug": "exit"}).status_code == 400                  # the app's own
    assert c.patch(f"/api/orgs/{a}", headers=P, json={"slug": "Ch-ess"}).status_code == 400
    assert c.patch(f"/api/orgs/{a}", headers=P, json={"slug": "club7"}).status_code == 409
    assert c.patch(f"/api/orgs/{a}", headers=P, json={"slug": "Chess"}).json()["slug"] == "chess"
    r = c.get("/Chess", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"].endswith(f"?startapp=cl_{a}")
    assert c.get("/shahmatnyiklub", follow_redirects=False).headers["location"].endswith(f"cl_{a}")  # the old bio still works
    assert logic.orgnames.slug_for(con, "Shahmatnyi klub") == "shahmatnyiklub3"                 # and nobody else takes it
    assert c.get("/nosuchclub", follow_redirects=False).status_code == 200                              # the app itself
    assert c.get("/exit", follow_redirects=False).headers["location"].endswith("startapp=exit")


def test_custom_short_links(env, con):
    """A club's Vice+ makes kbtu.sow.kz/<slug> for the club, one of its published events or its round, never outside the
    app; names are first come, first served across club slugs and links, never the app's own; DMP's admin revokes any."""
    c, cfg = env
    ids = {n: login(c, i, n)["id"] for i, n in ((20, "pres"), (21, "vice"), (22, "head"), (23, "other"), (24, "boss"))}
    H = {n: tma(i, n.title()) for i, n in ((20, "pres"), (21, "vice"), (22, "head"), (23, "other"), (24, "boss"))}
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 0)")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (2, 'chess', 'club', 'Chess', 'CH', 'trophy_3d', 0)")
    con.executemany("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, ?, 0)",
                    [(1, ids["pres"], "president"), (1, ids["vice"], "vice"), (1, ids["head"], "head"), (2, ids["other"], "president")])
    con.execute("UPDATE users SET role = 'admin' WHERE id = ?", (ids["boss"],))
    start = int(time.time()) + 3600
    ev = c.post("/api/orgs/1/events", headers=H["pres"], json={"seats": None, "title": "Hack night", "place": "305", "startsAt": start, "endsAt": start + 7200,
                                                                "emoji": "laptop_3d", "color": "#3B6BFF"}).json()
    add = lambda who, body, org=1: c.post(f"/api/orgs/{org}/links", headers=H[who], json=body)  # noqa: E731
    assert add("head", {"slug": "join-it", "kind": "club"}).status_code == 403                  # Vice and above
    assert add("other", {"slug": "join-it", "kind": "club"}).status_code == 403                 # someone else's club
    assert add("vice", {"slug": "hack", "kind": "event", "eventId": ev["id"]}).status_code == 400  # a draft
    c.post(f"/api/events/{ev['id']}/publish", headers=H["pres"])
    other = c.post("/api/orgs/2/events", headers=H["other"], json={"seats": None, "title": "Blitz", "place": "305", "startsAt": start, "endsAt": start + 60,
                                                                    "emoji": "trophy_3d", "color": "#3B6BFF"}).json()
    c.post(f"/api/events/{other['id']}/publish", headers=H["other"])
    assert add("vice", {"slug": "blitz", "kind": "event", "eventId": other["id"]}).status_code == 400  # another club's event
    for bad in ("a", "-it", "it-", "i--t", "\u0430\u0431\u0432", "x" * 33, "it/../x", "https://evil.example"):
        assert add("vice", {"slug": bad, "kind": "club"}).status_code == 400, bad
    assert add("vice", {"slug": "evil", "kind": "url", "url": "https://evil.example"}).status_code == 400  # only into the app
    for taken in ("admin", "api", "login", "assets", "static", "privacy", "chess"):              # the app's own, a club's slug
        assert add("vice", {"slug": taken, "kind": "club"}).json()["message"] == "taken", taken
    assert add("vice", {"slug": "Join-IT", "kind": "club"}).status_code == 200
    assert add("vice", {"slug": "hack-night", "kind": "event", "eventId": ev["id"]}).status_code == 200
    got = add("pres", {"slug": "it-casting", "kind": "round"}).json()
    assert {(x["slug"], x["kind"], x["eventTitle"]) for x in got} == {("join-it", "club", None), ("hack-night", "event", "Hack night"), ("it-casting", "round", None)}
    assert add("other", {"slug": "join-it", "kind": "club"}, 2).json()["message"] == "taken"   # first come, first served
    assert c.patch("/api/orgs/2", headers=H["other"], json={"slug": "hacknight"}).status_code == 200
    assert add("vice", {"slug": "hacknight", "kind": "club"}).json()["message"] == "taken"      # nor a club's slug
    assert logic.orgnames.slug_for(con, "Join") == "join" and not logic._slug_free(con, "join-it", None)
    assert c.get("/api/orgs/1/links", headers=H["head"]).status_code == 403
    go = lambda p: c.get(p, follow_redirects=False).headers.get("location", "")  # noqa: E731
    assert go("/join-it").endswith("?startapp=cl_1") and go("/HACK-NIGHT").endswith(f"?startapp=ev_{ev['id']}") and go("/it-casting").endswith("?startapp=rc_1")
    assert go("/it").endswith("?startapp=cl_1")                                                   # the club's slug as before
    # its own Vice takes one down; another club can't; the admin revokes any, and the log says which
    assert c.delete("/api/links/join-it", headers=H["other"]).status_code == 403
    assert c.delete("/api/links/join-it", headers=H["vice"]).status_code == 204
    assert go("/join-it").endswith("?startapp=cl_1")                                             # its posters open the club now
    assert add("other", {"slug": "join-it", "kind": "club"}, 2).json()["message"] == "taken"   # never another club's
    assert "it-casting" in next(o for o in c.get("/api/admin/orgs", headers=H["boss"]).json() if o["id"] == 1)["shortLinks"]
    assert c.delete("/api/links/it-casting", headers=H["boss"]).status_code == 204
    assert c.delete("/api/links/it-casting", headers=H["boss"]).status_code == 404
    assert [r[0] for r in con.execute("SELECT action FROM audit_log WHERE action LIKE 'link_%' ORDER BY id")] == ["link_create"] * 3 + ["link_delete", "link_revoke"]
    # a deleted event takes its link along; a hidden club's links lead nowhere
    con.execute("UPDATE orgs SET status = 'hidden' WHERE id = 1")
    assert c.get("/hack-night", follow_redirects=False).status_code == 200
    con.execute("DELETE FROM events WHERE id = ?", (ev["id"],))
    assert not con.execute("SELECT 1 FROM short_links WHERE slug = 'hack-night'").fetchone()
    # an event deleted in the app keeps its link's name for its club, which may take it again
    con.execute("UPDATE orgs SET status = 'active' WHERE id = 1")
    ev2 = c.post("/api/orgs/1/events", headers=H["pres"], json={"seats": None, "title": "Draft", "place": "305", "startsAt": start, "endsAt": start + 60,
                                                                 "emoji": "laptop_3d", "color": "#3B6BFF"}).json()
    c.post(f"/api/events/{ev2['id']}/publish", headers=H["pres"])
    assert add("vice", {"slug": "draft-ev", "kind": "event", "eventId": ev2["id"]}).status_code == 200
    con.execute("UPDATE events SET status = 'cancelled' WHERE id = ?", (ev2["id"],))
    assert c.delete(f"/api/events/{ev2['id']}", headers=H["pres"]).status_code in (200, 204)
    assert add("other", {"slug": "draft-ev", "kind": "club"}, 2).json()["message"] == "taken"
    assert add("vice", {"slug": "draft-ev", "kind": "club"}).status_code == 200
    assert logic.kz_phone("\u0667\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668") is None    # Arabic-Indic digits
    assert logic.kz_phone("+7 701 234 56 7") is None and logic.kz_phone("701 234 56 78") == "+77012345678"
    assert logic.kz_phone("8 (701) 234-56-78") == logic.kz_phone("+7 701 234 5678") == "+77012345678"


def test_posts_scope_non_ascii_digit(env):
    """6: "org:" and a superscript two passed isdigit() and then broke int(): a 500. Now a 400, as any bad scope."""
    c, _ = env
    login(c, 1, "ann")
    assert c.get("/api/posts?scope=org:%C2%B2", headers=tma(1)).status_code == 400
    assert c.get("/api/posts?scope=org:%D9%A3", headers=tma(1)).status_code == 400  # an Arabic-Indic three
    assert c.get("/api/posts?scope=org:" + "9" * 30, headers=tma(1)).status_code == 400  # past SQLite's integers
    assert c.get("/api/posts?scope=all", headers=tma(1)).status_code == 200


def test_news_ranks_fresh_videos_and_mixes_clubs(env, con):
    """News (scope all) is ranked, not by time alone: a video outranks a post of its age, and one busy club's posts
    never run in a row while another club has some (logic.newsfeed.rank)."""
    c, _ = env
    login(c, 61, "ann")
    for oid in (1, 2):
        con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at) VALUES (?, ?, 'club', ?, 'C', 'laptop_3d', 1, 0)",
                    (oid, f"c{oid}", f"Club {oid}"))
    t = logic.core.now()
    for pid, oid, title, ago in ((1, 1, "Busy 1", 60), (2, 1, "Busy 2", 120), (3, 1, "Busy 3", 180), (4, 2, "Text", 7200), (5, 2, "Video", 7260)):
        con.execute("INSERT INTO posts (id, org_id, audience, title, body, created_at) VALUES (?, ?, 'public', ?, '', ?)", (pid, oid, title, t - ago))
    con.execute("INSERT INTO tt_videos (video_id, org_id, handle, post_id, published_at) VALUES ('7300000000000000001', 2, 'club', 5, 0)")
    assert [p["title"] for p in c.get("/api/posts?scope=all", headers=tma(61)).json()] == ["Busy 1", "Video", "Busy 2", "Text", "Busy 3"]


def test_older_videos_come_after_a_busy_news(env, con):
    """A channel busy enough to fill News pushes no club video out of the app: the newest ones follow its top 100, each once,
    and one taken down is in neither."""
    c, _ = env
    login(c, 61, "ann")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at) VALUES (1, 'c1', 'club', 'Club 1', 'C', 'laptop_3d', 1, 0)")
    t = logic.core.now()
    con.executemany("INSERT INTO posts (id, org_id, audience, title, body, created_at) VALUES (?, 1, 'public', ?, '', ?)",
                    [(n, f"Busy {n}", t - n) for n in range(1, 451)] + [(900 + n, f"Video {n}", t - n * 86400) for n in range(30)])
    con.executemany("INSERT INTO tt_videos (video_id, org_id, handle, post_id, published_at) VALUES (?, 1, 'club', ?, 0)",
                    [(f"73000000000000000{n:02d}", 900 + n) for n in range(30)])
    con.execute("UPDATE posts SET hidden_at = ? WHERE id = 902", (t,))
    got = [p["title"] for p in c.get("/api/posts?scope=all", headers=tma(61)).json()]
    assert len(got) == len(set(got)) == 100 + logic.newsfeed.MORE_VIDEOS
    assert "Video 0" in got[:100] and got[100:] == [f"Video {n}" for n in range(1, 22) if n != 2]


def test_hidden_club_sends_no_post(env, con):
    """A club the admin hid keeps its team, but neither a new post nor a bot message already queued goes out."""
    from kbtu import outbox
    c, cfg = env
    vice, mem = login(c, 61, "vice"), login(c, 63, "mem")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 1, 0)")
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, 'vice', 0), (1, ?, 'member', 0)", (vice["id"], mem["id"]))
    con.commit()
    post = {"title": "Meeting moved to 305", "body": "", "tag": "important"}
    assert c.post("/api/orgs/1/posts", headers=tma(61, "Vice"), json=post).status_code == 200
    m = con.execute("SELECT b.*, u.lang FROM bot_outbox b JOIN users u ON u.id = b.user_id WHERE b.kind = 'important' AND b.user_id = ?", (mem["id"],)).fetchone()
    assert outbox._render(con, m) is not None
    con.execute("UPDATE orgs SET status = 'hidden' WHERE id = 1")
    assert outbox._render(con, m) is None                                                  # queued: quiet now
    assert c.post("/api/orgs/1/posts", headers=tma(61, "Vice"), json={**post, "title": "Again"}).status_code == 404
