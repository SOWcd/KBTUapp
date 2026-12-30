"""Settings: saving them, correcting a student ID or a name once, my photo and the uploads nothing shows any more."""
from __future__ import annotations

import json
import re

from .. import birthdays, notifications, pymk
from ...db import tx
from ..core import (ApiError, LATIN_NAME, NAME, STUDENT_ID, Viewer, clean_bio, clean_nick, log_action, need_student,
                    one, rows)


FIXABLE = {"studentId": "student_id", "lastName": "last_name", "firstName": "first_name", "middleName": "middle_name",
           "lastLat": "last_lat", "firstLat": "first_lat", "middleLat": "middle_lat"}
# a city typed in: letters (Kazakh's too), spaces, hyphens, a slash for "Taraz/Sarykemer"; the picker offers the big ones
CITY_RE = re.compile(r"[A-Za-z\u0400-\u04ff][A-Za-z\u0400-\u04ff ./-]{1,39}")
ONCE = {**FIXABLE, "course": "course", "school": "school"}  # what My data lists as still mine to correct once (update_me)


class _Taken(ApiError):
    """sid_taken, with the ID and its holder for the admins (update_me); never in the reply, which carries `extra`."""
    def __init__(self, sid: str, holder: int | None):
        super().__init__("conflict", "sid_taken")
        self.sid, self.holder = sid, holder


def sid_tries(con, uid: int) -> int:
    """Student IDs tried on this account in a day: one count of 5, or
    "taken" would tell anyone which IDs are registered. Read it and add to it under one write lock."""
    return one(con, """SELECT COUNT(*) FROM audit_log WHERE target = ? AND at > ? AND (action = 'sid_try'
        OR action = 'identity_fix' AND json_extract(data, '$.field') = 'student_id')""", f"user:{uid}", core.now() - 86400)[0]


def fix_identity(con, uid: int, col: str, raw: object, admin: bool = False) -> None:
    """Settings → My data: a student corrects their student ID or a name once each (it came in wrong: a classmate's ID
    from the freshmen list, a typo at sign-up, the name in another script); the Latin name the same way, Latin letters
    only, and an empty one filled doesn't spend the once (no displayName to read it from); after that only support, the admin
    (`kbtu.admin fix`: no once, no year rule, no tolerance). The email is never changed: it is the KBTU Microsoft login
    (ms_link writes it from the token), what ties this row to a real person."""
    from ... import roster  # imports logic: here, not at the top
    v = " ".join(str(raw or "").split())
    if col == "student_id":
        v = v.replace(" ", "").upper()
        course = core.course_of(v)
        if not STUDENT_ID.fullmatch(v) or not isinstance(course, int) or not 1 <= course <= 6:
            raise ApiError("bad_input")
    elif col in LAT_COLS:  # Latin letters only: what goes to the university's lists in Latin
        if v and not LATIN_NAME.fullmatch(v) or not v and col != "middle_lat":
            raise ApiError("bad_input")
    elif v and not NAME.fullmatch(v) or not v and col != "middle_name":
        raise ApiError("bad_input")
    v = v or None
    # the row and its once read under the write lock (BEGIN IMMEDIATE): two taps at once can't both spend it
    with tx(con):
        s = one(con, "SELECT * FROM students WHERE user_id = ?", uid)
        if not s or not admin and (s["manual"] or core.is_staff(s)):
            raise ApiError("forbidden")  # unconfirmed: Microsoft's names come first; staff: the ID is a placeholder
        if not admin and col in s["fixed"].split(","):
            raise ApiError("conflict", "fixed")
        if v == s[col]:
            return  # nothing changes: the once isn't spent
        # only year 1 earns anything (free seats, first_year_free): an ID that would make me a 1st-year bachelor when I'm
        # not one is support's; any other year, earlier or later, is mine to correct once.
        # ponytail: deleting the account and joining again starts a fresh row (no year rule at sign-up, `fixed` empty):
        # a senior can come back a week later with a 1st-year's ID; MS_AGE_CUTOFF on closes it
        sid_moves = col == "student_id" and re.sub(r"\d+$", "", s["student_id"]) != re.sub(r"\d+$", "", v)
        if sid_moves and not admin and course == 1 and v[2] == "B" and not (s["course"] == 1 and s["student_id"][2:3] == "B"):
            raise ApiError("bad_input", "sid_year")
        if col == "student_id" and not admin and sid_tries(con, uid) >= 5:  # every ID tried counts, taken or not
            raise ApiError("rate_limited", "sid_tries")
        if col in ("first_name", "last_name", "first_lat", "last_lat") and not admin:
            # first and last stay KBTU's (Microsoft's) name, in another spelling at most (Latin/Cyrillic, -ayev/-aev):
            # two of its words kept and none added, or one could rename into someone else ("Serikbayev Aidos" then
            # first "Bekzat") or a title, and fool every organizer's list, the door and the club rosters
            ms = json.loads(s["ms_profile"] or "{}")
            ref = (ms.get("givenName") or s["first_name"], ms.get("surname") or s["last_name"])
            # the Latin pair: the other half's Latin, else its Cyrillic (_words reads both scripts as one)
            new = " ".join(v if c == col else s[c] or s[c[:-4] + "_name"] for c in (("first_lat", "last_lat") if col in LAT_COLS else ("first_name", "last_name")))
            # a word of 4+ letters one letter off KBTU's own is the same word (Ameli/Amelie, Aidos/Aydos)
            if not roster.same_person(new, *ref) or not all(_one_off(w, roster._words(" ".join(ref))) for w in roster._words(new)):
                raise ApiError("bad_input", "name_far")
        # an ID is free when no student has it and no list keeps it for another mail: the freshmen list (that student's
        # sign-up form would offer it) or a check-in's expected list (its CSV matches by ID: an absent friend would
        # show as "came")
        mail = (s["email"] or "").lower()
        held = col == "student_id" and (one(con, "SELECT user_id FROM students WHERE student_id = ? AND user_id != ?", v, uid)
                                        or one(con, "SELECT NULL FROM prefill WHERE student_id = ? AND email != ?", v, mail)
                                        or one(con, "SELECT NULL FROM qr_expected WHERE upper(student_id) = ? AND email != ? AND email NOT LIKE '#%'", v, mail))  # '#': a roll call's pasted row (no mail), which holds nothing
        if held:
            raise _Taken(v, held[0])  # the once isn't spent; update_me counts the try and asks the holder (id_clash)
        if col == "student_id":
            from .. import gpaquest  # imports account: here, not at the top
            gpaquest.forget(con, uid)  # its number belongs to the student behind the old ID
        con.execute(f"UPDATE students SET {col} = ?, fixed = ? WHERE user_id = ?",
                    (v, s["fixed"] if admin or col in LAT_COLS and s[col] is None  # an empty Latin one filled: not spent
                     else ",".join(filter(None, [*s["fixed"].split(","), col])), uid))
        # the course follows the year and degree letter only: a typo in the number keeps the stored one (a repeater's)
        if sid_moves:
            con.execute("UPDATE students SET course = ?, course_year = ? WHERE user_id = ?", (course, core.academic_year(), uid))
        log_action(con, None if admin else uid, "identity_fix", f"user:{uid}", json.dumps({"field": col, "old": s[col], "new": v}, ensure_ascii=False))


def _spend(con, uid: int, s, col: str, val) -> None:
    """Course and school: corrected once, then support (`kbtu.admin fix <user> reset`); an empty one filled is free.
    The school before the once is kept: going back to it is free, once (a mis-tap undone), and it stays spent."""
    was = json.loads(s["once_was"] or "{}")
    if s[col] is None:  # an empty one filled: free, even after the once (a school cleared before clearing was refused)
        return
    if col in s["fixed"].split(","):
        if col not in was or was[col] != val:
            raise ApiError("conflict", "fixed")
        del was[col]  # the undo used: no flipping back and forth
        con.execute("UPDATE students SET once_was = ? WHERE user_id = ?", (json.dumps(was, ensure_ascii=False), uid))
    else:  # the school's undo alone: a course back down would be the free-seat trick
        con.execute("UPDATE students SET fixed = ?, once_was = ? WHERE user_id = ?",
                    (",".join(filter(None, [*s["fixed"].split(","), col])), json.dumps({**was, col: s[col]} if col == "school" else was, ensure_ascii=False), uid))


def update_me(con, v: Viewer, patch: dict) -> None:
    """Settings' save, all or nothing: one transaction, so a refused field leaves the others unsaved."""
    err = None
    held = lambda: [tuple(r) for r in con.execute("SELECT student_id FROM students WHERE user_id = ?", (v.id,))]  # noqa: E731
    with tx(con):
        was = held()
        con.execute("SAVEPOINT patch")
        try:
            _update_me(con, v, patch)
        except ApiError as e:  # undone, yet an ID tried (taken, or free and then another field refused) counts under the same lock (sid_tries)
            looked = isinstance(e, _Taken) or held() != was
            con.execute("ROLLBACK TO patch")
            if looked:
                log_action(con, v.id, "sid_try", f"user:{v.id}")
            if isinstance(e, _Taken) and e.holder:  # the holder hears, as at sign-up
                id_clash(con, e.sid, v.id, e.holder)
            err = e
        con.execute("RELEASE patch")
    if err:
        raise err


def _update_me(con, v: Viewer, patch: dict) -> None:
    sets: dict[str, object] = {}
    if "birthDate" in patch or "birthdayNotify" in patch:
        need_student(v)
        core.need_current_student(con, v)
        if "birthDate" in patch:
            birth_date = birthdays.validate(patch["birthDate"])
            if birth_date is not None and patch.get("birthDateConsent") is not True:
                raise ApiError("bad_input", "birthDateConsent")
            penpal.too_young(con, v.id, birth_date)
            sets.update(birth_date=birth_date, birth_date_consent_at=core.now() if birth_date else None)
            if birth_date is None:
                sets["birthday_notify"] = 0
        if "birthdayNotify" in patch:
            on = patch["birthdayNotify"]
            if type(on) is not bool or on and not (sets.get("birth_date") if "birthDate" in patch else
                    one(con, "SELECT birth_date FROM users WHERE id = ?", v.id)[0]):
                raise ApiError("bad_input", "birthdayNotify")
            sets["birthday_notify"] = int(on)
        # An opt-in in the day's last hour must still reach the next postman round.
        con.execute("DELETE FROM meta WHERE key = 'birthdays_hour'")
    if "friendsWrite" in patch:
        from .. import friend_contact
        need_student(v)
        if type(patch["friendsWrite"]) is not bool or v.staff_org:
            raise ApiError("bad_input")
        core.need_current_student(con, v)
        if patch["friendsWrite"]:  # off works in any session, whatever the switch
            if not friend_contact.enabled(con):
                raise ApiError("not_found")
            friend_contact.require_contact_session(con, v.id)
    for k, col in SETTINGS.items():
        if k not in patch:
            continue
        if k in notifications.CATEGORIES:
            notifications.set_preference(con, v.id, k, bool(patch[k]))
            continue
        val = patch[k]
        if k == "lang" and val not in ("ru", "kk", "en") or k == "theme" and val not in ("light", "dark", None):
            raise ApiError("bad_input")
        sets[col] = val if k in ("lang", "theme") else int(bool(val))
    if "bio" in patch or "showcase" in patch or "nick" in patch:
        need_student(v)
    if "suggestMe" in patch:  # People you may know: my yes to its text, or gone both ways (logic/pymk.py)
        need_student(v)
        if not isinstance(patch["suggestMe"], bool):  # a consent: an explicit yes only
            raise ApiError("bad_input")
        pymk.switch(con, v.id, patch["suggestMe"])
    if "mutualNames" in patch:  # "Show me as a mutual friend": my yes to its text, or gone (logic/pymk.py)
        need_student(v)
        if not pymk.NAMES and patch["mutualNames"] is True:  # the area is off: no yes to a text nobody was shown
            raise ApiError("forbidden")
        if not isinstance(patch["mutualNames"], bool):  # a consent: an explicit yes only
            raise ApiError("bad_input")
        pymk.name_switch(con, v.id, patch["mutualNames"])
    if "nick" in patch:
        sets["nick"] = clean_nick(patch["nick"])
        if fchannel_club.taken(con, sets["nick"]):
            raise ApiError("bad_input", "nick")
    if "skin" in patch:  # my pick: a club with a lanyard (`_skin_ok`), "sower" or an archived look for the creator, null = the KBTU one (`_skin`)
        need_student(v)
        val = patch["skin"]
        founder = one(con, "SELECT is_founder FROM users WHERE id = ?", v.id)[0]
        if val is None:
            sets.update(skin_pick="kbtu", skin_org=None, skin_look=None)
        elif val == "sower" and founder:
            sets.update(skin_pick="sower", skin_org=None, skin_look=None)
        elif val in ARCHIVE and (founder or val in granted(con, v.id)):  # an archived look: anyone tries it on, the creator and its grantees wear it
            sets.update(skin_pick="sower", skin_org=None, skin_look=val)
        elif type(val) is int and _skin_ok(con, v.id, val):
            sets.update(skin_pick="org", skin_org=val, skin_look=None)
        else:
            raise ApiError("bad_input")
    if "frame" in patch:  # a frame over my photo (FRAMES), null for none; combined with any lanyard
        need_student(v)
        if patch["frame"] is not None and patch["frame"] not in FRAMES:
            raise ApiError("bad_input")
        sets["frame"] = patch["frame"]
    if "avatarTg" in patch:  # off only with a photo of my own to show (the upload turns it off by itself)
        if not patch["avatarTg"] and not one(con, "SELECT avatar_file_id FROM users WHERE id = ?", v.id)[0]:
            raise ApiError("bad_input")
        sets["avatar_tg"] = int(bool(patch["avatarTg"]))
    if "bio" in patch:
        sets["bio"] = clean_bio(patch["bio"])
    if "showcase" in patch:  # up to 6 keys: achievement codes and badges as b<event id>, in the order picked
        codes = {a[0] for a in ACHIEVEMENTS} - {"activist"}
        keys = [k for k in (patch["showcase"] if isinstance(patch["showcase"], list) else [])
                if isinstance(k, str) and (k in codes or re.fullmatch(r"b\d{1,9}", k))]
        sets["showcase"] = ",".join(list(dict.fromkeys(keys))[:6])
    if "phone" in patch:  # my kept phone (Settings → My data): changed, or null deletes it
        need_student(v)
        phone = None if patch["phone"] is None else kz_phone(patch["phone"])
        if patch["phone"] is not None and not phone:
            raise ApiError("bad_input")
        con.execute("UPDATE students SET phone = ? WHERE user_id = ?", (phone, v.id))
    if "school" in patch:  # Settings: mine over the list's (_from_list can be wrong): a KBTU school's name as the app keeps it, or none
        need_student(v)
        val = patch["school"]
        s = one(con, "SELECT school, fixed, once_was FROM students WHERE user_id = ?", v.id)
        o = val is not None and one(con, "SELECT name FROM orgs WHERE kind = 'school' AND status = 'active' AND name = ?", val if type(val) is str else None)
        back = "school" in s["fixed"].split(",") and json.loads(s["once_was"] or "{}").get("school", 0) == val  # as the portal wrote it
        if val is not None and not o and not back:
            raise ApiError("bad_input")
        new = o[0] if o else val if back else None
        if new is None and s["school"] is not None:  # no clearing: cleared by mistake, the once would go with it
            raise ApiError("bad_input")
        # once, as the ID (switched and back: another school's lanyard, chats and CSV lines);
        # filling an empty one is free. The lanyard reads the school live: it follows by itself
        if new != s["school"]:
            _spend(con, v.id, s, "school", new)
            con.execute("UPDATE students SET school = ? WHERE user_id = ?", (new, v.id))
    if "course" in patch:  # Settings → My data: a transfer's new ID says a year too low; up from the ID's year only, never
        need_student(v)  # below it (a lower one would take free 1st-year seats). course_year now: September moves it on
        s = one(con, "SELECT student_id, consent_version, course, fixed, once_was FROM students WHERE user_id = ?", v.id)
        lo, val = core.course_of(s["student_id"]), patch["course"]
        if core.is_staff(s):
            raise ApiError("forbidden")  # the ID is a placeholder
        if lo is None or type(val) is not int or not lo <= val <= 6:
            raise ApiError("bad_input")
        if val != s["course"]:  # once (else 2 to pass volunteers_senior, then 1 for a free seat); September's isn't one
            _spend(con, v.id, s, "course", val)
        con.execute("UPDATE students SET course = ?, course_year = ? WHERE user_id = ?", (val, core.academic_year(), v.id))
    for k, col in FIXABLE.items():  # once each (fix_identity); the email isn't here: it's the Microsoft login
        if k in patch:
            need_student(v)
            fix_identity(con, v.id, col, patch[k])
    if "city" in patch:  # Settings → Privacy also covers data supplied by a club roster.
        city = patch["city"]
        if city is not None and (not isinstance(city, str) or not CITY_RE.fullmatch(city := " ".join(city.split()))):
            raise ApiError("bad_input")
        sets["city"] = city
    if "notifyVia" in patch:  # one channel for my notifications (push.py): the app's push or Telegram's bot
        if patch["notifyVia"] not in ("app", "telegram"):
            raise ApiError("bad_input")
        sets["notify_via"] = patch["notifyVia"]
    if "cityHidden" in patch:  # off my profile, kept for me
        if not isinstance(patch["cityHidden"], bool):
            raise ApiError("bad_input")
        sets["city_hidden"] = int(patch["cityHidden"])
    if sets:
        con.execute(f"UPDATE users SET {', '.join(c + ' = ?' for c in sets)} WHERE id = ?", (*sets.values(), v.id))


def _drop_photo(con, fid: int | None) -> list[str]:
    """A photo of mine nobody shows any more: its row goes, and its files on disk (returned) unless another row has
    the same picture (files are named by their content)."""
    f = one(con, "SELECT id, path, kind FROM files WHERE id = ?", fid) if fid else None
    if not f:
        return []
    con.execute("DELETE FROM files WHERE id = ?", (f["id"],))
    # its reports go with it: the next file may get this id (a plain INTEGER PRIMARY KEY), and must not inherit them
    con.execute("DELETE FROM reports WHERE target = 'photo' AND target_id = ?", (f["id"],))
    # Private receipts and public photos live in different directories, even with the same digest; a public one may
    # also be a chat's or a Telegram userpic's picture (same bytes uploaded as an avatar), which must stay on disk.
    if f["kind"] == "receipt":
        return [] if one(con, "SELECT 1 FROM files WHERE path = ? AND kind = 'receipt'", f["path"]) else [f["path"]]
    return [f["path"]] if chatlist.photo_free(con, f["path"]) else []


_FILE_REFS = (("users", "avatar_file_id"), ("orgs", "logo_file_id"), ("events", "cover_file_id"),
              ("donations", "file_id"), ("receipts", "file_id"), ("event_photos", "file_id"), ("posts", "photo_file_id"),
              ("event_slides", "file_id"), ("takedowns", "file_id"), ("gallery_photos", "file_id"), ("event_covers", "file_id"),
              ("outside_events", "cover_file_id"))
_FILE_USED = " UNION ALL ".join(f"SELECT 1 FROM {table} WHERE {col} = {{fid}}" for table, col in _FILE_REFS)
def retire(con, *fids: int | None) -> None:
    """Pictures an edit took off or replaced: what nothing shows any more goes, its row now, its files with the bot's
    next round (drain_deleted_files). Inside the caller's tx."""
    con.executemany("INSERT OR IGNORE INTO meta (key, value) VALUES (?, '1')",
                    [(f"del-file:media:{p}",) for f in set(fids) for p in _drop_unused(con, f)])


UNUSED_COVERS = 20  # room for an editor's unsaved cover and slides


def _drop_unused(con, fid: int | None) -> list[str]:
    """_drop_photo for a file nothing shows any more."""
    if fid and con.execute(_FILE_USED.format(fid=":f"), {"f": fid}).fetchone():
        return []
    return _drop_photo(con, fid)


def trim_covers(con, uid: int, keep: int) -> list[str]:
    """After a cover upload, retire only the oldest unreferenced uploads, preserving the one just requested."""
    used = _FILE_USED.format(fid="f.id")
    stale = rows(con, f"""SELECT f.id FROM files f WHERE f.owner_id = ? AND f.kind = 'event_cover'
        AND NOT EXISTS ({used}) ORDER BY f.id = ? DESC, f.id DESC LIMIT -1 OFFSET ?""", uid, keep, UNUSED_COVERS)
    return [p for row in stale for p in _drop_photo(con, row[0])]


def set_photo(con, v: Viewer, saved: dict) -> list[str]:
    """My own photo (a processed upload, media.save) instead of Telegram's: the "Photo from Telegram" switch goes off
   . The one it replaces is deleted; returns its files to remove from disk."""
    need_student(v)
    # one write: two uploads at once would both read the same "old" and the first one's photo would stay, shown nowhere
    with tx(con):
        old = one(con, "SELECT avatar_file_id FROM users WHERE id = ?", v.id)[0]
        f = one(con, "SELECT id FROM files WHERE sha256 = ? AND kind = 'avatar' AND owner_id = ?", saved["sha256"], v.id)
        fid = f["id"] if f else con.execute("""INSERT INTO files (sha256, kind, mime, bytes, width, height, path, owner_id, created_at, color)
            VALUES (?, 'avatar', 'image/webp', ?, ?, ?, ?, ?, ?, ?)""", (saved["sha256"], saved["bytes"], saved["width"], saved["height"],
                                                                    saved["path"], v.id, core.now(), saved["color"])).lastrowid
        con.execute("UPDATE users SET avatar_file_id = ?, avatar_tg = 0 WHERE id = ?", (fid, v.id))
        return _drop_unused(con, old) if old and old != fid else []  # a take-down's undo may still hold it


def drop_my_photo(con, v: Viewer) -> list[str]:
    """My own photo deleted (the upload shouldn't stay on the server): Telegram's is back; returns
    its files to remove from disk."""
    need_student(v)
    with tx(con):
        old = one(con, "SELECT avatar_file_id FROM users WHERE id = ?", v.id)[0]
        con.execute("UPDATE users SET avatar_file_id = NULL, avatar_tg = 1 WHERE id = ?", (v.id,))
        return _drop_unused(con, old) if old else []  # a take-down's undo may still hold it


# Last: the package's other areas first, so all its names exist before any other domain loads (as when it
# was one module), then the other domains: they import this package too, and each needs the other's names
# only when a function runs
from . import badges, consents, deletion, journal, me_page, prefill, schedules, signin  # noqa: E402,F401
from .. import chatlist, core, fchannel_club, penpal  # noqa: E402
from ..organizing import kz_phone  # noqa: E402
from ..profiles import ACHIEVEMENTS  # noqa: E402
from .badges import ARCHIVE, FRAMES, _one_off, _skin_ok, granted  # noqa: E402
from .me_page import SETTINGS  # noqa: E402
from .prefill import LAT_COLS  # noqa: E402
from .signin import id_clash  # noqa: E402
