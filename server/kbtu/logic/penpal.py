"""The anonymous New Year pen pal (ENABLE_PENPAL; the Secret Santa chat's pattern, logic/santa.py). A verified student of
18 or more (never staff, a manual account or someone banned from it) agrees to its rules (CONSENT, the feature's own,
the privacy policy's pen pal sentence) and waits; one random batch an hour, 10:00-22:00 Almaty, only with PAIR_MIN or more waiting,
pairs them two by two, never friends, a block either way or a past pair (penpal_never). Each side of a pair sees only a
mask the pair drew (an index the app names), never a name, photo or id; no typing, read or online marks.
Plain words only: links, @handles, t.me and phone-like digit runs are cut out before a message is kept.
Leaving, a staff ban and a report all end the pair the same way: the other side sees "left" and gets a free rejoin.
Leaving takes the pair's words with it; a report shuts the thread for both and shows it, with both people, to the app's
staff alone (Admin), who may ban either side. On SEASON_END everything goes but reported threads still open, those
REPORT_MAX after the report at most. The reveal (REVEAL): from VOTE_FROM each side of a live pair may answer "show
my Telegram if they agree too", and change it, until REVEAL_AT; from then both see the answer at once: the other's
@username only if both said yes, the pair is still live and neither side is barred (_why); otherwise, or with no
answer, nothing ever. The result is the pair's state at REVEAL_AT: a pair that ends later (a leave, a report, a ban, an
account gone) keeps it for whoever still sees that pair, so one side can't take it back after seeing the other. A ban
before the deadline already ended the pair. The answers go with the pairs at SEASON_END."""
from __future__ import annotations

import calendar
import hashlib
import re
import secrets
import time

from ..db import tx

from .core import PERSON, TZ, ApiError, Viewer, _once, log_action, now, one, person_ref, rows, staff_sql

CONSENT = "pp1"  # the rules sheet's one box (and "I am 18"): the privacy policy's pen pal sentence
DAY = 86400
MASKS = 16  # web penpal.ts names them (pp.mask0..15)
JOINS = 2  # pairs I may start: the first and one rejoin; a pair ended by the other side, a ban or a report gives one back
PAIR_FIRST, PAIR_LAST, PAIR_MIN = 10, 22, 4  # hourly Almaty batches, inclusive; only with this many waiting
MSG_MAX, MSG_MIN, MSG_DAY = 500, 10, 150  # a message's length; mine a minute, a day
PAIR_UNTIL = calendar.timegm((2026, 12, 31, 0, 0, 0)) - TZ  # no joining or pairing from Dec 31 (the reveal's day)
SEASON_END = calendar.timegm((2027, 1, 7, 0, 0, 0)) - TZ  # the policy's date: every pair, message and mask goes
# shortcut: constants, not config: the season is once a year
REVEAL = True  # the owner's yes, Dec 24; the policy says it (legal/privacy.*.html)
REVEAL_NOTICE = True  # the bot's "the question is open" to both sides of every live pair, once (the owner's yes, Dec 24)
VOTE_FROM = calendar.timegm((2026, 12, 31, 12, 0, 0)) - TZ  # the question opens
REVEAL_AT = calendar.timegm((2027, 1, 1, 12, 0, 0)) - TZ  # answers close; both sides see the result at the same moment
REPORT_MAX = 90 * DAY  # a reported thread the staff haven't handled stays this long after the report, past SEASON_END too

# links, Telegram, e-mails and @handles, phone-like runs of 7+ digits (spaces, dashes, dots or brackets between)
_SCRUB = re.compile(r"(?i)(?:https?://|www\.|tg://)\S*|\b(?:t|telegram)\s*\.?\s*me\s*/\S*|\b(?:t|telegram)\s*\.\s*me\b\S*|[\w.+-]{0,64}@\s*\w\S*"
                    r"|\b[\w-]+(?:\.[\w-]+)*\.(?:com|ru|kz|org|net|me|io|app|link|ly|gg|xyz|info|site|online)\b\S*"
                    r"|\+?\d(?:[\W_]{0,3}\d){6,}")
CUT = "•••"


def scrub(text: str) -> str:
    """One line of plain words: whatever could reach someone outside the app replaced with CUT."""
    return " ".join(_SCRUB.sub(CUT, " ".join(text.split())).split())


def _why(con, uid: int) -> str | None:
    """Why this account may not take part (None: it may): no KBTU sign-in, a manual or staff account, banned (from the
    app or from the pen pal), under 18 by the birthday they gave. App admins and moderators who are students take part
    like anyone (one interface for everyone)."""
    u = one(con, f"""SELECT u.banned_at, u.delete_at, u.birth_date, s.manual, {staff_sql()} AS staff
        FROM users u JOIN students s ON s.user_id = u.id WHERE u.id = ?""", uid)
    if not u:
        return "need_student"
    if u["manual"] or u["staff"]:
        return "staff"
    if u["banned_at"] or u["delete_at"] or one(con, "SELECT 1 FROM penpal_bans WHERE user_id = ?", uid):
        return "banned"
    if u["birth_date"] and u["birth_date"] > _adult_born():
        return "young"
    return None


def _adult_born() -> str:
    """The latest birthday of someone 18 today (Almaty); a Feb 29 birthday counts from Mar 1."""
    y, m, d = time.gmtime(now() + TZ)[:3]
    return f"{y - 18:04d}-{m:02d}-{d:02d}"


def _pair(con, uid: int):
    """My pair: the newest one I haven't moved on from (live, or ended and not yet dismissed)."""
    return one(con, "SELECT * FROM penpal_pairs WHERE a = ? AND a_out IS NULL OR b = ? AND b_out IS NULL ORDER BY id DESC LIMIT 1", uid, uid)


def _side(p, uid: int) -> str:
    return "a" if p["a"] == uid else "b"


def _give_back(con, uid: int | None) -> None:
    """A pair that ended not by my choice: one more pair for me."""
    if uid:
        con.execute("UPDATE penpal_people SET joins = MAX(joins - 1, 0) WHERE user_id = ?", (uid,))


def _next_batch() -> int:
    local = now() + TZ
    day = local - local % DAY
    hour = local % DAY // 3600 + 1
    at = day + max(PAIR_FIRST, hour) * 3600 if hour <= PAIR_LAST else day + DAY + PAIR_FIRST * 3600
    return at - TZ


def invite_ok(con, uid: int, tg: int | None = None) -> bool:
    """A never-joined student with every bot notice enabled; checked again just before sending.
    Opt-in project pings count too: an off switch is never treated as permission for this invitation.
    Not the outside events' one (it starts off, so it says nothing of a wish for silence), nor an outside game's."""
    from .notifications import CATEGORIES
    switches = ({col for col, _ in CATEGORIES.values()} | {"n_door", "n_forum", "n_forum_digest"}) - {"n_outside", "n_gpaquest"}
    return now() < PAIR_UNTIL and bool(one(con, f"""SELECT 1 FROM users u WHERE u.id = ?
        AND u.can_dm = 1 AND u.tg_id > 0 AND (? IS NULL OR u.tg_id = ?)
        AND {' AND '.join(f'u.{col} = 1' for col in sorted(switches))}
        AND NOT EXISTS (SELECT 1 FROM penpal_people p WHERE p.user_id = u.id)""", uid, tg, tg)) and not _why(con, uid)


def invite_queue(con, only: int | None, dry: bool) -> int:
    """The admin's explicit broadcast only; caller holds the transaction. A retained outbox row is the lifetime
    deduplication mark, including failed attempts. No platform payload: the device sweep must never remove it."""
    from .fchannel_hot import _CAPPED
    candidates = rows(con, f"""SELECT u.id FROM users u JOIN students s ON s.user_id = u.id
        WHERE (? IS NULL OR u.id = ?) AND NOT {_CAPPED}
        AND NOT EXISTS (SELECT 1 FROM bot_outbox b WHERE b.user_id = u.id AND b.kind = 'penpal_invite')""",
        only, only, now() - DAY)
    count = 0
    for u in candidates:
        if invite_ok(con, u[0]):
            if not dry:
                con.execute("""INSERT OR IGNORE INTO bot_outbox (user_id, kind, ref, send_after)
                    VALUES (?, 'penpal_invite', 'penpal_invite', ?)""", (u[0], now()))
            count += 1
    return count


def view(con, v: Viewer, version: str | None = None) -> dict | None:
    """The pen pal as I see it: my consent, why I may not take part, pairs left; waiting (and when the batch runs) or
    my pair: the two masks, and its words while it is live, each only "mine or not"; ended: 'left' (the other side
    left, was banned, deleted the account, or reported it) or 'reported' (I did). A live chat poll can skip an
    unchanged snapshot using its version."""
    with tx(con, write=False):
        me = one(con, "SELECT consent, waiting_since, joins FROM penpal_people WHERE user_id = ?", v.id)
        out: dict = {"consent": bool(me and me["consent"] == CONSENT), "joinsLeft": JOINS - (me["joins"] if me else 0),
                     "open": now() < PAIR_UNTIL}
        if why := _why(con, v.id):
            out["why"] = why
        p = _pair(con, v.id)
        if p:
            s = _side(p, v.id)
            o = "b" if s == "a" else "a"
            ended = None if not p["ended_at"] else "reported" if p["reported_by"] == s else "left"
            pair = {"me": p[f"{s}_mask"], "other": p[f"{o}_mask"], "at": p["created_at"], "ended": ended}
            if REVEAL and now() >= VOTE_FROM and (not ended or p["ended_at"] >= REVEAL_AT):
                pair["reveal"] = _reveal(con, p, s, o)
            if not ended:
                # The pair/id index answers idle polls without loading the transcript. Only visible fields feed the version.
                latest = one(con, "SELECT id FROM penpal_msgs WHERE pair_id = ? ORDER BY id DESC LIMIT 1", p["id"])
                out["v"] = hashlib.sha256(repr((out, pair, latest[0] if latest else 0)).encode()).hexdigest()[:24]
                if out["v"] == version:
                    return None
            out["pair"] = {**pair, "msgs": [] if ended else [
                {"id": m["id"], "mine": bool(m["from_a"]) == (s == "a"), "text": m["text"], "at": m["created_at"]}
                for m in rows(con, "SELECT id, from_a, text, created_at FROM penpal_msgs WHERE pair_id = ? ORDER BY id", p["id"])]}
        elif me and me["waiting_since"]:
            out["waiting"] = _next_batch()
        return out


def _reveal(con, p, s: str, o: str) -> dict:
    """The question in my live pair: my answer (None: none yet) and the deadline; before it, whether I have a @username
    to show; from it, 'other': their @username (no @), '' if they have none or the account is gone, only when both said
    yes (the caller passes only a pair live at REVEAL_AT; a barred side's pair ended before it)."""
    out: dict = {"mine": None if p[f"{s}_reveal"] is None else bool(p[f"{s}_reveal"]), "until": REVEAL_AT}
    if now() < REVEAL_AT:
        out["handle"] = bool(one(con, "SELECT tg_username FROM users WHERE id = ?", p[s])[0])
    elif p["a_reveal"] == 1 and p["b_reveal"] == 1 and not _off(con, p["a"], p["b"]):
        u = p[o] and one(con, "SELECT tg_username FROM users WHERE id = ?", p[o])
        out["other"] = (u[0] or "") if u else ""
    return out


def _off(con, a: int | None, b: int | None) -> bool:
    """What had parted these two by REVEAL_AT though their pair stayed live: a deletion asked, an account turned staff or
    unlinked, an age under 18, a block either way. A later deletion or block changes nothing (the result is kept); the other
    three hide it whenever they come."""
    from .account.deletion import DELETE_WAIT
    return any(u and _why(con, u) in ("need_student", "staff", "young") for u in (a, b)) \
        or bool(one(con, "SELECT 1 FROM users WHERE id IN (?, ?) AND delete_at < ?", a, b, REVEAL_AT + DELETE_WAIT)) \
        or bool(one(con, """SELECT 1 FROM blocks WHERE created_at < ? AND (user_id = ? AND blocked_id = ?
            OR user_id = ? AND blocked_id = ?)""", REVEAL_AT, a, b, b, a))


def vote(con, v: Viewer, body: dict) -> dict:
    """My answer to the reveal's question (yes: True or False) in my live pair, changeable from VOTE_FROM until REVEAL_AT."""
    yes = body.get("yes")
    if not isinstance(yes, bool):
        raise ApiError("bad_input", "yes")
    with tx(con):
        if not (REVEAL and VOTE_FROM <= now() < REVEAL_AT):
            raise ApiError("closed")
        p = _pair(con, v.id)
        if not p:
            raise ApiError("not_found")
        if p["ended_at"] or yes and _why(con, v.id):  # a yes can always be taken back
            raise ApiError("closed")
        con.execute(f"UPDATE penpal_pairs SET {_side(p, v.id)}_reveal = ? WHERE id = ?", (int(yes), p["id"]))
    return view(con, v)


def reveal_round(con) -> int:
    """Hourly (chores), with REVEAL_NOTICE: once the question opens, each side of a live pair hears it from the bot (a
    template, once). Returns the notices queued."""
    if not (REVEAL and REVEAL_NOTICE and VOTE_FROM <= now() < REVEAL_AT):
        return 0
    n = 0
    with tx(con):
        if not _once(con, "penpal_reveal", "1"):
            return 0
        for p in rows(con, "SELECT id, a, b FROM penpal_pairs WHERE ended_at IS NULL"):
            for u in (p["a"], p["b"]):
                if u and not _why(con, u):
                    notify(con, u, "penpal_reveal", f"prv:{p['id']}")
                    n += 1
    return n


def join(con, v: Viewer, body: dict) -> dict:
    """Into the queue, with the rules' box and "I am 18" ticked (the feature's own consent, kept with its version).
    A live pair refuses; an ended one I am still shown is dismissed. JOINS pairs at most, less those given back."""
    if body.get("consent") != CONSENT or body.get("adult") is not True:
        raise ApiError("bad_input", "consent")
    with tx(con):
        if why := _why(con, v.id):
            raise ApiError("forbidden", why)
        if now() >= PAIR_UNTIL:
            raise ApiError("closed")
        p = _pair(con, v.id)
        if p and not p["ended_at"]:
            raise ApiError("conflict", "paired")
        me = one(con, "SELECT waiting_since, joins FROM penpal_people WHERE user_id = ?", v.id)
        if not (me and me["waiting_since"]):
            if me and me["joins"] >= JOINS:
                raise ApiError("rate_limited", "penpal_joins")
            if p:
                con.execute(f"UPDATE penpal_pairs SET {_side(p, v.id)}_out = ? WHERE id = ?", (now(), p["id"]))
            con.execute("""INSERT INTO penpal_people (user_id, consent, consent_at, waiting_since, joins) VALUES (?, ?, ?, ?, 1)
                ON CONFLICT (user_id) DO UPDATE SET consent = excluded.consent, consent_at = excluded.consent_at,
                waiting_since = excluded.waiting_since, joins = joins + 1""", (v.id, CONSENT, now(), now()))
    return view(con, v)


def _end(con, p, uid: int) -> None:
    """uid leaves pair p, inside the caller's transaction: it ends for both, the other side sees "left" and gets a pair
    back; the leaver moves on at once. A live pair's words go with it (a reported one ended already, its words kept)."""
    s = _side(p, uid)
    if not p["ended_at"]:
        con.execute(f"UPDATE penpal_pairs SET ended_at = ?, {s}_out = ? WHERE id = ?", (now(), now(), p["id"]))
        con.execute("DELETE FROM penpal_msgs WHERE pair_id = ?", (p["id"],))
        _give_back(con, p["b" if s == "a" else "a"])
    else:
        con.execute(f"UPDATE penpal_pairs SET {s}_out = ? WHERE id = ?", (now(), p["id"]))


def leave(con, v: Viewer, waiting: bool = False) -> dict:
    """Out of the queue, out of my pair, or done with an ended pair: whichever I am in. waiting ("Stop waiting"): the
    queue alone; paired a moment ago, the pair stays and is shown."""
    with tx(con):
        # out of the queue before a batch took me: that join was never used
        con.execute("UPDATE penpal_people SET waiting_since = NULL, joins = MAX(joins - 1, 0) WHERE user_id = ? AND waiting_since IS NOT NULL", (v.id,))
        if not waiting and (p := _pair(con, v.id)):
            _end(con, p, v.id)
    return view(con, v)


def write(con, v: Viewer, body: dict) -> dict:
    """A message into my live pair: one line, 1..MSG_MAX after the scrub; MSG_MIN a minute and MSG_DAY a day. The
    other side hears it from the bot: a template with no words, once an hour per pair at most."""
    apple.need_terms(con, v)
    raw = body.get("text")
    if not isinstance(raw, str) or len(raw) > 2 * MSG_MAX:  # before the regex: a megabyte of text would hold the process
        raise ApiError("bad_input", "text")
    text = scrub(raw)
    if not 1 <= len(text) <= MSG_MAX or not text.replace(CUT, "").strip():
        raise ApiError("bad_input", "text")
    with tx(con):  # the counts and the insert as one: parallel taps can't pass the caps
        p = _pair(con, v.id)
        if not p:
            raise ApiError("not_found")
        if p["ended_at"] or _why(con, v.id):
            raise ApiError("closed")
        if one(con, "SELECT COUNT(*) FROM penpal_sends WHERE user_id = ? AND at > ?", v.id, now() - DAY)[0] >= MSG_DAY \
                or one(con, "SELECT COUNT(*) FROM penpal_sends WHERE user_id = ? AND at > ?", v.id, now() - 60)[0] >= MSG_MIN:
            raise ApiError("rate_limited", "penpal_msgs")
        con.execute("INSERT INTO penpal_sends (user_id, at) VALUES (?, ?)", (v.id, now()))
        s = _side(p, v.id)
        mid = con.execute("INSERT INTO penpal_msgs (pair_id, from_a, text, created_at) VALUES (?, ?, ?, ?)",
                          (p["id"], int(s == "a"), text, now())).lastrowid
        other = p["b" if s == "a" else "a"]
        if other and not one(con, """SELECT 1 FROM bot_outbox WHERE user_id = ? AND kind = 'penpal_msg' AND ref LIKE ?
                AND (send_after > ? OR sent_at IS NULL AND error IS NULL)""", other, f"pm:{p['id']}:%", now() - 3600):
            notify(con, other, "penpal_msg", f"pm:{p['id']}:{now()}")
    return {"id": mid, "mine": True, "text": text, "at": now()}


def report(con, v: Viewer) -> dict:
    """Report my live pair: it shuts for both (the other side sees "left", as any end) and goes, whole, to the app's
    staff; the other side gets a pair back, the reporter only for their first report. The staff hear it from the bot."""
    with tx(con):
        p = _pair(con, v.id)
        if not p:
            raise ApiError("not_found")
        if p["ended_at"]:
            raise ApiError("closed")  # already over (left, or reported): nothing of it is kept to send
        s = _side(p, v.id)
        con.execute("UPDATE penpal_pairs SET ended_at = ?, reported_by = ?, reported_at = ? WHERE id = ?", (now(), s, now(), p["id"]))
        _give_back(con, p["b" if s == "a" else "a"])
        # the reporter gets a pair back once a season: report-and-rejoin must not reroll partners without end
        if con.execute("UPDATE penpal_people SET reports = reports + 1 WHERE user_id = ?", (v.id,)).rowcount and \
                one(con, "SELECT reports FROM penpal_people WHERE user_id = ?", v.id)[0] == 1:
            _give_back(con, v.id)
        notify_staff(con, [m for m in _mods(con) if m not in (p["a"], p["b"])], "penpal_reported", f"ppr:{p['id']}")
    return view(con, v)


_OPEN = "FROM penpal_pairs WHERE reported_at IS NOT NULL AND done_at IS NULL"
_NOT_MINE = " AND ? NOT IN (COALESCE(a, 0), COALESCE(b, 0))"  # a moderator in the pair: another one decides (the masks would fall)


def reports(con, v: Viewer) -> list[dict]:
    """Admin → pen pal reports, the app's staff alone: each open report, its two people and masks, who reported, the
    whole thread and whether each side is banned. Each staff member's first look at a report is an audit row (who and
    which report, never a word): only this maps a mask to a person."""
    _mod(v)
    out = []
    with tx(con):
        for r in rows(con, f"SELECT * {_OPEN}{_NOT_MINE} ORDER BY reported_at", v.id):
            who = {p["id"]: person_ref(p) for p in rows(con, PERSON + " WHERE u.id IN (?, ?)", r["a"] or 0, r["b"] or 0)}
            out.append({"id": r["id"], "at": r["reported_at"], "by": r["reported_by"],
                        **{s: {"person": who.get(r[s]), "mask": r[f"{s}_mask"],
                               "banned": bool(r[s] and one(con, "SELECT 1 FROM penpal_bans WHERE user_id = ?", r[s]))} for s in ("a", "b")},
                        "msgs": [{"id": m["id"], "fromA": bool(m["from_a"]), "text": m["text"], "at": m["created_at"]}
                                 for m in rows(con, "SELECT id, from_a, text, created_at FROM penpal_msgs WHERE pair_id = ? ORDER BY id", r["id"])]})
            if not one(con, "SELECT 1 FROM audit_log WHERE actor_id = ? AND action = 'penpal_report_read' AND target = ?", v.id, f"penpal_report:{r['id']}"):
                log_action(con, v.id, "penpal_report_read", f"penpal_report:{r['id']}")
    return out


def _open_report(con, v: Viewer, pid: int):
    r = one(con, f"SELECT * {_OPEN}{_NOT_MINE} AND id = ?", v.id, pid)
    if not r:
        raise ApiError("not_found")
    return r


def report_done(con, v: Viewer, pid: int) -> None:
    """The staff handled a report: it leaves the list (its thread goes with the season's sweep)."""
    _mod(v)
    with tx(con):
        _open_report(con, v, pid)
        con.execute("UPDATE penpal_pairs SET done_at = ? WHERE id = ?", (now(), pid))
        log_action(con, v.id, "penpal_report_done", f"penpal_report:{pid}")


def ban(con, v: Viewer, pid: int, body: dict) -> None:
    """From a report, the staff ban one side from the pen pal (on: True) or lift it (False, the undo): banned, out of
    the queue, their live pair ended as a leave ends one. Lifting gives nothing back. Audit row: who, which report, side."""
    _mod(v)
    side, on = body.get("side"), body.get("on")
    if side not in ("a", "b") or not isinstance(on, bool):
        raise ApiError("bad_input")
    with tx(con):
        r = one(con, f"SELECT * FROM penpal_pairs WHERE id = ? AND reported_at IS NOT NULL{_NOT_MINE}", pid, v.id)
        if not r or on and r["done_at"]:  # a ban from an open report; its undo from a handled one too
            raise ApiError("not_found")
        uid = r[side]
        if not uid:
            raise ApiError("not_found")  # the account is gone
        if on:
            con.execute("INSERT OR IGNORE INTO penpal_bans (user_id, at) VALUES (?, ?)", (uid, now()))
            con.execute("UPDATE penpal_people SET waiting_since = NULL WHERE user_id = ?", (uid,))
            if (p := _pair(con, uid)) and not p["ended_at"]:
                _end(con, p, uid)
        else:
            con.execute("DELETE FROM penpal_bans WHERE user_id = ?", (uid,))
        log_action(con, v.id, "penpal_ban" if on else "penpal_unban", f"penpal_report:{pid}", f'{{"side": "{side}"}}')


def _never(con, x: int, y: int) -> bool:
    a, b = min(x, y), max(x, y)
    return bool(one(con, """SELECT 1 FROM penpal_never WHERE a = ? AND b = ? UNION ALL SELECT 1 FROM friendships WHERE a = ? AND b = ?
        UNION ALL SELECT 1 FROM blocks WHERE user_id = ? AND blocked_id = ? OR user_id = ? AND blocked_id = ?""", a, b, a, b, x, y, y, x))


def pair_hour(con) -> int:
    """The hourly batch (chores, 10:00-22:00 Almaty, until PAIR_UNTIL): with PAIR_MIN or more waiting who
    still may take part, a random order, each paired with the first after them they may meet. The rest wait for
    the next batch. Each pair draws two masks and is told by the bot (a template). Returns the pairs made."""
    local = now() + TZ
    if not PAIR_FIRST <= local % DAY // 3600 <= PAIR_LAST or now() >= PAIR_UNTIL:
        return 0
    made = 0
    with tx(con):
        if not _once(con, "penpal_hour", str(local // 3600)):
            return 0
        waiting = [r[0] for r in rows(con, "SELECT user_id FROM penpal_people WHERE waiting_since IS NOT NULL") if not _why(con, r[0])]
        if len(waiting) < PAIR_MIN:
            return 0
        secrets.SystemRandom().shuffle(waiting)
        free = set(waiting)
        for x in waiting:
            if x not in free:
                continue
            y = next((y for y in waiting if y != x and y in free and not _never(con, x, y)), None)
            if y is None:
                continue
            free -= {x, y}
            ma, mb = secrets.SystemRandom().sample(range(MASKS), 2)
            pid = con.execute("INSERT INTO penpal_pairs (a, b, a_mask, b_mask, created_at) VALUES (?, ?, ?, ?, ?)", (x, y, ma, mb, now())).lastrowid
            con.execute("INSERT OR IGNORE INTO penpal_never (a, b) VALUES (?, ?)", (min(x, y), max(x, y)))
            con.execute("UPDATE penpal_people SET waiting_since = NULL WHERE user_id IN (?, ?)", (x, y))
            for u in (x, y):
                notify(con, u, "penpal_paired", f"pp:{pid}")
            made += 1
    return made


def pushable(con, uid: int, kind: str, pid: int) -> bool:
    """The bot's look as a pen pal message goes: still my live pair (paired: and nothing written yet is no matter); the
    reveal's notice only while the question is open."""
    p = _pair(con, uid)
    return bool(p) and p["id"] == pid and not p["ended_at"] and not _why(con, uid) \
        and (kind != "penpal_reveal" or REVEAL and now() < REVEAL_AT and p[f"{_side(p, uid)}_reveal"] is None)


def reported_open(con, pid: int, uid: int) -> bool:
    return bool(one(con, f"SELECT 1 {_OPEN}{_NOT_MINE} AND id = ?", uid, pid))


def forget(con) -> None:
    """Nightly (daily.stats_day): the day's send counts; from SEASON_END every pair (their words cascade), the queue,
    consents, the never-again pairs, bans and reveal answers, except reported threads still open, kept REPORT_MAX after
    the report (their answers go)."""
    con.execute("DELETE FROM penpal_sends WHERE at <= ?", (now() - DAY,))
    if now() >= SEASON_END:
        con.execute("DELETE FROM penpal_pairs WHERE reported_at IS NULL OR done_at IS NOT NULL OR reported_at <= ?", (now() - REPORT_MAX,))
        con.execute("UPDATE penpal_pairs SET a_reveal = NULL, b_reveal = NULL WHERE a_reveal IS NOT NULL OR b_reveal IS NOT NULL")
        for t in ("penpal_people", "penpal_never", "penpal_bans"):
            con.execute(f"DELETE FROM {t}")
        # the bot's rows name a pair (pp:/pm:<pair>): who talked to whom goes with the pairs
        con.execute("DELETE FROM bot_outbox WHERE kind IN ('penpal_paired', 'penpal_msg', 'penpal_reveal')")
        con.execute("DELETE FROM bot_outbox WHERE kind = 'penpal_reported' AND CAST(substr(ref, 5) AS INTEGER) NOT IN (SELECT id FROM penpal_pairs)")


def too_young(con, uid: int, born: str | None) -> None:
    """A birthday under 18 saved: their yes to the reveal goes for good, whatever they write there later."""
    if born and born > _adult_born():
        con.execute("UPDATE penpal_pairs SET a_reveal = CASE WHEN a = ? THEN NULL ELSE a_reveal END, b_reveal = CASE WHEN b = ? THEN NULL ELSE b_reveal END WHERE a = ? OR b = ?",
                    (uid,) * 4)


def drop(con, uid: int) -> None:
    """uid can't take part any more (an app ban, an account going): their live pair ends as a leave ends one."""
    if (p := _pair(con, uid)) and not p["ended_at"]:
        _end(con, p, uid)


def gone(con, uid: int) -> None:
    """An account being deleted (account.delete_me, before its rows go): out of its pair as a leave (the other side sees
    "left"), and its words in a reported thread too. Its other rows go by deletion's lists; a pair keeps a NULL side."""
    drop(con, uid)
    con.execute("""DELETE FROM penpal_msgs WHERE id IN (SELECT m.id FROM penpal_msgs m JOIN penpal_pairs p ON p.id = m.pair_id
        WHERE p.a = ? AND m.from_a = 1 OR p.b = ? AND m.from_a = 0)""", (uid, uid))


from . import apple  # noqa: E402
from .tgcomments import _mods  # noqa: E402  (they import core, core imports this)
from .oversight import _mod  # noqa: E402
from .seats import notify, notify_staff  # noqa: E402
