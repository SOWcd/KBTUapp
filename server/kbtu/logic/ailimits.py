"""The owner's AI accounts and their limits (the Profile's sheet, the creator's alone): one JSON blob his own machine
pushes through the CLI (`admin ai-limits --gz`), kept whole in meta. Nothing about the accounts lives in the code: the
names, the numbers and the warning levels all come in the blob. A level that rises for an account within its week
(pace, then act, then late) is one bot message to the creator."""
from __future__ import annotations

import datetime
import json

from ..db import tx
from .core import ApiError, Viewer, one
from .helpus import _founders
from .seats import notify

KEY, MOST, RANK = "ai_limits", 64, {"pace": 1, "act": 2, "late": 3}


def _blob(con) -> dict:
    r = one(con, "SELECT value FROM meta WHERE key = ?", KEY)
    return json.loads(r[0]) if r else {"at": None, "accounts": []}


def get(con, v: Viewer) -> dict:
    if not _owner(con, v):
        raise ApiError("forbidden")
    return _blob(con)


def _week(a: dict) -> str:
    return str((a.get("week") or {}).get("reset"))[:13]  # to the hour: the reset's seconds differ between reads


def store(con, raw: bytes) -> int:
    """The new blob in place of the old; how many accounts' warnings were queued. ValueError: not the blob's shape."""
    new = json.loads(raw)
    accs = new.get("accounts") if isinstance(new, dict) else None
    if not isinstance(accs, list) or len(accs) > MOST or not all(isinstance(a, dict) and isinstance(a.get("name"), str) for a in accs):
        raise ValueError("accounts")
    told = 0
    with tx(con):
        was = {a["name"]: a for a in _blob(con)["accounts"]}
        for a in accs:
            old, level = was.get(a["name"], {}), a.get("level")
            if RANK.get(level, 0) <= (RANK.get(old.get("level"), 0) if _week(old) == _week(a) else 0):
                continue
            by = int(datetime.datetime.fromisoformat(a["start_by"]).timestamp())
            for f in _founders(con):  # (user, kind, ref) is unique: a level is told once a week even if the old blob is lost
                notify(con, f, "ai_limit", f"ail:{level}:{_week(a)}:{a['name']}", json.dumps({"name": a["name"], "pct": int(a["projected"]), "by": by}))
            told += 1
        con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (KEY, json.dumps(new, ensure_ascii=False)))
    return told


from .oversight import _owner  # noqa: E402  (oversight imports half the logic: last, as the other domains do)
