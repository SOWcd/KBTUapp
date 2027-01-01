"""Render queued notifications from the current state of their source records."""
from __future__ import annotations

import json

from .. import bookings, logic, texts
from ..logic import bday, birthdays, chess, gpaquest_notices, newcomer_notices, one
from . import clubs, events, forum


def render(con, m, plus: bool = False) -> tuple[str, str | None, str | list] | None:
    """(text, button, startapp) for one outbox row, or None when what it was about is gone. A list in place of startapp
    is the whole keyboard (rows of buttons: "start" opens the app there, "url" a link, "callback_data" a tap)."""
    kind, ref, lang = m["kind"], m["ref"].split(":"), m["lang"]
    if kind in logic.credits.NOTICES:
        return logic.credits.thanks_notice(con, m)
    if kind in ("friend_contact_ask", "friend_contact_yes"):
        from ..logic import friend_contact
        return friend_contact.render(con, m)
    if kind == newcomer_notices.KIND:
        return newcomer_notices.render(con, m)
    if kind in gpaquest_notices.OUTBOX:
        return gpaquest_notices.render(con, m)
    if kind in logic.core.STAFF_KINDS and not one(con, "SELECT 1 FROM users WHERE id = ? AND role IN ('admin', 'moderator')", m["user_id"]):
        return None  # staff work, and they aren't staff any more
    if kind == "penpal_invite":
        return (*texts.bot_message(lang, kind), "pp") if logic.penpal.invite_ok(con, m["user_id"], m["tg_id"]) else None
    if kind == "app_broadcast" and m["ref"] == "penpal_invite":
        return None  # this template must never take the unrestricted broadcast path
    if kind == "outside_new":  # xe:<day>: the outside events published that day (logic/outside.py), those still up
        found = logic.outside.news(con, int(ref[1])) if logic.outside.TELL else []  # switched off with some still queued
        return (*texts.bot_message(lang, kind, n=len(found), list="\n".join(f"• {e['title']}" for e in found[:3])), "afisha") if found else None
    if kind == "birthday":
        return birthdays.render(con, m)
    if kind == "bday_card":  # bc:<day>, on its evening: my card was signed (logic/bday.py)
        return bday.render(con, m)
    if kind == "app_broadcast":  # the creator's CLI announcement, with a Telegram URL button
        msg = texts.broadcast_message(lang, m["ref"])
        url = json.loads(m["payload"]).get("url")
        votes = [{"text": texts.bot_message(lang, f"vote_{v}")[0], "callback_data": f"bv:{v}:{m['ref']}"} for v in (1, 0)]
        return (msg[0], None, [[{"text": msg[1], "url": url}], votes]) if msg and url else None
    if kind == "notice":  # the creator's CLI notice to a list (admin notice): a fixed template, the creator's own fields
        p = json.loads(m["payload"])
        return (texts.bot_message(lang, p["t"], **p["p"])[0], None, "") if p.get("t") in texts.NOTICES else None
    if kind.startswith("ako_"):  # an applicant's reminder with sample data, to the owner first (admin ako-preview)
        return logic.ako.preview(kind, lang)
    if kind == bookings.KIND:  # sl:<hour>: an hour before my appointment, never saying with whom (sp: a booking in flight, never sent)
        return (*texts.bot_message(lang, kind, when=texts.when(int(ref[1]), lang)), "slot") if ref[0] == "sl" and int(ref[1]) > logic.now() else None
    if kind.startswith("lib_"):  # library seats (logic/library.py): a seat's number and its table's label, never a name
        return logic.library.render(con, m, lang)
    if kind in ("appeal_answer", "ask_answer"):  # apl:<id>, to its author: SG answered the appeal, or a person the question
        # KRI couldn't (a template, never the words); opens its own view; gone, or the help desk off for me (the button would open nothing): nothing
        mine = one(con, "SELECT 1 FROM appeal_authors WHERE appeal_id = ? AND user_id = ?", int(ref[1]), m["user_id"])
        ok = mine and (kind == "appeal_answer" or logic.appeals.answer_open(con, m["user_id"]))
        return (*texts.bot_message(lang, kind), f"{'apl' if kind == 'appeal_answer' else 'ask'}_{int(ref[1])}") if ok else None
    if kind == "apple_linked":  # al:<at>: an Apple ID linked from a browser session (routes/signin.py link_apple)
        return (*texts.bot_message(lang, kind), "me")
    if kind == "account_moved":  # am:<at>, to the old Telegram: its account moved to another one (signin.ms_move)
        return (*texts.bot_message(lang, kind), "")
    if kind == "sid_check":  # sc:<student id>, to its holder: someone else typed it; quiet once they changed theirs
        held = one(con, "SELECT 1 FROM students WHERE user_id = ? AND student_id = ?", m["user_id"], ref[1])
        return (*texts.bot_message(lang, kind, sid=ref[1]), "me") if held else None
    if kind == "sid_free":  # sf:<student id>, parked for the one turned away; woken when it's freed (migration 127)
        free = not one(con, "SELECT 1 FROM students WHERE student_id = ?", ref[1])
        return (*texts.bot_message(lang, kind, sid=ref[1]), "me") if free else None
    if kind == "id_clash":  # Render queued clash alerts until they expire so pending notices can still reach admins.
        who = [one(con, """SELECT u.tg_id, u.tg_username, u.tg_first_name, s.first_name, s.last_name, s.email
            FROM users u LEFT JOIN students s ON s.user_id = u.id WHERE u.id = ?""", int(x)) for x in ref[2:4]]
        if not all(who):
            return None
        f, held = {}, json.loads(m["payload"] or "{}")  # the holder as they were when it happened
        for k, p in zip("ab", who):
            f[k + "name"] = (k == "b" and held.get("name")) or " ".join(x for x in (p["first_name"], p["last_name"]) if x) or p["tg_first_name"]
            f[k + "mail"] = (k == "b" and held.get("email")) or p["email"] or "—"
            f[k + "tg"] = "@" + p["tg_username"] if p["tg_username"] else p["tg_first_name"]
            f[k + "id"] = p["tg_id"]
        return (*texts.bot_message(lang, kind, sid=ref[1], **f), "")
    # bf/bo:<day> to the admins; uo/ub:<since> to the owner; the installed Android app's first launch (account._play_seen), or the creator's preview
    if kind in ("backup_failed", "backup_ok", "userbot_off", "userbot_ok", "android_welcome"):
        return (*texts.bot_message(lang, kind), "")
    if kind in ("prefill_other_id", "prefill_id_held"):  # pf:<user>, ph:<user>:<holder>, to the owner (account.ms_link)
        return (*texts.bot_message(lang, kind, user=ref[1], holder=ref[-1]), "")
    if kind == "delete_soon":  # del:<when>, to me; gone if I changed my mind
        at = one(con, "SELECT delete_at FROM users WHERE id = ?", m["user_id"])["delete_at"]
        return (*texts.bot_message(lang, kind, when=texts.when(at, lang).split(",")[0]), "me") if at else None
    if kind == "chess_invite":
        name = chess.invitation_sender(con, m["user_id"], int(ref[1]))
        return (*texts.bot_message(lang, kind, name=name), "chess_invites") if name else None
    if kind in chess.GAME_NOTICES:
        game_id = int(ref[1])
        if chess.game_notice_allowed(con, m["user_id"], game_id, kind):
            return (*texts.bot_message(lang, kind), f"chess_game_{game_id}")
        return None
    if kind == "friend_request":  # fq:<asker>:<day>; gone once answered or taken back
        p = one(con, logic.PERSON + " WHERE u.id = ? AND u.banned_at IS NULL AND u.delete_at IS NULL", int(ref[1]))
        ok = p and one(con, "SELECT 1 FROM friend_requests WHERE from_id = ? AND to_id = ? AND status = 'pending'", int(ref[1]), m["user_id"])
        return (*texts.bot_message(lang, kind, name=logic.shown_name(p)), "friends") if ok else None
    if kind == "penpal_reported":  # ppr:<pair>, to moderators: a pen pal chat was reported; quiet once handled
        return (*texts.bot_message(lang, kind), "capps") if logic.penpal.reported_open(con, int(ref[1]), m["user_id"]) else None
    if kind in ("penpal_paired", "penpal_msg", "penpal_reveal"):  # pp:/pm:<pair>:<at>/prv:<pair>, to one side: while the pair is still live for them, no words
        return (*texts.bot_message(lang, kind), "pp") if logic.penpal.pushable(con, m["user_id"], kind, int(ref[1])) else None
    if kind == "chat_suggested":  # cs:<day>, to admins and moderators: once a day at most, while some still wait
        n = one(con, "SELECT COUNT(*) FROM chats WHERE status = 'pending'")[0]
        return (*texts.bot_message(lang, kind, n=n), "achats") if n else None
    if kind == "chat_approved":  # ca:<chat>, to each who suggested it, while it is still in the catalog: the Chats screen
        c = one(con, "SELECT title, kind, forum FROM chats WHERE id = ? AND status = 'live'", int(ref[1]))
        return (*texts.chat_approved(lang, "forum" if c["forum"] else c["kind"], c["title"]), "chats") if c else None
    if kind == "research_request":  # rr:<id>, to the creator while it waits
        r = one(con, "SELECT 1 FROM research_requests WHERE id = ? AND approved_at IS NULL", int(ref[1]))
        return (*texts.bot_message(lang, kind), "capps") if r else None
    if kind == "research_live":  # rl:<id>, to its author while their survey is open: that survey
        f = one(con, "SELECT 1 FROM forms WHERE slug = ? AND closed_at IS NULL", f"r{ref[1]}")
        return (*texts.bot_message(lang, kind), f"rs_r{ref[1]}") if f else None
    if kind in ("anon_feedback", "helper_offer"):  # afb:<day> | ho:<id>, to the creator: the template only, the words are read in Admin
        boss = one(con, "SELECT 1 FROM users WHERE id = ? AND is_founder = 1 AND role = 'admin'", m["user_id"])  # still the creator
        return (*texts.bot_message(lang, kind), "voices") if boss else None
    if kind == "achievement":  # ach:<code>:<level>: a new level, once (→ aw_<code>: the card, Share there)
        code, level = ref[1], int(ref[2])
        a = next((x for x in logic.ACHIEVEMENTS if x[0] == code), None)
        # gone with an Undo or a take-back before it went out: nothing to say
        if not a or not one(con, "SELECT 1 FROM achievement_levels WHERE user_id = ? AND code = ? AND level >= ?", m["user_id"], code, level):
            return None
        tier = f" · {texts.tier_name(lang, level, len(a[2]))}" if len(a[2]) > 1 else ""
        return (*texts.bot_message(lang, kind, name=texts.pick(texts.ACH_NAMES, lang)[code], tier=tier), f"aw_{logic.BADGE_OF.get(code, code)}")  # a variant opens its badge
    if kind in ("usage_week", "sid_page_clash", "club_hidden", "team_ask", "team_ask_yes", "team_ask_no"):  # retired: a row still queued from before goes nowhere
        return None
    if kind == "friend_new":  # fn:<the other one>:<day>; gone if they're no longer friends by then
        other = int(ref[1])
        p = one(con, logic.PERSON + " WHERE u.id = ?", other)
        friends = p and one(con, "SELECT 1 FROM friendships WHERE a = ? AND b = ?", min(other, m["user_id"]), max(other, m["user_id"]))
        return (*texts.bot_message(lang, kind, name=logic.shown_name(p)), f"u_{other}") if friends else None
    if kind in ("donation_confirmed", "donation_rejected"):
        d = one(con, "SELECT status, revision FROM donations WHERE id = ? AND user_id = ?", int(ref[1]), m["user_id"])
        still = d and d["status"] == kind.removeprefix("donation_") and d["revision"] == int(ref[2])
        return (*texts.bot_message(lang, kind), "donate") if still else None
    if kind == "credit_ask":  # cra, kbtu.admin credit ask: "shall we name you?", once; quiet once answered or nothing shipped is theirs
        return (*texts.bot_message(lang, kind), "people") if logic.credits.asking(con, m["user_id"]) else None  # (send_due reads where to again)

    if kind in forum.KINDS or kind.startswith("tgc_"):
        return forum.render(con, m, kind, ref, lang, plus)
    if kind in clubs.KINDS:
        return clubs.render(con, m, kind, ref, lang)
    return events.render(con, m, kind, ref, lang)
