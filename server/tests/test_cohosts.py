"""Co-hosted events (logic/cohosts.py; the review: .claude/reports/cohost-review.md): the invite, the answer, ending
it; nothing public before the yes; the co-host's event team at the door but nowhere else; one message per follower and
the weekly limit for both clubs; a plain member's rights; account deletion."""
from __future__ import annotations

import time

from kbtu import db, logic, outbox
from test_core import delete_now, env, login, set_clock, tma  # noqa: F401  (env is a fixture)

EV = {"place": "Atrium", "emoji": "crown_3d", "color": "#3B6BFF", "seats": 50}
HOST, CO, CO_HEAD, CO_MEMBER, FAN, BOTH, OTHER = 20, 21, 22, 23, 30, 31, 32


def _clubs(c, cfg, official=True):
    """Crystal (President tg 20, the host) and JCC (President 21, Head 22, Member 23); fan 30 follows JCC, 31 both."""
    for uid, name in ((HOST, "host"), (CO, "pres"), (CO_HEAD, "head"), (CO_MEMBER, "memb"), (FAN, "fan"), (BOTH, "both"), (OTHER, "other")):
        login(c, uid, name)
    con = db.connect(cfg.db_path)
    uid = lambda tg: con.execute("SELECT id FROM users WHERE tg_id = ?", (tg,)).fetchone()[0]  # noqa: E731
    host = logic.create_org(con, None, "Crystal", "CR", "crown_3d", official)
    co = logic.create_org(con, None, "JCC", "JC", "crown_3d", official)
    logic.set_role(con, None, uid(HOST), host, "president", "test")
    for tg, role in ((CO, "president"), (CO_HEAD, "head"), (CO_MEMBER, "member")):
        logic.set_role(con, None, uid(tg), co, role, "test")
    for tg, o in ((FAN, co), (BOTH, co), (BOTH, host)):
        assert c.put(f"/api/orgs/{o}/subscription", headers=tma(tg)).status_code == 200
    return con, host, co


def _event(c, host, publish=True, **kw):
    e = c.post(f"/api/orgs/{host}/events", headers=tma(HOST), json={"seats": None, **EV, "title": "Anime Quiz", "startsAt": logic.core.now() + 86400, **kw}).json()
    return c.post(f"/api/events/{e['id']}/publish", headers=tma(HOST)).json() if publish else e


def test_invite_accept_decline_leave(env):
    c, cfg = env
    con, host, co = _clubs(c, cfg)
    e = _event(c, host)
    eid = e["id"]
    invite = lambda who=HOST, org=co: c.put(f"/api/events/{eid}/cohost", headers=tma(who), json={"orgId": org})  # noqa: E731
    assert invite(org=host).status_code == 400  # not ourselves
    assert invite(who=CO).status_code == 403  # the co-host can't invite itself in
    r = invite()
    assert r.status_code == 200 and r.json()["cohost"]["status"] == "pending" and r.json()["coHost"] is None
    assert invite().status_code == 409  # one co-host
    told = con.execute("SELECT u.tg_id FROM bot_outbox b JOIN users u ON u.id = b.user_id WHERE b.kind = 'cohost_invite'").fetchall()
    assert [t[0] for t in told] == [CO]  # its President (and Vices), not the Head or a Member
    row = dict(con.execute("SELECT * FROM bot_outbox WHERE kind = 'cohost_invite'").fetchone()) | {"lang": "en"}
    text, _, start = outbox._render(con, row)
    assert "Crystal" in text and "JCC" in text and "Anime Quiz" not in text and "Atrium" not in text and start == f"st_{co}"  # no words of the host's draft
    # the co-host's Head can't answer; its President sees it in Studio and declines
    assert c.get(f"/api/orgs/{co}/cohosts", headers=tma(CO_HEAD)).status_code == 403
    assert c.post(f"/api/events/{eid}/cohost/answer", headers=tma(CO_HEAD), json={"yes": True}).status_code == 404
    assert [x["event"]["id"] for x in c.get(f"/api/orgs/{co}/cohosts", headers=tma(CO)).json()] == [eid]
    assert c.post(f"/api/events/{eid}/cohost/answer", headers=tma(CO), json={"yes": False}).json() == []
    assert c.get(f"/api/events/{eid}", headers=tma(HOST)).json()["cohost"]["status"] == "declined"
    assert invite().status_code == 409  # never asked twice for one event
    # another event: accepted, then the co-host leaves; the host may invite again and then removes
    eid = _event(c, host)["id"]
    assert invite().status_code == 200
    assert c.post(f"/api/events/{eid}/cohost/answer", headers=tma(CO), json={"yes": True}).status_code == 200
    assert c.post(f"/api/events/{eid}/cohost/answer", headers=tma(CO), json={"yes": True}).status_code == 409  # answered
    assert c.get(f"/api/events/{eid}", headers=tma(OTHER)).json()["coHost"]["id"] == co
    assert c.delete(f"/api/events/{eid}/cohost", headers=tma(CO_HEAD)).status_code == 403  # a Head can't leave for the club
    assert c.delete(f"/api/events/{eid}/cohost", headers=tma(CO)).status_code == 204
    assert c.get(f"/api/events/{eid}", headers=tma(OTHER)).json()["coHost"] is None
    left = con.execute("SELECT u.tg_id FROM bot_outbox b JOIN users u ON u.id = b.user_id WHERE b.kind = 'cohost_left'").fetchall()
    assert [t[0] for t in left] == [HOST]  # the host club's leaders now
    assert invite().status_code == 200
    c.post(f"/api/events/{eid}/cohost/answer", headers=tma(CO), json={"yes": True})
    assert c.delete(f"/api/events/{eid}/cohost", headers=tma(HOST)).status_code == 204
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'cohost_removed'").fetchone()[0] == 1
    # only on a public event; and a co-hosted one stays public
    team = _event(c, host, visibility="members")
    assert c.put(f"/api/events/{team['id']}/cohost", headers=tma(HOST), json={"orgId": co}).status_code == 400
    assert invite().status_code == 200
    body = {"seats": None, **EV, "title": "Anime Quiz", "startsAt": logic.core.now() + 86400, "visibility": "members"}
    assert c.patch(f"/api/events/{eid}", headers=tma(HOST), json=body).status_code == 400


def test_pending_shows_nowhere(env):
    """Until the yes the co-host's name is nowhere: the card, its page's list, the counts, the followers."""
    c, cfg = env
    con, host, co = _clubs(c, cfg)
    eid = _event(c, host)["id"]
    c.put(f"/api/events/{eid}/cohost", headers=tma(HOST), json={"orgId": co})
    assert c.get(f"/api/events/{eid}", headers=tma(OTHER)).json()["coHost"] is None
    assert c.get(f"/api/events/{eid}", headers=tma(OTHER)).json()["cohost"] is None  # the host's view only
    assert eid not in [x["id"] for x in c.get("/api/events", headers=tma(OTHER), params={"org": co}).json()]
    assert next(o for o in c.get("/api/orgs", headers=tma(OTHER)).json() if o["id"] == co)["upcoming"] == 0
    assert con.execute("SELECT COUNT(*) FROM bot_outbox b JOIN users u ON u.id = b.user_id WHERE b.kind = 'new_event' AND u.tg_id = ?", (FAN,)).fetchone()[0] == 0
    c.post(f"/api/events/{eid}/cohost/answer", headers=tma(CO), json={"yes": True})
    assert c.get(f"/api/events/{eid}", headers=tma(OTHER)).json()["coHost"]["name"] == "JCC"
    assert eid in [x["id"] for x in c.get("/api/events", headers=tma(OTHER), params={"org": co}).json()]
    assert c.get("/api/events", headers=tma(OTHER)).json()[0]["coHost"]["id"] == co  # Afisha's shared card, at once
    con.execute("UPDATE orgs SET status = 'archived' WHERE id = ?", (co,))
    assert c.get(f"/api/events/{eid}", headers=tma(OTHER)).json()["coHost"] is None  # an archived co-host is gone


def test_cohost_can_scan_but_not_run(env):
    """The co-host's event team works the door and reads the list (no receipts, no CSV); never edits, prices, seats,
    cancels or deletes. Its plain Member sees it in Studio and nothing more."""
    c, cfg = env
    con, host, co = _clubs(c, cfg)
    eid = _event(c, host)["id"]
    c.put(f"/api/events/{eid}/cohost", headers=tma(HOST), json={"orgId": co})
    assert c.get(f"/api/events/{eid}/attendees", headers=tma(CO)).status_code == 403  # pending: nothing yet
    c.post(f"/api/events/{eid}/cohost/answer", headers=tma(CO), json={"yes": True})
    code = c.post(f"/api/events/{eid}/registration", headers=tma(OTHER), json={}).json()["my"]["ticketCode"]
    con.execute("UPDATE events SET starts_at = ? WHERE id = ?", (logic.core.now() + 600, eid))
    for who in (CO, CO_HEAD):
        assert c.get(f"/api/events/{eid}/attendees", headers=tma(who)).status_code == 200
        assert c.get(f"/api/events/{eid}/door", headers=tma(who)).status_code == 200
    assert c.post(f"/api/events/{eid}/checkin", headers=tma(CO_HEAD), json={"code": code}).json()["result"] == "ok"
    # the list for the co-host: short names, no answers; a change of time tells its leaders once
    # Populate real saved answers: a null assertion on an unanswered registration would not test redaction.
    con.execute("UPDATE registrations SET answers = ? WHERE event_id = ?", ('[{"q":"Building","a":"A"}]', eid))
    assert c.get(f"/api/events/{eid}/attendees", headers=tma(HOST)).json()[0]["answers"] == [{"q": "Building", "a": "A"}]
    a = c.get(f"/api/events/{eid}/attendees", headers=tma(CO)).json()[0]
    assert a["fullName"] == "Other T" and a["answers"] is None and a["receipt"] is None
    body = {"seats": None, **EV, "title": "Anime Quiz", "startsAt": logic.core.now() + 7200}
    assert c.patch(f"/api/events/{eid}", headers=tma(HOST), json=body).status_code == 200
    assert c.patch(f"/api/events/{eid}", headers=tma(HOST), json={"seats": None, **body, "startsAt": body["startsAt"] + 60}).status_code == 200
    told = con.execute("SELECT u.tg_id FROM bot_outbox b JOIN users u ON u.id = b.user_id WHERE b.kind = 'cohost_changed'").fetchall()
    assert [t[0] for t in told] == [CO]
    assert c.post(f"/api/events/{eid}/attendees/export", headers=tma(CO)).status_code == 403
    body = {"seats": None, **EV, "title": "Taken over", "startsAt": logic.core.now() + 86400}
    for r in (c.patch(f"/api/events/{eid}", headers=tma(CO), json={**body, "price": 5000, "payToName": "Me", "payPhone": "87011234567"}),
              c.patch(f"/api/events/{eid}", headers=tma(CO), json=body), c.post(f"/api/events/{eid}/seats", headers=tma(CO), json={"add": 5}),
              c.post(f"/api/events/{eid}/cancel", headers=tma(CO)), c.delete(f"/api/events/{eid}", headers=tma(CO)),
              c.post(f"/api/events/{eid}/updates", headers=tma(CO), json={"body": "hello all"}),
              c.post(f"/api/events/{eid}/place", headers=tma(CO), json={"place": "101"}),
              c.put(f"/api/events/{eid}/cohost", headers=tma(CO), json={"orgId": co})):
        assert r.status_code == 403, (r.request.method, r.request.url, r.text)
    assert c.get(f"/api/events/{eid}", headers=tma(OTHER)).json()["title"] == "Anime Quiz"
    # a plain member of the co-host: no door, no list
    for r in (c.get(f"/api/events/{eid}/attendees", headers=tma(CO_MEMBER)), c.get(f"/api/events/{eid}/door", headers=tma(CO_MEMBER)),
              c.post(f"/api/events/{eid}/checkin", headers=tma(CO_MEMBER), json={"code": code})):
        assert r.status_code == 403
    # the co-host's Studio lists it for its whole team as its own, without the host's counters; the host's drafts stay
    # hidden, and a pending invite's event isn't there
    draft = _event(c, host, publish=False)["id"]
    con.execute("INSERT INTO event_cohosts (event_id, org_id, status, created_at) VALUES (?, ?, 'accepted', 0)", (draft, co))
    pending = _event(c, host)["id"]
    con.execute("INSERT INTO event_cohosts (event_id, org_id, status, created_at) VALUES (?, ?, 'pending', 0)", (pending, co))
    for who in (CO_HEAD, CO_MEMBER):
        listed = {x["id"]: x for x in c.get(f"/api/orgs/{co}/events", headers=tma(who)).json()}
        assert eid in listed and draft not in listed and pending not in listed, who
        assert all(listed[eid][k] == 0 for k in ("questions", "toCheck", "savedBy", "volunteersAsked", "teamAsks"))
    # a taken-down (or deleted, still undoable) event and a hidden host's: not in the co-host's list either (review)
    con.execute("UPDATE events SET hidden_at = 1 WHERE id = ?", (eid,))
    assert eid not in [x["id"] for x in c.get(f"/api/orgs/{co}/events", headers=tma(CO_MEMBER)).json()]
    con.execute("UPDATE events SET hidden_at = NULL WHERE id = ?", (eid,))
    con.execute("UPDATE orgs SET status = 'hidden' WHERE id = ?", (host,))
    assert eid not in [x["id"] for x in c.get(f"/api/orgs/{co}/events", headers=tma(CO_MEMBER)).json()]
    con.execute("UPDATE orgs SET status = 'active' WHERE id = ?", (host,))
    assert eid in [x["id"] for x in c.get(f"/api/orgs/{co}/events", headers=tma(CO_MEMBER)).json()]
    assert c.get(f"/api/orgs/{co}/events", headers=tma(OTHER)).status_code == 403  # not in the club: nothing
    # ended: the door closes at once
    c.delete(f"/api/events/{eid}/cohost", headers=tma(HOST))
    assert c.get(f"/api/events/{eid}/door", headers=tma(CO)).status_code == 403


def test_cohost_moves_the_place_and_nothing_else(env):
    """The accepted co-host's event team changes the place (a room, a venue with its 2GIS link, online, to be
    confirmed) by the editor's checks; nothing else of the event; who's coming and the host's leaders hear. Not a
    pending or declined co-host, not its plain Member, not after it ended or the event is over."""
    c, cfg = env
    con, host, co = _clubs(c, cfg)
    eid = _event(c, host)["id"]
    move = lambda who, eid=eid, **kw: c.put(f"/api/events/{eid}/cohost/place", headers=tma(who), json={"place": "", "placeUrl": None, "online": False, **kw})  # noqa: E731
    assert move(CO_HEAD, place="305").status_code == 403  # no co-host
    c.put(f"/api/events/{eid}/cohost", headers=tma(HOST), json={"orgId": co})
    assert move(CO, place="305").status_code == 403  # pending
    c.post(f"/api/events/{eid}/cohost/answer", headers=tma(CO), json={"yes": True})
    c.post(f"/api/events/{eid}/registration", headers=tma(OTHER), json={})
    for who in (CO_MEMBER, OTHER, HOST):  # no events right in the co-host club (the host has its own editor)
        assert move(who, place="305").status_code == 403, who
    # the Head (the events right): a campus room in its canonical form, and only the place is read from the body
    r = move(CO_HEAD, place="ab 3 · 305", placeUrl="https://2gis.kz/almaty/geo/1", title="Taken over", seats=1, price=5000, startsAt=1)
    assert r.status_code == 200 and r.json()["place"] == "\u0410\u0411 · 3 \u044d\u0442\u0430\u0436 · 305" and r.json()["placeUrl"] is None
    e = con.execute("SELECT * FROM events WHERE id = ?", (eid,)).fetchone()
    assert (e["title"], e["seats"], e["price"]) == ("Anime Quiz", 50, None) and e["starts_at"] > logic.core.now()
    # a venue with its 2GIS link; online with its link (no place then); back to "to be confirmed"
    r = move(CO, place="Dostyk Plaza", placeUrl="https://2gis.kz/almaty/geo/1").json()
    assert (r["place"], r["placeUrl"], r["online"]) == ("Dostyk Plaza", "https://2gis.kz/almaty/geo/1", False)
    r = move(CO_HEAD, place="ignored", online=True, onlineUrl="https://meet.google.com/abc-defg-hij").json()
    assert (r["place"], r["placeUrl"], r["online"], r["onlineUrl"]) == ("", None, True, "https://meet.google.com/abc-defg-hij")
    r = move(CO_HEAD).json()
    assert (r["place"], r["placeUrl"], r["online"], r["onlineUrl"]) == ("", None, False, None)
    for bad in ({"place": "x" * 81}, {"place": "Mall", "placeUrl": "https://evil.example/2gis.kz/"}, {"place": 5}, {"online": None},
                {"online": True, "onlineUrl": "http://meet.google.com/abc"}, {"online": True, "onlineUrl": "https://t.me/joinchat"}):
        assert move(CO_HEAD, **bad).status_code == 400, bad
    assert c.get(f"/api/events/{eid}", headers=tma(OTHER)).json()["place"] == ""
    # who's coming hears (the host's own notice), the host's leaders once, named by the co-host club; ours don't
    assert move(CO_HEAD, place="Atrium").status_code == 200
    told = lambda kind: [t[0] for t in con.execute("SELECT u.tg_id FROM bot_outbox b JOIN users u ON u.id = b.user_id WHERE b.kind = ?", (kind,))]  # noqa: E731
    assert told("event_changed") == [OTHER] and told("cohost_changed") == [HOST]
    row = dict(con.execute("SELECT * FROM bot_outbox WHERE kind = 'cohost_changed'").fetchone()) | {"lang": "en"}
    text, _, start = outbox._render(con, row)
    con.execute("BEGIN")
    con.execute("UPDATE org_members SET role = 'member' WHERE user_id = ?", (row["user_id"],))
    assert outbox._render(con, row) is None  # no longer the host's leader
    con.execute("ROLLBACK")
    assert row["ref"].endswith(":co") and "JCC" in text and "Crystal" not in text and "Atrium" not in text and start == f"ev_{eid}"
    assert con.execute("SELECT body FROM event_updates WHERE event_id = ? ORDER BY rowid DESC", (eid,)).fetchone()[0].endswith("Atrium")
    assert move(CO_HEAD, place="Atrium").status_code == 200  # the same place: nothing changes, nothing counted
    # a move's line in Updates doesn't use up the host's three updates a day
    for n, place in enumerate(("201", "202", "203")):
        assert move(CO_HEAD, place=place).status_code == 200
    assert c.post(f"/api/events/{eid}/updates", headers=tma(HOST), json={"body": "Bring your student card"}).status_code in (200, 201, 204)
    # a co-host club's moves in a day are capped (each one may message everyone coming)
    con.execute("UPDATE meta SET value = ? WHERE key LIKE 'cohost_move:%'", (str(logic.cohosts.COHOST_MOVES_A_DAY),))
    assert move(CO_HEAD, place="101").status_code == 429
    con.execute("DELETE FROM meta WHERE key LIKE 'cohost_move:%'")
    # a draft, a cancelled or a finished event: closed; a taken-down one: not there
    for sql, code in (("status = 'draft'", 409), ("status = 'cancelled'", 409), ("starts_at = 1, ends_at = 2", 409), ("hidden_at = 1", 404)):
        was = dict(con.execute("SELECT status, starts_at, ends_at, hidden_at FROM events WHERE id = ?", (eid,)).fetchone())
        con.execute(f"UPDATE events SET {sql} WHERE id = ?", (eid,))
        assert move(CO_HEAD, place="102").status_code == code, sql
        con.execute("UPDATE events SET status = ?, starts_at = ?, ends_at = ?, hidden_at = ? WHERE id = ?", (*was.values(), eid))
    # the co-host club hidden or archived: its team moves nothing; ended by the host: the same
    con.execute("UPDATE orgs SET status = 'archived' WHERE id = ?", (co,))
    assert move(CO_HEAD, place="102").status_code == 403
    con.execute("UPDATE orgs SET status = 'active' WHERE id = ?", (co,))
    assert move(CO_HEAD, place="102").status_code == 200
    c.delete(f"/api/events/{eid}/cohost", headers=tma(HOST))
    assert move(CO, place="103").status_code == 403
    # declined: never
    other = _event(c, host)["id"]
    c.put(f"/api/events/{other}/cohost", headers=tma(HOST), json={"orgId": co})
    c.post(f"/api/events/{other}/cohost/answer", headers=tma(CO), json={"yes": False})
    assert move(CO, eid=other, place="103").status_code == 403
    assert con.execute("SELECT place FROM events WHERE id = ?", (other,)).fetchone()[0] == "Atrium"


def test_paid_receipts_stay_with_the_host(env):
    c, cfg = env
    con, host, co = _clubs(c, cfg)
    con.execute("UPDATE users SET role = 'user'")
    e = _event(c, host, publish=False, price=2000, payToName="Crystal Treasurer", payPhone="87011234567")
    c.post(f"/api/events/{e['id']}/publish", headers=tma(HOST))
    c.put(f"/api/events/{e['id']}/cohost", headers=tma(HOST), json={"orgId": co})
    c.post(f"/api/events/{e['id']}/cohost/answer", headers=tma(CO), json={"yes": True})
    reg = con.execute("SELECT id FROM users WHERE tg_id = ?", (OTHER,)).fetchone()[0]
    c.post(f"/api/events/{e['id']}/registration", headers=tma(OTHER), json={})
    rid = con.execute("SELECT id FROM registrations WHERE user_id = ?", (reg,)).fetchone()[0]
    con.execute("INSERT INTO files (sha256, kind, mime, bytes, width, height, path, created_at) VALUES ('x', 'receipt', 'image/webp', 1, 1, 1, 'r', 0)")
    con.execute("INSERT INTO receipts (registration_id, file_id, via, amount, sender_name, created_at) VALUES (?, last_insert_rowid(), 'app', 2000, 'Ali T', strftime('%s'))", (rid,))  # sent for this seat (after its sign-up)
    con.execute("UPDATE registrations SET status = 'going' WHERE id = ?", (rid,))
    co_view = c.get(f"/api/events/{e['id']}/attendees", headers=tma(CO)).json()
    assert co_view and co_view[0]["receipt"] is None  # the co-host sees the person, not the payment
    assert c.get(f"/api/events/{e['id']}/attendees", headers=tma(HOST)).json()[0]["receipt"]["sender"] == "Ali T"
    cid = con.execute("SELECT id FROM receipts").fetchone()[0]
    assert c.post(f"/api/receipts/{cid}/review", headers=tma(CO), json={"reject": True, "why": "unclear"}).status_code == 403
    assert c.get(f"/api/events/{e['id']}", headers=tma(CO)).json()["payPhone"] is None


def test_feed_dedupe_and_weekly_limit(env, monkeypatch):
    """Both clubs' followers hear once each, someone following both once; an initiative co-host under its own week."""
    c, cfg = env
    t0 = int(time.time())
    clock = [t0]
    set_clock(monkeypatch, lambda: clock[0])
    con, host, co = _clubs(c, cfg, official=False)
    heard = lambda tg: con.execute("""SELECT COUNT(*) FROM bot_outbox b JOIN users u ON u.id = b.user_id
        WHERE b.kind = 'new_event' AND u.tg_id = ?""", (tg,)).fetchone()[0]  # noqa: E731
    e = _event(c, host, publish=False)  # invited and accepted as a draft: its publish tells both clubs' followers
    c.put(f"/api/events/{e['id']}/cohost", headers=tma(HOST), json={"orgId": co})
    c.post(f"/api/events/{e['id']}/cohost/answer", headers=tma(CO), json={"yes": True})
    assert heard(FAN) == 0
    c.post(f"/api/events/{e['id']}/publish", headers=tma(HOST))
    assert heard(FAN) == 1 and heard(BOTH) == 1
    # a second one the same week: JCC's week is used, so its fan hears nothing (and Crystal's too)
    clock[0] += 3600
    x = _event(c, host)
    c.put(f"/api/events/{x['id']}/cohost", headers=tma(HOST), json={"orgId": co})
    c.post(f"/api/events/{x['id']}/cohost/answer", headers=tma(CO), json={"yes": True})  # accepted once out: told now, if at all
    assert heard(FAN) == 1 and heard(BOTH) == 1
    clock[0] = t0 + 7 * 86400 + 1
    y = _event(c, host)
    c.put(f"/api/events/{y['id']}/cohost", headers=tma(HOST), json={"orgId": co})
    c.post(f"/api/events/{y['id']}/cohost/answer", headers=tma(CO), json={"yes": True})
    assert heard(FAN) == 2 and heard(BOTH) == 2  # a new week: once each, not twice for the one who follows both


def test_withdrawing_doesnt_reset_the_limit(env):
    """Invite and take back, 15 times: refused after 10 (the count isn't the rows a withdrawal deletes)."""
    c, cfg = env
    con, host, co = _clubs(c, cfg)
    eid = _event(c, host)["id"]
    codes = []
    for _ in range(15):
        codes.append(c.put(f"/api/events/{eid}/cohost", headers=tma(HOST), json={"orgId": co}).status_code)
        c.delete(f"/api/events/{eid}/cohost", headers=tma(HOST))
    assert codes == [200] * 10 + [429] * 5


def test_left_cohost_followers_hear_nothing(env):
    """A follower of the co-host alone, queued when it accepted, hears nothing once it left before the message went."""
    c, cfg = env
    con, host, co = _clubs(c, cfg)
    eid = _event(c, host)["id"]
    c.put(f"/api/events/{eid}/cohost", headers=tma(HOST), json={"orgId": co})
    c.post(f"/api/events/{eid}/cohost/answer", headers=tma(CO), json={"yes": True})
    q = "SELECT b.* FROM bot_outbox b JOIN users u ON u.id = b.user_id WHERE b.kind = 'new_event' AND u.tg_id = ?"
    row = lambda: dict(con.execute(q, (FAN,)).fetchone()) | {"lang": "en"}  # noqa: E731
    assert "JCC" in outbox._render(con, row())[0]
    c.delete(f"/api/events/{eid}/cohost", headers=tma(CO))
    assert outbox._render(con, row()) is None


def test_a_removed_cohost_hears_each_time_as_it_was(env):
    """Its leaders hear it by the title they knew, though the event was renamed for the team alone, hidden or deleted
    since; invited back they don't, and a second removal is told too."""
    c, cfg = env
    con, host, co = _clubs(c, cfg)
    eid = _event(c, host)["id"]
    due = lambda: con.execute("SELECT *, 'en' AS lang FROM bot_outbox WHERE kind = 'cohost_removed' ORDER BY id").fetchall()  # noqa: E731

    def join():
        assert c.put(f"/api/events/{eid}/cohost", headers=tma(HOST), json={"orgId": co}).status_code == 200
        c.post(f"/api/events/{eid}/cohost/answer", headers=tma(CO), json={"yes": True})
    join()
    c.delete(f"/api/events/{eid}/cohost", headers=tma(HOST))
    assert outbox._render(con, due()[0])[2] == f"ev_{eid}"
    join()
    assert outbox._render(con, due()[0]) is None
    con.execute("UPDATE bot_outbox SET ref = ref || '0', sent_at = 1 WHERE kind = 'cohost_removed'")  # told; the same second here
    c.delete(f"/api/events/{eid}/cohost", headers=tma(HOST))
    assert len(due()) == 2
    for after in ("UPDATE events SET title = 'Secret', visibility = 'members'", "UPDATE events SET hidden_at = 1", "DELETE FROM events"):
        con.execute(after)
        text, _, start = outbox._render(con, due()[1])
        assert "Anime Quiz" in text and "JCC" in text and "Secret" not in text and start == "afisha"


def test_the_end_of_a_cohosting_is_told_once_and_only_to_its_leaders(env):
    """Ended, back in and ended again before the bot's round: one message. Told though the event was cancelled since,
    never to someone who stopped leading that club."""
    c, cfg = env
    con, host, co = _clubs(c, cfg)
    for kind, by, to, club in (("cohost_removed", HOST, CO, co), ("cohost_left", CO, HOST, host)):
        eid = _event(c, host)["id"]
        due = lambda: con.execute("SELECT *, 'en' AS lang FROM bot_outbox WHERE kind = ? AND sent_at IS NULL AND error IS NULL", (kind,)).fetchall()  # noqa: E731, B023
        for _ in range(2):
            con.execute("UPDATE bot_outbox SET ref = ref || '0' WHERE kind = ?", (kind,))  # the same second here
            assert c.put(f"/api/events/{eid}/cohost", headers=tma(HOST), json={"orgId": co}).status_code == 200
            assert c.post(f"/api/events/{eid}/cohost/answer", headers=tma(CO), json={"yes": True}).status_code == 200
            assert c.delete(f"/api/events/{eid}/cohost", headers=tma(by)).status_code == 204
        assert len(due()) == 1
        con.execute("UPDATE events SET title = 'Secret', status = 'cancelled' WHERE id = ?", (eid,))
        text = outbox._render(con, due()[0])[0]
        assert "Anime Quiz" in text and "Secret" not in text
        lead = "UPDATE org_members SET role = ? WHERE org_id = ? AND user_id = (SELECT id FROM users WHERE tg_id = ?)"
        con.execute(lead, ("member", club, to))
        assert outbox._render(con, due()[0]) is None
        con.execute(lead, ("president", club, to))


def test_a_cohost_invite_and_its_answer_stay_inside_the_clubs(env):
    """A draft's title goes to no one who left: the inviter out of the host club, a leader out of the invited one."""
    c, cfg = env
    con, host, co = _clubs(c, cfg)
    eid = _event(c, host, publish=False)["id"]
    row = lambda kind: con.execute("SELECT *, 'en' AS lang FROM bot_outbox WHERE kind = ?", (kind,)).fetchone()  # noqa: E731
    out = lambda tg: con.execute("DELETE FROM org_members WHERE user_id = (SELECT id FROM users WHERE tg_id = ?)", (tg,))  # noqa: E731
    c.put(f"/api/events/{eid}/cohost", headers=tma(HOST), json={"orgId": co})
    invited = row("cohost_invite")
    assert outbox._render(con, invited)
    con.execute("BEGIN")
    out(CO)
    assert outbox._render(con, invited) is None
    con.execute("ROLLBACK")
    c.post(f"/api/events/{eid}/cohost/answer", headers=tma(CO), json={"yes": False})
    assert "Anime Quiz" in outbox._render(con, row("cohost_no"))[0]
    out(HOST)
    assert outbox._render(con, row("cohost_no")) is None


def test_invites_rate_limited_and_closed(env):
    c, cfg = env
    con, host, co = _clubs(c, cfg)
    others = [logic.create_org(con, None, f"Club{i}", "C", "crown_3d", True) for i in range(logic.cohosts.COHOST_INVITES_A_DAY + 1)]
    codes = [c.put(f"/api/events/{_event(c, host)['id']}/cohost", headers=tma(HOST), json={"orgId": o}).status_code for o in others]
    assert codes[:-1] == [200] * logic.cohosts.COHOST_INVITES_A_DAY and codes[-1] == 429
    gone = _event(c, host)
    c.post(f"/api/events/{gone['id']}/cancel", headers=tma(HOST))
    con.execute("DELETE FROM event_cohosts")
    assert c.put(f"/api/events/{gone['id']}/cohost", headers=tma(HOST), json={"orgId": co}).status_code == 409  # cancelled
    hidden = logic.create_org(con, None, "Gone", "G", "crown_3d", True)
    con.execute("UPDATE orgs SET status = 'hidden' WHERE id = ?", (hidden,))
    assert c.put(f"/api/events/{_event(c, host)['id']}/cohost", headers=tma(HOST), json={"orgId": hidden}).status_code == 400


def test_deleting_an_account_keeps_the_cohost(env):
    c, cfg = env
    con, host, co = _clubs(c, cfg)
    eid = _event(c, host)["id"]
    c.put(f"/api/events/{eid}/cohost", headers=tma(HOST), json={"orgId": co})
    c.post(f"/api/events/{eid}/cohost/answer", headers=tma(CO), json={"yes": True})
    delete_now(c, cfg, tma(CO))
    assert [tuple(r) for r in con.execute("SELECT status, invited_by IS NOT NULL, decided_by FROM event_cohosts")] == [("accepted", 1, None)]


def test_a_school_can_be_invited(env):
    # a faculty (e.g. the School of IT) co-hosts a club's screening: its President answers like a club's
    c, cfg = env
    con, host, co = _clubs(c, cfg)
    con.execute("UPDATE orgs SET kind = 'school' WHERE id = ?", (co,))
    eid = _event(c, host)["id"]
    assert c.put(f"/api/events/{eid}/cohost", headers=tma(HOST), json={"orgId": co}).status_code == 200
    assert c.post(f"/api/events/{eid}/cohost/answer", headers=tma(CO), json={"yes": True}).status_code == 200
