"""The creator's AI accounts' limits (logic/ailimits.py): the CLI stores the pushed blob, the creator alone reads it, and a
warning level that rises within an account's week is one bot message to him, never repeated."""
import base64
import gzip
import json

import pytest

from helpers import env, login, tma  # noqa: F401
from kbtu import admin, config, db, outbox


def test_blob_owner_only_and_one_message_per_level(env, monkeypatch):
    c, cfg = env
    monkeypatch.setattr(config, "load", lambda: cfg)
    boss, other = login(c, 1, "boss")["id"], login(c, 2, "admin")["id"]
    con = db.connect(cfg.db_path)
    con.execute("UPDATE users SET is_founder = 1, role = 'admin' WHERE id = ?", (boss,))
    con.execute("UPDATE users SET role = 'admin' WHERE id = ?", (other,))
    acc = lambda level, week="2026-12-03T08:00:00+00:00": {  # noqa: E731
        "name": "Made <up> 1", "kind": "Codex", "group": "ours", "owner": None, "five": None, "week": {"pct": 40, "reset": week},
        "target": 100, "projected": 60, "hours_needed": 30.0, "level": level, "start_by": "2026-12-01T09:00:00+00:00"}
    push = lambda *accs: admin.main(["ai-limits", "--gz", base64.b64encode(gzip.compress(json.dumps({"at": "2026-11-28T10:00:00+00:00", "accounts": accs}).encode())).decode()])  # noqa: E731
    sent = lambda: [r["ref"].split(":")[1] for r in con.execute("SELECT ref FROM bot_outbox WHERE kind = 'ai_limit' ORDER BY id")]  # noqa: E731
    assert c.get("/api/admin/ai-limits", headers=tma(1)).json() == {"at": None, "accounts": []}
    assert c.get("/api/admin/ai-limits", headers=tma(2)).status_code == 403  # an admin who is not the creator
    push(acc(None))
    assert c.get("/api/admin/ai-limits", headers=tma(1)).json()["accounts"][0]["name"] == "Made <up> 1" and sent() == []
    for level in ("pace", "pace", "late", "act", "late"):  # a rise tells once; back down and up again: nothing new
        push(acc(level))
    assert sent() == ["pace", "late"]
    push(acc("pace", "2026-12-10T08:00:00+00:00"))  # the next week starts over
    assert sent() == ["pace", "late", "pace"]
    m = dict(con.execute("SELECT b.*, 'ru' AS lang FROM bot_outbox b WHERE kind = 'ai_limit' ORDER BY id").fetchone())
    assert m["user_id"] == boss
    text, button, start = outbox._render(con, m)
    assert text.startswith("⚠") and "Made &lt;up&gt; 1" in text and "60%" in text and "14:00" in text and button and start == "ai"
    con.execute("UPDATE users SET is_founder = 0 WHERE id = ?", (boss,))
    assert outbox._render(con, m) is None and c.get("/api/admin/ai-limits", headers=tma(1)).status_code == 403
    with pytest.raises(SystemExit, match="not the limits JSON"):
        admin.main(["ai-limits", "--gz", base64.b64encode(gzip.compress(b"[1]")).decode()])


def test_gz_argument_inflates_no_further_than_its_cap():
    big = gzip.compress(b"0" * (admin.EVENT_STDIN + 4096))  # ~8 KB that would be 8 MB: never inflated past the cap
    assert len(admin._unpack_gz(base64.b64encode(big).decode(), "--gz")) == admin.EVENT_STDIN + 1
    assert admin._unpack_gz(base64.b64encode(gzip.compress(b"{}")).decode(), "--gz") == b"{}"
    with pytest.raises(SystemExit, match="base64 of gzip expected"):  # cut short: not a whole gzip
        admin._unpack_gz(base64.b64encode(gzip.compress(b'{"a": 1}')[:-6]).decode(), "--gz")
    with pytest.raises(SystemExit, match="base64 of gzip expected"):  # two members (cat a.gz b.gz): never only the first
        admin._unpack_gz(base64.b64encode(gzip.compress(b"[1,") + gzip.compress(b"2]")).decode(), "--gz")
