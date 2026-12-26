"""Club membership, recruiting and Studio notification templates."""
from __future__ import annotations

import json

from .. import casting_slots, logic, mirror, texts
from ..logic import newsfeed, one
from ..logic.core import evdel

KINDS = frozenset({
    "channel_ask", "auto_event", "group_event", "event_review", "fwd_suggest", "event_approved", "event_returned",
    "join_request", "roster_claim", "join_decided", "broadcast", "important", "important_news", "important_last",
    "casting_open", "club_hidden",
    "club_application", "club_path", "club_top", "club_application_decided", "club_handover", "club_official",
    "club_unofficial", "round_open", "round_interview", "round_iv_nudge", "round_iv_remind", "round_place",
    "round_call", "round_yes", "round_no", "memo_ready", "probation_passed", "removal_ask", "santa_news",
})

_ROUND_APP = """SELECT a.*, r.org_id, r.status AS rstatus, o.name FROM round_apps a JOIN rounds r ON r.id = a.round_id
    JOIN orgs o ON o.id = r.org_id AND o.status = 'active' WHERE a.id = ?"""  # an application with its round and club


def render(con, m, kind: str, ref: list[str], lang: str):
    if kind == "channel_ask":  # ca:<org>, to the club's President (admin channel-ask): gone once the club has its channel
        o = one(con, """SELECT o.name FROM orgs o JOIN org_members m ON m.org_id = o.id AND m.user_id = ? AND m.role = 'president'
            WHERE o.id = ? AND o.status = 'active'""", m["user_id"], int(ref[1]))
        return (*texts.bot_message(lang, kind, name=o["name"]), f"ce_{ref[1]}") if o and not mirror.has_channel(con, int(ref[1])) else None
    if kind in ("auto_event", "group_event"):  # ae:/ge:<event>, to its club's President, once: a draft found in the club's channel or group; quiet once published, deleted or dismissed
        e = one(con, """SELECT e.org_id, o.name FROM events e JOIN orgs o ON o.id = e.org_id AND o.status = 'active'
            JOIN org_members m ON m.org_id = o.id AND m.user_id = ? AND m.role = 'president'
            WHERE e.id = ? AND e.status = 'draft' AND e.hidden_at IS NULL""", m["user_id"], int(ref[1]))
        return (*texts.bot_message(lang, kind, org=e["name"]), f"st_{e['org_id']}") if e else None
    if kind == "event_review":  # er:<event>:<day>, to the club's President and Vices: a member's draft waits for their yes; quiet once answered or gone
        e = one(con, """SELECT e.org_id, o.name FROM events e JOIN orgs o ON o.id = e.org_id AND o.status = 'active'
            JOIN event_reviews r ON r.event_id = e.id AND r.asked_at IS NOT NULL
            JOIN org_members m ON m.org_id = o.id AND m.user_id = ? AND m.role IN ('president', 'vice')
            WHERE e.id = ? AND e.status = 'draft' AND e.hidden_at IS NULL""", m["user_id"], int(ref[1]))
        return (*texts.bot_message(lang, kind, org=e["name"]), f"st_{e['org_id']}") if e else None
    if kind == "fwd_suggest":  # fs:<org>:<day>, to the club's President and Vices: forwarded announcements wait in Studio (logic/fwdev.py)
        o = one(con, """SELECT o.id, o.name FROM orgs o JOIN org_members m ON m.org_id = o.id AND m.user_id = ? AND m.role IN ('president', 'vice')
            JOIN students s ON s.user_id = m.user_id AND s.manual = 0
            WHERE o.id = ? AND o.status = 'active' AND EXISTS (SELECT 1 FROM fwd_events f JOIN events e ON e.id = f.event_id AND e.status = 'draft'
              AND e.hidden_at IS NULL JOIN event_reviews r ON r.event_id = e.id AND r.asked_at IS NOT NULL WHERE f.org_id = o.id)""", m["user_id"], int(ref[1]))
        return (*texts.bot_message(lang, kind, org=o["name"]), f"st_{o['id']}") if o and "events" in logic.rights_of(con, m["user_id"], o["id"]) else None
    if kind in ("event_approved", "event_returned"):  # ea:<event>, eb:<event>:<day>, to the member who made it; quiet if it changed since
        # returned: only to a member, who fixes it in Studio (a forwarded suggestion's sender outside the club can't)
        back = "" if kind == "event_approved" else """AND EXISTS (SELECT 1 FROM event_reviews r WHERE r.event_id = e.id AND r.asked_at IS NULL AND r.reason IS NOT NULL)
            AND EXISTS (SELECT 1 FROM org_members x WHERE x.org_id = e.org_id AND x.user_id = e.created_by)"""
        e = one(con, f"""SELECT e.id, e.org_id, o.name FROM events e JOIN orgs o ON o.id = e.org_id AND o.status = 'active'
            WHERE e.id = ? AND e.created_by = ? AND e.hidden_at IS NULL AND e.status = ? {back}""", int(ref[1]), m["user_id"], "draft" if back else "published")
        return (*texts.bot_message(lang, kind, org=e["name"]), f"st_{e['org_id']}" if back else f"ev_{e['id']}") if e else None
    if kind == "join_request":  # jr:<org>:<applicant>:<day>, to the club's Vice+; gone once withdrawn or answered
        o, p = one(con, "SELECT name FROM orgs WHERE id = ?", int(ref[1])), one(con, logic.PERSON + " WHERE u.id = ?", int(ref[2]))
        ok = o and p and one(con, "SELECT 1 FROM join_requests WHERE org_id = ? AND user_id = ? AND status = 'pending'", int(ref[1]), int(ref[2])) \
            and "team" in logic.rights_of(con, m["user_id"], int(ref[1]))  # left the club or lost the right since: not theirs to hear
        return (*texts.bot_message(lang, kind, org=o["name"], name=logic.short_name(p)), f"jr_{ref[1]}") if ok else None
    if kind == "roster_claim":  # rq:<row>:<student>, to the club's President (or DMP): it's them under another name?
        r = one(con, "SELECT o.name FROM roster_pending r JOIN orgs o ON o.id = r.org_id WHERE r.id = ? AND r.claimed_by = ?", int(ref[1]), int(ref[2]))
        p = one(con, logic.PERSON + " WHERE u.id = ?", int(ref[2]))
        return (*texts.bot_message(lang, kind, org=r["name"], name=logic.short_name(p)), "rq") if r and p else None
    if kind == "join_decided":  # jr:<request>:yes|no, to the applicant
        r = one(con, "SELECT j.org_id, o.name FROM join_requests j JOIN orgs o ON o.id = j.org_id WHERE j.id = ?", int(ref[1]))
        return (*texts.bot_message(lang, "join_yes" if ref[2] == "yes" else "join_no", org=r["name"]), f"cl_{r['org_id']}" if ref[2] == "yes" else "clubs") if r else None
    if kind in ("broadcast", "important"):  # post:<id>, to every club member / to its club's members; gone if taken down
        post = one(con, "SELECT p.title, p.i18n, o.name FROM posts p JOIN orgs o ON o.id = p.org_id AND o.status = 'active' WHERE p.id = ? AND p.hidden_at IS NULL", int(ref[1]))
        return (*texts.bot_message(lang, kind, org=post["name"], title=logic.title_in(post, lang)), "news") if post else None
    if kind in newsfeed.NOTICES:  # post:<id>, to its club's followers; gone once read, over, taken down or unfollowed
        p = newsfeed.notice(con, m["user_id"], int(ref[1]), kind)
        if not p:
            return None
        text, button = texts.bot_message(lang, kind, org=p["name"], title=logic.title_in(p, lang), day=texts.when(p["important_until"], lang).split(",")[0])
        return text, None, [[{"text": button, "start": f"np_{p['org_id']}_{p['id']}"},
                             {"text": texts.bot_message(lang, "important_read")[0], "callback_data": f"ir:{p['id']}"}]]
    if kind == "casting_open":  # cst:<post>, to a club's followers who aren't in it; gone once it's over, cancelled or deleted
        p = one(con, """SELECT p.casting_from, o.name FROM posts p JOIN orgs o ON o.id = p.org_id AND o.status = 'active'
            WHERE p.id = ? AND p.hidden_at IS NULL AND p.casting_cancelled_at IS NULL AND p.casting_to > ?""", int(ref[1]), logic.now())
        return (*texts.bot_message(lang, kind, org=p["name"], when=texts.when(p["casting_from"], lang)), "news") if p else None
    if kind == "club_hidden":  # chid:<org>, to its president, once; gone if the club has gathered its people meanwhile
        c = one(con, """SELECT o.id, o.name, (SELECT COUNT(*) FROM org_members m WHERE m.org_id = o.id) AS n FROM orgs o WHERE o.id = ? AND o.status = 'active'""", int(ref[1]))
        return (*texts.bot_message(lang, kind, org=c["name"], n=c["n"], need=logic.clubs.CLUB_MIN), f"cl_{c['id']}") if c and c["n"] < logic.clubs.CLUB_MIN else None
    if kind == "club_application":  # capp:<id>, to moderators and the admin while it waits
        a = one(con, "SELECT name, status FROM club_applications WHERE id = ?", int(ref[1]))
        return (*texts.bot_message(lang, kind, name=a["name"]), "capps") if a and a["status"] == "pending" else None
    if kind == "club_path":  # opath:<id>, to the admins while it waits
        r = one(con, "SELECT o.name FROM official_requests r JOIN orgs o ON o.id = r.org_id WHERE r.id = ? AND r.status = 'pending' AND o.official = 0", int(ref[1]))
        return (*texts.bot_message(lang, kind, name=r["name"]), "capps") if r else None
    if kind == "club_top":  # top:<org>, to the founder: a student initiative reached the Ascent's top (its lanyard is made by hand)
        o = one(con, "SELECT name FROM orgs WHERE id = ? AND top_at IS NOT NULL AND official = 0", int(ref[1]))
        return (*texts.bot_message(lang, kind, name=o["name"]), f"cl_{ref[1]}") if o else None
    if kind == "club_application_decided":  # cad:<id>:yes|no, to the applicant; a no's reason is read in the app (our words only here)
        a = one(con, "SELECT name, org_id, status FROM club_applications WHERE id = ?", int(ref[1]))
        if not a or a["status"] != ("approved" if ref[2] == "yes" else "rejected"):  # an Undo since: nothing to say
            return None
        return (*texts.bot_message(lang, "club_yes" if ref[2] == "yes" else "club_no", name=a["name"]), f"cl_{a['org_id']}" if ref[2] == "yes" and a["org_id"] else "newclub")
    # ho:<org>, to the new President: the old one deleted the account (logic.account._hand_over)
    if kind == "club_handover":
        o = one(con, "SELECT name FROM orgs WHERE id = ?", int(ref[1]))
        return (*texts.bot_message(lang, kind, name=o["name"]), f"cl_{ref[1]}") if o else None
    if kind in ("club_official", "club_unofficial"):  # off:<org>, to the club's President: DMP gave the ✓ or took it (said only while still so)
        o = one(con, "SELECT name, official FROM orgs WHERE id = ?", int(ref[1]))
        return (*texts.bot_message(lang, kind, name=o["name"]), f"cl_{ref[1]}") if o and bool(o["official"]) == (kind == "club_official") else None
    if kind == "round_open":  # ro:<round>, to a club's followers who aren't in it; gone once it stops taking applications
        r = one(con, "SELECT r.*, o.name FROM rounds r JOIN orgs o ON o.id = r.org_id AND o.status = 'active' WHERE r.id = ? AND r.status = 'open' AND r.closes_at > ?", int(ref[1]), logic.now())
        ok = r and not one(con, "SELECT 1 FROM org_members WHERE org_id = ? AND user_id = ?", r["org_id"], m["user_id"])
        return (*texts.bot_message(lang, kind, org=r["name"], until=texts.when(r["closes_at"], lang)), f"rc_{r['org_id']}") if ok else None
    if kind in ("round_interview", "round_iv_nudge", "round_iv_remind"):  # iv: / ivn: / ivr:<application>[:<slot>:<when>]
        a = one(con, _ROUND_APP, int(ref[1]))
        # gone, withdrawn, over or their result went out; a nudge once they picked a time
        if not a or a["stage"] == "withdrawn" or a["rstatus"] == "done" or a["sent_at"] or kind == "round_iv_nudge" and a["slot_id"]:
            return None
        # "pick a time" only to the still shortlisted, the nudge only while a time is left ahead (a booked one's reminder stands)
        if kind != "round_iv_remind" and a["stage"] != "next" or kind == "round_iv_nudge" and not one(
                con, "SELECT 1 FROM round_slots WHERE round_id = ? AND starts_at > ?", a["round_id"], logic.now()):
            return None
        if kind == "round_iv_remind":
            s = one(con, "SELECT * FROM round_slots WHERE id = ?", a["slot_id"]) if a["slot_id"] == int(ref[2]) else None
            if not s or s["starts_at"] <= logic.now():
                return None
            return (*texts.bot_message(lang, kind, org=a["name"], when=texts.when(s["starts_at"], lang), place=texts.place_or_tba(s["place"], lang)),
                    f"iv_{a['org_id']}")
        return (*texts.bot_message(lang, kind, org=a["name"]), f"iv_{a['org_id']}")
    if kind == "round_place":  # ivp:<application>:<slot>:<n>, casting_slots.set_place: that slot as it is now; quiet once decided, over, booked elsewhere, full or edited back
        a = one(con, _ROUND_APP, int(ref[1]))
        s = a and a["stage"] == "next" and a["rstatus"] != "done" and not a["sent_at"] and casting_slots.place_slot(con, a, int(ref[2]))
        if not s or s["place"] == json.loads(m["payload"] or "{}").get("was"):
            return None
        return (*texts.bot_message(lang, kind, org=a["name"], when=texts.when_span(s["starts_at"], s["ends"], lang),
                                   place=texts.place_or_tba(s["place"], lang)), f"iv_{a['org_id']}")
    if kind == "round_call":  # ivc:<application>:<slot>:<start>, casting_slots.call_slot: "come over" while the window is on; quiet once decided, came or over
        a = one(con, _ROUND_APP, int(ref[1]))
        s = a and a["rstatus"] != "done" and one(con, f"""SELECT s.*, {casting_slots._ENDS} AS ends, (SELECT minutes FROM round_wide w WHERE w.slot_id = s.id) AS wide
            FROM round_slots s WHERE s.id = ? AND s.round_id = ? AND s.starts_at = ?""", int(ref[2]), a["round_id"], int(ref[3]))
        if not casting_slots.call_holds(a, s):
            return None
        return (*texts.bot_message(lang, kind, org=a["name"], when=texts.when_span(s["starts_at"], s["ends"], lang),
                                   place=texts.place_or_tba(s["place"], lang)), f"iv_{a['org_id']}")
    if kind in ("round_yes", "round_no"):  # ry: / rn:<application>, the results, to each applicant
        a = one(con, """SELECT a.*, r.org_id, r.decline_text, r.group_link, o.name, t.name AS dept FROM round_apps a JOIN rounds r ON r.id = a.round_id
            JOIN orgs o ON o.id = r.org_id AND o.status = 'active' LEFT JOIN org_tags t ON t.id = a.taken_tag WHERE a.id = ?""", int(ref[1]))
        if not a:
            return None
        if kind == "round_yes":
            # the club's group: its invite waits in the app (the club's sheet), the bot only says so (AGENTS.md: templates only)
            key = kind + ("_dept" if a["dept"] else "") + ("_group" if a["group_link"] else "")
            return (*texts.bot_message(lang, key, org=a["name"], dept=a["dept"] or ""), f"cl_{a['org_id']}")
        if a["decline_text"]:  # the club's own words are in the app, never in the bot's message (AGENTS.md: templates only)
            return (*texts.bot_message(lang, "round_no_why", org=a["name"]), f"iv_{a['org_id']}")
        return (*texts.bot_message(lang, kind, org=a["name"]), "clubs")
    if kind == "memo_ready":  # memo:<org>:<monday>, to whoever has "memo"; gone if nothing asks DMP any more, it's sent, or that
        # Wednesday's 18:00 passed ("today until 18:00" held behind a broadcast or the night)
        if logic.now() >= int(ref[2]) - 5 * 86400 + 18 * 3600:
            return None
        o = one(con, "SELECT name FROM orgs WHERE id = ?", int(ref[1]))
        n = one(con, f"""SELECT COUNT(*) FROM events WHERE org_id = ? AND status IN ('draft', 'published') AND memo IS NOT NULL
            AND memo_only = 0 AND NOT {evdel('events')} AND memo_sent_at IS NULL AND starts_at >= ? AND starts_at < ?""",
                int(ref[1]), int(ref[2]), int(ref[2]) + 7 * 86400)[0]
        return (*texts.bot_message(lang, kind, org=o["name"], n=n), f"memo_{ref[1]}") if o and n else None
    if kind == "probation_passed":  # pp:<org>:<day>, to the person, while they're still in the club
        o = one(con, "SELECT o.name FROM orgs o JOIN org_members mm ON mm.org_id = o.id AND mm.user_id = ? WHERE o.id = ?", m["user_id"], int(ref[1]))
        return (*texts.bot_message(lang, kind, org=o["name"]), f"cl_{ref[1]}") if o else None
    if kind == "removal_ask":  # rm:<request>, to each Roster holder who outranks the person; gone once decided
        q = one(con, "SELECT q.*, o.name AS org FROM removal_requests q JOIN orgs o ON o.id = q.org_id WHERE q.id = ? AND q.status = 'pending'", int(ref[1]))
        if not q or m["user_id"] not in logic.teams.removal_leaders(con, q["org_id"], q["user_id"], q["by_id"]):
            return None
        p = one(con, logic.PERSON + " WHERE u.id = ?", q["user_id"])
        if not p:
            return None
        b = one(con, logic.PERSON + " WHERE u.id = ?", q["by_id"])
        return (*texts.bot_message(lang, kind, by=logic.short_name(b) if b else "?", name=logic.short_name(p), org=q["org"],
                                   ban=texts.pick(texts.BAN, lang) if q["ban"] else ""), f"tm_{q['org_id']}")
    if kind == "santa_news":  # sn:<org>, to its President or Vice (queued before the announcement was retired), opens the Santa welcome over Studio: quiet once they aren't
        o = one(con, """SELECT o.name FROM orgs o JOIN org_members mm ON mm.org_id = o.id AND mm.user_id = ? AND mm.role IN ('president', 'vice')
            WHERE o.id = ? AND o.status = 'active'""", m["user_id"], int(ref[1]))
        return (*texts.bot_message(lang, kind, org=o["name"]), f"sn_{ref[1]}") if o else None
