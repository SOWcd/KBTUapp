"""Replaying the deletion journal (journal.py) over a restored snapshot before the app serves it: each erasure the
snapshot predates is run again (deletion.py), so nothing deleted comes back. Apart from journal and deletion, which
need not import each other."""
from __future__ import annotations

import hashlib
import re

from ...db import tx
from .. import core
from ..core import Viewer, rows
from .deletion import delete_me, drain_deleted_files
from .journal import DELETION_LOG_DAYS, _deletion_hash, _journal, _replay_certificates, _salt
from .signin import dmp_ids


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
        from .. import evreports
        for u in rows(con, """SELECT u.id, u.tg_id, u.created_at, u.role, s.verified_at FROM users u
                LEFT JOIN students s ON s.user_id = u.id WHERE u.tg_id > 0"""):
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
        # an erased person's DMP grant, also in a copy from before their first open (no account in it to match)
        for d in rows(con, "SELECT * FROM dmp_list"):
            if any(scope == "dmp" for x in dmp_ids(d) for _, scope, _ in records.get(_deletion_hash(salt, x), [])):
                con.execute("DELETE FROM dmp_list WHERE id = ?", (d["id"],))
        _replay_certificates(con, salt, records)
        con.executemany("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                        ((f"delreplay:{h}", str(latest[h])) for h in records))
        # All account decisions and SQL succeeded. An unlink failure rolls the checkpoints back for retry.
        drain_deleted_files(con)
        return len(files), len(latest)
