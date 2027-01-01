"""Replaying the deletion journal (journal.py) over a restored snapshot before the app serves it: each erasure the
snapshot predates is run again (deletion.py), so nothing deleted comes back. Apart from journal and deletion, which
need not import each other."""
from __future__ import annotations

import hashlib
import logging
import re

from ...db import tx
from .. import bday, core
from ..core import Viewer, rows
from ..seats import notify
from .deletion import DELETE_WAIT, delete_me, drain_deleted_files
from .journal import DELETION_LOG_DAYS, _deletion_hash, _journal, _replay_certificates, _salt, sign_id, wait_id
from .signin import dmp_ids, end_joined, end_tokens, shut_out

log = logging.getLogger("kbtu.restore")


def replay_deletions(con) -> tuple[int, int]:
    """Replay the journal before serving a snapshot. Each snapshot remembers the erasures it already applied."""
    path = _journal(con)
    with tx(con):
        drain_deleted_files(con)
        applied = {key.removeprefix("delreplay:"): int(value) for key, value in
                   rows(con, "SELECT key, value FROM meta WHERE key GLOB 'delreplay:*'")}
        if not path.exists():
            if applied:
                raise RuntimeError("restore deletions.log beside the database before starting")
            return 0, 0
        salt = _salt(path)
        records = {}
        latest = {}
        salt_tag = hashlib.sha256(salt.encode()).hexdigest()[:16]
        for line in path.read_text().splitlines():
            m = re.fullmatch(r"([0-9]+) ([0-9a-f]{32})(?: (photos|reports|dmp|cert_drop|cert_restore|cert_revoke:[0-9]+))?"
                             r"(?: v2:([0-9]+):([0-9a-f]{16}))?", line)
            if not m:
                raise RuntimeError("invalid deletions.log record")
            day, h, scope, version, tag = m.groups()
            if scope and scope != "photos" and version is None:
                raise RuntimeError("invalid withdrawal in deletions.log")
            if tag and tag != salt_tag:
                raise RuntimeError("deletions.salt does not match deletions.log")
            generation = int(version or day)
            latest[h] = max(generation, latest.get(h, -1))
            if generation > applied.get(h, -1):
                records.setdefault(h, []).append((generation, scope or "", version is None))
        cutoff = core.now() - DELETION_LOG_DAYS * 86400
        if any(g // 86400 * 86400 > cutoff and g > latest.get(h, -1) for h, g in applied.items()):
            raise RuntimeError("restore the latest deletions.log before starting")
        if not records:
            return 0, len(latest)
        files = []
        gone = {h for h, changes in records.items() if any(scope == "dmp" for _, scope, _ in changes)}
        erased = lambda *names: any(_deletion_hash(salt, x) in gone for x in names)  # noqa: E731
        from .. import apple, evreports, gpaquest, oidc
        for u in rows(con, "SELECT id, created_at, delete_at FROM users"):  # deletions asked for or called off since the copy
            if waits := sorted(records.get(_deletion_hash(salt, wait_id(u["id"], u["created_at"])), []), key=lambda r: r[0]):
                asked, scope, _ = waits[-1]
                if scope == "dmp":
                    at = None
                elif u["delete_at"] and all(s != "dmp" for _, s, _ in waits):
                    at = u["delete_at"]
                else:  # asked for since: a whole week again, and the bot says so. Its change of heart may be what the lost journal held
                    at = max(asked // 86400 * 86400 + 86400, core.now()) + DELETE_WAIT
                    notify(con, u["id"], "delete_soon", f"del:{at}", after=core.now() + 3600)  # past the restore's own hold (restore.py)
                con.execute("UPDATE users SET delete_at = ? WHERE id = ?", (at, u["id"]))
                con.execute("DELETE FROM meta WHERE key = ?", (f"delphotos:{u['id']}",))
                if scope == "photos":
                    con.execute("INSERT INTO meta (key, value) VALUES (?, '1')", (f"delphotos:{u['id']}",))
        for u in rows(con, """SELECT u.id, u.tg_id, u.created_at, u.role, s.verified_at FROM users u
                LEFT JOIN students s ON s.user_id = u.id WHERE u.tg_id > 0 OR u.created_at > 0"""):  # shut_out's too
            reports_key = _deletion_hash(salt, f"reports:{u['id']}:{u['created_at']}")
            if any(scope == "reports" for _, scope, _ in records.get(reports_key, [])):
                evreports.erase(con, u["id"])
            # Both journal formats may refer to this row. Apply its earliest outstanding erasure once.
            legacy_key = _deletion_hash(salt, str(u["tg_id"]))
            row_key = _deletion_hash(salt, f"user:{u['id']}:{u['created_at']}")
            for generation, scope, legacy in sorted(records.get(legacy_key, []) + records.get(row_key, [])):
                if scope in ("reports", "dmp") or scope.startswith("cert_"):
                    continue
                if legacy:
                    verified = u["verified_at"]
                    if verified is None or verified >= generation + 86400:
                        continue
                    if verified >= generation:
                        raise RuntimeError("same-day verification in a legacy deletion record; reconcile the snapshot before starting")
                # Use the photo choice for the incarnation present in the snapshot.
                con.execute("DELETE FROM meta WHERE key = ?", (f"delphotos:{u['id']}",))
                if scope == "photos":
                    con.execute("INSERT INTO meta (key, value) VALUES (?, '1')", (f"delphotos:{u['id']}",))
                files.append(delete_me(con, Viewer(u["id"], u["role"], True)))
                break
        # Sign-ins taken back since the copy: a Telegram the account moved off, an Apple ID taken off it (the last way in
        # there too: whoever holds it may be why it went)
        shut = {u["id"] for u in rows(con, "SELECT id, created_at, tg_id FROM users WHERE tg_id > 0")
                if (last := records.get(_deletion_hash(salt, sign_id(*u)))) and max(last)[1] == "dmp"}
        for i in rows(con, "SELECT subject, user_id, created_at FROM identities WHERE provider = 'apple'"):
            if erased(apple.link_id(*i)):
                con.execute("DELETE FROM identities WHERE provider = 'apple' AND subject = ?", (i["subject"],))
                con.execute("DELETE FROM web_sessions WHERE user_id = ?", (i["user_id"],))
                end_joined(con, i["user_id"])  # what it could have copied goes too, as at the unlink (apple.unlink_apple)
                end_tokens(con, i["user_id"])
                if not apple.telegram_linked(con, i["user_id"]):
                    shut.add(i["user_id"])
        for uid in sorted(shut):
            shut_out(con, uid)
        if shut:
            log.warning("restored copy: accounts nobody can open until their owner confirms KBTU again or the support moves them: %s", sorted(shut))
        bday.replay(con, erased)  # a birthday, its yeses and a chat's greetings taken back since
        gpaquest.replay(con, erased)  # a yes to the game's sign-in taken back since: its number too
        oidc.replay(con, erased)  # the same for every other app signed in to with the app
        # an erased person's DMP grant, also in a copy from before their first open (no account in it to match)
        for d in rows(con, "SELECT * FROM dmp_list"):
            if erased(*dmp_ids(d)):
                con.execute("DELETE FROM dmp_list WHERE id = ?", (d["id"],))
        # and their rows in imported lists (list_ids). By student ID the freshmen list's rest alone, with no name to
        # compare: at worst a classmate whose ID was mistyped fills the form by hand
        for r in rows(con, "SELECT email FROM prefill"):
            if erased(f"mail:{r['email']}"):
                con.execute("DELETE FROM prefill WHERE email = ?", (r["email"],))
        for r in rows(con, "SELECT id, email, student_id FROM prefill_rest"):
            if erased(f"mail:{r['email']}", f"sid:{r['student_id']}"):
                con.execute("DELETE FROM prefill_rest WHERE id = ?", (r["id"],))
        for r in rows(con, "SELECT DISTINCT email FROM qr_expected"):
            if erased(f"mail:{r['email']}"):
                con.execute("DELETE FROM qr_expected WHERE email = ?", (r["email"],))
        _replay_certificates(con, salt, records)
        con.executemany("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                        ((f"delreplay:{h}", str(latest[h])) for h in records))
        # All account decisions and SQL succeeded. An unlink failure rolls the checkpoints back for retry.
        drain_deleted_files(con)
        return len(files), len(latest)
