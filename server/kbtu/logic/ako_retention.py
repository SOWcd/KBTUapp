"""Admissions catalogue seeding and nightly retention of packages and private files."""
from __future__ import annotations

import json
import time
from ..db import tx
from . import core
from .core import rows
from . import ako


def seed(con, oid: int) -> int:
    """The programs from i18n/ako.json for this org (admin CLI, qa.py): new ones added, known ones updated in place
    (their packages keep pointing at them). Returns how many."""
    data = json.loads(ako.DATA.read_text(encoding="utf-8"))["programs"]
    with tx(con):
        for n, p in enumerate(data):
            for k in ("first", "later", "optional"):
                if not set(p[k]) <= set(ako.DOCS):
                    raise ValueError(f"{p['key']}: unknown document in {k}")
            info = json.dumps({lang: p[lang] for lang in ako.LANGS}, ensure_ascii=False)
            con.execute("""INSERT INTO ako_programs (org_id, key, kind, info, url, interview, first, later, optional, sort)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (org_id, key) DO UPDATE SET kind = excluded.kind, info = excluded.info,
                url = excluded.url, interview = excluded.interview, first = excluded.first, later = excluded.later,
                optional = excluded.optional, sort = excluded.sort""",
                        (oid, p["key"], p["kind"], info, p["url"], int(p["interview"]), ",".join(p["first"]), ",".join(p["later"]),
                         ",".join(p["optional"]), n))
    return len(data)


def sweep(con) -> None:
    """Nightly (daily.stats_day): drafts never sent go DRAFT_KEEP after their last change, sent packages KEEP after
    sending, with their files; a starter's address hash after a day; past slots nobody holds; the reminders' chat and
    send marks a day after the interview (the chat also once decided)."""
    t = core.now()
    with tx(con):
        gone = rows(con, """SELECT id FROM ako_apps WHERE (status = 'draft' AND updated_at < ?) OR (sent_at IS NOT NULL AND sent_at < ?)""",
                    t - ako.DRAFT_KEEP, t - ako.KEEP)
        ids = [r[0] for r in gone]
        paths = [r[0] for r in rows(con, f"SELECT path FROM ako_files WHERE app_id IN ({core._qs(ids)})", *ids)] if ids else []
        if ids:
            con.execute(f"DELETE FROM ako_apps WHERE id IN ({core._qs(ids)})", ids)
        con.execute("DELETE FROM ako_starts WHERE at < ?", (t - ako.IP_KEEP,))
        con.execute("DELETE FROM ako_uploads WHERE at < ?", (t - 86400,))
        # an idle draft's seat stops counting after DRAFT_HOLD and goes on the next booking or here: a seat is for people who send
        con.execute(f"UPDATE ako_apps SET slot_id = NULL WHERE slot_id IS NOT NULL AND {ako._IDLE}", (t - ako.DRAFT_HOLD,))
        con.execute("""DELETE FROM ako_slots WHERE starts_at < ? AND id NOT IN (SELECT slot_id FROM ako_apps WHERE slot_id IS NOT NULL)""",
                    (t - 30 * 86400,))
        # the reminders' chat once there is nothing to remind of: decided, or a day after the interview
        con.execute("""DELETE FROM ako_chats WHERE app_id IN (SELECT id FROM ako_apps WHERE status IN ('accepted', 'declined')
            OR slot_id IN (SELECT id FROM ako_slots WHERE starts_at < ?))""", (t - 86400,))
        con.execute("DELETE FROM ako_sends WHERE slot_at < ?", (t - 86400,))  # by the interview's time: a mark gone early sends again
    ako._unlink(ako.root_of(con), paths)
    _orphans(con)


def _orphans(con) -> None:
    """Files nothing points to (a crash between the write and the commit, a ZIP never sent): gone after a day."""
    root = ako.root_of(con)
    if not root.is_dir():
        return
    known = {r[0] for r in rows(con, "SELECT path FROM ako_files")}
    old = time.time() - 86400  # the disk's clock, not the rules'
    for f in [*root.glob("*/*"), *root.glob(".zip-*")]:
        rel = f.relative_to(root).as_posix()
        try:
            if f.is_file() and rel not in known and f.stat().st_mtime < old:
                f.unlink()
        except FileNotFoundError:
            pass
