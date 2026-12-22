"""Clubs and schools: the list, joining, the club's own profile, starting a club, creating orgs (their names: orgnames)."""
from __future__ import annotations

import json
import re
import sqlite3

from ..db import tx

from .core import (ApiError, PERSON_COLS, RANK, Viewer, _by_id, _may, _org, _qs, _roles, log_action,
    _once, need_student, one, org_ref, overseer, person_ref, role_in, rows)
from .orgnames import RESERVED, SLUG, _looks_ok, _rename_ok, _slug_free, org_name


# ---------------------------------------------------------------- orgs

def org_shape(con, v: Viewer, o: sqlite3.Row) -> dict:
    return org_shapes(con, v, [o])[0]


def org_shapes(con, v: Viewer, found: list[sqlite3.Row], share: bool = False) -> list[dict]:
    """Clubs (types.ts Org), each count and each of my marks read once for the whole list (card by card, Clubs is 560 queries).
    share: the list everyone opens takes the part that is the same for all from core.shared()."""
    if not found:
        return []
    ids = [o["id"] for o in found]
    q = _qs(ids)
    part = core.shared("org", found, lambda f: _org_parts(con, f)) if share else _org_parts(con, found)
    mine = {r["org_id"]: r for r in rows(con, f"""SELECT m.org_id, m.role, {core.TITLES}, t.rights FROM org_members m
        LEFT JOIN org_roles t ON t.id = m.role_id WHERE m.user_id = ? AND m.org_id IN ({q})""", v.id, *ids)} if v.student else {}
    subscribed = {r[0] for r in rows(con, f"SELECT org_id FROM subscriptions WHERE user_id = ? AND org_id IN ({q})", v.id, *ids)} if v.student else set()
    asked = {r["org_id"]: r for r in rows(con, f"SELECT org_id, status, decided_at FROM join_requests WHERE user_id = ? AND org_id IN ({q}) ORDER BY id",
                                          v.id, *ids)} if v.student else {}  # the last one wins
    live = [i for i in ids if part[i]["round"]]
    applied = {r[0] for r in rows(con, f"""SELECT r.org_id FROM round_apps a JOIN rounds r ON r.id = a.round_id WHERE a.user_id = ? AND r.org_id IN ({_qs(live)})
        AND r.status != 'done' AND a.stage != 'withdrawn'""", v.id, *live)} if v.student and live else set()
    # my friends in each club: friends already see each other's clubs (profiles.person); a club hiding its members, or a
    # friend who hides where they go, shows nobody. One query for the whole list; two faces and the total are all a card needs
    pals: dict[int, list] = {}
    if v.student:
        for p in rows(con, f"""SELECT {PERSON_COLS}, m.org_id AS in_org FROM org_members m JOIN orgs o ON o.id = m.org_id JOIN users u ON u.id = m.user_id
                LEFT JOIN students s ON s.user_id = u.id WHERE m.org_id IN ({q}) AND o.members_hidden = 0 AND u.show_going = 1 AND u.banned_at IS NULL
                AND m.user_id IN (SELECT b FROM friendships WHERE a = ? UNION SELECT a FROM friendships WHERE b = ?) ORDER BY m.joined_at, u.id""", *ids, v.id, v.id):
            pals.setdefault(p["in_org"], []).append(person_ref(p))
    return [{
        **part[o["id"]], "friends": pals.get(o["id"], [])[:2], "friendsN": len(pals.get(o["id"], [])), "round": {**r, "applied": o["id"] in applied} if (r := part[o["id"]]["round"]) else None,
        "myRequest": _request_state(asked.get(o["id"])), "subscribed": o["id"] in subscribed,
        "myRole": mine[o["id"]]["role"] if o["id"] in mine else None,
        **({"myTitle": mine[o["id"]]["title"], "myTitleKk": mine[o["id"]]["title_kk"], "myTitleEn": mine[o["id"]]["title_en"]} if o["id"] in mine else {"myTitle": None}),
        "myRights": _ordered(core.club_rights(mine[o["id"]]["role"], mine[o["id"]]["rights"], o)) if o["id"] in mine else [],
        "writable": part[o["id"]]["writable"] and bool(v.student),  # as org()'s contact: to signed-in students only
    } for o in found]


def _org_parts(con, found: list[sqlite3.Row]) -> dict[int, dict]:
    """The part of each club's shape that is the same for every viewer."""
    ids = [o["id"] for o in found]
    q = _qs(ids)
    count = lambda table, where="", *at: dict(rows(con, f"SELECT org_id, COUNT(*) FROM {table} WHERE org_id IN ({q}) {where} GROUP BY org_id", *ids, *at))  # noqa: E731
    subs, members = count("subscriptions"), count("org_members")
    upcoming = count("events", "AND status = 'published' AND hidden_at IS NULL AND starts_at > ?", core.now())
    for o, n in rows(con, f"""SELECT c.org_id, COUNT(*) FROM event_cohosts c JOIN events e ON e.id = c.event_id JOIN orgs o ON o.id = c.org_id AND o.status = 'active' WHERE c.org_id IN ({q})
            AND c.status = 'accepted' AND e.status = 'published' AND e.hidden_at IS NULL AND e.starts_at > ? GROUP BY c.org_id""", *ids, core.now()):
        upcoming[o] = upcoming.get(o, 0) + n  # and the ones it co-hosts (cohosts.py)
    # its latest public event that ended in the last 30 days: the Clubs list's line when nothing is coming. One query for
    # all (SQLite's bare columns follow MAX); the same for every viewer, so public ones only
    last = {r["org_id"]: r for r in rows(con, f"""SELECT org_id, id, title, i18n, MAX(starts_at) AS starts_at FROM events
        WHERE org_id IN ({q}) AND status = 'published' AND hidden_at IS NULL AND visibility = 'public' AND school IS NULL AND starts_at > ?
        AND COALESCE(ends_at, starts_at + ?) <= ? GROUP BY org_id""", *ids, core.now() - 30 * 86400, core.NO_END, core.now())}
    # Publish only a club-wide average. Wait until voting closes so a viewer cannot watch individual votes change it.
    from .organizing import RATE_FOR, RATE_SHOW
    ratings = dict(rows(con, f"""SELECT org_id, ROUND(1.0 * SUM(points) / SUM(votes), 1) FROM (
        SELECT e.org_id, SUM(r.score) AS points, COUNT(*) AS votes
        FROM events e JOIN event_ratings r ON r.event_id = e.id
        WHERE e.org_id IN ({q}) AND e.status = 'published' AND e.hidden_at IS NULL AND e.visibility = 'public'
          AND e.school IS NULL AND r.public_after < ? AND COALESCE(e.ends_at, e.starts_at + ?) < ?
        GROUP BY e.id HAVING COUNT(*) >= ?
        ) GROUP BY org_id""", *ids, core.now(), core.NO_END, core.now() - RATE_FOR, RATE_SHOW))
    files = _by_id(con, "files", (o["logo_file_id"] for o in found))
    # a recruitment round taking applications (casting.py); whether I applied to it is mine (org_shapes)
    live = {r["org_id"]: r for r in rows(con, f"SELECT id, org_id, closes_at FROM rounds WHERE org_id IN ({q}) AND status = 'open' AND closes_at > ?", *ids, core.now())}
    # quick: nothing to answer or pick, so one tap sends it (the app skips the sheet)
    quick = {r[0] for r in rows(con, f"""SELECT r.id FROM rounds r WHERE r.id IN ({_qs(live)})
        AND NOT EXISTS (SELECT 1 FROM round_questions WHERE round_id = r.id) AND (SELECT COUNT(*) FROM round_departments WHERE round_id = r.id) <= 1""",
        *(x["id"] for x in live.values()))} if live else set()
    # the last CLUB_QUIET: what makes a club quiet (no event, post or round) and what Popular's rank counts.
    # Sent to every viewer, so public ones only: the numbers must not give away a team's closed meetings or posts
    cut = core.now() - CLUB_QUIET
    events = count("events", "AND status = 'published' AND hidden_at IS NULL AND visibility = 'public' AND MAX(created_at, COALESCE(starts_at, 0)) > ?", cut)
    posts = count("posts", "AND hidden_at IS NULL AND audience = 'public' AND created_at > ?", cut)
    rounds = {r[0] for r in rows(con, f"SELECT DISTINCT org_id FROM rounds WHERE org_id IN ({q}) AND closes_at > ?", *ids, cut)}  # open now or closed inside it
    won = awards(con, ids)
    # has someone "Message the club" writes to (_contact's rule, its yes or no): the list carries it, so the club's sheet
    # lays its footer out once, before its page is read
    writable = {r[0] for r in rows(con, f"""SELECT DISTINCT m.org_id FROM org_members m JOIN orgs o ON o.id = m.org_id JOIN users u ON u.id = m.user_id
        WHERE m.org_id IN ({q}) AND o.members_hidden = 0 AND m.role IN ('president', 'vice') AND u.tg_username IS NOT NULL
        AND u.tg_username != '' AND u.banned_at IS NULL""", *ids)}
    return {o["id"]: {
        **org_ref(con, o, files), "description": o["description"], "links": shown_links(o["links"]),
        **({"i18n": json.loads(o["i18n"])} if o["i18n"] else {}),
        "round": {"id": (rid := live[o["id"]]["id"]), "closesAt": live[o["id"]]["closes_at"], "quick": rid in quick} if o["id"] in live else None,
        "subscribers": subs.get(o["id"], 0), "members": members.get(o["id"], 0), "upcoming": upcoming.get(o["id"], 0),
        # The preview shows only the title; full descriptions still come from the event's own page.
        "last": {"id": e["id"], "title": e["title"], "startsAt": e["starts_at"],
                 **({"i18n": {k: {"title": x["title"]} for k, x in json.loads(e["i18n"]).items()}} if e["i18n"] else {})}
        if (e := last.get(o["id"])) else None,
        "recruiting": bool(o["recruiting"]), "membersHidden": bool(o["members_hidden"]), "joinQuestions": _join_qs(o),
        "canBroadcast": bool(o["can_broadcast"]), "canOversee": bool(o["can_oversee"]),
        "top": bool(o["top_at"]) and not o["official"],  # the Ascent's top: its own block in the clubs list
        "category": o["category"], "awards": won.get(o["id"], []), "writable": o["id"] in writable,
        "quiet": o["kind"] == "club" and not o["official"] and o["created_at"] <= cut
        and not (events.get(o["id"]) or posts.get(o["id"]) or o["id"] in rounds),
        "rank": members.get(o["id"], 0) + 5 * events.get(o["id"], 0) + 2 * posts.get(o["id"], 0),  # Popular's order
        "eventRating": ratings.get(o["id"]) if o["status"] == "active" and o["kind"] in ("club", "school") else None,
    } for o in found}


def awards(con, ids: list[int]) -> dict[int, list[dict]]:
    """KBTU Awards a club won (types.ts Org.awards), newest year first; one query for all the clubs."""
    won: dict[int, list[dict]] = {}
    for r in rows(con, f"SELECT org_id, year, title FROM org_awards WHERE org_id IN ({_qs(ids)}) ORDER BY year DESC, created_at, title", *ids):
        won.setdefault(r["org_id"], []).append({"year": r["year"], "title": r["title"]})
    return won


def set_award(con, actor: int | None, oid: int, year: object, title: object, on: bool) -> bool:
    """Add (on) or remove a club's KBTU Awards nomination (the admin CLI, Admin's club page); False: nothing changed."""
    title = title.strip() if isinstance(title, str) else ""
    if not (isinstance(year, int) and 2000 <= year <= 2100 and 0 < len(title) <= 80 and title.isprintable()):
        raise ApiError("bad_input")
    with tx(con):
        if not one(con, "SELECT 1 FROM orgs WHERE id = ?", oid):
            raise ApiError("not_found")
        n = con.execute("INSERT OR IGNORE INTO org_awards (org_id, year, title, created_at) VALUES (?, ?, ?, ?)", (oid, year, title, core.now())).rowcount if on \
            else con.execute("DELETE FROM org_awards WHERE org_id = ? AND year = ? AND title = ?", (oid, year, title)).rowcount
        if n:
            log_action(con, actor, "org_award" if on else "org_award_del", f"org:{oid}", json.dumps({"year": year, "title": title}))
    core._SHARED.clear()  # the lists' cached part holds the awards
    return bool(n)


def hidden_day(con) -> None:
    """11:00 (Almaty) daily: the president of a club under CLUB_MIN hears once that the registry doesn't show it
    (notify's unique key is the once). Two days' grace: a new club is still gathering its people."""
    local = core.now() + core.TZ
    if local % 86400 < 11 * 3600 or not _once(con, "club_hidden_day", str(local // 86400)):
        return
    for uid, oid in rows(con, """SELECT m.user_id, o.id FROM orgs o JOIN org_members m ON m.org_id = o.id AND m.role = 'president'
            WHERE o.kind = 'club' AND o.status = 'active' AND o.created_at < ?
            AND (SELECT COUNT(*) FROM org_members x WHERE x.org_id = o.id) < ?""", core.now() - 2 * 86400, CLUB_MIN):
        notify(con, uid, "club_hidden", f"chid:{oid}")


def _join_qs(o: sqlite3.Row) -> list[dict]:
    """The always-open applications' questions (types.ts RoundQuestion; the id is the position)."""
    return [{"id": i, "kind": k, "text": t, "options": opts or None, "required": req, "tagId": None}
            for i, (k, t, opts, req, _) in enumerate(json.loads(o["join_questions"] or "[]"))]


CLUB_MIN = 5  # a club of fewer isn't in the registry (official ones too)
CLUB_QUIET = 30 * 86400  # no event, post or round this long: "quiet" (_org_parts), folded at the end of Initiatives; new clubs get this long too
CATEGORIES = ("it", "art", "sport", "business", "science", "volunteer")  # types.ts OrgCategory; the Clubs tab's tiles


def listed(con, v: Viewer, small: bool = False) -> list[sqlite3.Row]:
    """The clubs the registry shows me (orgs(), search.clubs). A club under CLUB_MIN people isn't a club yet:
    off the registry for everyone but its own (the admin too: one interface); its page (org) and its events
    stay reachable, and search finds it (small=True, every club not hidden). One subquery for all, never per card.
    The open round's id rides along: core.shared() keys a club's cached part by its row, so a round opened or closed
    shows at once in every worker, not SHARED_TTL later (a student's "Apply" sent a join request meanwhile)."""
    return rows(con, """SELECT *, (SELECT MAX(r.id) FROM rounds r WHERE r.org_id = o.id AND r.status = 'open') AS open_round
        FROM orgs o WHERE status = 'active' AND kind NOT IN ('office','app')
        AND (kind != 'club' OR EXISTS (SELECT 1 FROM org_members m WHERE m.org_id = o.id AND m.user_id = ?)
             OR (SELECT COUNT(*) FROM org_members m WHERE m.org_id = o.id) >= ?)""", v.id, 0 if small else CLUB_MIN)


def orgs(con, v: Viewer) -> list[dict]:
    # the registry's own, and those under its size bar marked `small`: the app keeps them for search alone
    shown = {o["id"] for o in listed(con, v)}
    found = [{**o, "small": o["id"] not in shown} for o in org_shapes(con, v, listed(con, v, small=True), share=True)]
    return sorted(found, key=lambda o: (not o.get("gov"), not o["subscribed"], -o["subscribers"]))


def org(con, v: Viewer, oid: int, *, demo: bool = False) -> dict:
    o = one(con, "SELECT * FROM orgs WHERE id = ? AND (status = 'active' OR status = 'hidden' AND ?)", oid, v.role == "admin")
    if not o:
        raise ApiError("not_found")
    from ..casting import group_link  # imports logic: here, not at the top
    # Google Play's reviewer (app.is_demo) sees the club, never its people; a club that hides its members hides its leaders too (people())
    hidden = o["members_hidden"] and not role_in(con, v, oid) and v.role not in ("admin", "moderator")
    leaders = [] if demo or hidden else _people(con, oid, "AND m.role IN ('president', 'vice')")
    return {**org_shape(con, v, o), "leaders": leaders, "chats": org_chats(con, oid),
            "contact": _contact(con, oid) if v.student else None, "groupLink": group_link(con, v, oid)}


def _contact(con, oid: int) -> str | None:
    """Whom "Message the club" writes to: the President's @username, else a Vice's (public roles; never a
    Head's). None for a club that hides its members. Only to signed-in students (the people list never shows usernames)."""
    r = one(con, """SELECT u.tg_username FROM orgs o JOIN org_members m ON m.org_id = o.id JOIN users u ON u.id = m.user_id
        WHERE o.id = ? AND o.members_hidden = 0 AND m.role IN ('president', 'vice') AND u.tg_username IS NOT NULL
        AND u.tg_username != '' AND u.banned_at IS NULL
        ORDER BY m.role = 'vice', m.joined_at, m.user_id LIMIT 1""", oid)
    return r[0] if r else None


def _people(con, oid: int, where: str = "") -> list[dict]:
    found = rows(con, f"""SELECT {PERSON_COLS}, m.role, {core.TITLES} FROM org_members m JOIN users u ON u.id = m.user_id
        JOIN students s ON s.user_id = u.id LEFT JOIN org_roles t ON t.id = m.role_id WHERE m.org_id = ? {where}""", oid)
    return sorted(({"person": person_ref(p), "role": p["role"], **core.titled(p)} for p in found),
                  key=lambda m: (-RANK[m["role"]], m["person"]["name"]))


def people(con, v: Viewer, oid: int) -> list[dict]:
    """Everyone in a club or school, for anyone (President and Vice first, a button for the rest), unless
    the club hides the list: then its own people and the app's staff only. Names and roles, never @usernames (team()).
    Signed-in students only: a guest Telegram account must not map people to their clubs (as profiles.person())."""
    need_student(v)
    o = one(con, "SELECT members_hidden FROM orgs WHERE id = ? AND status = 'active'", oid)
    if not o:
        raise ApiError("not_found")
    if o["members_hidden"] and not role_in(con, v, oid) and v.role not in ("admin", "moderator"):
        raise ApiError("forbidden")
    return _people(con, oid)


def subscribe(con, v: Viewer, oid: int, on: bool) -> dict:
    with tx(con):
        need_student(v)
        if on and not one(con, "SELECT 1 FROM orgs WHERE id = ? AND status = 'active'", oid):
            raise ApiError("not_found")  # before the row: none kept for a hidden club, no 500 for a gone one
        if on:
            con.execute("INSERT OR IGNORE INTO subscriptions (user_id, org_id, created_at) VALUES (?, ?, ?)", (v.id, oid, core.now()))
        else:
            con.execute("DELETE FROM subscriptions WHERE user_id = ? AND org_id = ?", (v.id, oid))
    return org(con, v, oid)


# ---------------------------------------------------------------- the club's own profile


def update_org(con, v: Viewer, oid: int, body: dict) -> dict:
    """The club's own profile and settings (Vice+): whether it takes applications, and what students see on its
    sheet — the name and its short one, its logo (an upload of the editor's; null: the emoji on its cover again), emoji
    and cover, about, up to 6 links. Only what is sent changes, all or nothing. DMP may set any club's short name and its name (an official club's name is DMP's alone)."""
    # DMP: any club's abbr, and an official club's name (the club's own Vice+ renames a student initiative)
    if not (body and body.keys() <= {"abbr", "name"} and ("name" not in body or _org(con, oid)["official"]) and overseer(con, v)):
        _may(con, v, oid, "profile")
    bad, sets = object(), {}
    text = lambda k: str(body.get(k) or "").strip()  # noqa: E731
    if "recruiting" in body:
        sets["recruiting"] = body["recruiting"] if isinstance(body["recruiting"], bool) else bad
    if "joinQuestions" in body:  # the always-open applications' own questions, as a round's (casting.py)
        from ..casting import clean_questions
        sets["join_questions"] = json.dumps(clean_questions(body["joinQuestions"], []), ensure_ascii=False) if isinstance(body["joinQuestions"], list) else bad
    if "category" in body:
        sets["category"] = body["category"] if body["category"] is None or body["category"] in CATEGORIES else bad
    if "membersHidden" in body:
        sets["members_hidden"] = body["membersHidden"] if isinstance(body["membersHidden"], bool) else bad
    if "name" in body:  # no "KBTU" in it; an acronym it carried becomes the abbr, unless one is sent too; "Club" stays
        named, acro = org_name(text("name"), club=False)  # the club's own choice (else a President's "Cheerleading Club" comes back cut)
        sets["name"] = named if 2 <= len(text("name")) <= 60 else bad
        if acro and "abbr" not in body:
            sets["abbr"] = acro
    if "slug" in body:  # the short link is the President's
        if _roles(con, v).get(oid) != "president":
            raise ApiError("forbidden")
        s = text("slug").lower()
        sets["slug"] = s if SLUG.fullmatch(s) and s not in RESERVED else bad
        if sets["slug"] is not bad and not _slug_free(con, s, oid):
            raise ApiError("conflict", "taken")
    if "short" in body:
        sets["short"] = text("short").upper() if 1 <= len(text("short")) <= 2 else bad
    if "abbr" in body:  # one word, 2-8 letters or digits (no "_", dots or signs, as in "JCC_KBTU"): it sits inline beside a role or a place
        sets["abbr"] = text("abbr") if re.fullmatch(r"[^\W_]{2,8}", text("abbr")) else bad
    if "emoji" in body:
        sets["emoji"] = text("emoji") if re.fullmatch(r"[a-z0-9_]{1,40}", text("emoji")) else bad
    if "cover" in body:
        c = body["cover"]
        sets["cover"] = c if isinstance(c, int) and not isinstance(c, bool) and 0 <= c < COVERS else bad
    if "description" in body:
        sets["description"] = text("description") if len(text("description")) <= 600 else bad
    if "links" in body:
        sets["links"] = json.dumps(body["links"]) if _links_ok(body["links"]) else bad
    if "logoId" in body:
        lg = body["logoId"]
        if lg is not None and (not isinstance(lg, int) or isinstance(lg, bool)):
            sets["logo_file_id"] = bad
        elif lg != _org(con, oid)["logo_file_id"]:  # the logo it has stays, whoever uploaded it
            own = lg is None or one(con, "SELECT 1 FROM files WHERE id = ? AND kind = 'event_cover' AND owner_id = ?", lg, v.id)
            sets["logo_file_id"] = lg if own else bad
    if not body or any(x is bad for x in sets.values()):
        raise ApiError("bad_input")
    if sets:
        before = _org(con, oid)
        shown = json.loads(before["i18n"]) if before["i18n"] else {}
        for k in ("name", "description"):  # the app showed a translation in the form: sent back unchanged, it's no edit
            if k in sets and any(sets[k] == f.get(k) for f in shown.values()):
                sets[k] = before[k]
        with tx(con):  # the name checked and taken at once
            if sets.get("name", before["name"]) != before["name"]:
                if before["official"] and not overseer(con, v):  # the ✓ was given to this name: DMP renames an official club
                    raise ApiError("forbidden", "name")
                _rename_ok(con, oid, sets["name"])
            for k in ("abbr", "short"):
                if sets.get(k, before[k]) != before[k]:
                    _looks_ok(sets[k])
            if sets.get("slug", before["slug"]) != before["slug"]:  # the old short link stays this club's
                if not _slug_free(con, sets["slug"], oid):
                    raise ApiError("conflict", "taken")
                _keep_name(con, before["slug"], oid)
            con.execute(f"UPDATE orgs SET {', '.join(k + ' = ?' for k in sets)} WHERE id = ?", (*sets.values(), oid))  # keys from the list above
        if "description" in sets and sets["description"] != before["description"]:
            con.execute("UPDATE orgs SET lang = NULL, ai_tries = 0 WHERE id = ?", (oid,))  # translated again (ai.py)
        if before["i18n"] and (gone := {k for k in ("name", "description") if k in sets and sets[k] != before[k]}):
            # a field edited by hand (in Russian, or whatever was typed) is shown as typed in every language
            tr = {lang: g for lang, f in json.loads(before["i18n"]).items() if (g := {k: x for k, x in f.items() if k not in gone})}
            con.execute("UPDATE orgs SET i18n = ? WHERE id = ?", (json.dumps(tr, ensure_ascii=False), oid))
    if sets.keys() - {"recruiting"}:
        log_action(con, v.id, "org_edit", f"org:{oid}", json.dumps(sorted(sets.keys() - {"recruiting"})))
    core._SHARED.clear()  # event cards carry the club's name and logo: seen at once here (other workers: SHARED_TTL)
    return org(con, v, oid)


def delete_org(con, v: Viewer, oid: int) -> None:
    """A President's own club made by mistake goes (else its President is stuck as the President of one): only
    a student club nobody else is in, that never published an event and isn't official; otherwise conflict says why
    (members / events / official). As the admin's hide (oversight.admin_hide_org): hidden, never removed, so the admin
    can bring it back; audit-logged. The President leaves it (role history by its trigger)."""
    with tx(con):
        o = one(con, "SELECT * FROM orgs WHERE id = ? AND status = 'active'", oid)
        if not o:
            raise ApiError("not_found")
        if role_in(con, v, oid) != "president":
            raise ApiError("forbidden")
        if o["official"] or o["kind"] != "club":
            raise ApiError("conflict", "official")
        if one(con, "SELECT 1 FROM org_members WHERE org_id = ? AND user_id != ?", oid, v.id):
            raise ApiError("conflict", "members")
        if one(con, "SELECT 1 FROM events WHERE org_id = ? AND status != 'draft'", oid):
            raise ApiError("conflict", "events")
        con.execute("UPDATE orgs SET status = 'hidden' WHERE id = ?", (oid,))
        con.execute("DELETE FROM org_members WHERE org_id = ?", (oid,))
        log_action(con, v.id, "org_delete", f"org:{oid}", json.dumps({"name": o["name"]}, ensure_ascii=False))
    core._SHARED.clear()


# split out by topic (the same names, reached here as before); imported last: each imports this one
from .clubs_join import COVERS, REAPPLY, UNDO_WAIT, _links_ok, _may_ask, _request_state, apply  # noqa: E402,F401
from .clubs_join import apply_club, club_applications, decide_club_application, decide_join  # noqa: E402,F401
from .clubs_join import join_requests, my_club_application, shown_links, social_links  # noqa: E402,F401
from .clubs_join import undo_club_refusal, withdraw  # noqa: E402,F401
from .clubs_official import ask_official, decide_official, official_path, official_requests  # noqa: E402,F401
from .clubs_official import stories_open, undo_official  # noqa: E402,F401
from .clubs_setup import OFFICIAL_ROLES, SCHOOLS, _keep_name, _official, add_link, create_org  # noqa: E402,F401
from .clubs_setup import drop_link, fill_abbrs, org_links, seed_schools, start_by_slug  # noqa: E402,F401
# the other domains' (the split parts read some through this module), imported last: they import this one too,
# and each needs the other's names only when a function runs
from . import core, oversight  # noqa: E402,F401
from .chatlist import org_chats  # noqa: E402
from .oversight import DMP_COLS  # noqa: E402,F401
from .seats import joined, notify, notify_staff  # noqa: E402,F401
from .teams import _ordered, banned  # noqa: E402,F401
