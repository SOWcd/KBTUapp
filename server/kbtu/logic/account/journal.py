"""The deletion journal (deletions.log) and certificate revocations: written durably before the commit, replayed over a
restored snapshot so nothing deleted comes back."""
from __future__ import annotations

import hashlib
import os
import re
import secrets
from pathlib import Path

from ...db import tx
from ..core import one, rows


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


def _deletion_log(con, uid: int, photos: bool = False, dmp: list[str] | tuple = (), created: int | None = None, *, reports: bool = False) -> None:
    """created: the row's created_at from before the erasure (a deleted account's own is 0 by now)."""
    if created is None:
        created = one(con, "SELECT created_at FROM users WHERE id = ?", uid)[0]
    # Moving an account swaps its Telegram identity but preserves the database row.
    # The account's own record, then what it had under other names (dmp_ids, list_ids).
    _write(con, [(f"{'reports' if reports else 'user'}:{uid}:{created}", " reports" if reports else " photos" if photos else ""), *((x, " dmp") for x in dmp)])


def gone_log(con, ids: list[str]) -> None:
    """What was taken back and stays so in a restored copy, under a name no other row ever has: an Apple ID taken off
    (apple.link_id). The scope stays dmp, the prefix in the hash tells the kinds apart: an image from before a kind
    refuses to start on a scope it doesn't know, and a rollback must start."""
    _write(con, [(x, " dmp") for x in ids])


def wait_id(uid: int, created: int) -> str:
    """An account's week before its deletion: asked for (scope photos, or none) or called off (dmp); the last one holds."""
    return f"wait:{uid}:{created}"


def wait_log(con, uid: int, scope: str) -> None:
    _write(con, [(wait_id(uid, one(con, "SELECT created_at FROM users WHERE id = ?", uid)[0]), scope)])


def sign_id(uid: int, created: int, tg: int) -> str:
    """The Telegram that opens an account: taken off it by a move (dmp) or put on it (no scope); the last one holds."""
    return f"tg:{uid}:{created}:{tg}"


def payer_id(tg: int) -> str:
    """Who deleted an account that had given Stars: their payments don't come back to a new one (stars.again)."""
    return f"stars:{tg}"


def written_at(con, name: str) -> int:
    """The day a name last went into the journal, this copy's or one replayed over it (0: never)."""
    path = _journal(con)
    r = one(con, "SELECT value FROM meta WHERE key = ?", f"delreplay:{_deletion_hash(_salt(path), name)}") if path.exists() else None
    return int(r[0]) if r else 0


def _write(con, records: list[tuple[str, str]]) -> None:
    path = _journal(con)
    if not path.exists() and one(con, "SELECT 1 FROM meta WHERE key GLOB 'delreplay:*'"):
        raise RuntimeError("restore deletions.log before deleting accounts")
    salt = _salt(path)
    day = core.now() // 86400 * 86400
    tag = hashlib.sha256(salt.encode()).hexdigest()[:16]
    lines = []  # each with its own generation
    for h, sc in ((_deletion_hash(salt, x), scope) for x, scope in records):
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


# core alone, last as in the package's other areas (core is loading when this package is); the journal needs no
# other area of the package, nor any other domain: replay.py, which replays it, does
from .. import core  # noqa: E402
