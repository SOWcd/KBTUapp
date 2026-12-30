"""Event cards and photos: an event's card and full page (types.ts EventCard, EventFull), uploaded photos and their
shapes. The other domains' parts of a page come through core, which imports them last."""
from __future__ import annotations

import json
import sqlite3

from ..db import tx
from .core import ApiError, GUESTS_SEEN, PERSON_COLS, Viewer, _by_id, _qs, can, door_at, one, org_ref, person_ref, rows, shared
from .core import may_cover, next_id
from . import core


def media_shape(f: sqlite3.Row) -> dict:
    """types.ts Media. Relative URLs: the app resolves them against its own address (routes/pages.py serves /media/)."""
    return {"id": f["id"], "url": f"media/{f['path']}.webp", "thumb": f"media/{f['path']}.t.webp", "w": f["width"], "h": f["height"], "blur": "", "color": f["color"]}


def photo(con, file_id: int | None) -> dict | None:
    f = one(con, "SELECT * FROM files WHERE id = ?", file_id) if file_id else None
    return media_shape(f) if f else None


def _focus_of(s: str | None) -> list[float] | None:
    return [float(c) for c in s.split(",")] if s else None


def _event_cover(con, e: sqlite3.Row, files: dict | None = None, by: list | None = None) -> dict | None:
    """types.ts Media with its focus, and `formats`: those that have their own crop ({focus}) or their own photo (a whole
    Media) over it (event_covers). by: that event's rows when a list read them once for all its events."""
    cover = media_shape(files[e["cover_file_id"]]) if files and e["cover_file_id"] in files else photo(con, e["cover_file_id"])
    if cover:
        cover["focus"] = _focus_of(e["cover_focus"])
        own = {}
        for r in rows(con, "SELECT * FROM event_covers WHERE event_id = ?", e["id"]) if by is None else by:
            f = files[r["file_id"]] if files and r["file_id"] in files else one(con, "SELECT * FROM files WHERE id = ?", r["file_id"]) if r["file_id"] else None
            own[r["format"]] = {**(media_shape(f) if f else {}), "focus": _focus_of(r["focus"])}
        if own:
            cover["formats"] = own
    return cover


UPLOAD_LIMIT = {"receipt": 8, "avatar": 8, "cover": 24, "album": 40, "document": 8, "cert_template": 12, "video": 4}
UPLOAD_WINDOW = 600


def upload_attempt(con, v: Viewer, kind: str) -> None:
    """Reserve processing before decoding. One small counter per person and kind across workers and transports."""
    _rate_attempt(con, f"upload:{v.id}:{kind}", UPLOAD_LIMIT[kind], UPLOAD_WINDOW)


def rate_attempt(con, uid: int, action: str, cap: int, window: int = 600) -> None:
    """Reserve a short burst slot across workers. Call before external work or inside the write it protects."""
    _rate_attempt(con, f"rate:{uid}:{action}", cap, window)


def export_attempt(con, v: Viewer) -> None:
    """Share the Telegram file budget across rosters and reports before building or auditing a file."""
    rate_attempt(con, v.id, "telegram_file", 30)


def forum_report_attempt(con, uid: int) -> None:
    rate_attempt(con, uid, "forum_comment_report", 20)


def _rate_attempt(con, key: str, cap: int, window: int) -> None:
    with tx(con):
        t = core.now()
        row = one(con, "SELECT value FROM meta WHERE key = ?", key)
        start, count = map(int, row[0].split(":")) if row else (t, 0)
        if t >= start + window:
            start, count = t, 0
        if count >= cap:
            raise ApiError("rate_limited")
        con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, f"{start}:{count + 1}"))


def add_photo(con, v: Viewer, saved: dict) -> dict:
    """A processed upload (media.save) becomes a file the uploader can put on an event. Organizers only (Head+), and the admin."""
    if not may_cover(con, v):
        raise ApiError("forbidden")
    f = one(con, "SELECT * FROM files WHERE sha256 = ? AND kind = 'event_cover' AND owner_id = ?", saved["sha256"], v.id)
    if not f:
        cur = con.execute("""INSERT INTO files (sha256, kind, mime, bytes, width, height, path, owner_id, created_at, color)
            VALUES (?, 'event_cover', 'image/webp', ?, ?, ?, ?, ?, ?, ?)""", (saved["sha256"], saved["bytes"], saved["width"], saved["height"],
                                                                        saved["path"], v.id, core.now(), saved["color"]))
        f = one(con, "SELECT * FROM files WHERE id = ?", cur.lastrowid)
    return media_shape(f)


def card(con, v: Viewer, e: sqlite3.Row) -> dict:
    return cards(con, v, [e])[0]


def receipt_warnings(receipt: sqlite3.Row | None) -> list[str]:
    if not receipt or receipt["status"] != "accepted" or receipt["reviewed_at"] is not None:
        return []
    return [x for x in receipt["flags"].split(",") if x and x not in ("spot", "partial", "resent")]


def cards(con, v: Viewer, evs: list[sqlite3.Row], share: bool = False) -> list[dict]:
    """Event cards (types.ts EventCard). A list asks each thing once for all its events: card by card, the Afisha of a
    few hundred events is 1200 queries and the slowest call of the app's start. share: the lists everyone
    opens (Afisha) take the part that is the same for all from shared(); a single card is always read fresh."""
    if not evs:
        return []
    ids = [e["id"] for e in evs]
    q = _qs(ids)
    part = shared("event", evs, lambda found: _event_parts(con, found)) if share else _event_parts(con, evs)
    mine = {r["event_id"]: r for r in rows(con, f"SELECT * FROM registrations WHERE user_id = ? AND event_id IN ({q})", v.id, *ids)}
    regs = [r["id"] for r in mine.values()]
    receipts = {c["registration_id"]: c for c in rows(con, f"""SELECT c.registration_id, c.status, c.flags, c.reviewed_at FROM receipts c JOIN registrations r ON r.id = c.registration_id
        WHERE c.registration_id IN ({_qs(regs)}) AND c.created_at >= r.created_at ORDER BY c.id""", *regs)}  # the last one of this seat wins
    rated = dict(rows(con, f"SELECT event_id, score FROM event_ratings WHERE user_id = ? AND event_id IN ({q})", v.id, *ids))
    saved = {r[0] for r in rows(con, f"SELECT event_id FROM saved_events WHERE user_id = ? AND event_id IN ({q})", v.id, *ids)}
    asks = dict(rows(con, f"SELECT event_id, status FROM team_asks WHERE user_id = ? AND event_id IN ({q})", v.id, *ids))  # seats.team_ask
    friends: dict[int, list] = {}
    if v.student:  # friends see where you go only if you allow it; guests see nobody; nobody at a private-guests org's (GUESTS_SEEN)
        for p in rows(con, f"""SELECT {PERSON_COLS}, r.event_id AS ev FROM registrations r JOIN users u ON u.id = r.user_id
                LEFT JOIN students s ON s.user_id = u.id WHERE r.event_id IN ({q}) AND r.status = 'going' AND u.show_going = 1 AND {GUESTS_SEEN.format(e='r.event_id')}
                AND r.user_id IN (SELECT b FROM friendships WHERE a = ? UNION SELECT a FROM friendships WHERE b = ?) ORDER BY r.id""", *ids, v.id, v.id):
            friends.setdefault(p["ev"], []).append(person_ref(p))
    out = []
    for e in evs:
        reg, my = mine.get(e["id"]), None
        if reg:
            my = {"status": reg["status"], "cancelReason": reg["cancel_reason"], "ticketCode": reg["ticket_code"].partition("-")[2] if reg["status"] == "going" else None,
                  "holdUntil": reg["hold_until"], "checkedInAt": reg["checked_in_at"], "receipt": c["status"] if (c := receipts.get(reg["id"])) else "none",
                  "receiptFlags": receipt_warnings(c),
                  "free": bool(reg["free"]),
                  "ics": f"/api/events/{e['id']}/ics?k={core.ics_sig(e['id'])}" if reg["status"] == "going" and e["visibility"] == "public" and not e["school"] else None,
                  "rating": rated.get(e["id"]) if reg["checked_in_at"] is not None else None,
                  "ratingDismissed": bool(reg["rating_dismissed"]), "note": reg["note"]}
        out.append({**part[e["id"]], "my": my, "saved": e["id"] in saved, "friends": friends.get(e["id"], []),
                    **({"teamAsk": a} if (a := asks.get(e["id"])) else {})})
    return out


def _event_parts(con, evs: list[sqlite3.Row]) -> dict[int, dict]:
    """The part of each event's card that is the same for every viewer."""
    ids = [e["id"] for e in evs]
    q = _qs(ids)
    taken = dict(rows(con, f"SELECT event_id, COUNT(*) FROM registrations WHERE event_id IN ({q}) AND (status IN ('hold','going') OR checked_in_at IS NOT NULL) GROUP BY event_id", *ids))
    paid = [e["id"] for e in evs if e["price"] and e["free_first"]]  # free seats for 1st-years are counted only where there are some
    free = dict(rows(con, f"SELECT event_id, COUNT(*) FROM registrations WHERE event_id IN ({_qs(paid)}) AND status = 'going' AND free = 1 GROUP BY event_id",
                     *paid)) if paid else {}
    orgs = _by_id(con, "orgs", (e["org_id"] for e in evs))
    co = core.cohosts_of(con, ids)  # the accepted co-host club, shown beside the host ("Crystal × JCC")
    slides: dict[int, list] = {}
    for r in rows(con, f"SELECT event_id, file_id FROM event_slides WHERE event_id IN ({q}) ORDER BY pos", *ids):
        slides.setdefault(r["event_id"], []).append(r["file_id"])
    covers: dict[int, list] = {}  # a format's own crop or photo (event_covers)
    for r in rows(con, f"SELECT * FROM event_covers WHERE event_id IN ({q})", *ids):
        covers.setdefault(r["event_id"], []).append(r)
    files = _by_id(con, "files", [*(e["cover_file_id"] for e in evs), *(o["logo_file_id"] for o in [*orgs.values(), *co.values()]),
                                  *(i for s in slides.values() for i in s), *(r["file_id"] for c in covers.values() for r in c)])
    videos = _by_id(con, "videos", (e["video_id"] for e in evs))
    santas = core.santa.parts(con, ids)  # Secret Santa is on: sign-up asks a wishlist (santa.py)
    return {e["id"]: (core.lend if e["hidden_at"] or orgs[e["org_id"]]["status"] == "hidden" else dict)({
        "id": e["id"], "org": org_ref(con, orgs[e["org_id"]], files), "coHost": org_ref(con, co[e["id"]], files) if e["id"] in co else None,
        "status": e["status"], "title": e["title"],
        "startsAt": e["starts_at"], "endsAt": e["ends_at"], "publishedAt": e["published_at"], "place": e["place"], "placeUrl": e["place_url"],
        "online": e["online"] is not None, "onlineUrl": e["online"] or None,  # validated when saved (online_url)
        "cover": _event_cover(con, e, files, covers.get(e["id"], [])),
        "slides": [media_shape(files[i]) for i in slides.get(e["id"], []) if i in files],
        "emoji": e["emoji"], "color": e["color"], "tint": e["tint"] or "#3B6BFF", "seats": e["seats"], "taken": taken.get(e["id"], 0),
        "firstYear": bool(e["first_year"]), "needsPhone": bool(e["needs_phone"]), "needsVolunteers": e["volunteers"], "externalUrl": e["external_url"], "guestHost": e["guest_host"],
        # its own questions at sign-up ("questions" is Studio's count)
        "form": json.loads(e["questions"]) if e["questions"] else None, "price": e["price"], "visibility": e["visibility"],
        "regUntil": e["reg_until"], "doorAt": door_at(e) if e["starts_at"] else None, "lateSignup": bool(e["late_signup"]), "freeFirst": e["free_first"] if e["price"] else None,
        "guestList": bool(e["guest_list"]), "ageCheck": bool(e["age_check"]),
        "freeLeft": max(0, e["free_first"] - free.get(e["id"], 0)) if e["price"] and e["free_first"] else None,
        "leadersFrom": e["leaders_from"], "meeting": bool(e["meeting"]),
        **({"school": e["school"]} if e["school"] else {}),  # only its students see it (seats.school_ok): their label
        **({"teamMin": e["team_min"], "teamMax": e["team_max"], "teamCap": e["team_cap"]} if e["team_max"] is not None else {}),  # a team event (evteams.py)
        "video": core.video_shape(x) if (x := videos.get(e["video_id"])) and x["status"] == "ready" else None,
        **({"santa": santas[e["id"]]} if e["id"] in santas else {}),
        **({"i18n": {k: {"title": x["title"]} for k, x in json.loads(e["i18n"]).items()}} if e["i18n"] else {}),
    }) for e in evs}


def full(con, v: Viewer, e: sqlite3.Row) -> dict:
    head = can(con, v, e["org_id"], "events")  # the club's team only: the app's admin sees the event as a student does
    c = card(con, v, e)
    # the treasurer's Kaspi name and phone: only to who pays (a held or taken seat) and the club's team, never to all;
    # the admin from Admin (staff_org) runs the event but gets none of the club's own: no Kaspi details, no DMP memo,
    # no rating comments
    lent = v.staff_org == e["org_id"] and not v.lent_full  # the creator sees it as its President does
    pay = head and not lent or can(con, v, e["org_id"], "money") or (c["my"] or {}).get("status") in ("hold", "going")
    out = _full(con, v, e, c, head, pay)
    if e["status"] == "draft":  # a member's draft and its way to the club's yes (organizing.submit_event)
        r = one(con, "SELECT asked_at, reason FROM event_reviews WHERE event_id = ?", e["id"])
        out["review"] = {"mine": e["created_by"] == v.id, "askedAt": r["asked_at"] if r else None, "reason": r["reason"] if r else None}
    if v.lent_full and v.staff_org == e["org_id"]:
        out["lentFull"] = True  # the editor shows him its President's rows (app.viewer decided)
    if lent:
        out["memo"] = None
        if out["ratings"]:
            out["ratings"]["comments"] = []
    return core.lend(out) if e["hidden_at"] else out


def _full(con, v: Viewer, e: sqlite3.Row, c: dict, head: bool, pay: bool) -> dict:
    return {**c, **({"i18n": json.loads(e["i18n"])} if e["i18n"] else {}), "description": e["description"],
            "payToName": e["pay_to_name"] if pay else None, "payPhone": e["pay_phone"] if pay else None, "meetingTag": e["meeting_tag"], "forBoard": bool(e["for_board"]),
            "memo": json.loads(e["memo"]) if head and e["memo"] else None, "cohost": core.cohost_view(con, e) if head else None,
            "crew": core.crew_view(con, v, e), "myCrew": core.crew_kind(con, v, e),  # the door helpers (crew.py): theirs to give, mine to use
            "badgeName": e["badge_name"], **core._album_view(con, v, e), "commentsOn": bool(e["comments_on"]),
            "doc": _doc_view(con, e["id"]),
            "discuss": e["channel_link"] if e["comments_on"] else None,  # its post's comments in Telegram (the talk is there)
            "comments": one(con, "SELECT COUNT(*) FROM comments WHERE event_id = ? AND deleted_at IS NULL", e["id"])[0],
            "updates": [{"id": u["id"], "body": u["body"], "at": u["created_at"], "canDelete": head}
                        for u in rows(con, """SELECT * FROM event_updates WHERE event_id = ? AND body != ?
                            ORDER BY created_at DESC, id DESC LIMIT 10""", e["id"], REMOVED_UPDATE)],
            **core._rating_view(con, v, e, head), "volunteers": core._volunteers_view(con, v, e, head), "teams": core.evteams.view(con, v, e, head),
            **core.santa.view(con, v, e, head),
            "chat": e["chat_link"] if e["chat_link"] and (head or core._chat_ok(con, e, v.id)) else None, "chatLinked": bool(e["chat_id"]) if head else None,
            # no video, no query (most events): `id = NULL` matches nothing, yet it would still be asked on every sheet opened
            "wideVideo": core.video_shape(x) if e["wide_video_id"] and (x := one(con, "SELECT * FROM videos WHERE id = ?", e["wide_video_id"])) and (head or x["status"] == "ready") else None,
            # the editor sees its video while it is still being compressed (or why it failed)
            **({"video": core.video_shape(x)} if head and e["video_id"] and (x := one(con, "SELECT * FROM videos WHERE id = ?", e["video_id"])) else {})}


REMOVED_UPDATE = "  "  # the body CHECK requires two characters, and validated posts cannot be all whitespace


def next_update_id(con) -> int:
    floor = 0
    if not one(con, "SELECT 1 FROM meta WHERE key = 'seq:event_updates'"):
        # A deleted update from before the high-water mark can still have a queued notice.
        floor = one(con, """SELECT COALESCE(MAX(CAST(substr(ref, 5) AS INTEGER)), 0)
            FROM bot_outbox WHERE kind = 'event_update' AND ref LIKE 'upd:%'""")[0]
    return next_id(con, "event_updates", floor=floor)


def _doc_view(con, eid: int) -> dict | None:
    """types.ts EventDoc: the event's rules as its pages' pictures (organizing.put_doc); title None: the app says "Rules"."""
    r = one(con, "SELECT title, pages FROM event_docs WHERE event_id = ?", eid)
    return {"title": r["title"], "pages": [{"url": f"media/{p['path']}.webp", "thumb": f"media/{p['path']}.t.webp", "w": p["w"], "h": p["h"],
            "blur": "", "color": p["color"]} for p in json.loads(r["pages"])]} if r else None
