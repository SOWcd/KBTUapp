"""Inline mode: "@KBTUappBot <words>" typed in any chat (bot_ears.hear answers it with inline_answer)."""
from __future__ import annotations

import re

from . import bot, logic, texts
from .config import Config
from .logic import now, one, rows


INLINE_EVENTS = 5  # the empty query's upcoming events; a typed one shows up to 20 matches
INLINE_POSTS = 3  # the empty query's own forum posts, newest first


def inline_answer(cfg: Config, con, q: dict) -> dict:
    """answerInlineQuery's body for "@KBTUappBot <words>" in any chat: only our templates, each with a button into the
    app. A student: my friend link, each club whose team link is live and that I may share (the "team" right; a typing
    pop-up never makes one), my recent signed forum posts live in the channel, and the afisha's upcoming events as an anonymous student sees them. Anyone else: one button."""
    tg = (q.get("from") or {}).get("id")
    if held := re.fullmatch(r"sh_([\w-]{22})", str(q.get("query") or "").strip()):  # _share_start's button: that card alone, to the account that opened it
        card = logic.share_card(con, tg, held[1], forum=cfg.enable_forum)
        return {"inline_query_id": q["id"], "results": [card] if card else [], "is_personal": True, "cache_time": 0}
    me = bot._student(con, tg)
    lang = me["lang"] if me else str((q.get("from") or {}).get("language_code") or "")[:2]
    body: dict = {"inline_query_id": q["id"], "results": [], "is_personal": True, "cache_time": 10}
    if not me:
        body["button"] = {"text": texts.bot_message(lang, "welcome")[1], "web_app": {"url": f"https://{cfg.domain}/"}}
        return body
    app = f"https://t.me/{cfg.bot_username}?startapp="

    def article(rid: str, title: str, text: str, button: str, start: str, **more) -> dict:
        return {"type": "article", "id": rid, "title": title, **more,
                "input_message_content": {"message_text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}},
                "reply_markup": {"inline_keyboard": [[{"text": button, "url": app + start}]]}}

    words = str(q.get("query") or "").strip()[:64]
    out = body["results"]
    if not words:
        v = logic.Viewer(me["id"], me["role"], True)
        name = logic.shown_name(one(con, logic.PERSON + " WHERE u.id = ?", me["id"]))
        out.append(article("rf", *texts.share_invite("rf", lang, name=name), f"r_{logic._qr_code(con, me['id'], 'link_code')}"))
        mine = [oid for oid, r in logic._rights(con, v).items() if "team" in r]
        for o in rows(con, f"""SELECT o.id, o.name, i.token, i.expires_at, i.created_by FROM orgs o JOIN org_invites i ON i.org_id = o.id AND i.multi = 1
                AND i.revoked_at IS NULL AND i.expires_at > ? WHERE o.status = 'active' AND o.id IN ({','.join('?' * len(mine)) or 'NULL'})
                ORDER BY o.name""", now(), *mine):
            if not logic.teams.member_invite_issuer(con, o["id"], o["created_by"]):
                continue
            title, text, button = texts.share_invite("jm", lang, club=o["name"], until=texts.when(o["expires_at"], lang).split(",")[0])
            out.append(article(f"jm-{o['id']}", title, text, button, f"join_{o['id']}_{o['token']}"))
        # my own live forum posts, signed ones only: the one who sends an inline card shows in the chat, so an anonymous
        # post here, or one I wrote as my club, would tell whose it is
        if cfg.enable_forum:
            for p in rows(con, """SELECT id, body FROM fchan_posts WHERE user_id = ? AND anon = 0 AND org_id IS NULL AND status = 'live' AND tg_msg > 0
                    ORDER BY id DESC LIMIT ?""", me["id"], INLINE_POSTS):
                title, text, button, desc = texts.share_post(lang, p["body"])
                out.append(article(f"fp-{p['id']}", title, text, button, f"fp_{p['id']}", **({"description": desc} if desc else {})))
    # the afisha as a nobody sees it: published, public, on the general afisha (never drafts, hidden or members-only)
    evs = [e for e in logic.seats.events(con, logic.Viewer(0, "user", False)) if e["status"] == "published"
           and (not words or logic.search.hit(words, [e["title"], *((x or {}).get("title") for x in (e.get("i18n") or {}).values())]))]
    for e in evs[:20 if words else INLINE_EVENTS]:
        place = texts.where(e["place"], e["online"], lang)
        caption, button = texts.share_event(lang, e["title"], e["startsAt"], place, texts.event_org(e, lang), e["price"], e["taken"])
        poster = f"https://{cfg.domain}/og/poster.jpg?c={(e['color'] or e['tint'] or '#3B6BFF').lstrip('#')}&e={e['emoji'] or 'sparkles_3d'}"
        out.append(article(f"ev-{e['id']}", e["title"], caption, button, f"ev_{e['id']}", thumbnail_url=poster,
                           description=" · ".join([texts.when(e["startsAt"], lang), *([place] if place else [])])))
    return body
