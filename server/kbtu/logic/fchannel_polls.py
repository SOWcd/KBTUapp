"""Two kinds of forum post: a poll and its votes, an ask for help and who is coming (fchannel.py is the map)."""
from __future__ import annotations

import json

from ..db import tx
from .core import ApiError, PERSON_COLS, Viewer, need_student, one, person_ref, rows
from .fchannel import _linky, _visible


# ---- polls: a post (its body the question) with 2-6 options, signed or anonymous. The AI reads the question and the
# options at once; its noise or ad refuses (no appeal: a moderator looks at every poll anyway); anything else waits for a
# moderator (owner, Nov 12). Out in the channel as the question, the options as lines, the signature; open for its
# days from then (closes_at, written once: a restore or a republish never reopens it). A vote is final and leaves two
# rows with no key between them (migration 266): I voted, and the option's count. The bars show to those who voted once
# POLL_SHOWN have, and to everyone once it closes; the author like anyone else. Not editable (votes would change meaning).
# ponytail: both rows land in one commit, so two reads of the database (two nightly backups, a watcher re-reading
# prod) around a lone vote can pair them; and deleting an account drops its "I voted" while the count stays, so one
# person who deletes and verifies again votes twice. Fine for forum polls; if a poll ever decides something, delay
# the count's write (random, hourly) and keep a keyed hash of the Microsoft identity until the poll closes.
POLL_DAYS = (1, 3, 7)
POLL_OPTIONS = (2, 6)
OPTION_MAX = 80
QUESTION_MAX = 300
POLLS_A_DAY = 1   # a student's polls in any 24 h, refused ones counted (rows kept their day: sweep)
POLL_SHOWN = 5    # fewer votes than this: only the total (one known voter's choice can't be read off the bars)
OPTION_MARK = "▫️ "  # each option's line in the channel


def _option(raw: object) -> str:
    """One option: one line, invisible characters out, spaces squeezed, no link."""
    s = " ".join("".join(c for c in raw if _visible(c)).split()) if isinstance(raw, str) else ""
    if not 1 <= len(s) <= OPTION_MAX:
        raise ApiError("bad_input", "poll")
    if _linky(s):
        raise ApiError("bad_input", "links")
    return s


def _poll_in(raw: object) -> tuple[list[str], int]:
    """A new poll's options and days, as the composer sends them: {"options": [...], "days": 1 | 3 | 7}."""
    opts, days = (raw.get("options"), raw.get("days")) if isinstance(raw, dict) else (None, None)
    if not isinstance(opts, list) or not POLL_OPTIONS[0] <= len(opts) <= POLL_OPTIONS[1] or type(days) is not int or days not in POLL_DAYS:
        raise ApiError("bad_input", "poll")
    out = [_option(o) for o in opts]
    if len({o.casefold() for o in out}) < len(out):
        raise ApiError("bad_input", "poll")
    return out, days


def _is_poll(con, pid: int) -> bool:
    return one(con, "SELECT 1 FROM fchan_polls WHERE post_id = ?", pid) is not None


def words(con, pid: int, body: str) -> str:
    """A post's words as the channel shows them (before the signature): a poll's options under its question. The one
    place they're put together: the send, the signature's rewrite, a lost send's match, a report's text."""
    q = one(con, "SELECT options FROM fchan_polls WHERE post_id = ?", pid)
    opts = json.loads(q[0]) if q else []
    return body + "".join(("\n\n" if i == 0 else "\n") + OPTION_MARK + o for i, o in enumerate(opts))


def _polls(con, v: Viewer, ids) -> dict[int, dict]:
    """The polls among these posts as cards show them (types.ts ChannelPoll), three queries for all of them. voted:
    whether I did (my choice stays on my device: nothing here knows it)."""
    ids = json.dumps(list(ids))
    polls = rows(con, "SELECT * FROM fchan_polls WHERE post_id IN (SELECT value FROM json_each(?))", ids)
    if not polls:
        return {}
    mine = {r[0] for r in rows(con, "SELECT post_id FROM fchan_voted WHERE user_id = ? AND post_id IN (SELECT value FROM json_each(?))", v.id, ids)}
    tally: dict[int, dict[int, int]] = {}
    for r in rows(con, "SELECT post_id, choice, n FROM fchan_tally WHERE post_id IN (SELECT value FROM json_each(?))", ids):
        tally.setdefault(r["post_id"], {})[r["choice"]] = r["n"]
    out = {}
    for q in polls:
        opts, got = json.loads(q["options"]), tally.get(q["post_id"], {})
        total = sum(got.values())
        closed = q["closes_at"] is not None and q["closes_at"] <= core.now()
        shown = closed or q["post_id"] in mine and total >= POLL_SHOWN
        out[q["post_id"]] = {"options": opts, "days": q["days"], "closes": q["closes_at"], "closed": closed,
                             "voted": q["post_id"] in mine, "total": total, "counts": [got.get(i, 0) for i in range(len(opts))] if shown else None}
    return out


def vote(con, v: Viewer, pid: int, choice: object) -> dict:
    """My vote on a poll live in the channel and still open: final (a second one: conflict), counted with no account
    on it. The poll as my card shows it now."""
    need_student(v)
    if type(choice) is not int or not 0 <= choice < POLL_OPTIONS[1] or not 0 < pid < 1 << 63:
        raise ApiError("bad_input")
    with tx(con):
        core.need_current_student(con, v)
        q = one(con, """SELECT q.options, q.closes_at FROM fchan_polls q JOIN fchan_posts p ON p.id = q.post_id
            WHERE q.post_id = ? AND p.status = 'live' AND p.tg_msg > 0""", pid)
        if not q:
            raise ApiError("not_found")
        if q["closes_at"] is None or q["closes_at"] <= core.now():
            raise ApiError("conflict", "closed")
        if choice >= len(json.loads(q["options"])):
            raise ApiError("bad_input")
        if not con.execute("INSERT OR IGNORE INTO fchan_voted (post_id, user_id) VALUES (?, ?)", (pid, v.id)).rowcount:
            raise ApiError("conflict", "voted")
        con.execute("""INSERT INTO fchan_tally (post_id, choice, n) VALUES (?, ?, 1)
            ON CONFLICT (post_id, choice) DO UPDATE SET n = n + 1""", (pid, choice))
        return _polls(con, v, [pid])[pid]


def _poll_closes(con, pid: int) -> None:
    """Out in the channel: its days start now, once."""
    con.execute("UPDATE fchan_polls SET closes_at = COALESCE(closes_at, ? + days * 86400) WHERE post_id = ?", (core.now(), pid))


def _poll_off(con, pid: int) -> None:
    """A poll's words and votes, with its post's words (a refusal, the author's delete); the row stays for the day's cap."""
    con.execute("UPDATE fchan_polls SET options = '[]' WHERE post_id = ?", (pid,))
    con.execute("DELETE FROM fchan_voted WHERE post_id = ?", (pid,))
    con.execute("DELETE FROM fchan_tally WHERE post_id = ?", (pid,))


HELP_HOURS = (1, 3, 6, 12, 24)  # how long an ask for help stays up, the author's pick (the app offers 3 h first)


def _coming(con, v: Viewer, ps) -> dict[int, dict]:
    """Each ask for help's side: until when, how many said "I'm coming", whether I did; and to its author alone, who
    (newest first). One query for the counts of all of them, one for the people under my own."""
    if not ps:
        return {}
    ids = json.dumps([p["id"] for p in ps])
    got = {r["post_id"]: r for r in rows(con, """SELECT post_id, COUNT(*) n, MAX(user_id = ?) me FROM fchan_coming
        WHERE post_id IN (SELECT value FROM json_each(?)) GROUP BY post_id""", v.id, ids)}
    who: dict[int, list[dict]] = {}
    mine = [p["id"] for p in ps if p["user_id"] == v.id]
    if mine:
        # a block either way hides the two from each other (forum.block): never a face here, only the count
        for r in rows(con, f"""SELECT c.post_id, {PERSON_COLS} FROM fchan_coming c JOIN users u ON u.id = c.user_id
                LEFT JOIN students s ON s.user_id = u.id WHERE c.post_id IN (SELECT value FROM json_each(?))
                AND NOT EXISTS (SELECT 1 FROM blocks b WHERE b.user_id = ? AND b.blocked_id = c.user_id OR b.user_id = c.user_id AND b.blocked_id = ?)
                ORDER BY c.at DESC""", json.dumps(mine), v.id, v.id):
            who.setdefault(r["post_id"], []).append(person_ref(r))
    out = {}
    for p in ps:
        r = got.get(p["id"])
        out[p["id"]] = {"until": p["help_until"], "coming": r["n"] if r else 0, "me": bool(r and r["me"]),
                        **({"who": who.get(p["id"], [])} if p["user_id"] == v.id else {})}
    return out


def set_coming(con, v: Viewer, pid: int, coming: object) -> dict:
    """I'm coming (or not after all) to an ask for help: a verified student, someone else's, live in the channel and
    still up. Its author sees who; everyone else only how many."""
    need_student(v)
    if not isinstance(coming, bool) or not 0 < pid < 1 << 63:
        raise ApiError("bad_input")
    with tx(con):
        core.need_current_student(con, v)
        p = one(con, "SELECT user_id FROM fchan_posts WHERE id = ? AND status = 'live' AND tg_msg > 0 AND help_until > ?", pid, core.now())
        if not p:
            raise ApiError("not_found")
        if p["user_id"] == v.id:
            raise ApiError("bad_input", "own")
        if coming and one(con, "SELECT 1 FROM blocks WHERE user_id = ? AND blocked_id = ? OR user_id = ? AND blocked_id = ?", v.id, p["user_id"], p["user_id"], v.id):
            raise ApiError("not_found")  # blocked either way: as if it weren't there (a block is quiet; taking one back still works)
        if coming:
            con.execute("INSERT INTO fchan_coming (post_id, user_id, at) VALUES (?, ?, ?) ON CONFLICT DO NOTHING", (pid, v.id, core.now()))
        else:
            con.execute("DELETE FROM fchan_coming WHERE post_id = ? AND user_id = ?", (pid, v.id))
        return {"coming": one(con, "SELECT COUNT(*) FROM fchan_coming WHERE post_id = ?", pid)[0], "me": coming}


def _expired(p) -> bool:
    return p["help_until"] is not None and p["help_until"] <= core.now()


def expire_help(con) -> None:
    """Asks for help whose time is up: taken down as their author would (out of the channel, the words wiped), and
    who came forgotten (a taken-down one keeps its row for the moderators, never the list; a 'lost' send too, which may
    sit in the channel unmatched: found() needs its words, a moderator settles it). Every round: a read first, so a
    quiet round takes no write lock."""
    due = rows(con, """SELECT id FROM fchan_posts WHERE help_until <= ? AND (status IN ('held', 'live') AND COALESCE(why, '') != 'lost'
        OR id IN (SELECT post_id FROM fchan_coming))""", core.now())
    if not due:
        return
    with tx(con):
        for (pid,) in due:
            con.execute("DELETE FROM fchan_coming WHERE post_id = ?", (pid,))
            p = one(con, """SELECT * FROM fchan_posts WHERE id = ? AND status IN ('held', 'live') AND COALESCE(why, '') != 'lost'
                AND help_until <= ?""", pid, core.now())
            if p:
                _wipe(con, p)


# the other domains' and the sibling files', imported last: each needs the other's names only when a function runs
from . import core  # noqa: E402
from .fchannel_post import _wipe  # noqa: E402
