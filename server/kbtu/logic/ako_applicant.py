"""Applicant answers, submission and the public start page."""
from __future__ import annotations

from ..db import tx
from . import core
from .core import ApiError, one, rows
from . import ako


def public(con, slug: str) -> dict:
    """The start page of an org's admissions (its website's link): its name and open programs; nothing is made."""
    o = one(con, "SELECT id FROM orgs WHERE slug = ? AND status = 'active'", slug) if isinstance(slug, str) and len(slug) <= 40 else None
    programs = ako._found(ako._programs(con, o["id"]) if o else [])
    return {"org": ako._org(con, o["id"]), "programs": programs}


def start(con, slug: str, body: dict, ip: str, key: bytes) -> dict:
    """The public link's first real step: a draft with the program picked. The secret goes back once, here."""
    o = one(con, "SELECT id FROM orgs WHERE slug = ? AND status = 'active'", slug) if isinstance(slug, str) and len(slug) <= 40 else None
    p = ako._found(one(con, "SELECT id FROM ako_programs WHERE org_id = ? AND key = ? AND open = 1", o["id"], ako._key(body.get("program"))) if o else None)
    lang = body.get("lang") if body.get("lang") in ako.LANGS else "ru"
    who = ako.who_of(ip, key)
    token, digest = ako.new_token()
    t = core.now()
    # no cap for the org as a whole: a few addresses could shut the link for everyone; a flood's real cost is disk,
    # and the uploads' caps hold that (_room)
    with tx(con):  # the starts' own rows: a draft that is sent or deleted still counts for its day
        if one(con, "SELECT COUNT(*) FROM ako_starts WHERE ip = ? AND at > ?", who, t - 86400)[0] >= ako.STARTS_A_DAY:
            raise ApiError("rate_limited", "ako_starts")
        con.execute("INSERT INTO ako_starts (org_id, ip, at) VALUES (?, ?, ?)", (o["id"], who, t))
        con.execute("""INSERT INTO ako_apps (org_id, token, program_id, lang, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)""", (o["id"], digest, p["id"], lang, t, t))
    return {"token": token}


def view(con, token: str) -> dict:
    """What the applicant's page shows: the org, its programs, my answers and documents (names only: never their
    contents), my interview with its meeting link, and the times I may book."""
    a = ako._app(con, token)
    program = ako._needs(con, a)
    files = rows(con, "SELECT id, doc, mime, bytes, created_at FROM ako_files WHERE app_id = ? ORDER BY id", a["id"])
    slot = one(con, "SELECT * FROM ako_slots WHERE id = ?", a["slot_id"]) if a["slot_id"] else None
    return {"org": ako._org(con, a["org_id"]), "programs": ako._programs(con, a["org_id"]), "program": program["key"] if program else None,
            "name": a["name"], "phone": a["phone"], "email": a["email"], "lang": a["lang"], "status": a["status"],
            "consent": a["consent"] == ako.CONSENT, "sentAt": a["sent_at"], "rebook": a["rebook"],
            "files": [{"id": f["id"], "doc": f["doc"], "mime": f["mime"], "bytes": f["bytes"], "at": f["created_at"]} for f in files],
            "slot": {"id": slot["id"], "at": slot["starts_at"], "minutes": slot["minutes"], "teams": ako._teams(con, a["org_id"], slot)} if slot else None,
            "slots": ako._free(con, a) if program and program["interview"] and a["status"] in ("draft", "sent", "review") else [],
            "maxFiles": ako.MAX_FILES, "maxBytes": ako.FILE_BYTES, "remind": ako._reach(con, a, slot)}


def patch(con, token: str, body: dict) -> None:
    """The applicant's answers: program, name, phone, email, language, and the notice agreed to (consent: true)."""
    with tx(con):
        a = ako._editable(ako._app(con, token))
        sets: dict[str, object] = {}
        if "program" in body:
            p = one(con, "SELECT id, interview FROM ako_programs WHERE org_id = ? AND key = ? AND open = 1", a["org_id"], ako._key(body["program"]))
            if not p:
                raise ApiError("bad_input", "program")
            if a["status"] != "draft" and p["id"] != a["program_id"]:
                raise ApiError("closed", "ako_sent")  # a sent package changes program through the managers
            sets["program_id"] = p["id"]
            if not p["interview"]:
                sets["slot_id"] = None
        if "name" in body:
            sets["name"] = ako._line(body["name"], 120)
        if "phone" in body:
            sets["phone"] = ako._phone(body["phone"])
        if "email" in body:
            e = ako._line(body["email"], 254)
            if e and not ako._EMAIL.fullmatch(e):
                raise ApiError("bad_input", "email")
            sets["email"] = e
        if body.get("lang") in ako.LANGS:
            sets["lang"] = body["lang"]
        if body.get("consent") is True and a["consent"] != ako.CONSENT:
            sets["consent"], sets["consent_at"] = ako.CONSENT, core.now()
        if sets:
            con.execute(f"UPDATE ako_apps SET {', '.join(f'{k} = ?' for k in sets)}, updated_at = ? WHERE id = ?",
                        (*sets.values(), core.now(), a["id"]))


def _gone(a, cur) -> bool:
    """A public draft's time that has already begun: never sent with it, and free to move. The team's own drafts
    (created_by) and sent ones hold a real interview: the managers' to move (the public-draft test is ako._IDLE's)."""
    return bool(cur) and a["status"] == "draft" and a["created_by"] is None and cur["starts_at"] <= core.now()


def book(con, token: str, slot: object) -> dict:
    """The interview time picked, moved, or (None) given back. Two people on one last seat: the write lock lets one in."""
    with tx(con):
        a = ako._editable(ako._app(con, token))
        program = ako._needs(con, a)
        if not (program and program["interview"]):
            raise ApiError("bad_input", "ako_no_interview")
        have = {r[0] for r in rows(con, "SELECT DISTINCT doc FROM ako_files WHERE app_id = ?", a["id"])}
        if slot is not None and (a["consent"] != ako.CONSENT or any(d not in have for d in program["first"])):
            raise ApiError("bad_input", "ako_docs_first")  # a seat is held only by a package with its first documents
        cur = one(con, "SELECT starts_at FROM ako_slots WHERE id = ?", a["slot_id"]) if a["slot_id"] else None
        if cur and cur["starts_at"] <= core.now() + ako.CUTOFF and not _gone(a, cur):
            raise ApiError("closed", "ako_slot_late")  # too close to give back or move by hand: the managers move it
        if slot is None:
            con.execute("UPDATE ako_apps SET slot_id = NULL, updated_at = ? WHERE id = ?", (core.now(), a["id"]))
        else:
            ako._take(con, a, slot)
    return view(con, token)


def submit(con, token: str) -> dict:
    """Sent with what there is: the program, a name and a phone, the first documents, and an interview time when the
    program has one and there is a time to pick. What comes later never holds it up. Sending again changes nothing."""
    with tx(con):
        a = ako._app(con, token)
        program = ako._needs(con, a)
        if a["status"] != "draft":
            return view(con, token)
        have = {r[0] for r in rows(con, "SELECT DISTINCT doc FROM ako_files WHERE app_id = ?", a["id"])}
        missing = [d for d in (program["first"] if program else []) if d not in have]
        if not program or not a["name"] or not a["phone"] or a["consent"] != ako.CONSENT or missing:
            raise ApiError("bad_input", "ako_incomplete", {"missing": missing})
        cur = one(con, "SELECT starts_at FROM ako_slots WHERE id = ?", a["slot_id"]) if a["slot_id"] else None
        slot = None if _gone(a, cur) else a["slot_id"]
        if program["interview"] and not slot and ako._free(con, a):
            raise ApiError("bad_input", "ako_slot_needed")
        con.execute("UPDATE ako_apps SET status = 'sent', slot_id = ?, sent_at = ?, updated_at = ? WHERE id = ?",
                    (slot, core.now(), core.now(), a["id"]))
    return view(con, token)
