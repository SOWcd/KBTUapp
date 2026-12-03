"""The deletion journal (deletions.log) and certificate revocations: written durably before the commit, replayed over a
restored snapshot so nothing deleted comes back."""
from __future__ import annotations

import hashlib
import os
import re
import secrets
from pathlib import Path

from ...db import tx
from ..core import Viewer, one, rows


DELETION_LOG_DAYS = 40  # longer than any copy lives (R2 ~30 days): an older line can't be needed


def _journal(con) -> Path:
    return Path(one(con, "SELECT file FROM pragma_database_list WHERE name = 'main'")[0]).with_name("deletions.log")


def _durable_text(path: Path, value: str) -> None:
    """The SQLite writer lock serializes writers. Backups can read either complete file during replacement."""
    tmp = path.with_suffix(".tmp")
    with tmp.open("w") as f:
        f.write(value)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)
    directory = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def _salt(path: Path) -> str:
    salt = path.with_suffix(".salt")
    if not salt.exists():
        if path.exists():
            raise RuntimeError("restore deletions.salt beside deletions.log before starting")
        _durable_text(salt, secrets.token_hex(16))
    value = salt.read_text().strip()
    if not re.fullmatch("[a-f0-9]{32}", value):
        raise RuntimeError("invalid deletions.salt")
    return value


def _deletion_hash(salt: str, identity: str) -> str:
    return hashlib.sha256(f"{salt}:{identity}".encode()).hexdigest()[:32]


def _deletion_log(con, uid: int, photos: bool = False, dmp: list[str] | tuple = (), *, reports: bool = False) -> None:
    path = _journal(con)
    if not path.exists() and one(con, "SELECT 1 FROM meta WHERE key GLOB 'delreplay:*'"):
        raise RuntimeError("restore deletions.log before deleting accounts")
    salt = _salt(path)
    created = one(con, "SELECT created_at FROM users WHERE id = ?", uid)[0]
    # Moving an account swaps its Telegram identity but preserves the database row.
    kind = "reports" if reports else "user"
    day = core.now() // 86400 * 86400
    scope = " reports" if reports else " photos" if photos else ""
    tag = hashlib.sha256(salt.encode()).hexdigest()[:16]
    lines = []  # the account's own record, then its DMP grant's (dmp_ids), each with its own generation
    for h, sc in [(_deletion_hash(salt, f"{kind}:{uid}:{created}"), scope), *((_deletion_hash(salt, x), " dmp") for x in dmp)]:
        previous = one(con, "SELECT value FROM meta WHERE key = ?", f"delreplay:{h}")
        # The first new-format generation follows any day-only record. Two deletions in a day still differ.
        lines.append((h, sc, max(day + 1, int(previous[0]) + 1 if previous else 0)))
    old = path.read_text() if path.exists() else ""
    _durable_text(path, old + "".join(f"{day} {h}{sc} v2:{g}:{tag}\n" for h, sc, g in lines))
    con.executemany("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", ((f"delreplay:{h}", str(g)) for h, _, g in lines))


def _prune_deletion_log(con) -> None:
    with tx(con):
        path = _journal(con)
        if not path.exists():
            return
        lines = path.read_text().splitlines()
        cutoff = core.now() - DELETION_LOG_DAYS * 86400
        keep = [ln for ln in lines if ln.split()[:1] and ln.split()[0].isdigit() and int(ln.split()[0]) > cutoff]
        if len(keep) != len(lines):
            _durable_text(path, "".join(ln + "\n" for ln in keep))
        con.execute("DELETE FROM meta WHERE key GLOB 'delreplay:*' AND CAST(value AS INTEGER) < ?", (cutoff,))


# A drop is final; a revoke keeps the first timestamp until an explicit restoration.
def _certificate_state(revoked_at: int | None, changes: list[tuple[int, str]]) -> tuple[bool, int | None]:
    for _, scope in sorted(changes):
        if scope == "cert_drop":
            return True, revoked_at
        if scope == "cert_restore":
            revoked_at = None
        elif scope.startswith("cert_revoke:") and revoked_at is None:
            revoked_at = int(scope.split(":")[1])
    return False, revoked_at


def _certificate_log(con, code: str, revoked_at: int | None, scope: str) -> tuple[bool, int | None]:
    """A certificate's immutable code, salted and hashed: no holder, number or usable public link in the journal.
    The caller holds the writer lock; the journal is durable before its state and checkpoint commit together."""
    path = _journal(con)
    if not path.exists() and one(con, "SELECT 1 FROM meta WHERE key GLOB 'delreplay:*'"):
        raise RuntimeError("restore deletions.log before changing certificates")
    salt = _salt(path)
    h = _deletion_hash(salt, f"cert:{code}")
    previous = one(con, "SELECT value FROM meta WHERE key = ?", f"delreplay:{h}")
    checkpoint = int(previous[0]) if previous else 0
    tag = hashlib.sha256(salt.encode()).hexdigest()[:16]
    old = path.read_text() if path.exists() else ""
    pending = [(int(m[2]), m[1]) for m in re.finditer(rf"^[0-9]+ {h} (cert_\S+) v2:([0-9]+):{tag}$", old, re.M)
               if int(m[2]) > checkpoint]
    # The journal can be ahead of a rolled-back DB write. Fold those changes in before applying the new intent.
    state = _certificate_state(revoked_at, pending)
    generation = max((g for g, _ in pending), default=checkpoint)
    day = core.now() // 86400 * 86400
    requested = _certificate_state(state[1], [(0, scope)]) if not state[0] else state
    if requested != state:
        generation = max(day + 1, generation + 1)
        _durable_text(path, old + f"{day} {h} {scope} v2:{generation}:{tag}\n")
    if generation > checkpoint:
        con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"delreplay:{h}", str(generation)))
    return requested


def _replay_certificates(con, salt: str, records) -> None:
    if not any(scope.startswith("cert_") for changes in records.values() for _, scope, _ in changes):
        return
    for c in rows(con, "SELECT id, code, revoked_at FROM certs"):
        changes = [(g, scope) for g, scope, _ in records.get(_deletion_hash(salt, f"cert:{c['code']}"), [])]
        if changes:
            drop, revoked_at = _certificate_state(c["revoked_at"], changes)
            if drop:
                con.execute("DELETE FROM certs WHERE id = ?", (c["id"],))
            else:
                con.execute("UPDATE certs SET revoked_at = ? WHERE id = ?", (revoked_at, c["id"]))


def seed_certificate_revocations(con) -> None:
    """On upgrade, remember revocations already present in the live database."""
    with tx(con):
        if one(con, "SELECT 1 FROM meta WHERE key = 'certs:journal'"):
            return
        certificates = rows(con, "SELECT code, revoked_at FROM certs WHERE revoked_at IS NOT NULL")
        if certificates:
            path = _journal(con)
            salt = _salt(path)
            for code, revoked_at in certificates:
                h = _deletion_hash(salt, f"cert:{code}")
                if not one(con, "SELECT 1 FROM meta WHERE key = ?", f"delreplay:{h}"):
                    _certificate_log(con, code, None, f"cert_revoke:{revoked_at}")
        con.execute("INSERT INTO meta (key, value) VALUES ('certs:journal', '1')")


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


# Last: the package's other areas first, so all its names exist before any other domain loads (as when it
# was one module), then the other domains: they import this package too, and each needs the other's names
# only when a function runs
from . import badges, consents, deletion, me_page, prefill, schedules, settings, signin  # noqa: E402,F401
from .. import core  # noqa: E402
from .deletion import delete_me, drain_deleted_files  # noqa: E402
from .signin import dmp_ids  # noqa: E402
