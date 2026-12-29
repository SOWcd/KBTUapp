"""People's pages, awards and friends: streaks, achievements, grants, the first 500, friend requests and links.

This module is the map; each part lives in its own file beside it, and every name stays importable from here:
- profiles.py  a person's page (person, its PROFILES_A_DAY for strangers); the card number and "First 500", the
               anthem, the app's unlock moments; Admin -> Awards -> Show QR (app.py sets QR_KEY here, tests patch
               FIRST_N and PROFILES_A_DAY here, so they and what reads them stay)
- medals.py    achievements: check-ins counted, streaks; medals_board.py the streak board and the medal ranking;
               medals_levels.py levels reached and celebrated, the award catalog, my achievements and their rarity
- grants.py    manual awards: given, by a scan or a link, taken back and undone; Admin -> Awards' rows and chips
- friends.py   friend requests, the Friends page, finding a student, the invite link
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import time

from ..db import tx

from .core import ApiError, PERSON, Viewer, _admin, _roles, cards, day_of, log_action, need_student, one, org_ref, person_ref, rows


# Admin → Awards → Show QR: the giver's phone shows a big code the hall scans with its cameras, faster
# than scanning each card. Underneath: a grant link with no cap (once per person, logged and undone as one), qr = 1,
# for QR_LIFE at most, closed when the giver closes the screen (revoke_link). The code is t.me/…?startapp=bq_<token>_
# <slot>_<sig>, a new one every QR_SLOT s, taken QR_OK s after its slot ended: a photo of it goes stale within a minute.
QR_KEY = b""      # app.py: from the server's token key, the same on every worker
QR_SLOT = 20
QR_OK = 60        # a cold Telegram start on crowded wifi (checkin.py: 60 s is tight there)
QR_LIFE = 30 * 60
QR_LEASE = 15     # each poll of the screen renews this: the screen gone (killed, offline), its code stops this soon after
QR_TRIES = 10     # bad or stale codes one person may send in 10 min, then 'rate_limited'
_tries: dict[int, list[float]] = {}  # ponytail: per worker (WEB_CONCURRENCY multiplies it); a table if it is ever abused
QR_PARAM = re.compile(r"bq_([0-9a-f]{24})_(\d{1,12})_([0-9a-f]{16})")


def _qr_sig(token: str, slot: int) -> str:
    return hmac.new(QR_KEY, f"bq.{token}.{slot}".encode(), hashlib.sha256).hexdigest()[:16]


def open_qr(con, v: Viewer, code: object) -> dict:
    """The giver opens the screen for `code` (not Bug hunter: it adds up; the creator's own two: him alone)."""
    code = _giver(con, v, code, bulk=True)
    if code == "bugs":
        raise ApiError("bad_input")
    token = secrets.token_hex(12)
    con.execute("INSERT INTO grant_links (token, code, created_by, created_at, expires_at, multi, qr) VALUES (?, ?, ?, ?, ?, 1, 1)",
                (token, code, v.id, core.now(), core.now() + QR_LIFE))  # its lease: qr_code below
    log_action(con, v.id, "grant_link", f"link:{token[:8]}", json.dumps({"code": code, "qr": True}))
    return qr_code(con, v, token)


def qr_code(con, v: Viewer, token: str) -> dict:
    """The screen's current code (its maker's, while open), when the next comes, and how many got it here."""
    _admin(v)
    r = one(con, "SELECT * FROM grant_links WHERE token = ? AND qr = 1 AND created_by = ? AND expires_at > ?", str(token), v.id, core.now())
    if not r or (r["code"] in CREATOR_ONLY and not _owner(con, v)):
        raise ApiError("closed")
    con.execute("UPDATE grant_links SET lease_until = ? WHERE token = ?", (core.now() + QR_LEASE, r["token"]))
    t = time.time()
    slot = int(t) // QR_SLOT
    return {"token": r["token"], "code": r["code"], "param": f"bq_{r['token']}_{slot}_{_qr_sig(r['token'], slot)}",
            "next": QR_SLOT - int(t) % QR_SLOT, "until": r["expires_at"],
            "got": one(con, "SELECT COUNT(*) FROM grant_link_uses WHERE token = ?", r["token"])[0]}


def claim_qr(con, v: Viewer, p: object) -> dict:
    """A student scanned the shown code: the award, once (again: 'conflict'), as a link's use. Forged or stale:
    'bad_input' (qr_old: scan the screen again); closed: 'closed'; too many bad ones: 'rate_limited'."""
    need_student(v)
    t = time.time()
    tries = _tries[v.id] = [x for x in _tries.get(v.id, []) if x > t - 600]
    if len(tries) >= QR_TRIES:
        raise ApiError("rate_limited")
    m = QR_PARAM.fullmatch(str(p or ""))
    if not m or not hmac.compare_digest(_qr_sig(m[1], int(m[2])), m[3]):
        tries.append(t)
        raise ApiError("bad_input", "qr")
    if not 0 <= t - int(m[2]) * QR_SLOT <= QR_OK + QR_SLOT:
        tries.append(t)
        raise ApiError("bad_input", "qr_old")
    return use_grant_link(con, v, m[1], qr=True)


FIRST_N = 500  # Keep the stored "first50" key so existing grants still count for First 500.


def card_no(con, uid: int) -> None:
    """A student's number on the card: the order of first KBTU sign-in, kept for good, so a deleted account never
    frees it. The Creator's card shows 00000 and takes no number, staff none at all: the numbers count students."""
    # the last number given lives in meta: MAX + 1 alone gives the last card's number again once its account is purged
    n = con.execute(f"""UPDATE users SET card_no = 1 + MAX((SELECT COALESCE(MAX(card_no), 0) FROM users),
            (SELECT COALESCE(MAX(CAST(value AS INTEGER)), 0) FROM meta WHERE key = 'card_last'))
        WHERE id = ? AND card_no IS NULL AND is_founder = 0
        AND id NOT IN (SELECT user_id FROM students s WHERE {core.staff_sql()}) RETURNING card_no""", (uid,)).fetchone()
    if n:
        con.execute("""INSERT INTO meta (key, value) VALUES ('card_last', ?)
            ON CONFLICT (key) DO UPDATE SET value = MAX(CAST(value AS INTEGER), CAST(excluded.value AS INTEGER))""", (str(n[0]),))


def first_fifty(con, uid: int) -> None:
    """At a KBTU sign-in: the card number, then "First 500", the cards 00001-00500 (and the Creator's 00000).
    Kept as a grant; celebrated in the app only."""
    card_no(con, uid)
    u = one(con, "SELECT card_no, is_founder FROM users WHERE id = ?", uid)
    if not (u["is_founder"] or (u["card_no"] or FIRST_N + 1) <= FIRST_N) or one(con, "SELECT 1 FROM achievement_grants WHERE user_id = ? AND code = 'first50'", uid):
        return
    con.execute("INSERT INTO achievement_grants (user_id, code, note, created_at) VALUES (?, 'first50', 'verification', ?)", (uid, core.now()))
    log_action(con, None, "first50", f"user:{uid}")
    con.execute("""INSERT INTO achievement_levels (user_id, code, level, reached_at) VALUES (?, 'first50', 1, ?)
        ON CONFLICT (user_id, code) DO UPDATE SET level = MAX(level, 1), reached_at = excluded.reached_at""", (uid, core.now()))
    # no bot push: the app shows it the same minute (the lanyard's drop on the first Profile open), a DM on top of the
    # first run is one window too many


def anthem_heard(con, v: Viewer) -> list[dict]:
    """The anthem heard start to finish without skipping: the app knows (the sheet tracks skips) and says so at the song's
    end; once per student, again is a no-op. Celebrated in the app only (it is open right then), no bot message."""
    # ponytail: the app's word is trusted (an award for fun, kept light); a server-side play token if it is ever farmed
    need_student(v)
    with tx(con):
        if not one(con, "SELECT 1 FROM achievement_grants WHERE user_id = ? AND code = 'anthem'", v.id):
            con.execute("INSERT INTO achievement_grants (user_id, code, note, created_at) VALUES (?, 'anthem', 'listened', ?)", (v.id, core.now()))
            con.execute("""INSERT INTO achievement_levels (user_id, code, level, reached_at) VALUES (?, 'anthem', 1, ?)
                ON CONFLICT (user_id, code) DO UPDATE SET level = MAX(level, 1)""", (v.id, core.now()))
    return unlocked(con, v)


def unlocked(con, v: Viewer) -> list[dict]:
    """Levels reached that the app hasn't celebrated yet (the unlock moment), oldest first."""
    if not v.student:
        return []
    level = _activist_level(con, v.id)
    if level:
        have = one(con, "SELECT level FROM achievement_levels WHERE user_id = ? AND code = 'activist'", v.id)
        _unlock_activist(con, v.id, have[0] if have else 0, level)
    return [{"code": BADGE_OF.get(r["code"], r["code"]), "level": min(level, r["level"]) if r["code"] == "activist" else r["level"]}
            for r in rows(con, "SELECT code, level, seen FROM achievement_levels WHERE user_id = ? AND level > seen ORDER BY reached_at", v.id)
            if (r["code"] != "activist" or level > r["seen"]) and not (r["code"] in PRIVATE and core.in_ios())]  # money's medal: celebrated outside the iPhone app


def seen_unlock(con, v: Viewer, code: object, level: object) -> None:
    with tx(con):
        need_student(v)
        if not isinstance(code, str) or not isinstance(level, int) or isinstance(level, bool) or not 0 <= level <= 10:
            raise ApiError("bad_input")
        for c in BADGES.get(code, (code,)):  # a badge's moment shows once for all its variants
            con.execute("UPDATE achievement_levels SET seen = MAX(seen, ?) WHERE user_id = ? AND code = ?", (level, v.id, c))



PROFILES_A_DAY = 200  # strangers' profiles a day: browsing needs a few dozen, a scrape needs thousands


def _view_allowance(con, v: Viewer) -> None:
    views = one(con, "SELECT COUNT(*) FROM profile_views WHERE day = ? AND viewer_id = ?", day_of(core.now()), v.id)[0]
    attempts = one(con, "SELECT COUNT(*) FROM chess_search_attempts WHERE viewer_id = ? AND at > ?", v.id, core.now() - 86400)[0]
    if views + attempts >= PROFILES_A_DAY:
        raise ApiError("rate_limited")


def search_invite_attempt(con, v: Viewer) -> None:
    """Reserve the shared profile/search allowance before an invite's transaction can fail. No target is stored."""
    with tx(con):
        _view_allowance(con, v)
        con.execute("INSERT INTO chess_search_attempts (viewer_id, at) VALUES (?, ?)", (v.id, core.now()))


def _stranger_view(con, v: Viewer, uid: int) -> None:
    """Counts a profile opened by someone who is neither a friend nor a clubmate; past the day's limit, refused. One
    row per (Almaty day, viewer, profile), so reopening the same one is free; old days go in the daily job (stats_day)."""
    with tx(con):
        day = day_of(core.now())
        if one(con, "SELECT 1 FROM profile_views WHERE day = ? AND viewer_id = ? AND user_id = ?", day, v.id, uid):
            return
        _view_allowance(con, v)
        con.execute("INSERT INTO profile_views (day, viewer_id, user_id) VALUES (?, ?, ?)", (day, v.id, uid))


def person(con, v: Viewer, uid: int) -> dict:
    """A profile. Friends and clubmates see the full profile except achievement dates; anyone else the card, the bio and achievements
    (the "team" medal says only "some club", accepted), but not the clubs, past roles, event badges or a club's badge
    that came by itself (where someone goes can say more than they chose to show: a
    support group, a faith club) and at most PROFILES_A_DAY of them, so the student body can't be scraped by id."""
    need_student(v)
    p = one(con, PERSON + " WHERE u.id = ?", uid)
    s = one(con, "SELECT * FROM students WHERE user_id = ?", uid)
    if not p or not s:
        raise ApiError("not_found")
    u = one(con, "SELECT bio, showcase, show_going, can_friend, card_no, is_founder, tg_username, skin_pick, skin_org, skin_look, city, city_hidden, frame FROM users WHERE id = ?", uid)
    link = one(con, "SELECT created_at FROM friendships WHERE a = ? AND b = ?", min(uid, v.id), max(uid, v.id))
    # their @username, to their own club's team only (the team sees it in its roster anyway): "Message on Telegram"
    team = uid != v.id and one(con, """SELECT 1 FROM org_members a JOIN org_members b ON b.org_id = a.org_id
        JOIN orgs o ON o.id = a.org_id WHERE a.user_id = ? AND b.user_id = ? AND o.status = 'active'""", v.id, uid) is not None
    state = "none" if uid == v.id else friendship(con, v.id, uid)
    block = uid != v.id and blocked(con, v.id, uid)
    mine_block = block and bool(one(con, "SELECT 1 FROM blocks WHERE user_id = ? AND blocked_id = ?", v.id, uid))
    team = team and not block
    close = uid == v.id or link is not None or team
    if not close:
        _stranger_view(con, v, uid)
    # when a level was reached is the second of a check-in: matched against the Afisha it names the event
    picked = list(dict.fromkeys(BADGE_OF.get(k, k) for k in u["showcase"].split(",")))  # a variant picked on its own ("init26f") shows as its badge
    # Fuel (PRIVATE): not even locked on my own (no nudge to pay); on someone else's only if they showcase it (minors, pressure)
    ach = [a if uid == v.id else {**a, "at": None} for a in achievements(con, uid, own=uid == v.id)
           if (a["code"] not in PRIVATE or a["level"] and (uid == v.id or a["code"] in picked or a["code"] == "sponsor")) and (a["code"] not in CATALOG_HIDDEN or a["level"])]
    # a club that hides its members hides them here too, except from its own people, the app's staff and the person themselves
    shown = lambda o: not o["members_hidden"] or uid == v.id or v.role in ("admin", "moderator") or core.role_in(con, v, o["id"]) is not None  # noqa: E731
    for a in ach:  # the club a founder founded, to those who see someone's clubs
        if a["code"] == "streak" and uid != v.id and not link:
            a.pop("now", None)  # the current run (the flame) to me and my friends only; anyone else sees the medal alone
        if a["code"] == "club_founder" and a["level"] and close:
            o = one(con, "SELECT o.* FROM achievement_grants g JOIN orgs o ON 'org:' || o.id = g.note WHERE g.user_id = ? AND g.code = 'club_founder' ORDER BY g.id DESC", uid)
            a["org"] = org_ref(con, o) if o and shown(o) else None
    going = []
    if link and u["show_going"]:  # only events I may see myself: a friend's team-only meeting stays theirs
        roles, hidden = _roles(con, v), _hidden_orgs(con)  # read once for the list, not per event (_visible)
        going = cards(con, v, [e for e in rows(con, f"""SELECT e.* FROM registrations r JOIN events e ON e.id = r.event_id
            WHERE r.user_id = ? AND r.status = 'going' AND e.status = 'published' AND e.starts_at > ? AND {core.GUESTS_SEEN.format(e='e.id')}
            ORDER BY e.starts_at""", uid, core.now())
            if _visible(con, v, e, roles, hidden)])
    # "Bring a friend": the upcoming events I already invited them to, so the Invite sheet opens with them "Invited"
    invited = [r[0] for r in rows(con, """SELECT i.event_id FROM friend_invites i JOIN events e ON e.id = i.event_id
        WHERE i.from_id = ? AND i.to_id = ? AND e.starts_at > ?""", v.id, uid, core.now())] if link else []
    earned = rows(con, f"""SELECT e.* FROM registrations r JOIN events e ON e.id = r.event_id
        WHERE r.user_id = ? AND r.checked_in_at IS NOT NULL AND e.badge_name IS NOT NULL AND (r.user_id = ? OR {core.GUESTS_SEEN.format(e='e.id')})
        ORDER BY e.starts_at DESC""", uid, v.id) if close else []
    # the role shows only to the club's own team: outside, just the club
    clubs = rows(con, f"""SELECT m.role, {core.TITLES}, EXISTS (SELECT 1 FROM org_members x WHERE x.org_id = m.org_id AND x.user_id = ?) AS mine, o.*
        FROM org_members m JOIN orgs o ON o.id = m.org_id LEFT JOIN org_roles t ON t.id = m.role_id
        WHERE m.user_id = ? AND o.status = 'active'""", v.id, uid) if close else []  # a hidden or archived club is on nobody's profile
    # where they were before (org_history, written by triggers): a role held at least a day, the club still shown;
    # the role by the same rule as above. Newest first
    past = rows(con, """SELECT h.role, h.since, h.until, EXISTS (SELECT 1 FROM org_members x WHERE x.org_id = h.org_id AND x.user_id = ?) AS mine, o.*
        FROM org_history h JOIN orgs o ON o.id = h.org_id
        WHERE h.user_id = ? AND h.until IS NOT NULL AND h.until - h.since >= 86400 AND o.status = 'active'
        ORDER BY h.until DESC LIMIT 20""", v.id, uid) if close else []
    clubs, past = [o for o in clubs if shown(o)], [o for o in past if shown(o)]
    # the badges' clubs and every logo in two reads: one org and one logo per badge is ~2 queries a badge on each profile view
    hosts = core._by_id(con, "orgs", (e["org_id"] for e in earned))
    logos = core._by_id(con, "files", (o["logo_file_id"] for o in [*hosts.values(), *clubs, *past]))
    badges = [{"eventId": e["id"], "title": e["badge_name"], "org": org_ref(con, hosts[e["org_id"]], logos), "emoji": e["emoji"] or "party_popper_3d",
               "color": e["tint"] or "#3B6BFF", "at": e["starts_at"]} for e in earned]
    return {
        **person_ref(p), "no": 0 if u["is_founder"] else u["card_no"], "course": s["course"], "school": s["school"], "bio": u["bio"],
        "master": (s["student_id"] or "")[2:3] == "M",  # a master's 1st year isn't a bachelor's (the ID's letter)
        "city": u["city"] if u["city"] and not u["city_hidden"] else None,  # Honor profile visibility for fields supplied by a club roster.
        "attended": next(a["count"] for a in ach if a["code"] == "regular"),
        "clubs": [{"org": org_ref(con, m, logos), "role": m["role"] if m["mine"] else None, **(core.titled(m) if m["mine"] else {"title": None})} for m in clubs],
        "past": [{"org": org_ref(con, h, logos), "role": h["role"] if h["mine"] else None, "since": h["since"], "until": h["until"]} for h in past],
        "showcase": [a for c in picked for a in ach if a["code"] == c and a["level"] > 0],
        # the showcase as picked (achievements earned, badges owned), in order; empty = never picked, the badge shows a default
        "shelf": [k for k in picked if any(a["code"] == k and a["level"] > 0 for a in ach) or any(f"b{b['eventId']}" == k for b in badges)],
        "awards": {"achievements": ach, "badges": badges},
        "friendship": state, "friendsSince": link["created_at"] if link else None, "going": going, "invited": invited,
        **({"cvAvailable": True} if state == "incoming" and friend_cv.available(con, v, uid) else {}),
        "username": u["tg_username"] if team else None,
        **(friend_contact.profile_state(con, v, uid) if link and not block else {}),
        # a badge picked to be shown, shows; the one that came by itself from a club would tell a stranger the club
        "frame": u["frame"] if u["frame"] in FRAMES else None,  # on the lanyard, as the photo under it: seen by anyone who sees the card
        "skin": _skin(con, uid) if close else creator_look(u) if u["is_founder"] and u["skin_pick"] in ("sower", None)
                else u["skin_look"] if u["skin_pick"] == "sower" and u["skin_look"] in granted(con, uid)
                else u["skin_org"] if u["skin_pick"] == "org" and _skin_ok(con, uid, u["skin_org"]) else None,
        **({"flame": flame} if not block and (flame := fchannel_streak.flames(con, v, [uid]).get(uid)) else {}),  # days in a row in the Forum under their own name
        **({} if close else {"limited": True}),
        **({"closed": True} if state == "none" and (not u["can_friend"] or block) else {}),  # no "Add friend": their setting, or a block
        **({"blocked": True} if mine_block else {}),  # I blocked them: the card's Unblock (forum.block)
    }


from .medals import (ACHIEVEMENTS, ACTIVIST_EVENTS, ACTIVIST_POSTS, ADDS_UP, BADGE_OF, BADGES, CATALOG_HIDDEN,  # noqa: E402,F401
    CREATOR_ONLY, CRITIC, CRITIC_ON, DMP, DMP_ON, GRANTABLE, ONE_BY_ONE, PRIVATE, QUIET, _RARITY, _activist_count,
    _activist_level, _activist_posts, _busy, _came, _celebrate, _counts, _fold, _levels, _rarity, _season_start,
    _streak, _unlock_activist, _week, achievements, attended, brought, critic, board, board_changed, medal_ranking, streaks, sync_levels)
from .grants import (BATCH, CARD_WAIT, LINK_DAYS, SHOWN, _badge_row, _codes, _drop_grant, _giver, _grant, _item,  # noqa: E402,F401
    award_counts, award_people, awards_of, badge_sessions, claim_link, grant, grant_link, grant_scan, my_links,
    revoke_link, take_back, undo_batch, ungrant, use_grant_link)
from .friends import (FRIEND_ASKS_A_DAY, REASK_AFTER, _befriend, _can_friend, _friend_row, _inviter, _student,  # noqa: E402,F401
    add_by_link, answer_friend, ask_friend, blocked, find_student, friend_joined, friends, friendship, link_card,
    take_back_request, unfriend)

# the other domains', imported last: they import this one too, and each needs the other's names only
# when a function runs
from . import core, fchannel_streak, friend_contact, friend_cv, pymk  # noqa: E402
from .account.badges import FRAMES, _skin, _skin_ok, creator_look, granted  # noqa: E402
from .account.me_page import me  # noqa: E402
from .clubs import people  # noqa: E402
from .evextras import _ask_rating  # noqa: E402
from .oversight import _owner  # noqa: E402
from .seats import _hidden_orgs, _visible, notify  # noqa: E402
from .teams import team  # noqa: E402

from . import donations  # noqa: E402
