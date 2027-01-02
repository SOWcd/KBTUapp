"""The event editor's fields, checked: questions at sign-up, the campus place, online, a meeting's "For whom", the
covers, the price and the partner, the club's own translations (organizing.py is the map)."""
from __future__ import annotations

import json
import re
import sqlite3

from ..ai import fit
from .core import ApiError, RANK, TWO_GIS, Viewer, can, log_action, one, overseer, role_in, rows


QUESTIONS_MAX, QUESTION_MAX, OPTION_MAX = 5, 80, 40


def clean_questions(raw: object) -> str | None:
    """The editor's questions at sign-up, checked: up to 5, each its words (2-80), text or a choice of 2-8 options
    (1-40 each, no repeats), required or not. None: no questions. Kept as JSON."""
    if raw is None or raw == []:
        return None
    if not isinstance(raw, list) or len(raw) > QUESTIONS_MAX:
        raise ApiError("bad_input", "questions")
    out = []
    for q in raw:
        if not isinstance(q, dict):
            raise ApiError("bad_input", "questions")
        label, kind = " ".join(str(q.get("label") or "").split()), q.get("kind")
        opts = [" ".join(str(o).split()) for o in q.get("options") or []] if kind == "choice" else []
        if not 2 <= len(label) <= QUESTION_MAX or kind not in ("text", "choice") or not isinstance(q.get("required", False), bool) \
                or kind == "choice" and not (2 <= len(opts) <= 8 and len(set(opts)) == len(opts) and all(1 <= len(o) <= OPTION_MAX for o in opts)):
            raise ApiError("bad_input", "questions")
        out.append({"label": label, "kind": kind, **({"options": opts} if opts else {}), "required": bool(q.get("required"))})
    if len({q["label"].lower() for q in out}) != len(out):  # one column each in the table: no two the same
        raise ApiError("bad_input", "questions")
    return json.dumps(out, ensure_ascii=False)


# Main-building sides: a street's name or its two letters, the label, the floors. Only after the letters may a room
# follow ("TB 305"): after a street's whole name a long number is a house. In sync with web/src/lib/campusPlace.ts.
_CAMPUS_SIDES = (
    (r"[t\u0442][b\u0431]|(?:t[oö]le|\u0442[\u043e\u04e9]\u043b\u0435)(?:[- ]?(?:b[iy]|\u0431\u0438))?", "\u0422\u0411", 0, 5),
    (r"[a\u0430][b\u0431]|(?:ab[yi]?la[yi]|\u0430\u0431[\u044b\u0438]?\u043b\u0430\u0439)(?:[- ]?(?:k?han|\u0445\u0430\u043d\u0430?))?", "\u0410\u0411", 0, 4),
    (r"[p\u043f][f\u0444]|panfilova?|\u043f\u0430\u043d\u0444\u0438\u043b\u043e\u0432\u0430?", "\u041f\u0424", 0, 4),
    (r"[kq\u043a\u049b][b\u0431]|(?:[kq]az[yi]bek|[\u043a\u049b]\u0430\u0437[\u044b\u0438]\u0431\u0435\u043a)(?:[- ]?(?:b[iy]|\u0431\u0438))?", "\u041a\u0411", 1, 4),
)
_NTH = r"([0-9])(?:-?(?:st|nd|rd|th|\u044b\u0439|\u043e\u0439|\u0439|\u043e\u043c|\u043c|\u0456\u043d\u0448\u0456|\u043d\u0448\u0456|\u0448\u0456|\u044b\u043d\u0448\u044b|\u043d\u0448\u044b|\u0448\u044b))?"
_LEVEL = r"(?:floor|fl\.?|\u044d\u0442\u0430\u0436[\u0430-\u044f]{0,2}|\u044d\u0442\.?|[\u043a\u049b]\u0430\u0431\u0430\u0442[\u0430-\u044f\u04d9\u0456]{0,3})"
_GAP = r"(?:\s*[·,/:.]\s*|-|\s+[-–]\s+|\s+)?"
_ROOM_AFTER = r"(?:(?:room|aud|kab|cab|\u0430\u0443\u0434|\u043a\u0430\u0431)\.?\s*)?([1-57]\d\d[a-z\u0430-\u044f]?)"
_SIDE_FLOOR = re.compile(rf"([^0-9·,]+?){_GAP}(?:{_LEVEL}\s*)?{_NTH}(?:\s*-?\s*{_LEVEL})?(?:\s*·\s*(.+)|(?:\s*[,/]\s*|\s+){_ROOM_AFTER})?", re.I)
_FLOOR_SIDE = re.compile(rf"{_NTH}\s*-?\s*{_LEVEL}\s*[·,]?\s*([^0-9·,]+)", re.I)  # "3rd floor, TB"
_SIDE_ROOM = re.compile(rf"([^0-9·,]+?){_GAP}{_ROOM_AFTER}", re.I)  # "TB 305"


def campus_place(place: str) -> str | None:
    """Canonical main-building side and floor, optionally followed by a room."""
    text = " ".join(place.split())

    def floor_of(room: str) -> int:  # 7xx: Independence Hall's wing
        return 2 if room[0] == "7" else int(room[0])

    def find(name: str, floor: int, room: str | None = None, code: bool = False) -> str | None:
        for aliases, label, low, high in _CAMPUS_SIDES:
            if low <= floor <= high and (not code or len(name) == 2) and re.fullmatch(aliases, name, re.I):
                label = f"{label} · {floor} \u044d\u0442\u0430\u0436"
                return f"{label} · {room}" if room else label
        return None

    if m := _SIDE_FLOOR.fullmatch(text):
        name, floor, rest, room = m.groups()
        if room:
            return find(name, int(floor), room, code=True) if floor_of(room) == int(floor) else None
        return find(name, int(floor), rest)
    if m := _FLOOR_SIDE.fullmatch(text):
        return find(m[2], int(m[1]))
    m = _SIDE_ROOM.fullmatch(text)
    return find(m[1], floor_of(m[2]), m[2], code=True) if m else None


# a main-building room as people type it ("305", "Aud. 412", "43a", "Main building, 305") or a named place there, the whole
# text (web lib/map.ts reads the same names). Anything else counts as another venue: a message too many beats a wrong building
_MAIN = re.compile(
    r"(?:(?:main building|kbtu|\u043a\u0431\u0442\u0443|\u049b\u0431\u0442\u0443)[\s,\u00b7:-]+)?(?:"
    r"(?:(?:\u0430\u0443\u0434\w*|\u043a\u0430\u0431\w*|aud\w*|room)[.:]?\s*)?\u2116?\s*(?:[1-57]\d{2}[a-cv\u0430-\u0432]?|0?[1-9]\d?[a-gv\u0430-\u0433]?|868[c\u0441])(?:\s*[,(\u00b7].*)?"
    r"|(?:halyk\s+|\u0445\u0430\u043b\u044b\u043a\s+)?(?:co-?work\w*|\u043a\u043e\u0432\u043e\u0440\u043a\w*)|halyk|\u0445\u0430\u043b\u044b\u043a|atrium|\u0430\u0442\u0440\u0438\u0443\u043c\w*|foyer|\u0444\u043e\u0439\u0435|hall|\u0437\u0430\u043b|\u0445\u043e\u043b\u043b"
    r"|canteen|\u0441\u0442\u043e\u043b\u043e\u0432\u0430\u044f|\u0430\u0441\u0445\u0430\u043d\u0430|library|\u0431\u0438\u0431\u043b\u0438\u043e\u0442\u0435\u043a\u0430|\u043a\u0456\u0442\u0430\u043f\u0445\u0430\u043d\u0430"
    r"|(?:(?:hall|\u0437\u0430\u043b)\s+)?(?:independence|\u043d\u0435\u0437\u0430\u0432\u0438\u0441\u0438\u043c\u043e\u0441\u0442\u0438|\u0442\u04d9\u0443\u0435\u043b\u0441\u0456\u0437\u0434\u0456\u043a|kuna[ey]*v|\u043a\u0443\u043d\u0430\u0435\u0432\u0430?|\u049b\u043e\u043d\u0430\u0435\u0432|al-?farabi|\u0430\u043b\u044c-?\u0444\u0430\u0440\u0430\u0431\u0438|\u04d9\u043b-?\u0444\u0430\u0440\u0430\u0431\u0438)(?:\s+(?:hall|\u0437\u0430\u043b\w*|\u0445\u043e\u043b\u043b?\w*))?)",
    re.I)
_OTHER_BUILDING = re.compile(r"building\s*(?:no\.?|\u2116)?\s*2|\u043a\u043e\u0440\u043f\u0443\u0441|dorm|\u043e\u0431\u0449\u0430\u0433|\u0436\u0430\u0442\u0430\u049b\u0445\u0430\u043d\u0430", re.I)


def in_main(place: str) -> bool:
    """A place in the main building; Building 2, the dormitory, an address or an unknown venue is not."""
    return bool(campus_place(place) or _MAIN.fullmatch(place.strip()) and not _OTHER_BUILDING.search(place))


def _place(place: str, url: str | None) -> tuple[str, str | None]:
    """A place and its 2GIS link, checked: a main-building room in its canonical form (no link then), else up to 80
    characters; none is "to be confirmed" (a room asked of DMP)."""
    campus = campus_place(place) if len(place) <= 80 else None
    if campus:
        return campus, None
    if len(place) > 80 or url is not None and not (len(url) <= 500 and TWO_GIS.match(url)):
        raise ApiError("bad_input")
    return place, url


def place_fields(i: dict, was: str | None) -> dict:
    """The place alone, by the editor's own checks (`_place`, `online_fields`): a room, a venue and its 2GIS link,
    online and its link, or none yet. `online` is always said here, true or false. `was`: events.online."""
    place, url = i.get("place"), i.get("placeUrl")
    if not isinstance(place, str) or not (url is None or isinstance(url, str)) or not isinstance(i.get("online"), bool):
        raise ApiError("bad_input")
    place, url = _place(place.strip(), (url or "").strip() or None)
    return {"place": place, "place_url": url} | online_fields(i, was)


def clean_event(i: dict, oversee: bool = False) -> dict:
    """The editor's input, checked. A leaders meeting only from an oversight org
    (DMP), with the lowest role invited."""
    try:
        title, place = str(i["title"]).strip(), str(i["place"]).strip()
        description = str(i.get("description") or "").strip()
        url = (str(i.get("placeUrl") or "")).strip() or None
        starts, ends = int(i["startsAt"]), (int(i["endsAt"]) if i.get("endsAt") is not None else None)
        # capacity is chosen, never a default: a number, or null for no limit; left out is refused (an editor that
        # forgot the field would publish an unlimited event by accident)
        if "seats" not in i:
            raise ApiError("bad_input", "seats")
        seats = i["seats"]
        if not (seats is None or isinstance(seats, int) and not isinstance(seats, bool)):
            raise ApiError("bad_input", "seats")
        reg_until = int(i["regUntil"]) if i.get("regUntil") is not None else None
        emoji, color = str(i["emoji"]), str(i["color"])
        visibility = None if i.get("visibility") is None else str(i["visibility"])  # left out: kept as it is
        leaders = str(i.get("leadersFrom") or "president") if visibility == "leaders" else None
        meeting = i.get("meeting") is True  # a club meeting: team-only, someone's tag or the whole club expected
        # "For whom": one of the club's tags on any team-only event, required or not (_meeting_ok checks it)
        tag = int(i["meetingTag"]) if i.get("meetingTag") is not None else None
        board = i.get("forBoard") is True  # "For whom": the board (Head+), a built-in choice beside the tags
        vol = int(i["volunteers"]) if i.get("volunteers") else None  # how many volunteers it needs; none: off
        late = i.get("lateSignup") is True  # sign-up stays open until the end; no deadline then (_partner_ok checks the rest)
    except (KeyError, TypeError, ValueError):
        raise ApiError("bad_input")
    place, url = _place(place, url)
    ok = (0 < len(title) <= 80 and len(description) <= 2000
          and (ends is None or starts < ends <= starts + 31 * 86400)  # Cap the span in days because the door stays open for the whole event.
          and (seats is None or 0 < seats <= 5000) and (reg_until is None or reg_until <= starts)
          and re.fullmatch(r"#[0-9a-fA-F]{6}", color) and re.fullmatch(r"[a-z0-9_]{1,40}", emoji) and visibility in (None, "public", "members", *(("leaders",) if oversee else ()))
          and leaders in (None, "president", "vice", "head") and (not meeting or visibility == "members" and seats is None)
          and (vol is None or 1 <= vol <= 500 and not meeting) and not (board and tag))
    if not ok:
        raise ApiError("bad_input")
    return {"title": title, "description": description, "starts_at": starts, "ends_at": ends, "place": place, "place_url": url,
            "emoji": emoji, "color": color, "seats": seats, "reg_until": None if late else reg_until, "late_signup": int(late), "first_year": int(bool(i.get("firstYear"))),
            "needs_phone": int(i.get("needsPhone") is True),  # Keep the phone number so the next event can use it at sign-up.
            **({"questions": clean_questions(i["form"])} if "form" in i else {}),  # the questions at sign-up; left out: kept as they are
            "meeting": int(meeting), "meeting_tag": tag, "for_board": int(board), "volunteers": vol, "volunteers_senior": int(bool(vol and i.get("volunteersSenior"))),
            **({"visibility": visibility, "leaders_from": leaders} if visibility else {})}


def online_fields(i: dict, was: str | None) -> dict:
    """An online event, resolved against the saved one (`was`: events.online; None for a new event):
    - `online` left out: kept as it is (`onlineUrl` alone is refused: which way it was meant is unclear);
    - `online: true`: online; `onlineUrl` a link typed by the organizer (any https host, core.online_url), null or ''
      for none yet, left out to keep the saved link;
    - `online: false` (or anything but true): not online, the link gone.
    Online has no place: place and its 2GIS link are cleared whenever the event stays online."""
    if "online" not in i:
        if "onlineUrl" in i:
            raise ApiError("bad_input", "online")
        online = was
    elif i["online"] is not True:
        online = None
    elif "onlineUrl" not in i:
        online = was or ""
    else:
        raw = i["onlineUrl"]
        if raw is not None and not isinstance(raw, str):
            raise ApiError("bad_input", "online")
        link = core.online_url(raw, typed=True)
        if (raw or "").strip() and not link:
            raise ApiError("bad_input", "online")
        online = link or ""
    return {"online": online, **({"place": "", "place_url": None} if online is not None else {})}


def _meeting_ok(con, v: Viewer, oid: int, f: dict, priced: bool, was: tuple | None = None, vis: str = "public") -> None:
    """A meeting has no price. "For whom" (the tag) is one of the club's own, on a team-only event only (a meeting or
    not: a department's get-together today, its required meeting tomorrow). A Head with a department calls only that
    department; `was` (meeting, tag, board) before an edit: what someone else set stays as it is. `vis`: the
    event's visibility after the edit."""
    if f["meeting"] and priced or (f["meeting_tag"] or f["for_board"]) and f.get("visibility", vis) != "members" \
            or f["meeting_tag"] and not one(con, "SELECT 1 FROM org_tags WHERE id = ? AND org_id = ?", f["meeting_tag"], oid):
        raise ApiError("bad_input")
    if (f["meeting"] or f["meeting_tag"] or f["for_board"]) and (f["meeting"], f["meeting_tag"], f["for_board"]) != was \
            and RANK[role_in(con, v, oid) or "member"] < RANK["vice"]:
        own = depts_scope(con, oid, v.id)
        if own is not None and f["meeting_tag"] not in own:
            raise ApiError("forbidden", "dept")


def _cover(con, v: Viewer, body: dict, keep: int | None) -> int | None:
    """The editor's coverId: absent keeps the current photo, null removes it, an id must be the caller's upload."""
    if "coverId" not in body:
        return keep
    if body["coverId"] is None:
        return None
    fid = body["coverId"]
    f = type(fid) is int and 0 < fid < 2**63 and one(con, "SELECT id FROM files WHERE id = ? AND kind = 'event_cover' AND owner_id = ?", fid, v.id)
    if not f:
        raise ApiError("bad_input")
    return f["id"]


def _pictures(con, eid: int) -> list[int]:
    """The files the event's own pictures are: the cover, its formats' photos, the slides (not the guests' album)."""
    return [r[0] for r in rows(con, """SELECT cover_file_id FROM events WHERE id = ?1 AND cover_file_id IS NOT NULL
        UNION SELECT file_id FROM event_slides WHERE event_id = ?1
        UNION SELECT file_id FROM event_covers WHERE event_id = ?1 AND file_id IS NOT NULL""", eid)]


def _focus(body: dict, keep: str | None) -> str | None:
    """The editor's coverFocus: the point of the photo every frame keeps in view, [x, y] from 0 to 1; absent keeps it."""
    if "coverFocus" not in body:
        return keep
    if body["coverFocus"] is None:
        return None
    try:
        x, y = (float(c) for c in body["coverFocus"])
    except (TypeError, ValueError):
        raise ApiError("bad_input")
    if not (0 <= x <= 1 and 0 <= y <= 1):  # NaN fails here too
        raise ApiError("bad_input")
    return f"{x:.3f},{y:.3f}"


FORMATS = ("feed", "card", "list")


def _cover_by(con, v: Viewer, body: dict, eid: int, cover: int | None, was: int | None) -> None:
    """The editor's coverFormats: {format: {focus} | {id, focus} | null}, a format's own crop or its own photo over the one
    cover (the Feed's tall slide, the event's card, a list's thumbnail). Absent keeps them, a format's null goes back to
    the cover; a photo must be on that format already (a co-organizer's) or the caller's upload. No cover: none; another
    cover and nothing said: the crops made for the old one go."""
    if cover is None:
        con.execute("DELETE FROM event_covers WHERE event_id = ?", (eid,))
    elif body.get("coverFormats") is None:
        if cover != was:
            con.execute("DELETE FROM event_covers WHERE event_id = ? AND file_id IS NULL", (eid,))
    else:
        by = body["coverFormats"]
        if not isinstance(by, dict) or set(by) - set(FORMATS):
            raise ApiError("bad_input")
        for k, x in by.items():
            if x is not None and not isinstance(x, dict):
                raise ApiError("bad_input")
            fid, focus = (x.get("id"), _focus({"coverFocus": x.get("focus")}, None)) if x else (None, None)
            if fid is not None and (not isinstance(fid, int) or isinstance(fid, bool) or fid == cover or not one(
                    con, """SELECT 1 FROM event_covers WHERE event_id = ? AND format = ? AND file_id = ?
                    UNION ALL SELECT 1 FROM files WHERE id = ? AND kind = 'event_cover' AND owner_id = ?""", eid, k, fid, fid, v.id)):
                raise ApiError("bad_input")
            if fid is None and focus is None:
                con.execute("DELETE FROM event_covers WHERE event_id = ? AND format = ?", (eid, k))
            else:
                con.execute("INSERT OR REPLACE INTO event_covers (event_id, format, file_id, focus) VALUES (?, ?, ?, ?)", (eid, k, fid, focus))
    core._SHARED.pop(("event", eid), None)  # the Afisha's card shows them


def _pay(con, v: Viewer, body: dict, org: sqlite3.Row, e: sqlite3.Row | None = None) -> dict:
    """The price and where students send it: only an official club's Vice+ set them (the creator from Admin too, logged) (any club's Vice+ makes it free), and they are fixed once the
    first receipt is in; another price also waits for the paid holds to end (a wrong payee can be corrected: a receipt
    to the old one is flagged). Absent keeps them; a null price makes the event free. The phone is kept as +7XXXXXXXXXX.
    freeFirst: how many 1st-year students come free (the first ones to register); it can change any time.
    ponytail: a raised freeFirst doesn't turn 1st-years already holding a seat free; they pay or let it go."""
    if not any(k in body for k in ("price", "payToName", "payPhone", "freeFirst")):
        return {}
    price, name, phone, first = body.get("price", e["price"] if e else None), None, None, None
    if price is not None:
        name = " ".join(str(body.get("payToName", e["pay_to_name"] if e else None) or "").split())
        phone = kz_phone(body.get("payPhone", e["pay_phone"] if e else None))
        first = body.get("freeFirst", e["free_first"] if e else None) or None
        if (not isinstance(price, int) or isinstance(price, bool) or not 1 <= price <= 1_000_000
                or not 2 <= len(name) <= 80 or not phone
                or not (first is None or (isinstance(first, int) and not isinstance(first, bool) and 1 <= first <= 5000))):
            raise ApiError("bad_input")
    new = {"price": price, "pay_to_name": name, "pay_phone": phone, "free_first": first}
    old = {k: e[k] for k in new} if e else dict.fromkeys(new)
    if new == old:
        return {}
    if not (org["official"] or org["top_at"] or price is None) or not can(con, v, org["id"], "money"):  # a club that lost the ✓ may still go free
        raise ApiError("forbidden", "price")
    if e and not e["price"] and price and one(con,
            "SELECT 1 FROM registrations WHERE event_id = ? AND status != 'cancelled'", e["id"]):
        raise ApiError("conflict", "paid")  # an existing free sign-up never becomes a promise to pay
    if e and any(new[k] != old[k] for k in ("price", "pay_to_name", "pay_phone")) \
            and (one(con, "SELECT 1 FROM receipts c JOIN registrations r ON r.id = c.registration_id WHERE r.event_id = ?", e["id"])
                 or e["price"] and price and price != e["price"] and one(con, """SELECT 1 FROM registrations WHERE event_id = ? AND hold_until >= ?
                     AND status IN ('hold', 'going')""", e["id"], core.now())):
        raise ApiError("conflict", "paid")  # someone has paid by these details already
    if v.lent_full and v.staff_org == org["id"] and price is not None and (new["pay_to_name"], new["pay_phone"]) != (old["pay_to_name"], old["pay_phone"]):
        # Record the change without copying the payee's personal details into a permanent log.
        log_action(con, v.id, "staff_kaspi", f"org:{org['id']}", json.dumps({"event": e["id"] if e else None,
            "changed": [label for label, key in (("name", "pay_to_name"), ("phone", "pay_phone")) if new[key] != old[key]]}))
    return new


# a partner's name must not pass for KBTU's own: KBTU, DMP, a council, a school (en, ru)
GUEST_BANNED = re.compile(r"kbtu|\u043a\u0431\u0442\u0443|dmp|\u0434\u043c\u043f|council|\u0441\u043e\u0432\u0435\u0442|school", re.I)
HTTPS = re.compile(r"https://[^\s/?#]+\.[^\s/?#]+(?:[/?#]\S*)?")


def _partner(con, v: Viewer, body: dict, org: sqlite3.Row, e: sqlite3.Row | None = None) -> dict:
    """A partner's event (such as the Incubator's Halloween party): guestHost names the outside host, shown as
    "With <host>" (the club stays the one accountable), externalUrl is where people sign up. Only an official club's
    organizers or DMP set it, and not once people have signed up here. Absent keeps both."""
    if "guestHost" not in body:
        return {}
    host = " ".join(str(body.get("guestHost") or "").split()) or None
    url = str(body.get("externalUrl") or "").strip() or None
    if host and not (len(host) <= 60 and not GUEST_BANNED.search(host) and url and len(url) <= 500 and HTTPS.fullmatch(url)):
        raise ApiError("bad_input", "partner")
    # off again: its link goes with it; an older event's own external_url stays
    new = {"guest_host": host, "external_url": url if host else None if e is None or e["guest_host"] else e["external_url"]}
    old = {k: e[k] for k in new} if e else dict.fromkeys(new)
    if new == old:
        return {}
    if not (org["official"] or org["top_at"] or overseer(con, v) or host is None):  # off again needs no ✓ (a club that lost it)
        raise ApiError("forbidden", "partner")
    if host and e and one(con, "SELECT 1 FROM registrations WHERE event_id = ?", e["id"]):
        raise ApiError("conflict", "taken")
    return new


def _partner_ok(f: dict, e: sqlite3.Row | None = None) -> None:
    """A partner's event has no tickets: no price, public, not a meeting (the link out is the only way in). Late sign-up
    likewise: free, uncapped, public, ours (no receipt judged at the door, no waitlist nobody leaves)."""
    get = lambda k: f[k] if k in f else e[k] if e else None  # noqa: E731
    if get("guest_host") and (get("price") or get("meeting") or (get("visibility") or "public") != "public"):
        raise ApiError("bad_input", "partner")
    if get("late_signup") and (get("price") or get("seats") is not None or get("meeting") or (get("visibility") or "public") != "public"
                               or get("guest_host") or get("external_url")):
        raise ApiError("bad_input", "late")


def _school_only(org: sqlite3.Row, on: object) -> str | None:
    """"Only for <school>": a school's own org alone, and only its own school (its slug, account.school_slug's);
    off (None) is always allowed, so it can be switched off later."""
    if not isinstance(on, bool):
        raise ApiError("bad_input")
    if not on:
        return None
    if org["kind"] != "school" or org["slug"] not in {s["slug"] for s in SCHOOLS}:
        raise ApiError("forbidden", "school")
    return org["slug"]


def _own_tr(body: dict, f: dict) -> dict:
    """The announcement came in all three languages (the fill's `tr`, eventfill.filled): the club's own texts are kept
    as the event's translations, so the AI never translates it. Only all three and only for the very text being saved
    (the editor drops `tr` once the title or description is retyped); anything else: nothing, the AI's turn as ever."""
    tr, langs = body.get("tr"), ("ru", "kk", "en")
    if not isinstance(tr, dict) or tr.get("lang") not in langs:
        return {}
    out = {}
    for k in langs:
        if k == tr["lang"]:
            continue
        x = tr.get(k)
        title, desc = (x.get("title"), x.get("description")) if isinstance(x, dict) else (None, None)
        if not isinstance(title, str) or not isinstance(desc, str) or not title.strip():
            return {}
        out[k] = {"title": fit(" ".join(title.split()), 80), "description": fit(desc.strip(), 2000) if f["description"] else ""}
    return {"i18n": json.dumps(out, ensure_ascii=False), "lang": tr["lang"]}


# the other domains' and organizing's, imported last (as organizing.py does): each needs their names only
# when a function runs
from . import core  # noqa: E402
from .clubs import SCHOOLS  # noqa: E402
from .teams import depts_scope  # noqa: E402
from .organizing import kz_phone  # noqa: E402
