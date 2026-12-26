"""The volunteers ledger: the import (admin vol import) from the club's xlsx, a dry run first, undone as a batch."""
from __future__ import annotations

import hashlib
import json
import re

from ..db import tx
from .core import ApiError, log_action, now, one
from .vol import HOURS, MEMBERS, _khash


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^\w@]+", " ", str(s).lower()).split())


def _tg(s: str) -> str | None:
    t = re.sub(r"^(https?://)?(t\.me/|telegram\.me/)", "", str(s).strip().lower()).lstrip("@")
    return t if re.fullmatch(r"[a-z0-9_]{4,32}", t) else None


def _role(head: str) -> str | None:
    """The header's meaning, tolerant of spelling: name, tg, or None (kept raw only)."""
    words = _norm(head).split()
    if any(w == "\u0444\u0438\u043e" or w.startswith(("name", "\u0438\u043c\u044f")) for w in words):
        return "name"
    if any(w.startswith(("\u0442\u0435\u043b\u0435\u0433\u0440\u0430\u043c", "telegram")) or w in ("\u0442\u0433", "tg", "\u043d\u0438\u043a", "nick", "username") for w in words):
        return "tg"
    return None


def _sheet(book: dict, want: str, hint: str):
    return next((n for n in book if _norm(n) == _norm(want)), None) or next((n for n in book if hint in _norm(n)), None)


def _table(grid: list[list[str]]):
    """(header row index, headers) — the first row with two cells or more, within the first ten."""
    return next(((i, r) for i, r in enumerate(grid[:10]) if sum(1 for c in r if c) >= 2), (None, []))


def plan(data: bytes, balance: str | None = None) -> dict:
    """The dry run: what the file holds and what an import would make; never a name or a contact, only counts,
    headers and row numbers. Raises xlsx.Bad for a file it won't read."""
    from .. import xlsx
    book, formulas = xlsx.read(data)
    out = {"sha": hashlib.sha256(data).hexdigest(), "formulas": formulas, "sheets": {}, "problems": [], "people": []}
    recs: dict[str, dict] = {}
    used: set[str] = set()       # the records' keys
    ambiguous: set[str] = set()  # names two people have
    for want, hint in ((MEMBERS, "\u0443\u0447\u0430\u0441\u0442\u043d\u0438\u043a"), (HOURS, "\u0447\u0430\u0441")):
        name = _sheet(book, want, hint)
        if name is None:
            out["problems"].append(f"no sheet like {want!r}")
            continue
        hi, heads = _table(book[name])
        heads = [h or f"column {j + 1}" for j, h in enumerate(heads)]
        roles = {j: _role(h) for j, h in enumerate(heads)}
        col = {k: next((j for j, r in roles.items() if r == k), None) for k in ("name", "tg")}
        info = {"rows": 0, "headers": [[h, roles[j]] for j, h in enumerate(heads)], "matched": 0, "new": 0}
        out["sheets"][name] = info
        if hi is None or col["name"] is None and col["tg"] is None:
            out["problems"].append(f"{name}: no name or Telegram column")
            continue
        if balance and want == HOURS and balance not in heads:
            out["problems"].append(f"{name}: no column {balance!r} for the starting balance")
        for r, cells in enumerate(book[name][hi + 1:], hi + 2):
            cells = cells + [""] * (len(heads) - len(cells))
            if not any(cells):
                continue
            info["rows"] += 1
            if len(cells) > len(heads) and any(cells[len(heads):]):
                out["problems"].append(f"{name} row {r}: cells past the last header (kept as column N)")
            row = {(heads[j] if j < len(heads) else f"column {j + 1}"): c for j, c in enumerate(cells) if c}
            nm = cells[col["name"]] if col["name"] is not None else ""
            tg = _tg(cells[col["tg"]]) if col["tg"] is not None else None
            if col["tg"] is not None and cells[col["tg"]] and not tg:
                out["problems"].append(f"{name} row {r}: Telegram not a username (kept raw)")
            tgk, nk = tg and f"tg:{tg}", _norm(nm) and f"n:{_norm(nm)}"
            if not tgk and not nk:
                out["problems"].append(f"{name} row {r}: no name and no Telegram (kept, keyed by its cells)")
            rec = recs.get(tgk) if tgk else None
            if rec is None and nk and nk not in ambiguous:  # by the name only while one person has it
                byname = recs.get(nk)
                rec = byname if byname is not None and not (tg and byname["tg"] and byname["tg"] != tg) else None
            if rec and want in rec["sheets"]:
                out["problems"].append(f"{name} row {r}: repeats row {rec['sheets'][want]} (kept apart)")
                rec = None
            if rec is None:
                if nk in recs:
                    ambiguous.add(nk)  # a namesake: from now on that name matches nobody
                # every record keyed, a repeat too (its n-th time), so a deletion's marker covers it on any later list
                base = tgk if tgk and tgk not in used else nk if nk and nk not in used else tgk or nk or \
                    "raw:" + hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:32]
                key, n = base, 2
                while key in used:
                    key, n = f"{base}#{n}", n + 1
                used.add(key)
                rec = {"name": nm, "tg": tg, "key": key, "raw": {}, "sheets": {}, "balance": 0}
                out["people"].append(rec)
                info["new"] += 1
                if want == HOURS and out["sheets"].get(_sheet(book, MEMBERS, "\u0443\u0447\u0430\u0441\u0442\u043d\u0438\u043a") or "", {}).get("rows"):
                    out["problems"].append(f"{name} row {r}: on no row of the members sheet (a person of its own; the President may link both to one account)")
            else:
                info["matched"] += 1
            for k in filter(None, (tgk, nk)):
                recs.setdefault(k, rec)
            rec["sheets"][want] = r
            rec["raw"][name] = row
            rec["name"] = rec["name"] or nm
            rec["tg"] = rec["tg"] or tg
            if balance and want == HOURS and row.get(balance):
                try:
                    rec["balance"] = round(float(row[balance].replace(",", ".").replace(" ", "")) * 60)
                    if not 0 <= rec["balance"] <= 100000 * 60:
                        raise ValueError
                except (ValueError, OverflowError):
                    rec["balance"] = 0
                    out["problems"].append(f"{name} row {r}: {balance!r} isn't a number of hours (no balance)")
    return out


def counts(p: dict) -> dict:
    return {"people": len(p["people"]), "sheets": {k: {x: y for x, y in v.items() if x != "headers"} for k, v in p["sheets"].items()},
            "withBalance": sum(1 for r in p["people"] if r["balance"]), "formulas": p["formulas"], "problems": len(p["problems"])}


def apply(con, org: int, p: dict, source: str) -> dict:
    """One transaction: the batch (where the list came from, as given) and every record whose key isn't in the club yet.
    The same file twice is the same batch."""
    with tx(con):
        old = one(con, "SELECT id FROM vol_batches WHERE org_id = ? AND sha = ? AND undone_at IS NULL", org, p["sha"])
        if old:
            return {"batch": old[0], "again": True, "added": 0, "there": len(p["people"])}
        bid = con.execute("INSERT INTO vol_batches (org_id, source, sha, counts, created_at) VALUES (?, ?, ?, ?, ?)",
                          (org, source, p["sha"], json.dumps(counts(p)), now())).lastrowid
        added = there = deleted = 0
        for r in p["people"]:
            if r["key"] and one(con, "SELECT 1 FROM vol_keys WHERE org_id = ? AND ikey = ?", org, r["key"]):
                there += 1
                continue
            if r["key"] and one(con, "SELECT 1 FROM vol_gone WHERE org_id = ? AND khash = ?", org, _khash(org, r["key"])):
                deleted += 1  # deleted on their request: never back from a list
                continue
            vid = con.execute("INSERT INTO vol_people (org_id, name, tg, raw, balance, batch_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                              (org, r["name"], r["tg"], json.dumps(r["raw"], ensure_ascii=False), r["balance"], bid, now())).lastrowid
            if r["key"]:
                con.execute("INSERT INTO vol_keys (org_id, ikey, vol_id) VALUES (?, ?, ?)", (org, r["key"], vid))
            added += 1
        log_action(con, None, "vol_import", f"org:{org}", json.dumps({"batch": bid, "added": added, "there": there, "deleted": deleted}))
    return {"batch": bid, "again": False, "added": added, "there": there, "deleted": deleted}


def undo(con, org: int, bid: int) -> dict:
    """The batch's records go, except those used since (linked, shifts, misses or edits): those stay and are counted."""
    with tx(con):
        if not one(con, "SELECT 1 FROM vol_batches WHERE id = ? AND org_id = ? AND undone_at IS NULL", bid, org):
            raise ApiError("not_found")
        used = """user_id IS NOT NULL OR EXISTS (SELECT 1 FROM vol_ties WHERE vol_id = p.id) OR EXISTS (SELECT 1 FROM vol_shifts WHERE vol_id = p.id) OR EXISTS (SELECT 1 FROM vol_misses WHERE vol_id = p.id)
            OR EXISTS (SELECT 1 FROM vol_edits WHERE vol_id = p.id)"""
        kept = one(con, f"SELECT COUNT(*) FROM vol_people p WHERE batch_id = ? AND ({used})", bid)[0]
        gone = con.execute(f"DELETE FROM vol_people AS p WHERE batch_id = ? AND NOT ({used})", (bid,)).rowcount
        con.execute("UPDATE vol_batches SET undone_at = ? WHERE id = ?", (now(), bid))
        log_action(con, None, "vol_import_undo", f"org:{org}", json.dumps({"batch": bid, "gone": gone, "kept": kept}))
    return {"gone": gone, "kept": kept}
