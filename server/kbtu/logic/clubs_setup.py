"""Making clubs: creating an org (the admin), its short names and links (kbtu.sow.kz/<slug>), its fixed roles, KBTU's
schools."""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import core
from .. import media
from ..db import tx
from .core import ApiError, Viewer, _admin, _may, _org, can, one, rows
from .orgnames import SHORT, SLUG, _skeleton, _slug_free, guess_abbr, org_name, slug_for
from . import clubs


def create_org(con, actor: int | None, name: str, short: str, emoji: str, official: bool, slug: str | None = None,
               kind: str = "club") -> int:
    """A club or a school, by the admin (the app or the CLI). A school (KBTU's own, a few, made by the
    admin, never by an application) is official from the start and never closes; its President has a club
    President's rights. A slug nobody chose comes from the name (kbtu.sow.kz/<slug>). Recruiting starts closed:
    the club opens it in Studio."""
    abbr = guess_abbr(name)
    name = org_name(name)[0]  # no "KBTU", the short form to abbr
    slug = slug or slug_for(con, name)
    cur = con.execute("INSERT INTO orgs (slug, kind, name, short, abbr, emoji, official, created_by, created_at, recruiting) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)",
                      (slug, kind, name, short, abbr, emoji, int(official or kind == "school"), actor, core.now()))
    for rn, color, lv in OFFICIAL_ROLES:
        con.execute("INSERT INTO org_roles (org_id, name, color, level, fixed, created_at) VALUES (?, ?, ?, ?, 1, ?)", (cur.lastrowid, rn, color, lv, core.now()))
    clubs.log_action(con, actor, "org_create", f"org:{cur.lastrowid}", json.dumps({"name": name}))
    return cur.lastrowid


def fill_abbrs(con) -> None:
    """At start: an org without a short name takes its initials (the clubs made before it existed); a set one stays.
    (No "Club" cut here: run at every start it would cut a club's own
    "Club" from its rename again.)"""
    with tx(con):
        for o in rows(con, "SELECT id, name FROM orgs WHERE abbr IS NULL"):
            con.execute("UPDATE orgs SET abbr = ? WHERE id = ?", (guess_abbr(o["name"]), o["id"]))
        # Normalize stored abbreviations so Studio and the public cards use the same naming rules.
        for o in rows(con, "SELECT id, name, abbr FROM orgs WHERE abbr IS NOT NULL"):
            if re.fullmatch(r"[^\W_]{2,8}", o["abbr"]) and not re.search("kbt[uy]", _skeleton(o["abbr"])):
                continue
            kept = "".join(w for w in re.findall(r"[^\W_]+", o["abbr"]) if not re.search("kbt[uy]", _skeleton(w)))[:8]
            new = kept if len(kept) >= 2 else guess_abbr(o["name"])
            con.execute("UPDATE orgs SET abbr = ? WHERE id = ?", (new, o["id"]))
            clubs.log_action(con, None, "org_edit", f"org:{o['id']}", json.dumps({"abbr": [o["abbr"], new], "by": "rule"}))


def start_by_slug(con, slug: str) -> str | None:
    """What kbtu.sow.kz/<slug> opens, as the bot's startapp: a club by its slug (or one it had), else a club's own short
    link, else the club a gone link's name still leads to (_keep_name)."""
    s = slug.lower()
    gone = lambda: one(con, "SELECT o.id FROM meta m JOIN orgs o ON o.id = CAST(m.value AS INTEGER) WHERE m.key = ? AND o.status = 'active'",  # noqa: E731
                       f"slug:{s}")
    if SLUG.fullmatch(s) and (o := one(con, "SELECT id FROM orgs WHERE slug = ? AND status = 'active'", s) or gone()):
        return f"cl_{o[0]}"
    if sl := one(con, "SELECT l.* FROM short_links l JOIN orgs o ON o.id = l.org_id WHERE l.slug = ? AND o.status = 'active'", s):
        return {"club": f"cl_{sl['org_id']}", "event": f"ev_{sl['event_id']}", "round": f"rc_{sl['org_id']}"}[sl["kind"]]
    return f"cl_{o[0]}" if (o := gone()) else None


LINKS_MAX = 20  # a club's: the names are everyone's, first come, first served


def org_links(con, v: Viewer, oid: int) -> list[dict]:
    _may(con, v, oid, "profile")
    return [{"slug": sl["slug"], "kind": sl["kind"], "eventId": sl["event_id"], "eventTitle": sl["title"], "createdAt": sl["created_at"]}
            for sl in rows(con, "SELECT l.*, e.title FROM short_links l LEFT JOIN events e ON e.id = l.event_id WHERE l.org_id = ? ORDER BY l.created_at DESC, l.slug", oid)]


def add_link(con, v: Viewer, oid: int, body: dict) -> list[dict]:
    """Vice+ (the club's profile right) points kbtu.sow.kz/<slug> at the club, one of its published events, or its round;
    never anywhere outside the app (a phishing page on our domain)."""
    _may(con, v, oid, "profile")
    s, kind, eid = str(body.get("slug") or "").strip().lower(), body.get("kind"), body.get("eventId")
    if not SHORT.fullmatch(s) or kind not in ("club", "event", "round") or (kind == "event") != (eid is not None):
        raise ApiError("bad_input")
    if kind == "event" and not (type(eid) is int and one(con, "SELECT 1 FROM events WHERE id = ? AND org_id = ? AND status = 'published'", eid, oid)):
        raise ApiError("bad_input")
    with tx(con):
        _may(con, v, oid, "profile")
        held = one(con, "SELECT value FROM meta WHERE key = ?", f"slug:{s}")
        if held and held[0] == str(oid):  # its own old name (a gone link, an old club slug) comes back to it
            con.execute("DELETE FROM meta WHERE key = ?", (f"slug:{s}",))
        if not _slug_free(con, s, None):
            raise ApiError("conflict", "taken")
        if one(con, "SELECT COUNT(*) FROM short_links WHERE org_id = ?", oid)[0] >= LINKS_MAX:
            raise ApiError("conflict", "limit")
        core.rate_attempt(con, v.id, "short_link", 12)
        con.execute("INSERT INTO short_links (slug, org_id, kind, event_id, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)", (s, oid, kind, eid, v.id, core.now()))
        clubs.log_action(con, v.id, "link_create", f"org:{oid}", json.dumps({"slug": s, "kind": kind}))
    return org_links(con, v, oid)


def drop_link(con, v: Viewer, slug: str) -> None:
    """Its club's Vice+ takes a link down; the app's admin (DMP) revokes anyone's."""
    sl = one(con, "SELECT * FROM short_links WHERE slug = ?", slug.lower())
    if not sl:
        raise ApiError("not_found")
    with tx(con):
        own = can(con, v, sl["org_id"], "profile")
        if not own:
            _admin(v)
        con.execute("DELETE FROM short_links WHERE slug = ?", (sl["slug"],))
        _keep_name(con, sl["slug"], sl["org_id"])
        clubs.log_action(con, v.id, "link_delete" if own else "link_revoke", f"org:{sl['org_id']}", json.dumps({"slug": sl["slug"]}))


def _keep_name(con, s: str, oid: int) -> None:
    """A gone short link's name stays its club's and leads to the club (printed posters of one club
    would open another's), as a changed club slug does."""
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"slug:{s}", str(oid)))


OFFICIAL_ROLES = (("Vice", "#7C4DFF", "vice"), ("Head", "#3B6BFF", "head"))


def _official(con, oid: int, level: str) -> int | None:
    """The club's fixed role of a level (Vice, Head), which a Vice or Head without a role name holds."""
    r = one(con, "SELECT id FROM org_roles WHERE org_id = ? AND fixed = 1 AND level = ?", oid, level)
    return r[0] if r else None


SCHOOLS_VERSION = "3"  # 2: the short names (SITE, ISE, KMA); 3: SEPI's Russian short name fixed
SCHOOLS = json.loads((Path(__file__).parent.with_name("i18n") / "schools.json").read_text(encoding="utf-8"))


def seed_schools(con, root: Path) -> None:
    """KBTU's schools from its site (kbtu.edu.kz/ru/shkoly, /kz/mektepter, /en/schools): once, at start under the migration lock, with their crests (kbtu/schools/<slug>.png) and
    names in three languages. A school made by hand before is found by its slug or any of its names and filled in."""
    done = one(con, "SELECT value FROM meta WHERE key = 'schools'")
    if done and done[0] == SCHOOLS_VERSION:
        return
    with tx(con):
        for s in SCHOOLS:
            names = {s[lang]["name"].lower() for lang in ("ru", "kk", "en")}
            o = next((o for o in rows(con, "SELECT * FROM orgs WHERE kind = 'school'") if o["slug"] == s["slug"] or o["name"].strip().lower() in names), None)
            if o is None:
                slug = s["slug"] if _slug_free(con, s["slug"], None) else None
                o = _org(con, create_org(con, None, s["ru"]["name"], s["short"], s["emoji"], True, slug, "school"))
            logo = o["logo_file_id"]
            if logo is None:
                saved = media.save((Path(__file__).parent.with_name("schools") / f"{s['slug']}.png").read_bytes(), root)
                logo = con.execute("""INSERT INTO files (sha256, kind, mime, bytes, width, height, path, created_at, color)
                    VALUES (?, 'org_logo', 'image/webp', ?, ?, ?, ?, ?, ?)""", (saved["sha256"], saved["bytes"], saved["width"], saved["height"],
                                                                          saved["path"], core.now(), saved["color"])).lastrowid
            # a later version brings new translations (the short names) and leaves what the school typed
            tr = {"ru": {"abbr": s["ru"]["abbr"]}, **{k: s[k] for k in ("kk", "en")}}
            own = done and o["description"] != s["ru"]["description"]  # the school's own text: the AI translates it (ai.py), not the site's
            if own:
                tr = {k: {a: b for a, b in x.items() if a != "description"} for k, x in tr.items()}
            con.execute("UPDATE orgs SET i18n = ?, logo_file_id = ?, official = 1, lang = ? WHERE id = ?",
                        (json.dumps(tr, ensure_ascii=False), logo, None if own else "ru", o["id"]))
            if not done:
                con.execute("UPDATE orgs SET name = ?, description = ? WHERE id = ?", (s["ru"]["name"], s["ru"]["description"], o["id"]))
        con.execute("INSERT INTO meta (key, value) VALUES ('schools', ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (SCHOOLS_VERSION,))
