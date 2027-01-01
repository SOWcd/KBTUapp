"""/api/me: the profile the app opens with, memberships and the creator's lent Studio, the device seen, the support
contacts."""
from __future__ import annotations

import json

from ... import db
from .. import appchats, notifications, pymk
from ...db import tx
from ..core import (ApiError, NO_END, PERSON, RANK, Viewer, avatar_of, name_i18n, one, org_ref, person_ref,
                    _rights_from, rows, shown_name)


SETTINGS = {"lang": "lang", "theme": "theme", "nDoor": "n_door", "showGoing": "show_going", "hideFirstYear": "hide_first_year",
            "canFriend": "can_friend", "friendsWrite": "friends_write", "showBoard": "show_board",
            "nGqDuel": "n_gq_duel", "nGqClan": "n_gq_clan", "nGqFriend": "n_gq_friend", "nGqStreak": "n_gq_streak",  # under nGpaQuest
            **{k: col for k, (col, _) in notifications.CATEGORIES.items()}}



def _channel(c) -> dict | None:
    """An org's main chat for Studio's tile: its name, and whether its posts reach the news (a public channel, the switch on, proven its own)."""
    from ... import mirror  # it imports this package
    return {"title": c["title"], "mirror": chatlist.mirrored(c) and c["kind"] == "channel" and bool(mirror.username(c["url"]))} if c else None


def _membership(con, m, mains: dict, logos: dict, desks: tuple[set[int], set[int]] | None = None) -> dict:
    """One of /api/me's memberships (and the creator's lent one, lent_studio: no admissions there, ako._access refuses it)."""
    return {"org": org_ref(con, m, logos), "role": m["role"], **core.titled(m), "rights": _ordered(core.club_rights(m["role"], m["rights"], m)),
            "oversee": bool(m["can_oversee"] and m["role"] != "member"),
            # admissions (logic/ako.py): the org takes applications; head and up run them, a named reviewer reads
            **({"ako": a} if desks and (a := ako.manages(m["id"], m["role"], desks)) else {}),
            **({"channel": _channel(mains.get(m["id"]))} if "profile" in _rights_from(m["role"], m["rights"]) else {}),
            # the composer's locked state (clubs.stories_open): read only for a writer of a student initiative
            **({"storiesLocked": True} if "posts" in _rights_from(m["role"], m["rights"]) and not m["official"]
               and m["kind"] == "club" and not stories_open(con, m) else {})}


def lent_studio(con, v: Viewer, oid: int) -> dict:
    """The creator's Studio of a club he isn't in (Admin, X-Staff-Org, app.viewer): its President's membership as /api/me
    would give it, and every role of the club's model for his "view as" (the levels, then the club's own roles): each
    one's rights as the server lends them with X-Staff-Role. Never its reports: their consent names the club's team alone (evreports.py)."""
    o = one(con, "SELECT * FROM orgs WHERE id = ?", oid)
    if not (v.lent_full and v.staff_org == oid and o):
        raise ApiError("forbidden", "staff")
    main = one(con, "SELECT org_id, title, kind, url, mirror, tg_chat_id FROM chats WHERE main = 1 AND org_id = ?", oid)
    m = {**dict(o), "role": "president", "rights": None, "title": None, "title_kk": None, "title_en": None}
    out = _membership(con, m, {oid: main} if main else {}, core._by_id(con, "files", [o["logo_file_id"]]))
    lent = lambda lv, r: [x for x in _ordered(core.club_rights(lv, r, o)) if x != "reports"]  # noqa: E731
    out["rights"] = lent("president", None)
    own = rows(con, "SELECT id, name, name_kk, name_en, level, rights FROM org_roles WHERE org_id = ? ORDER BY id", oid)
    return {"membership": out, "roles": [{"key": lv, "level": lv, "title": None, "titleKk": None, "titleEn": None, "rights": lent(lv, None)}
                                         for lv in ("president", "vice", "head", "member")]
            + [{"key": f"r{r['id']}", "level": r["level"], "title": r["name"], "titleKk": r["name_kk"], "titleEn": r["name_en"],
                "rights": lent(r["level"], r["rights"])} for r in sorted(own, key=lambda r: -RANK[r["level"]])]}


PLATFORMS = ("android", "ios", "desktop", "web")  # the coarse device kinds kept (user_platforms); the web app picks one


def seen_platform(con, uid: int, kind: str | None, app: str | None = None) -> None:
    """The device kind someone opened the app on, from /api/me: a read first, then a write (never waited for) at most
    once a day per kind, so the creator can write to the people of one platform (admin broadcast --platform).
    app='play': it was the installed Android app (android_app), so its install row and sheet stop."""
    if kind not in PLATFORMS:
        return
    if (at := one(con, "SELECT seen_at FROM user_platforms WHERE user_id = ? AND kind = ?", uid, kind)) is None or at[0] <= core.now() - 86400:
        db.maybe(con, con.execute, """INSERT INTO user_platforms (user_id, kind, seen_at) VALUES (?, ?, ?)
            ON CONFLICT (user_id, kind) DO UPDATE SET seen_at = excluded.seen_at""", (uid, kind, core.now()))
    if app == "play" and kind == "android":
        if (at := one(con, "SELECT seen_at FROM android_app WHERE user_id = ?", uid)) is None or at[0] <= core.now() - 86400:
            db.maybe(con, _play_seen, con, uid, at is None)


WELCOME = "android_welcome"  # meta key: 'on' once the creator approved the text (admin android-welcome on)


def _play_seen(con, uid: int, first: bool) -> None:
    """The installed Android app's day, and on its first launch the bot's one thanks (bot_outbox's unique row; the nightly
    sweep deletes it after 90 days with android_app, so a comeback later may be thanked again). Nobody is thanked before
    the creator turned it on."""
    con.execute("""INSERT INTO android_app (user_id, seen_at) VALUES (?, ?)
        ON CONFLICT (user_id) DO UPDATE SET seen_at = excluded.seen_at""", (uid, core.now()))
    if first and one(con, "SELECT 1 FROM meta WHERE key = ? AND value = 'on'", WELCOME):
        notify(con, uid, WELCOME, "")


def me(con, v: Viewer) -> dict:
    from .. import friend_contact
    from ... import checkin, push, roster
    if v.student and roster.due(con, v.id):  # a read first: the write lock only when a row would join
        db.maybe(con, roster.match, con, v.id)  # A matching club roster row can add a membership. Skip the match if the database is busy.
    u = one(con, "SELECT * FROM users WHERE id = ?", v.id)
    s = one(con, "SELECT * FROM students WHERE user_id = ?", v.id)
    relink = bool(s and s["manual"])  # typed in before Microsoft only: signed out until Microsoft confirms
    s = None if relink else s
    caller = core.CALLER.get() or {}
    kbtu_signin = caller.get("kbtu_signin_enabled", True)
    ms = ms_pending(con, v.id) if kbtu_signin and not s and not relink else None
    dmp = dmp_listed(con, v.id) if not s and not relink else None
    members = rows(con, f"""SELECT m.role, m.user_id, {core.TITLES}, t.rights, o.* FROM org_members m JOIN orgs o ON o.id = m.org_id
        LEFT JOIN org_roles t ON t.id = m.role_id WHERE m.user_id = ? AND o.status = 'active'""", v.id) if s else []
    # Studio's "Channel → news" tile (Vice+, who link chats): each org's main chat, one read for all of them
    mains = {c["org_id"]: c for c in rows(con, f"SELECT org_id, title, kind, url, mirror, tg_chat_id FROM chats WHERE main = 1 AND org_id IN ({','.join('?' * len(members))})",
                                          *(m["id"] for m in members))} if members else {}
    logos = core._by_id(con, "files", (m["logo_file_id"] for m in members))  # every club's logo in one read, not one per membership
    desks = ako.desks(con, (m["id"] for m in members), v.id)  # admissions, likewise
    tickets = one(con, """SELECT COUNT(*) FROM registrations r JOIN events e ON e.id = r.event_id
        WHERE r.user_id = ? AND r.status = 'going' AND COALESCE(e.ends_at, e.starts_at + ?) > ?""", v.id, NO_END, core.now())[0]
    name_row = one(con, PERSON + " WHERE u.id = ?", v.id)
    own = one(con, "SELECT path FROM files WHERE id = ?", u["avatar_file_id"]) if u["avatar_file_id"] else None
    # the card number at the KBTU sign-in, in the order people came (one sees who came 84th); staff (kbtu.admin staff)
    # take none. A deleted account's number is never given again. A qualifying number missing its award gets it now.
    new = u["card_no"] is None and not u["is_founder"]
    if s and not core.is_staff(s) and (new or (u["is_founder"] or (u["card_no"] or profiles.FIRST_N + 1) <= profiles.FIRST_N)
                                       and not one(con, "SELECT 1 FROM achievement_grants WHERE user_id = ? AND code = 'first50'", v.id)):
        if new:
            with tx(con):  # the number in the order people came: it waits for the lock, once per person
                first_fifty(con, v.id)
        else:
            db.maybe(con, first_fifty, con, v.id)  # a missing "First 500" repaired (skipped in a burst: the next open)
        u = one(con, "SELECT * FROM users WHERE id = ?", v.id)
    return {
        "id": u["id"], "tg": {"id": u["tg_id"], "username": u["tg_username"], "firstName": u["tg_first_name"], "lastName": u["tg_last_name"]},
        "consentAccepted": u["policy_version"] == CONSENT or bool(s and not s["manual"] and s["consent_version"] == CONSENT),
        "avatar": avatar_of(name_row), "name": shown_name(name_row), **name_i18n(name_row), "nick": u["nick"],
        "birthDate": u["birth_date"], "birthdayToday": core.birthday_today(u["birth_date"]),
        "birthdayNotify": bool(u["birthday_notify"]),
        "photo": {"telegram": bool(u["avatar_tg"]), "tg": avatar_of({**name_row, "own_photo": None}), "own": f"media/{own['path']}.t.webp" if own else None},
        "student": {"studentId": s["student_id"], "firstName": s["first_name"], "lastName": s["last_name"], "middleName": s["middle_name"], "email": s["email"],
                    "lastLat": s["last_lat"], "firstLat": s["first_lat"], "middleLat": s["middle_lat"],
                    "phone": s["phone"], "course": s["course"], "courseMin": core.course_of(s["student_id"]), "school": s["school"], "schoolSlug": school_slug(s["school"]), "program": s["program"], "syncedAt": s["synced_at"],
                    "ms": s["ms_oid"] is not None, "manual": bool(s["manual"]), "consent": s["consent_version"],
                    "freeFirst": core.first_year_free(con, v.id),  # the event sheet's "Go free" (_free_seat's rule)
                    # what My data still lets me correct myself (fix_identity, _spend): for staff only the school
                    "fixable": [k for k, c in ONCE.items() if (c not in s["fixed"].split(",") or c in ("school", "course") and s[c] is None) and (c == "school" or not core.is_staff(s))],
                    # spent, yet the value before it can come back once (_spend)
                    "undo": {k: x for k, x in json.loads(s["once_was"] or "{}").items() if k in s["fixed"].split(",")}} if s else None,
        # signed in with Microsoft, the student ID and year still to type: the form shows the account's names
        # prefill: the student ID an organizers' check-in list, or the freshmen list when the name matches, has for this KBTU mail (checkin.py)
        "msPending": {**{k: ms[k] for k in ("first", "last", "email")}, "prefill": checkin.prefill(con, ms["email"], ms)} if ms else None,
        "relink": relink and kbtu_signin,
        # signed in with Microsoft here, its KBTU account on another Telegram: "move it here?" (signin.ms_move)
        "msMove": (kbtu_signin and not s and not relink and ms_move_offer(con, v.id)) or None,
        # what organisations' lists have about me: "is this you?", on my profile only after my yes (claims.py)
        "claims": claims.mine(con, s, u) if s else [],
        # the creator's staff (staff_ok): Microsoft and the policy, no student ID (the welcome's sign-in, the form without it)
        **({"msOnly": True} if kbtu_signin and not s and not relink and staff_ok(con, v.id, ms) else {}),
        # students my links brought (signed in with KBTU) and my shared links' opens (signin.refer): counts, never who
        "referrals": {"count": brought(con, v.id), "opens": u["link_opens"], "code": _qr_code(con, v.id, "link_code")} if s else None,
        "role": u["role"], "canDm": bool(u["can_dm"]),
        # notifications on one channel (push.py): my pick, and app: a live app token of mine (Settings shows the pick then)
        "notify": {"via": u["notify_via"], "app": bool(one(con, f"SELECT {push.LIVE.format('?')}", v.id, *push.bounds(core.now()))[0])},
        "founder": bool(u["is_founder"]), "mark": u["mark"], "qr": f"{v.id}_{_qr_code(con, v.id)}" if s else None,
        "no": (0 if u["is_founder"] else u["card_no"]) if s else None,
        "oversee": any(m["can_oversee"] and m["role"] != "member" for m in members),
        "bio": u["bio"], "showcase": [x for x in u["showcase"].split(",") if x],
        "settings": {**{k: (u[c] if k in ("lang", "theme") else bool(u[c])) for k, c in SETTINGS.items() if k != "hideFirstYear"},
                     "suggestMe": pymk.is_on(con, v.id),
                     "mutualNames": pymk.names_on(con, v.id)},
        # oversee: this org is DMP and I lead in it: Studio shows the registry with it picked
        "memberships": [_membership(con, m, mains, logos, desks) for m in members],
        # an office's own person before the KBTU sign-in: the app greets them as the team once (web App teamHi); no rights in it
        # (DMP's own hello already left on another phone: not again as the office's)
        "office": org_ref(con, o) if not s and (o := one(con, """SELECT o.* FROM org_members m JOIN orgs o ON o.id = m.org_id
            WHERE m.user_id = ? AND o.kind = 'office' AND o.status = 'active'""", v.id)) and not (o["slug"] == "dmp" and dmp and dmp["greeted_at"]) else None,
        # on DMP's list, not signed in, not greeted yet: the office's one-time hello, then Microsoft (web App teamHi)
        "dmpHi": org_ref(con, d) if dmp and dmp["greeted_at"] is None
                 and (d := one(con, "SELECT * FROM orgs WHERE slug = 'dmp' AND status = 'active'")) else None,
        "counters": {"tickets": tickets, "unreadBroadcasts": unread_broadcasts(con, v),
                     "friendRequests": (one(con, "SELECT COUNT(*) FROM friend_requests WHERE to_id = ? AND status = 'pending'", v.id)[0]
                                        + friend_contact.incoming_count(con, v)) if v.student else 0,
                     "inbox": inbox.count(con, v, forum=caller.get("forum_enabled", True))},  # Admin's shield (logic/inbox.py)
        "unlocked": unlocked(con, v),
        **appchats.mine(con, v.id),  # in the app's channel / group: Profile hides their rows
        **({"join": j} if (j := appchats.asks(con, v.id)) else {}),  # an ask to come into one, when one is due (off by default)
        **({"joinOffer": True} if s and appchats.offer_on(con) else {}),
        "skin": _skin(con, v.id) if s else None,
        "looks": granted(con, v.id) if s else [],  # the archived lanyards unlocked for me (the picker's lock)
        "frame": u["frame"] if s and u["frame"] in FRAMES else None,
        "deleteAt": u["delete_at"],  # my week to change my mind, whoever may ask it (a student, relink, an Apple account)
        "city": {"name": u["city"], "hidden": bool(u["city_hidden"])} if u["city"] else None,
        "roster": _roster_mine(con, v.id),
        # the capsule's running check-in, and the check-in page's way in: "pair" for who runs a club's events (Studio's
        # "Check-in" row; Profile's too while nothing in Studio leads there: a door handed over by the volunteers ledger,
        # only while its session is open; never the app's admin for every club: that's Admin)
        "checkin": checkin.running(con, v),
        "bigScreen": "pair" if any("events" in _rights_from(m["role"], m["rights"]) for m in members) or one(con, """SELECT 1 FROM vol_hands h
            JOIN qr_sessions s ON s.id = h.session_id WHERE h.user_id = ? AND h.revoked_at IS NULL AND s.ended_at IS NULL""", v.id)
            else None,
        "androidApp": bool(one(con, "SELECT 1 FROM android_app WHERE user_id = ?", v.id)),  # Profile's Google Play row goes
        "chessInvites": chess.invite_count(con, v),
        "game": rooms.mine(con, v.id),  # a game I'm still in: the app opens it again at launch (web App.svelte)
    }


def roster_requests(con, v: Viewer, org: int | None = None) -> list[dict]:
    """Claims I confirm (roster.requests) with the club and the student as the app shows them."""
    from ... import roster
    out, got = [], roster.requests(con, v, org)
    orgs = core._by_id(con, "orgs", (r["org"] for r in got))  # the clubs, their logos and the people: one read each for the list
    logos = core._by_id(con, "files", (o["logo_file_id"] for o in orgs.values()))
    uids = list({r["user"] for r in got})
    people = {p["id"]: p for p in rows(con, PERSON + f" WHERE u.id IN ({','.join('?' * len(uids))})", *uids)} if uids else {}
    for r in got:
        o, p = orgs.get(r["org"]), people.get(r["user"])
        if o and p:
            out.append({**r, "org": org_ref(con, o, logos), "person": person_ref(p)})
    return out


def _roster_mine(con, uid: int) -> dict | None:
    """roster.mine with the clubs as the app shows them."""
    from ... import roster
    got = roster.mine(con, uid)
    if not got:
        return None
    orgs = {i: org_ref(con, o) for i, o in core._by_id(con, "orgs", (x["org"] for k in got for x in got[k])).items()}
    return {k: [{**x, "org": orgs[x["org"]]} for x in got[k] if x["org"] in orgs] for k in got}



# "Support & ideas" at the bottom of Me: the creator, then the main admin (Alikhan). A new main admin:
# this line. Their Telegram usernames are the chat links; the cards are the app's own (photo as everywhere).
SUPPORT = ("Sowers", "Relson69")


def support(con) -> list[dict]:
    found = {p["tg_username"].lower(): p for p in rows(con, f"""SELECT {core.PERSON_COLS}, u.tg_username FROM users u
        LEFT JOIN students s ON s.user_id = u.id WHERE lower(u.tg_username) IN ({",".join("?" * len(SUPPORT))}) AND u.banned_at IS NULL""",
        *(n.lower() for n in SUPPORT))}
    return [{**person_ref(p), "username": p["tg_username"]} for n in SUPPORT if (p := found.get(n.lower()))]


# Last: the package's other areas first, so all its names exist before any other domain loads (as when it
# was one module), then the other domains: they import this package too, and each needs the other's names
# only when a function runs
from . import badges, consents, deletion, journal, prefill, schedules, settings, signin  # noqa: E402,F401
from .. import ako, chatlist, chess, claims, core, inbox, profiles, rooms  # noqa: E402
from ..clubs import stories_open  # noqa: E402
from ..newsfeed import unread_broadcasts  # noqa: E402
from ..profiles import brought, first_fifty, unlocked  # noqa: E402
from ..seats import notify  # noqa: E402
from ..teams import _ordered  # noqa: E402
from .badges import FRAMES, _qr_code, _skin, granted, school_slug  # noqa: E402
from .consents import CONSENT  # noqa: E402
from .settings import ONCE  # noqa: E402
from .signin import dmp_listed, ms_move_offer, ms_pending, staff_ok  # noqa: E402
