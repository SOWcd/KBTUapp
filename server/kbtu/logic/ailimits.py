"""The owner's AI accounts and their limits (the Profile's sheet, the creator's alone): one JSON blob his own machine
pushes through the CLI (`admin ai-limits --gz`), kept whole in meta. Nothing about the accounts lives in the code: the
names, the numbers and the warning levels all come in the blob. The levels only colour the sheet: no bot message (owner,
Dec 2: the orchestrator watches them, the alerts were noise)."""
from __future__ import annotations

import json

from ..db import tx
from .core import ApiError, Viewer, one

KEY, MOST = "ai_limits", 64


def _blob(con) -> dict:
    r = one(con, "SELECT value FROM meta WHERE key = ?", KEY)
    return json.loads(r[0]) if r else {"at": None, "accounts": []}


def get(con, v: Viewer) -> dict:
    if not _owner(con, v):
        raise ApiError("forbidden")
    return _blob(con)


def store(con, raw: bytes) -> int:
    """The new blob in place of the old; how many accounts it holds. ValueError: not the blob's shape."""
    new = json.loads(raw)
    accs = new.get("accounts") if isinstance(new, dict) else None
    if not isinstance(accs, list) or len(accs) > MOST or not all(isinstance(a, dict) and isinstance(a.get("name"), str) for a in accs):
        raise ValueError("accounts")
    with tx(con):
        con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (KEY, json.dumps(new, ensure_ascii=False)))
    return len(accs)


from .oversight import _owner  # noqa: E402  (oversight imports half the logic: last, as the other domains do)
