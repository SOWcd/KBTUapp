"""The Forum without barriers and its switches (fchannel.py is the map). With `free` on (the default; `admin forum free
off` brings every old rule back) no link, mention, number, short or repeated text is refused, and what the AI doubts is
one bot message to the founder with Open and Remove. Four things stay guarded, each by a switch of its own: a threat,
someone's private data, sexual words about a person (these hide at once) and the help path of a person in distress."""
from __future__ import annotations

import json
import re

from .. import texts
from ..db import tx
from . import core
from .core import ApiError, one, rows

GUARDS = ("threat", "private", "sexual", "help")
SWITCHES = ("free", *GUARDS)  # meta forum_rule:<name>, 'off'; no row: on
GROUP = 20    # seconds the founder's message waits for others flagged beside it
SHOWN = 10    # texts one message names; the rest are counted, with a button to Admin
AGAIN = 86400  # a post sent `again` (the app's retry after a lost answer) is looked for this far back, word for word
FLOOD = 10    # times the counts that stay (photos, private answers): past any person, short of a script


def on(con, name: str) -> bool:
    return not one(con, "SELECT 1 FROM meta WHERE key = ? AND value = 'off'", f"forum_rule:{name}")


def switch(con, name: str, yes: bool) -> None:
    with tx(con):
        con.execute("DELETE FROM meta WHERE key = ?" if yes else "INSERT OR REPLACE INTO meta (key, value) VALUES (?, 'off')", (f"forum_rule:{name}",))


def guarded(con, name: str) -> bool:
    """One of the GUARDS holds: its own switch, which counts only while the rest is free."""
    return not on(con, "free") or on(con, name)


def flag(con, what: str, rid: int) -> None:
    """The AI doubts a text that stays up (what: 'p' a post, 'r' a comment): to the founder, inside the caller's
    transaction. The ones of the same GROUP seconds share one message, added to only before it is due."""
    if not on(con, "free"):
        return
    due, item = (core.now() // GROUP + 1) * GROUP, json.dumps([what, rid])
    for (uid,) in rows(con, "SELECT id FROM users WHERE is_founder = 1 AND role = 'admin' AND banned_at IS NULL AND tg_id > 0"):
        con.execute("""INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, 'fch_flag', ?, ?, ?)
            ON CONFLICT (user_id, kind, ref) DO UPDATE SET payload = json_insert(payload, '$.items[#]', json(?))""",
                    (uid, f"fl:{due}", f'{{"items": [{item}]}}', due, item))


def flag_render(con, m, lang: str):
    """The founder's message: the kind and the place of each text still up and still doubted (not edited clean, not kept
    by a moderator meanwhile), never its words; Open and Remove for each."""
    up = []
    for what, rid in dict.fromkeys(map(tuple, json.loads(m["payload"])["items"])):
        r = one(con, "SELECT id AS post, note FROM fchan_posts WHERE id = ? AND status = 'live'" if what == "p" else """SELECT p.id AS post, r.note
            FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id WHERE r.id = ? AND r.status = 'live' AND p.status = 'live'""", rid)
        if r and r["note"] and r["note"] != "check":
            up.append((what, rid, r["note"], r["post"]))
    if not up:
        return None
    w, lines, keys = texts.pick(texts.FORUM_FLAG, lang), [], []
    for n, (what, rid, why, post) in enumerate(up[:SHOWN], 1):
        n = f" {n}" if len(up) > 1 else ""
        lines.append(f"{n[1:]}{'. ' if n else ''}{w[what]}: {w['why'].get(why, w['why']['ai'])}")
        keys.append([{"text": w["open"] + n, "start": f"fp_{post}"}, {"text": w["remove"] + n, "callback_data": f"fx:{what}:{rid}"}])
    if len(up) > SHOWN:
        lines.append(w["more"].format(n=len(up) - SHOWN))
        keys.append([{"text": w["admin"], "start": "capps"}])
    return texts.bot_message(lang, "fch_flag", items="\n".join(lines))[0], None, keys


def flag_tap(con, tg_id: int, msg: dict, what: str, rid: int, data: str) -> tuple[str, list] | None:
    """The founder's tap on Remove: a moderator's ordinary take-down (audited, undone in Admin). The message's new text
    and the buttons left on it; None: not the founder."""
    u = one(con, "SELECT id, lang FROM users WHERE tg_id = ? AND is_founder = 1 AND role = 'admin' AND banned_at IS NULL", tg_id)
    if not u:
        return None
    said, v = "removed", core.viewer_of(con, u["id"])
    try:
        fchannel_mod.mod_decide(con, v, rid, False) if what == "p" else fchannel_mod.reply_mod_decide(con, v, rid, False)
    except ApiError:  # deleted by its author or taken down meanwhile
        said = "gone"
    keys = (msg.get("reply_markup") or {}).get("inline_keyboard") or []
    mine = next((b["text"] for row in keys for b in row if b.get("callback_data") == data), "")
    n = re.search(r"\d+$", mine)
    text = f"{msg.get('text', '')}\n\n🗑 {f'{n[0]}. ' if n else ''}{texts.pick(texts.FORUM_FLAG, u['lang'])[said]}"
    return text, [row for row in keys if all(b.get("callback_data") != data for b in row)]


from . import fchannel_mod  # noqa: E402
