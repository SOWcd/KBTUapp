"""Event, registration and Secret Santa notification templates."""
from __future__ import annotations

import json

from .. import logic, texts
from ..logic import one, rows

SANTA_KINDS = frozenset({"santa_open", "santa_soon", "santa_nudge", "santa_drawn", "santa_changed", "santa_wish", "santa_two", "santa_alone", "santa_eve",
                         "santa_few", "santa_wait", "santa_late", "santa_msg", "santa_reply"})
# <prefix>:<event>[:...], each with a button to that event: quiet for whoever can't open it now (the last block has its own check)
OPENS_EVENT = frozenset({"team_ask", "team_ask_yes", "team_ask_no", "rate", "photo_report", "photo_call", "comment_question", "comment_answer",
                         "volunteer_yes", "volunteer_no", "team_left", "team_consent", "team_placed", "team_removed", "team_missed",
                         "leaders_invite", "meeting_invite", "friend_invite", "u18_leave", "org_ask"})
LOST = ("event_cancelled", "seat_removed", "receipt_rejected")  # a seat or money of theirs: they hear it whatever they can open now


def render(con, m, kind: str, ref: list[str], lang: str):
    def ev(e):
        return {
            "title": logic.title_in(e, lang),
            "when": texts.when(e["starts_at"], lang),
            "place": texts.place_or_tba(e["place"], lang, "online" in e.keys() and e["online"] is not None),
        }

    def reminders():
        return one(con, "SELECT n_remind FROM users WHERE id = ?", m["user_id"])[0]

    def listed(evs):  # a line per event, the first one opened
        text, button = texts.bot_message(lang, kind, list="\n".join(f"• {logic.title_in(e, lang)}, {texts.when(e['starts_at'], lang)}" for e in evs))
        return text, button, f"ev_{evs[0]['id']}"

    if kind in OPENS_EVENT and (e := one(con, "SELECT * FROM events WHERE id = ?", int(ref[1]))) and not logic.seats.sees(con, m["user_id"], e):
        return None  # its club hidden, made team-only or a school's own since: it would open nothing for them
    if kind == "end_ask":  # ee:<event>: has it ended? (logic/evend.py) while my ask is open; Yes / Still on, a tap each
        e = logic.evend.open_ask(con, m["user_id"], int(ref[1]))
        if not e:
            return None
        yes, no = texts.bot_message(lang, "end_ask_buttons")
        k = f"ee:{e['id']}"
        return texts.bot_message(lang, kind, title=logic.title_in(e, lang))[0], None, [[{"text": yes, "callback_data": f"{k}:y"}, {"text": no, "callback_data": f"{k}:n"}]]
    if kind == "org_ask":  # oa:<event>:<organizer>, payload nick: write to the event's organizer (no username of mine to give
        # him). The ask's own rules (organizing._reach) again: quiet once my seat or the event is gone (cancelled, a
        # week after the end), he lost the club's right or is banned, either of us blocked the other, or his username
        # isn't the one he asked with (a handle he gave up may be someone else's now)
        e = one(con, """SELECT e.*, o.name AS org_name FROM events e JOIN orgs o ON o.id = e.org_id JOIN registrations r ON r.event_id = e.id
            AND r.user_id = ? AND (r.status = 'going' OR r.status = 'hold' AND r.hold_until >= ?)
            WHERE e.id = ? AND e.status = 'published' AND e.hidden_at IS NULL""", m["user_id"], logic.now(), int(ref[1]))
        o, me, nick = int(ref[2]), m["user_id"], json.loads(m["payload"] or "{}").get("nick")
        if not e or logic.seats.end_of(e) + logic.organizing.REVEAL_AFTER < logic.now() or "events" not in logic.rights_of(con, o, e["org_id"]) \
                or not one(con, "SELECT 1 FROM users WHERE id = ? AND banned_at IS NULL AND tg_username = ?", o, nick) \
                or one(con, "SELECT 1 FROM blocks WHERE (user_id = ? AND blocked_id = ?) OR (user_id = ? AND blocked_id = ?)", o, me, me, o):
            return None
        text, button = texts.bot_message(lang, kind, title=logic.title_in(e, lang), org=e["org_name"])
        return text, None, [[{"text": button, "url": f"https://t.me/{nick}"}]]
    if kind == "team_ask":  # ta:<event>:<member>:<day>, to the club's President and Vices; gone once answered, withdrawn or too late
        e = one(con, "SELECT * FROM events WHERE id = ? AND status = 'published' AND hidden_at IS NULL", int(ref[1]))
        p = one(con, logic.PERSON + " WHERE u.id = ?", int(ref[2]))
        ok = e and p and logic.signup_open(e) and one(con, "SELECT 1 FROM team_asks WHERE event_id = ? AND user_id = ? AND status = 'pending'", e["id"], p["id"]) \
            and one(con, "SELECT 1 FROM org_members WHERE org_id = ? AND user_id = ?", e["org_id"], p["id"]) \
            and logic.teamseats.may_decide(con, logic.seats.as_viewer(con, m["user_id"]), e["id"])  # still the club's, asker and reader
        return (*texts.bot_message(lang, kind, name=logic.short_name(p), title=logic.title_in(e, lang)), f"mg_{e['id']}") if ok else None
    if kind in ("team_ask_yes", "team_ask_no"):  # tad:<event>:<day>, to the member; quiet if it changed since or sign-up is over
        e = one(con, "SELECT * FROM events WHERE id = ? AND status = 'published' AND hidden_at IS NULL", int(ref[1]))
        ok = e and logic.signup_open(e) and one(con, "SELECT 1 FROM team_asks WHERE event_id = ? AND user_id = ? AND status = ?",
                                                e["id"], m["user_id"], kind.rsplit("_", 1)[1])
        return (*texts.bot_message(lang, kind, **ev(e)), f"ev_{e['id']}") if ok else None
    if kind == "rate":  # rate:<event>, an hour after the end, to those checked in; not if rated already or reminders are off
        e = one(con, "SELECT title, i18n FROM events WHERE id = ? AND status = 'published' AND hidden_at IS NULL", int(ref[1]))
        ok = e and reminders() and not one(con, "SELECT 1 FROM event_ratings WHERE event_id = ? AND user_id = ?", int(ref[1]), m["user_id"])
        return (*texts.bot_message(lang, kind, title=logic.title_in(e, lang)), f"ev_{ref[1]}") if ok else None
    if kind == "event_update":  # upd:<id>; gone if the organizer deleted it, the event is no longer on or I'm not in it
        u = one(con, """SELECT e.*, o.name AS org_name FROM event_updates x JOIN events e ON e.id = x.event_id JOIN orgs o ON o.id = e.org_id
            WHERE x.id = ? AND x.body != ? AND e.status = 'published' AND e.hidden_at IS NULL
            AND EXISTS (SELECT 1 FROM registrations r WHERE r.event_id = e.id AND r.user_id = ? AND r.status IN ('going', 'hold', 'waitlist'))""",
            int(ref[1]), logic.core.REMOVED_UPDATE, m["user_id"])
        return (*texts.bot_message(lang, kind, title=logic.title_in(u, lang), org=u["org_name"]), f"ev_{u['id']}") if u and logic.seats.sees(con, m["user_id"], u) else None
    if kind == "event_reported":  # er:<event>:<its oldest open report>, to moderators: 3 people reported it; quiet once decided or taken down
        r = one(con, "SELECT 1 FROM reports r JOIN events e ON e.id = r.target_id AND e.hidden_at IS NULL WHERE r.id = ? AND r.status = 'open'", int(ref[2]))
        return (*texts.bot_message(lang, kind), "capps") if r else None
    if kind == "photo_report":  # ph:<event>, to those who came, once: the guests' album filled up
        e = one(con, "SELECT id, title, i18n FROM events WHERE id = ? AND status = 'published' AND hidden_at IS NULL", int(ref[1]))
        n = one(con, "SELECT COUNT(*) FROM event_photos WHERE event_id = ?", int(ref[1]))[0]
        return (*texts.bot_message(lang, kind, title=logic.title_in(e, lang), n=n), f"ph_{e['id']}") if e and n else None
    if kind == "photo_call":  # ph2:<event>, admin photo-call: those who came, once; quiet once guests can't add (closed, a week on)
        e = one(con, "SELECT * FROM events WHERE id = ? AND status = 'published' AND hidden_at IS NULL", int(ref[1]))
        return (*texts.bot_message(lang, kind, title=logic.title_in(e, lang)), f"ph_{e['id']}") if e and logic.now() <= logic.end_of(e) + logic.ALBUM_FOR else None
    if kind == "u18_leave":  # u18:<event>:<round>; a corrected age or undone check-in makes it stale
        e = one(con, """SELECT e.* FROM events e JOIN registrations r ON r.event_id = e.id
            JOIN reg_age a ON a.registration_id = r.id WHERE e.id = ? AND e.age_check = 1 AND e.status = 'published'
            AND e.hidden_at IS NULL AND r.user_id = ? AND r.status = 'going' AND r.checked_in_at IS NOT NULL AND a.adult = 0""",
                int(ref[1]), m["user_id"])
        return (*texts.bot_message(lang, kind), f"ev_{e['id']}") if e and not logic.door_shut(e, logic.now()) else None
    if kind in ("comment_question", "comment_answer"):  # cq:<event>:<hour> to the club's Head+ · ca:<event>:<answer> to askers
        e = one(con, "SELECT e.id, e.title, e.i18n, o.name FROM events e JOIN orgs o ON o.id = e.org_id WHERE e.id = ? AND e.status = 'published' AND e.hidden_at IS NULL",
                int(ref[1]))
        if not e or not reminders():
            return None
        if kind == "comment_question" and not logic._asking(con, e["id"], m["user_id"]):  # answered or read before the card went out
            return None
        if kind == "comment_answer" and not one(con, "SELECT 1 FROM comments WHERE id = ? AND deleted_at IS NULL", int(ref[2])):
            return None
        return (*texts.bot_message(lang, kind, title=logic.title_in(e, lang), org=e["name"]), f"cm_{e['id']}")
    if kind == "comment_reply":  # cr:<post|event>:<id>:<hour>, to whoever was answered; follows the reminders switch
        if not logic.moderation._sees(con, logic.seats.as_viewer(con, m["user_id"]), ref[1], int(ref[2])):
            return None  # the thread's own rule: a team-only event, a post for clubs' people
        x = one(con, "SELECT title, i18n FROM events WHERE id = ? AND status = 'published' AND hidden_at IS NULL" if ref[1] == "event"
                else "SELECT title, i18n FROM posts WHERE id = ?", int(ref[2]))
        # an answer of that hour still up, not by someone they blocked: the AI or its author may have taken it since
        x = one(con, f"""SELECT 1 FROM comments c JOIN comments p ON p.id = c.reply_to WHERE c.{'event_id' if ref[1] == 'event' else 'post_id'} = ? AND p.user_id = ?
            AND c.user_id != p.user_id AND c.deleted_at IS NULL AND c.created_at / 3600 = ? AND {logic.core.NOT_BLOCKED.format(u='c.user_id')}""",
                int(ref[2]), m["user_id"], int(ref[3]), m["user_id"]) and x
        return (*texts.bot_message(lang, kind, title=logic.title_in(x, lang)), f"{'cm' if ref[1] == 'event' else 'cp'}_{ref[2]}") if x and reminders() else None
    if kind in ("volunteer_yes", "volunteer_no"):  # vo:<event>:<when>; quiet if the decision changed since or the event is over
        e = one(con, "SELECT e.*, o.name AS org_name FROM events e JOIN orgs o ON o.id = e.org_id WHERE e.id = ? AND e.status = 'published' AND e.hidden_at IS NULL AND e.starts_at > ?",
                int(ref[1]), logic.now())
        x = e and one(con, "SELECT status FROM volunteers WHERE event_id = ? AND user_id = ?", e["id"], m["user_id"])
        if not x or x["status"] != kind.split("_")[1]:
            return None
        return (*texts.bot_message(lang, kind, org=e["org_name"], **ev(e)), f"ev_{e['id']}")
    if kind == "team_left":  # tl:<event>:<team>:<when>, evteams.left: to its captain while the team stands and the event hasn't started
        e = one(con, "SELECT * FROM events WHERE id = ? AND status = 'published' AND hidden_at IS NULL AND starts_at > ?", int(ref[1]), logic.now())
        mine = e and one(con, "SELECT 1 FROM event_team_members WHERE team_id = ? AND user_id = ?", int(ref[2]), m["user_id"])
        return (*texts.bot_message(lang, kind, **ev(e)), f"ev_{e['id']}") if mine else None
    if kind == "team_consent":  # tc:<event>[:<when>], evteams.remind; quiet once agreed, out of the event, or it started
        e = one(con, "SELECT * FROM events WHERE id = ? AND status = 'published' AND hidden_at IS NULL AND starts_at > ? AND team_max IS NOT NULL", int(ref[1]), logic.now())
        if not e or one(con, "SELECT 1 FROM team_consents WHERE user_id = ?", m["user_id"]) or not one(  # agreed, or withdrew it: never asked
                con, "SELECT 1 FROM registrations WHERE event_id = ? AND user_id = ? AND status IN ('going', 'hold', 'waitlist')", e["id"], m["user_id"]):
            return None
        return (*texts.bot_message(lang, kind, **ev(e)), f"tc_{e['id']}")
    if kind in ("team_placed", "team_removed", "team_missed"):  # tp:<event>:<team> / tr: / tm:<event>:<when>, evteams.py; quiet once it started or changed since
        e = one(con, "SELECT * FROM events WHERE id = ? AND status = 'published' AND hidden_at IS NULL AND starts_at > ?", int(ref[1]), logic.now())
        x = e and one(con, "SELECT team_id FROM event_team_members WHERE event_id = ? AND user_id = ?", e["id"], m["user_id"])
        if kind == "team_missed" and not (e and e["team_max"] is not None and one(con, "SELECT 1 FROM registrations WHERE event_id = ? AND user_id = ? AND status = 'going'", e["id"], m["user_id"])):
            return None  # "your ticket is yours" only while it is
        if not e or kind == "team_placed" and not (x and x[0] == int(ref[2])) or kind != "team_placed" and x:
            return None
        return (*texts.bot_message(lang, kind, **ev(e)), f"ev_{e['id']}")
    if kind in ("leaders_invite", "meeting_invite"):  # li: / mi:<event>, to everyone invited; quiet once they've answered or it's over
        e = one(con, "SELECT e.*, o.name AS org_name FROM events e JOIN orgs o ON o.id = e.org_id WHERE e.id = ? AND e.status = 'published' AND e.hidden_at IS NULL AND e.starts_at > ?",
                int(ref[1]), logic.now())
        ok = e and not one(con, "SELECT 1 FROM registrations WHERE event_id = ? AND user_id = ?", e["id"], m["user_id"])
        return (*texts.bot_message(lang, kind, org=e["org_name"], **ev(e)), f"ev_{e['id']}") if ok else None
    if kind == "friend_invite":  # fi:<event>:<inviter>; gone if the event is off or has started, they're in already, or no longer friends (an unfriend, a block)
        e = one(con, "SELECT * FROM events WHERE id = ? AND status = 'published' AND hidden_at IS NULL AND starts_at > ?", int(ref[1]), logic.now())
        p = one(con, logic.PERSON + " WHERE u.id = ?", int(ref[2]))
        if not e or not p or not one(con, "SELECT 1 FROM friendships WHERE a = ? AND b = ?", min(p["id"], m["user_id"]), max(p["id"], m["user_id"])) or one(con, "SELECT 1 FROM registrations WHERE event_id = ? AND user_id = ? AND status IN ('going', 'hold', 'waitlist')",
                                 e["id"], m["user_id"]):
            return None
        return (*texts.bot_message(lang, kind, name=logic.shown_name(p), **ev(e)), f"ev_{e['id']}")
    if kind == "saved_tomorrow":  # sv:<day>: my saved events tomorrow I'm not going to (gone if I signed up meanwhile)
        day = int(ref[1])
        if day != logic.core.day_of(logic.now()):
            return None  # held through the night: "tomorrow" is today by now
        evs = rows(con, """SELECT e.* FROM saved_events s JOIN events e ON e.id = s.event_id WHERE s.user_id = ?
            AND e.status = 'published' AND e.hidden_at IS NULL AND e.starts_at >= ? AND e.starts_at < ? AND NOT EXISTS (SELECT 1 FROM registrations r
            WHERE r.event_id = e.id AND r.user_id = s.user_id AND r.status IN ('going', 'hold', 'waitlist')) ORDER BY e.starts_at""",
                   m["user_id"], (day + 1) * 86400 - 5 * 3600, (day + 2) * 86400 - 5 * 3600)
        evs = logic.seats.visible_events(con, logic.seats.as_viewer(con, m["user_id"]), evs)
        return listed(evs) if evs else None
    if kind == "place_tba":  # tba:<day>, to an event's maker: all their coming events still without a place
        evs = rows(con, """SELECT * FROM events WHERE created_by = ? AND status = 'published' AND hidden_at IS NULL
            AND place = '' AND online IS NULL AND starts_at > ? AND id NOT IN (SELECT event_id FROM santa_events) ORDER BY starts_at""",
                   m["user_id"], logic.now())
        evs = logic.seats.visible_events(con, logic.seats.as_viewer(con, m["user_id"]), evs)
        return listed(evs) if evs else None
    if kind == "santa_reported":  # srp:<report>, to moderators: a Santa chat was reported; quiet once handled
        r = one(con, "SELECT 1 " + logic.santa._OPEN_FOR + " AND id = ?", m["user_id"], m["user_id"], int(ref[1]))
        return (*texts.bot_message(lang, kind), "capps") if r else None
    if kind in SANTA_KINDS:
        return _santa(con, m, lang)
    if kind == "crew_added":  # cw:<event>, to the helper (logic/crew.py): quiet once the right is gone or the event over
        e = one(con, """SELECT e.*, o.name AS org FROM event_crew c JOIN events e ON e.id = c.event_id JOIN orgs o ON o.id = c.org_id
            WHERE c.event_id = ? AND c.user_id = ? AND e.status = 'published' AND e.hidden_at IS NULL AND e.visibility = 'public'
            AND COALESCE(e.ends_at, e.starts_at + ?) > ? AND o.status = 'active' AND (c.org_id = e.org_id OR EXISTS (SELECT 1 FROM event_cohosts x
            WHERE x.event_id = e.id AND x.org_id = c.org_id AND x.status = 'accepted'))""", int(ref[1]), m["user_id"], logic.NO_END, logic.now())
        return (*texts.bot_message(lang, kind, org=e["org"], **ev(e)), f"ev_{e['id']}") if e else None
    if kind in ("cohost_removed", "cohost_left") and (was := json.loads(m["payload"] or "{}")).get("event"):  # the co-hosting is over: told as it was (seats.as_was)
        if not one(con, "SELECT 1 FROM orgs WHERE id = ? AND status = 'active'", was["to"]) or m["user_id"] not in logic.cohosts._leaders(con, was["to"]):
            return None  # no longer that club's President or Vice: its title isn't theirs to read
        if one(con, "SELECT 1 FROM event_cohosts WHERE event_id = ? AND org_id = ? AND status = 'accepted'", int(ref[1]), int(ref[2])):
            return None  # back in since
        e = one(con, "SELECT * FROM events WHERE id = ?", int(ref[1]))
        return (*texts.bot_message(lang, kind, host=was["event"]["org_name"], org=was["org"], **ev(was["event"])),
                f"ev_{e['id']}" if e and logic.seats.sees(con, m["user_id"], e) else "afisha")
    if kind.startswith("cohost_"):  # ch: / chd: / che:<event>:<club> (logic/cohosts.py): quiet once what it says is no longer so
        e = one(con, """SELECT e.*, h.name AS host, c.name AS org, x.status AS co FROM events e JOIN orgs h ON h.id = e.org_id JOIN orgs c ON c.id = ?
            LEFT JOIN event_cohosts x ON x.event_id = e.id AND x.org_id = c.id WHERE e.id = ? AND e.status != 'cancelled' AND e.hidden_at IS NULL
            AND h.status = 'active' AND c.status = 'active' AND COALESCE(e.ends_at, e.starts_at + ?) > ?""", int(ref[2]), int(ref[1]), logic.NO_END, logic.now())
        want = {"cohost_invite": "pending", "cohost_yes": "accepted", "cohost_no": "declined", "cohost_changed": "accepted"}.get(kind)
        if not e or (e["co"] != want if want else e["co"] == "accepted"):
            return None
        if kind in ("cohost_yes", "cohost_no"):  # to whoever invited, while they still run the host's events (the admin: from Admin)
            v = logic.seats.as_viewer(con, m["user_id"])
            if v.role != "admin" and not logic.can(con, v, e["org_id"], "events"):
                return None
        elif m["user_id"] not in logic.cohosts._leaders(con, e["org_id"] if kind == "cohost_left" or ref[4:] == ["co"] else int(ref[2])):
            return None  # no longer that club's President or Vice
        # the invite opens our Studio (its To do answers it); the rest open the event
        who = e["org"] if kind == "cohost_changed" and ref[4:] == ["co"] else e["host"]  # chc:...:co: the co-host moved it, the host's leaders hear
        return (*texts.bot_message(lang, kind, host=who, org=e["org"], **ev(e)), f"st_{ref[2]}" if kind == "cohost_invite" else f"ev_{e['id']}")
    e = one(con, "SELECT e.*, o.name AS org_name, o.status AS org_status FROM events e JOIN orgs o ON o.id = e.org_id WHERE e.id = ?", int(ref[1]))
    # a moderator's take-down (hidden_at) or the admin's hidden club: nobody can open it, so nobody hears of it (LOST still goes)
    if kind not in LOST and (not e or e["status"] != "published" or e["hidden_at"] or e["org_status"] == "hidden"):
        return None
    seen = bool(e) and kind != "event_cancelled" and logic.seats.sees(con, m["user_id"], e)
    if kind in LOST:  # the event as it was when they lost it (seats.as_was), edited, hidden or deleted since
        e = json.loads(m["payload"] or "{}").get("event") or e
    if not e or not seen and kind not in LOST:
        return None
    if kind in ("remind_2h", "meet_call") and e["starts_at"] <= logic.now():
        return None  # "in 2 hours" / "in an hour" after the start (a postman that was down): too late to say
    if kind == "remind_2h" and not one(con, "SELECT 1 FROM registrations WHERE event_id = ? AND user_id = ? AND status = 'going'", e["id"], m["user_id"]):
        return None
    if kind == "event_changed" and not one(con, """SELECT 1 FROM registrations WHERE event_id = ? AND user_id = ?
            AND status IN ('going', 'hold', 'waitlist')""", e["id"], m["user_id"]):
        return None  # it waits 10 minutes: they left meanwhile
    # "pay within 30 minutes" only while that hold lasts: a late send (a queue behind a broadcast) would ask money for a gone seat
    # and only that hold's: promote() stamps the hold's created_at with the ref's moment, so an older unsent one stays quiet
    if kind == "seat_hold" and not one(con, """SELECT 1 FROM registrations WHERE event_id = ? AND user_id = ? AND status = 'hold' AND hold_until >= ?
            AND (? IS NULL OR created_at = ?)""", e["id"], m["user_id"], logic.now(), *[int(ref[2]) if len(ref) > 2 else None] * 2):
        return None
    if kind in ("remind_2h", "seat_free", "going_ok", "door_open") and e["visibility"] != "public":  # a club's own event has no ticket
        kind += "_team"
    if kind.startswith("door_open") and (not one(con, "SELECT n_door FROM users WHERE id = ?", m["user_id"])[0] or not one(
            con, "SELECT 1 FROM registrations WHERE event_id = ? AND user_id = ? AND status = 'going' AND checked_in_at IS NULL", e["id"], m["user_id"])):
        return None
    co = one(con, "SELECT o.name FROM event_cohosts x JOIN orgs o ON o.id = x.org_id WHERE x.event_id = ? AND x.status = 'accepted' AND o.status = 'active'",
             e["id"]) if kind == "new_event" else None  # a co-hosted event names both clubs
    # queued for a co-host's follower (payload co): quiet once that club no longer co-hosts it
    via = json.loads(m["payload"] or "{}").get("co") if kind == "new_event" else None
    if via and not one(con, """SELECT 1 FROM event_cohosts x JOIN orgs o ON o.id = x.org_id
            WHERE x.event_id = ? AND x.org_id = ? AND x.status = 'accepted' AND o.status = 'active'""", e["id"], via):
        return None
    if kind == "new_event" and not one(con, """SELECT 1 FROM subscriptions WHERE user_id = ? AND (org_id = ? OR org_id IN (SELECT x.org_id
            FROM event_cohosts x JOIN orgs o ON o.id = x.org_id AND o.status = 'active' WHERE x.event_id = ? AND x.status = 'accepted'))""",
            m["user_id"], e["org_id"], e["id"]):
        return None  # it may wait for the morning: unfollowed meanwhile
    # Use the generic template if the payload has no recognized rejection reason.
    why = texts.pick(texts.REJECT_WHY, lang).get(json.loads(m["payload"] or "{}").get("why")) if kind == "receipt_rejected" else None
    if why:
        kind = "receipt_rejected_why"
    text, button = texts.bot_message(lang, kind, org=e["org_name"] + (f" × {co[0]}" if co else ""), why=why or "", **ev(e))
    if not seen:  # a cancel's button says the other events; an event they can't open would open nothing
        return text, button, "afisha"
    return text, button, f"{'tk' if kind in ('remind_2h', 'seat_free', 'going_ok', 'door_open') else 'ev'}_{int(ref[1])}"


def _santa(con, m, lang: str) -> tuple[str, str | None, str] | None:
    """Secret Santa's templates (logic/santa.py): each read when it goes, quiet once it no longer holds (joined since,
    left the club or the game, drawn, the deadline or the ring moved). Never a name, a wishlist or a pair. Refs:
    so:/sr:<org>:<event> (the invite, the organizer's reminder), else <prefix>:<event>[:...]."""
    kind, ref, uid, t = m["kind"], m["ref"].split(":"), m["user_id"], logic.now()
    eid = int(ref[2]) if ref[0] in ("so", "sr") else int(ref[1])
    e = one(con, """SELECT e.*, o.name AS org, s.drawn_at, g.budget FROM events e JOIN orgs o ON o.id = e.org_id AND o.status = 'active'
        JOIN santa_events s ON s.event_id = e.id LEFT JOIN santa_games g ON g.event_id = e.id
        WHERE e.id = ? AND e.status = 'published' AND e.hidden_at IS NULL""", eid)
    chat = kind in ("santa_msg", "santa_reply")  # the chat outlives the gifts day
    if not e or not chat and (e["starts_at"] <= t) != (kind == "santa_late"):  # only "the gifts day came undrawn" speaks of a day begun
        return None
    playing = one(con, logic.santa._GOING + " AND p.user_id = ?", e["id"], uid)
    title, go = logic.title_in(e, lang), f"ev_{e['id']}"
    if kind in ("santa_open", "santa_soon", "santa_nudge"):  # to the club's people the game is for, not in yet, while wishlists are taken
        if e["drawn_at"] or playing or (e["reg_until"] or t + 1) <= t or not logic.santa._for(con, e, uid):
            return None
        soon = kind == "santa_soon"
        return (*texts.bot_message(lang, kind, org=e["org"], until=texts.when(e["reg_until"], lang) if e["reg_until"] else "",
                                   terms=texts.santa_terms(lang, e["budget"], None if soon else e["reg_until"])), go)
    if kind in ("santa_few", "santa_wait", "santa_late"):  # to its President and Vices: the game waits for them
        if e["drawn_at"] or uid not in logic.santa._heads(con, e) or kind == "santa_few" and e["reg_until"] != int(ref[2]):
            return None
        return (*texts.bot_message(lang, kind, title=title, n=len(rows(con, logic.santa._IN, e["id"]))), f"mg_{e['id']}")
    if not e["drawn_at"] or not playing:  # the rest go to those playing a drawn game
        return None
    ring = one(con, "SELECT COUNT(*) FROM santa_people WHERE event_id = ?", e["id"])[0]
    if kind == "santa_two" and ring != 2 or kind == "santa_alone" and ring != 1:
        return None  # the ring changed again since: a newer message says how it stands
    if kind in ("santa_drawn", "santa_changed", "santa_eve", "santa_wish") and not one(con, "SELECT 1 FROM santa_people WHERE event_id = ? AND user_id = ? AND gives_to != user_id", e["id"], uid):
        return None  # everyone else left: no person to give to (santa_alone says so)
    if kind == "santa_eve" and len(ref) > 2 and int(ref[2]) != e["starts_at"]:
        return None  # the gifts day moved since: the new eve has its own message
    if chat and not logic.santa.pushable(con, e["id"], uid, kind):
        return None  # no chat for them any more (retired, over, out of the club) or the thread shut; never its words, only that there are some
    where = f"\n📍 {e['place']}" if e["place"] else ""  # a Santa game: never online
    return (*texts.bot_message(lang, kind, title=title, when=texts.when(e["starts_at"], lang), where=where), go)
