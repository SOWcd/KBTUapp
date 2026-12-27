"""Forum, study request and contact notification templates."""
from __future__ import annotations

import json
import secrets

from .. import logic, texts, tgc
from ..logic import fchannel_answers, fchannel_notices, one
from ..logic.fchannel import HARM_SQL

KINDS = frozenset({
    "fch_comments", "fch_answer", "fch_hot", "fch_pick", "fch_reactions", "fch_reply_gone",
    "fch_posted", "fch_declined", "fch_hidden", "fch_flag", "fch_reply_queue", "fch_appeal",
    "ask_match", "ask_hidden", "contact_ask", "contact_ok",
})


def _appeal_kind(n: int) -> str:
    """The appeals message by Russian plural: 1 alone, 21/31…, 2–4/22…, the rest (kk, en: one text past 1)."""
    if n == 1:
        return "fch_appeal"
    if n % 10 == 1 and n % 100 != 11:
        return "fch_appeal_one"
    return "fch_appeal_few" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "fch_appeal_many"


def render(con, m, kind: str, ref: list[str], lang: str, plus: bool):
    if kind.startswith("tgc_"):  # the forum channel's comments (tgc.py)
        return tgc.render(con, m, lang)
    if kind == "fch_comments" and ref[0] in ("fa", "fm"):  # fa:<post>: someone answered my comment there (fchannel.answered), never who; fm: my mask's
        post = one(con, """SELECT p.id FROM fchan_posts p JOIN users u ON u.id = ? WHERE p.id = ? AND p.status = 'live' AND p.tg_msg > 0
              AND u.tg_id = ? AND u.tg_id > 0 AND u.can_dm = 1 AND u.banned_at IS NULL AND u.n_forum_comments = 1""",
            m["user_id"], int(ref[1]), m["tg_id"])
        return (*texts.bot_message(lang, "fch_comment_reply"), f"fp_{post['id']}") if post else None
    if kind == "fch_comments":
        post = one(con, """SELECT p.id FROM fchan_posts p JOIN users u ON u.id = p.user_id
            WHERE p.id = ? AND p.user_id = ? AND p.status = 'live' AND p.tg_msg > 0
              AND u.tg_id = ? AND u.tg_id > 0 AND u.can_dm = 1 AND u.banned_at IS NULL AND u.n_forum_comments = 1""",
            int(ref[1]), m["user_id"], m["tg_id"])
        # smart notices on: no word on a mask's phone that a name's never shows ("your anonymous reply")
        template = "fch_reply_answer" if json.loads(m["payload"]).get("answer") and not fchannel_notices.enabled(con) else kind
        return (*texts.bot_message(lang, template), f"fp_{post['id']}") if post else None
    if kind == "fch_answer":
        return fchannel_answers.render(con, m, plus)
    if kind == "fch_pick":  # fh:<post>: one worth joining, a template and its topic
        return fchannel_notices.render(con, m)
    if kind in ("fch_hot", "fch_reactions"):  # fh:<post> to a reader who missed it, fr:<post> to its author: a template and a count
        return logic.fchannel.hot_render(con, m)
    if kind == "fch_reply_gone":  # fg:<reply>, to the post's author (through the post): its card
        r = one(con, "SELECT p.id FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id WHERE r.id = ? AND p.user_id = ? AND p.status = 'live'",
                int(ref[1]), m["user_id"])
        return (*texts.bot_message(lang, kind), f"fp_{r['id']}") if r else None
    if kind in ("fch_posted", "fch_declined"):  # fp:<post> / fd:<post>, to its author: still out, still declined (an undo, a delete: nothing)
        r = one(con, "SELECT id FROM fchan_posts WHERE id = ? AND user_id = ? AND " + ("status = 'live' AND tg_msg > 0" if kind == "fch_posted"
                # declined: never once it went out (an undo published it, then a take-down)
                else "status = 'hidden' AND why = 'moderator' AND NOT EXISTS (SELECT 1 FROM bot_outbox b WHERE b.user_id = fchan_posts.user_id AND b.kind = 'fch_posted' AND b.ref = 'fp:' || fchan_posts.id)"),
                int(ref[1]), m["user_id"])
        return (*texts.bot_message(lang, kind), f"fp_{r['id']}") if r else None
    if kind == "fch_hidden":  # fx:<post> / fy:<reply>, to its author: the AI hid it, while it still is; the app says why
        r = one(con, f"SELECT id FROM fchan_posts WHERE id = ? AND user_id = ? AND status = 'hidden' AND why IN {HARM_SQL}", int(ref[1]), m["user_id"]) \
            if ref[0] == "fx" else one(con, f"""SELECT p.id FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id LEFT JOIN fchan_signed s ON s.reply_id = r.id
                WHERE r.id = ? AND COALESCE(s.user_id, p.user_id) = ? AND r.status = 'hidden' AND r.why IN {HARM_SQL} AND p.status = 'live'""", int(ref[1]), m["user_id"])
        return (*texts.bot_message(lang, kind if ref[0] == "fx" else "fch_reply_hidden"), f"fp_{r['id']}") if r else None
    if kind == "fch_flag":  # fl:<when due>, to the founder: texts that stay up and the AI doubts, with Open and Remove
        return logic.fchannel.flag_render(con, m, lang)
    if kind == "fch_reply_queue":  # rq:<reply>, to moderators: anonymous authors' replies reported or held, in Admin
        n = one(con, """SELECT COUNT(*) FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id
            WHERE r.status = 'held' AND r.why != 'check'
            OR r.status = 'live' AND EXISTS (SELECT 1 FROM fchan_reply_reports x WHERE x.reply_id = r.id)
            OR r.status = 'hidden' AND r.why = 'reports' AND p.status = 'live'""")[0]
        return (*texts.bot_message(lang, kind, n=n), "capps") if n else None
    if kind == "fch_appeal":  # fq:<hour>, to moderators: refused posts their authors sent for a look, waiting in Admin
        n = one(con, f"SELECT COUNT(*) FROM fchan_posts WHERE (status = 'held' OR status = 'hidden' AND why IN {HARM_SQL}) AND appealed_at IS NOT NULL")[0]
        return (*texts.bot_message(lang, _appeal_kind(n), n=n), "capps") if n else None
    if kind == "ask_match":  # am:<request>: a project request for my skills; quiet once it's gone or my pings are off
        a = one(con, "SELECT * FROM asks WHERE id = ? AND status = 'live' AND expires_at > ?", int(ref[1]), logic.now())
        return (*texts.bot_message(lang, kind), f"fa_{a['id']}") if a and one(con, "SELECT 1 FROM users WHERE id = ? AND ask_pings = 1 AND open_projects = 1", m["user_id"]) \
            and not logic.profiles.blocked(con, a["user_id"], m["user_id"]) else None
    if kind == "contact_ask":  # ct:<contact>[:<token>]: someone offers help or wants to get in touch; Accept shares both contacts
        tok = ref[2] if len(ref) > 2 else None  # the offer's own: a reused id never shows (or answers) another's
        if not tok and (old := one(con, "SELECT id FROM contacts WHERE id = ? AND to_id = ? AND status = 'pending' AND token IS NULL", int(ref[1]), m["user_id"])):
            tok = secrets.token_hex(4)  # Give tokenless offers a token so the card can identify the exact offer.
            con.execute("UPDATE contacts SET token = ? WHERE id = ?", (tok, old["id"]))
        c = tok and one(con, "SELECT * FROM contacts WHERE id = ? AND to_id = ? AND status = 'pending' AND token = ?", int(ref[1]), m["user_id"], tok)
        p = c and logic.forum.offer_stands(con, c) and one(con, logic.PERSON + " WHERE u.id = ?", c["from_id"])
        if not p:
            return None
        a = one(con, "SELECT title, subject FROM asks WHERE id = ?", c["ask_id"]) if c["ask_id"] else None
        kind = ("contact_subj" if a["subject"] else "contact_ask") if a else "contact_ask_plain"  # a subject's: its catalogue name
        text = texts.bot_message(lang, kind, name=logic.short_name(p), title=a["title"] if a else "")[0]
        yes, no = texts.bot_message(lang, "contact_buttons")
        k = f"ct:{c['id']}:{tok}"
        return text, None, [[{"text": yes, "callback_data": f"{k}:y"}, {"text": no, "callback_data": f"{k}:n"}]]
    if kind == "contact_ok":  # co:<contact>:to|from:<token>: accepted; each side gets the other's Telegram, never a stranger's
        c = len(ref) > 3 and one(con, "SELECT * FROM contacts WHERE id = ? AND status = 'accepted' AND token = ?", int(ref[1]), ref[3])
        mine = c and logic.forum.offer_stands(con, c) and m["user_id"] == c["from_id" if ref[2] == "to" else "to_id"]  # rendered for its own recipient only
        other = mine and c["to_id" if ref[2] == "to" else "from_id"]
        p = other and one(con, logic.PERSON + " WHERE u.id = ?", other)
        if not p:
            return None
        text, button = texts.bot_message(lang, kind, name=logic.short_name(p))
        to = logic.telegram_of(con, other)
        return text, None, [[{"text": button, "url": to}]] if to else None
    if kind == "ask_hidden":  # ah:<request>, to its author: why it's gone from the lists
        a = one(con, "SELECT title, why, subject FROM asks WHERE id = ? AND status = 'hidden'", int(ref[1]))
        why = texts.pick(texts.ASK_WHY, lang).get(a["why"] or "") if a else None
        return (*texts.bot_message(lang, kind, title=a["title"], why=why), f"sj_{a['subject']}" if a["subject"] else f"fa_{ref[1]}") if why else None
