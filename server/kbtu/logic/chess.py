"""KBTU chess: verified players, private challenges, timed matches and Elo.

SQLite is authoritative across workers. A move names the ply it was made on.
Clock deadlines are absolute milliseconds. A ranked result and both players'
Elo changes are recorded in the same transaction.
"""
from __future__ import annotations

import re
import secrets
import time
from typing import Literal

from Chessnut import Game
from Chessnut.game import InvalidMove

from ..db import tx
from . import core
from .core import ApiError, Viewer, one, rows
from .seats import notify

CONSENT = "chess1"
# Players who enrolled before this (Almaty 2026-12-04 16:00) agreed to friends-only challenges: strangers can't challenge them.
STRANGER_RELEASE = 1796382000
DEFAULT_CONTROL = "5+3"
PRESETS = ("1+0", "1+1", "2+1", "3+0", "3+2", "5+0", DEFAULT_CONTROL, "10+0", "15+10", "30+0")
RatingMode = Literal["bullet", "blitz", "rapid"]
MODES = ("bullet", "blitz", "rapid")
START_RATING = 800
SEARCH = 90
INVITE_LIFE = 86400
DECLINE_LIFE = 7 * 86400
GAME_LIFE = 30 * 86400
PAIR_RATED_DAILY = 3  # rated games a pair may play a day; later ones are unrated, so friends can't trade rating
GAME_NOTICES = ("chess_started", "chess_finished")
GAME_NOTICE_DAILY = 4
_TOURNAMENT_HISTORY = """(g.tournament_id IS NULL OR EXISTS (
    SELECT 1 FROM chess_tournament_games slot JOIN chess_tournaments t ON t.id = g.tournament_id
    WHERE slot.game_id = g.id AND t.expires_at > ?))"""
DRAW_GAP = 10  # plies between one side's draw offers
MOVE = re.compile(r"[a-h][1-8][a-h][1-8][qrbn]?")
BOARD_THEMES = ("sage", "slate")
CLUB_BOARD = "larpers"
ELIGIBLE = "u.banned_at IS NULL AND u.delete_at IS NULL AND s.manual = 0 AND NOT " + core.staff_sql()
BLOCKED = """EXISTS (SELECT 1 FROM blocks WHERE (user_id = ?1 AND blocked_id = u.id)
    OR (blocked_id = ?1 AND user_id = u.id))"""
PAIR = f"""JOIN students s ON s.user_id = u.id WHERE {ELIGIBLE} AND NOT {BLOCKED} AND u.id IN (?2, ?3)"""
FRIENDS = """EXISTS (SELECT 1 FROM friendships f WHERE f.a = MIN({a}, {b}) AND f.b = MAX({a}, {b}))"""
SEARCHABLE = "{u}.can_friend = 1 AND {u}.tg_username IS NOT NULL"
INVITE_ALLOWED = f"""({FRIENDS.format(a='i.from_id', b='i.to_id')} OR (i.via_search AND EXISTS (
    SELECT 1 FROM users recipient JOIN chess_players p ON p.user_id = recipient.id
    WHERE recipient.id = i.to_id AND {SEARCHABLE.format(u='recipient')} AND p.consent = '{CONSENT}'
    AND p.joined_at >= {STRANGER_RELEASE})))"""


def now_ms() -> int:
    return time.time_ns() // 1_000_000


def _student(con, v: Viewer) -> None:
    core.need_student(v)
    core.need_current_student(con, v)
    if not one(con, f"SELECT 1 FROM users u JOIN students s ON s.user_id = u.id WHERE u.id = ? AND {ELIGIBLE}", v.id):
        raise ApiError("need_student")


def _player(con, uid: int):
    return one(con, "SELECT * FROM chess_players WHERE user_id = ? AND consent = ?", uid, CONSENT)


def _rating(con, uid: int, mode: RatingMode):
    return one(con, "SELECT rating, played FROM chess_ratings WHERE user_id = ? AND mode = ?", uid, mode)


def _pair(con, a: int, b: int, friends: bool) -> bool:
    return a != b and one(con, "SELECT COUNT(*) FROM users u " + PAIR +
                          (f" AND (u.id = ?1 OR {FRIENDS.format(a='?1', b='u.id')})" if friends else ""), a, a, b)[0] == 2


def _person(p) -> dict:
    # The chess consent shares the display name and photo, without extra profile fields.
    public = core.person_ref(p)
    return {k: public[k] for k in ("id", "name", "avatar", "birthdayToday")} | {
        "i18n": {lang: {"name": words["name"]} for lang, words in public.get("i18n", {}).items() if "name" in words}
    }


def _invitations(con, uid: int, t: int, *, count=False, incoming=False):
    incoming = incoming or count
    person = "i.from_id" if incoming else "CASE WHEN i.to_id = ?1 THEN i.from_id ELSE i.to_id END"
    addressed = "i.to_id = ?1" if incoming else "(i.to_id = ?1 OR i.from_id = ?1)"
    select = "SELECT COUNT(*)" if count else f"SELECT {core.PERSON_COLS}, i.id AS invite, i.time_control, i.ranked, i.via_search, i.to_id = ?1 AS incoming"
    quiet = "AND NOT EXISTS (SELECT 1 FROM chess_invite_mutes m WHERE m.user_id = ?1 AND m.from_id = i.from_id)" if incoming else ""
    sql = f"""{select} FROM chess_invites i
        JOIN users u ON u.id = {person}
        JOIN students s ON s.user_id = u.id
        WHERE {addressed} AND i.status = 'pending' AND i.at > ?2
        AND {ELIGIBLE} AND {INVITE_ALLOWED} AND NOT {BLOCKED} {quiet}"""
    if count:
        return one(con, sql, uid, t - INVITE_LIFE)[0]
    return [{"id": r["invite"], "person": _person(r), "incoming": bool(r["incoming"]),
             "control": r["time_control"], "ranked": bool(r["ranked"]), "viaSearch": bool(r["via_search"])}
            for r in rows(con, sql + " ORDER BY i.at DESC, i.id DESC", uid, t - INVITE_LIFE)]


def invite_count(con, v: Viewer) -> int:
    return _invitations(con, v.id, core.now(), count=True) if v.student else 0


def challenges(con, v: Viewer) -> dict:
    """Only incoming, actionable invitations for the app-wide alert."""
    _student(con, v)
    invites = _invitations(con, v.id, core.now(), incoming=True)
    return {"invites": invites, "consent": CONSENT, "enrolled": bool(invites and _player(con, v.id))}


LARPERS_SLUG = "o.slug IN ('chesslarpers', 'chess_larpers', 'chess-larpers')"
LARPERS = f"""({LARPERS_SLUG}
    OR o.id = CAST((SELECT value FROM meta WHERE key = 'slug:chesslarpers') AS INTEGER))"""


def _larpers(con, uid: int):
    return one(con, f"""SELECT o.status, o.members_hidden
        FROM orgs o JOIN org_members m ON m.org_id = o.id
        WHERE m.user_id = ? AND o.kind = 'club' AND o.status != 'archived' AND {LARPERS}""", uid)


def _board_themes(con, uid: int) -> tuple[str, ...]:
    return (*BOARD_THEMES, CLUB_BOARD) if _larpers(con, uid) else BOARD_THEMES


def _board_theme(con, p) -> str:
    chosen = p["board_theme"]
    if chosen == CLUB_BOARD and chosen not in _board_themes(con, p["user_id"]):
        return BOARD_THEMES[0]
    return chosen


def lobby(con, v: Viewer) -> dict:
    _student(con, v)
    t = core.now()
    p = _player(con, v.id)
    active = p["active_game"] if p else None
    if active:
        r = _game_row(con, v.id, active)
        if not r or r["result"]:
            active = None
        elif r["deadline"] <= now_ms() or not _pair(con, r["white_id"], r["black_id"], False):
            with tx(con):
                current = _game_row(con, v.id, active)
                if current:
                    _tick(con, current, now_ms())
                p = _player(con, v.id)
            active = p["active_game"] if current and p else None
    latest = one(con, f"""SELECT g.id FROM (
        SELECT id, ended_at, tournament_id, black_id AS opponent FROM chess_games WHERE white_id = ?1 AND ended_at IS NOT NULL
        UNION ALL SELECT id, ended_at, tournament_id, white_id FROM chess_games WHERE black_id = ?1 AND ended_at IS NOT NULL
        ) g JOIN users u ON u.id = g.opponent JOIN students s ON s.user_id = u.id
        WHERE {ELIGIBLE} AND NOT {BLOCKED} AND g.ended_at > ?2 AND {_TOURNAMENT_HISTORY}
        ORDER BY g.id DESC LIMIT 1""", v.id, t - GAME_LIFE, t) if p else None
    searching = p["search_until"] if p else None
    themes = _board_themes(con, v.id)
    theme = p["board_theme"] if p and p["board_theme"] in themes else BOARD_THEMES[0]
    ratings = {mode: {"rating": START_RATING, "played": 0} for mode in MODES}
    if p:
        for r in rows(con, "SELECT mode, rating, played FROM chess_ratings WHERE user_id = ?", v.id):
            ratings[r["mode"]] = {"rating": r["rating"], "played": r["played"]}
    muted = [r[0] for r in rows(con, "SELECT from_id FROM chess_invite_mutes WHERE user_id = ?", v.id)]
    return {"consent": CONSENT, "enrolled": p is not None, "ratings": ratings, "muted": muted,
            "gameAlerts": bool(p and p["game_alerts"]),
            "searchUntil": searching if searching and searching > t else None, "active": active,
            "latest": latest[0] if latest else None, "invites": _invitations(con, v.id, t),
            "theme": theme, "themes": themes, "controls": PRESETS,
            "searchControl": p["search_control"] if searching and searching > t else None}


def standings(con, v: Viewer, offset: int, mode: RatingMode = "blitz") -> dict:
    ranked = f"""FROM chess_ratings r JOIN chess_players p ON p.user_id = r.user_id
        JOIN users u ON u.id = p.user_id JOIN students s ON s.user_id = u.id
        WHERE r.mode = ?3 AND r.played > 0 AND p.consent = ?2 AND {ELIGIBLE} AND NOT {BLOCKED}"""
    with tx(con, write=False):
        _student(con, v)
        page = rows(con, f"""SELECT {core.PERSON_COLS}, r.rating, r.played {ranked}
            ORDER BY r.rating DESC, r.played DESC, r.user_id LIMIT 51 OFFSET ?4""", v.id, CONSENT, mode, offset)
        me = one(con, f"SELECT r.rating, r.played {ranked} AND r.user_id = ?1", v.id, CONSENT, mode)
        mine = one(con, f"""SELECT COUNT(*) + 1 {ranked} AND (r.rating, r.played, -r.user_id) > (?4, ?5, -?1)""",
                   v.id, CONSENT, mode, me["rating"], me["played"])[0] if me else None
    return {"rows": [{"person": _person(r), "rating": r["rating"], "played": r["played"], "place": i}
                     for i, r in enumerate(page[:50], offset + 1)], "more": len(page) > 50, "place": mine}


def enroll(con, v: Viewer, consent: object) -> None:
    if consent != CONSENT:
        raise ApiError("bad_input", "consent")
    with tx(con):
        _student(con, v)
        con.execute("""INSERT INTO chess_players (user_id, consent, joined_at) VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET consent = excluded.consent, joined_at = excluded.joined_at
            WHERE chess_players.consent != excluded.consent""", (v.id, CONSENT, core.now()))


def set_theme(con, v: Viewer, theme: str) -> dict:
    with tx(con):
        _student(con, v)
        if not _player(con, v.id):
            raise ApiError("forbidden", "chess_consent")
        if theme not in _board_themes(con, v.id):
            raise ApiError("forbidden", "chess_theme")
        con.execute("UPDATE chess_players SET board_theme = ? WHERE user_id = ?", (theme, v.id))
    return lobby(con, v)


def set_game_alerts(con, v: Viewer, enabled: bool) -> None:
    with tx(con):
        _student(con, v)
        if not _player(con, v.id):
            raise ApiError("forbidden", "chess_consent")
        con.execute("UPDATE chess_players SET game_alerts = ? WHERE user_id = ?", (enabled, v.id))
        if not enabled:
            _drop_queued_game_alerts(con, v.id)


def _drop_queued_game_alerts(con, uid):
    con.execute("""UPDATE bot_outbox SET error = 'gone' WHERE user_id = ?
        AND kind IN (?, ?) AND sent_at IS NULL AND error IS NULL""", (uid, *GAME_NOTICES))


def _leave(con, uid: int) -> None:
    """Count an active ranked game and drop the player's challenges."""
    p = _player(con, uid)
    if p and p["active_game"]:
        r = one(con, "SELECT * FROM chess_games WHERE id = ? AND ? IN (white_id, black_id)", p["active_game"], uid)
        if r and r["ranked"] and r["ply"] >= 2:
            t = now_ms()
            if r["deadline"] <= t:
                _tick(con, r, t, check_pair=False)
            else:
                winner = "b" if r["white_id"] == uid else "w"
                _finish(con, _freeze(con, r, t), winner, "resign", t)
    con.execute("DELETE FROM chess_invites WHERE from_id = ?1 OR to_id = ?1", (uid,))


def gone(con, uid: int, *, account_deleted: bool = True) -> None:
    """Leaving Chess or deleting the account: erase the player, ratings, games and challenges with them.
    Mute choices stay until account deletion; a deleted account's hosted tournaments go too."""
    from . import chess_tournament
    chess_tournament.withdraw(con, uid, account_deleted=account_deleted)
    con.execute("""DELETE FROM bot_outbox WHERE kind = 'chess_invite' AND ref IN (
        SELECT 'ch:' || id FROM chess_invites WHERE from_id = ?1 OR to_id = ?1)""", (uid,))
    _leave(con, uid)
    # unsent alerts about these games die, but stay counted against the daily cap until the sweep
    con.execute("""UPDATE bot_outbox SET error = 'gone' WHERE kind IN (?, ?) AND sent_at IS NULL AND error IS NULL AND ref IN (
        SELECT 'cg:' || id FROM chess_games WHERE white_id = ?3
        UNION ALL SELECT 'cg:' || id FROM chess_games WHERE black_id = ?3)""", (*GAME_NOTICES, uid))
    con.execute("DELETE FROM chess_players WHERE user_id = ?", (uid,))  # ratings and games cascade


def withdraw(con, v: Viewer) -> None:
    """Leave Chess: the same erasure as account deletion (the policy's promise), so past opponents' history loses these games."""
    with tx(con):
        _student(con, v)
        gone(con, v.id, account_deleted=False)


def _ready(con, uid: int):
    p = _player(con, uid)
    if not p:
        raise ApiError("forbidden", "chess_consent")
    if p["active_game"]:
        r = _game_row(con, uid, p["active_game"])
        if not r:
            con.execute("UPDATE chess_players SET active_game = NULL WHERE user_id = ?", (uid,))
        elif not _tick(con, r, now_ms())["result"]:
            raise ApiError("conflict", "chess_playing")
    return _player(con, uid) if p["active_game"] else p


def _clock(control: str) -> tuple[int, int]:
    if not re.fullmatch(r"[1-9][0-9]{0,2}\+(0|[1-9][0-9]?)", control):
        raise ApiError("bad_input", "chess_control")
    minutes, increment = map(int, control.split("+"))
    if minutes > 120 or increment > 60:
        raise ApiError("bad_input", "chess_control")
    return minutes * 60_000, increment * 1000


def _rating_mode(control: str) -> RatingMode:
    base, increment = _clock(control)
    duration = base + increment * 40
    if duration < 180_000:
        return "bullet"
    return "blitz" if duration < 600_000 else "rapid"


def _start(con, a, b, ranked: bool, control: str, *, ordered: bool = False, friend_challenge: bool = False) -> int:
    w, b = (a, b) if ordered or secrets.randbits(1) else (b, a)
    t = now_ms()
    start, _ = _clock(control)
    if ranked and one(con, """SELECT COUNT(*) FROM chess_games WHERE ranked = 1 AND started_at > ?
            AND ((white_id = ?2 AND black_id = ?3) OR (white_id = ?3 AND black_id = ?2))""",
            t - 86_400_000, w["user_id"], b["user_id"])[0] >= PAIR_RATED_DAILY:
        ranked = False
    mode = _rating_mode(control) if ranked else "blitz"
    white_rating, black_rating = (_rating(con, p["user_id"], mode) if ranked else None for p in (w, b))
    gid = con.execute("""INSERT INTO chess_games
        (white_id, black_id, ranked, fen, white_ms, black_ms, deadline, started_at,
         white_rating, black_rating, white_theme, black_theme, time_control, rating_mode)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (w["user_id"], b["user_id"], int(ranked), Game.default_fen,
        start, start, t + start, t, white_rating["rating"] if white_rating else START_RATING,
        black_rating["rating"] if black_rating else START_RATING, _board_theme(con, w), _board_theme(con, b), control, mode)).lastrowid
    con.execute("UPDATE chess_players SET active_game = ?, search_until = NULL WHERE user_id IN (?, ?)",
                (gid, w["user_id"], b["user_id"]))
    if friend_challenge and _pair(con, w["user_id"], b["user_id"], True):
        _notify_game(con, gid, "chess_started", w["user_id"], b["user_id"])
    return gid


def queue(con, v: Viewer, search: bool, control: str = DEFAULT_CONTROL) -> dict:
    if search and control not in PRESETS:
        raise ApiError("bad_input", "chess_control")
    with tx(con):
        _student(con, v)
        p = _player(con, v.id)
        if not p:
            raise ApiError("forbidden", "chess_consent")
        if not search:
            con.execute("UPDATE chess_players SET search_until = NULL WHERE user_id = ?", (v.id,))
        elif not p["active_game"] or _tick(con, _game(con, v.id, p["active_game"]), now_ms())["result"]:
            p = _player(con, v.id) if p["active_game"] else p
            t = core.now()
            mode = _rating_mode(control)
            rating = _rating(con, v.id, mode)
            rival = one(con, f"""SELECT p.* FROM chess_players p JOIN users u ON u.id = p.user_id
                JOIN students s ON s.user_id = u.id LEFT JOIN chess_ratings r ON r.user_id = p.user_id AND r.mode = ?6
                WHERE p.search_until > ?2 AND p.active_game IS NULL
                AND u.id != ?1 AND p.consent = ?3 AND p.search_control = ?5 AND {ELIGIBLE} AND NOT {BLOCKED}
                ORDER BY ABS(COALESCE(r.rating, ?7) - ?4) > 200, p.search_until, ABS(COALESCE(r.rating, ?7) - ?4) LIMIT 1""",
                v.id, t, CONSENT, rating["rating"] if rating else START_RATING, control, mode, START_RATING)
            if rival:
                _start(con, p, rival, True, control)
            else:
                con.execute("UPDATE chess_players SET search_until = ?, search_control = ? WHERE user_id = ?",
                            (t + SEARCH, control, v.id))
    return lobby(con, v)


def set_invite_mute(con, v: Viewer, uid: int, muted: bool) -> dict:
    with tx(con):
        _student(con, v)
        if muted:
            if not (one(con, "SELECT 1 WHERE " + FRIENDS.format(a="?1", b="?2"), v.id, uid)
                    or one(con, "SELECT 1 FROM chess_invites WHERE from_id = ? AND to_id = ?", uid, v.id)
                    or one(con, "SELECT 1 FROM chess_invite_limits WHERE user_id = ? AND to_id = ?", uid, v.id)):
                raise ApiError("not_found")
            con.execute("INSERT OR IGNORE INTO chess_invite_mutes VALUES (?, ?)", (v.id, uid))
        else:
            con.execute("DELETE FROM chess_invite_mutes WHERE user_id = ? AND from_id = ?", (v.id, uid))
    return lobby(con, v)


def _invite_muted(con, uid: int, sender: int) -> bool:
    return one(con, "SELECT 1 FROM chess_invite_mutes WHERE user_id = ? AND from_id = ?", uid, sender) is not None


def invitation_sender(con, uid: int, iid: int) -> str | None:
    """Resolve the recipient's pending, unmuted challenge at delivery time."""
    sender = one(con, """SELECT from_id FROM chess_invites WHERE id = ? AND to_id = ?
        AND status = 'pending' AND at > ?""", iid, uid, core.now() - INVITE_LIFE)
    if not sender or _invite_muted(con, uid, sender[0]) or not _pair(con, uid, sender[0], True):
        return None
    person = one(con, core.PERSON + " WHERE u.id = ?", sender[0])
    return core.shown_name(person) if person else None


def _stranger_ok(con, uid: int) -> bool:
    p = _player(con, uid)
    return bool(p and p["joined_at"] >= STRANGER_RELEASE)


def _daily_invites(con, uid: int) -> None:
    if one(con, "SELECT COUNT(*) FROM chess_invite_limits WHERE user_id = ? AND at > ?", uid, core.now() - INVITE_LIFE)[0] >= 20:
        raise ApiError("rate_limited", "chess_invites")


def invite(con, v: Viewer, uid: int, control: str = DEFAULT_CONTROL, ranked: bool = False, username: str | None = None) -> dict:
    from .profiles import search_invite_attempt

    _student(con, v)
    # Sender-only checks first: a sender who can't challenge anyone must learn nothing about the target.
    with tx(con):
        _ready(con, v.id)
        _daily_invites(con, v.id)
    friend = one(con, "SELECT 1 WHERE " + FRIENDS.format(a="?1", b="?2"), v.id, uid)
    searching = username is not None or not friend
    if searching:
        # Commit even a missing, closed, mismatched or malformed target's attempt before validation.
        search_invite_attempt(con, v)
    _clock(control)
    with tx(con):
        _student(con, v)
        _ready(con, v.id)
        if not _pair(con, v.id, uid, False):
            raise ApiError("not_found", "chess_target")
        friend = one(con, "SELECT 1 WHERE " + FRIENDS.format(a="?1", b="?2"), v.id, uid)
        if not searching and not friend:
            # A friendship removed before this transaction cannot bypass the search allowance.
            raise ApiError("not_found", "chess_target")
        # Outside the friends list, require the exact handle the sender searched for.
        if searching or not friend:
            handle = (username or "").strip()
            if ranked or not re.fullmatch(r"@[A-Za-z0-9_]{4,32}", handle) or not one(
                    con, f"SELECT 1 FROM users u WHERE u.id = ? AND {SEARCHABLE.format(u='u')} AND lower(u.tg_username) = lower(?)",
                    uid, handle[1:]) or (not friend and (not _stranger_ok(con, uid) or _invite_muted(con, uid, v.id))):
                raise ApiError("not_found", "chess_target")
        t = core.now()
        if not friend and one(con, """SELECT 1 FROM chess_invite_limits
                WHERE user_id = ? AND to_id = ? AND declined_at > ?""", v.id, uid, t - DECLINE_LIFE):
            raise ApiError("not_found", "chess_target")
        pending = """i.status = 'pending' AND i.at > ?3
            AND ((i.from_id = ?1 AND i.to_id = ?2) OR (i.from_id = ?2 AND i.to_id = ?1))"""
        pair = (v.id, uid, t - INVITE_LIFE)
        found = one(con, f"SELECT i.from_id FROM chess_invites i WHERE {pending} AND {INVITE_ALLOWED}", *pair)
        if found and found["from_id"] != v.id:
            raise ApiError("conflict", "chess_incoming")
        if not found:
            _daily_invites(con, v.id)
            if (one(con, "SELECT 1 FROM chess_invite_limits WHERE user_id = ? AND to_id = ? AND at > ?",
                       v.id, uid, t - (INVITE_LIFE if searching or not friend else 120))
                or one(con, "SELECT 1 FROM chess_invites WHERE from_id = ? AND to_id = ? AND at > ?",
                       v.id, uid, t - (INVITE_LIFE if searching or not friend else 120))):
                raise ApiError("rate_limited", "chess_invites")
        if not found:
            # one bot message per friend a day: cancel and re-invite every 2 minutes must not become 20 DMs
            told = friend and one(con, "SELECT 1 FROM chess_invite_limits WHERE user_id = ? AND to_id = ? AND at > ?", v.id, uid, t - INVITE_LIFE)
            con.execute("INSERT INTO chess_invite_limits (user_id, to_id, at) VALUES (?, ?, ?)", (v.id, uid, t))
            # Close pending challenges that no longer apply before creating a new one for the pair.
            con.execute(f"UPDATE chess_invites AS i SET status = 'closed' WHERE {pending}", pair)
            iid = con.execute("""INSERT INTO chess_invites (from_id, to_id, at, status, time_control, ranked, via_search)
                VALUES (?, ?, ?, 'pending', ?, ?, ?)""", (v.id, uid, t, control, int(ranked), not friend)).lastrowid
            if friend and not told and not _invite_muted(con, uid, v.id):
                notify(con, uid, "chess_invite", f"ch:{iid}")
    return lobby(con, v)


def answer(con, v: Viewer, iid: int, action: str) -> dict:
    with tx(con):
        _student(con, v)
        col = "from_id" if action == "cancel" else "to_id"
        r = one(con, f"SELECT * FROM chess_invites WHERE id = ? AND {col} = ? AND status = 'pending' AND at > ?",
                iid, v.id, core.now() - INVITE_LIFE)
        if not r:
            raise ApiError("not_found")
        if action == "accept":
            if not _pair(con, v.id, r["from_id"], False) or not one(
                    con, f"SELECT 1 FROM chess_invites i WHERE i.id = ? AND {INVITE_ALLOWED}", iid):
                raise ApiError("not_found")
            _start(con, _ready(con, v.id), _ready(con, r["from_id"]), bool(r["ranked"]), r["time_control"],
                   friend_challenge=not r["via_search"])
        elif action == "decline" and (r["via_search"] or not one(
                con, "SELECT 1 WHERE " + FRIENDS.format(a="?1", b="?2"), r["from_id"], v.id)):
            con.execute("""UPDATE chess_invite_limits SET declined_at = ?
                WHERE user_id = ? AND to_id = ? AND at = ?""", (core.now(), r["from_id"], v.id, r["at"]))
        con.execute("UPDATE chess_invites SET status = 'closed' WHERE id = ?", (iid,))
    return lobby(con, v)


def _notify_game(con, gid: int, kind: str, white: int, black: int) -> None:
    ref = f"cg:{gid}"
    for uid in (white, black):
        p = _player(con, uid)
        if not p or not p["game_alerts"]:
            continue
        if kind == "chess_finished" and not one(con, """SELECT 1 FROM bot_outbox
            WHERE user_id = ? AND kind = 'chess_started' AND ref = ? AND error IS NULL""", uid, ref):
            continue
        if one(con, """SELECT COUNT(*) FROM bot_outbox WHERE user_id = ? AND kind IN (?, ?) AND send_after > ?""",
               uid, *GAME_NOTICES, core.now() - 86400)[0] < GAME_NOTICE_DAILY:
            notify(con, uid, kind, ref)


def history(con, v: Viewer, before: int) -> dict:
    _student(con, v)
    cutoff = core.now() - GAME_LIFE
    games = rows(con, f"""SELECT {core.PERSON_COLS}, g.id AS game, g.result, g.side, g.ended_at, g.time_control
        FROM (
            SELECT id, black_id AS opponent, result, 'w' AS side, ended_at, time_control, tournament_id FROM chess_games
                WHERE white_id = ?1 AND id < ?2 AND ended_at IS NOT NULL
            UNION ALL
            SELECT id, white_id, result, 'b', ended_at, time_control, tournament_id FROM chess_games
                WHERE black_id = ?1 AND id < ?2 AND ended_at IS NOT NULL
        ) g JOIN users u ON u.id = g.opponent JOIN students s ON s.user_id = u.id
        WHERE {ELIGIBLE} AND NOT {BLOCKED} AND g.ended_at > ?3 AND {_TOURNAMENT_HISTORY}
        ORDER BY g.id DESC LIMIT 21""", v.id, before, cutoff, core.now())
    return {"games": [{"id": r["game"], "opponent": _person(r), "result": r["result"], "side": r["side"],
                       "endedAt": r["ended_at"], "control": r["time_control"]} for r in games[:20]],
            "next": games[19]["game"] if len(games) > 20 else None}


def _available_game(con, gid: int):
    now = core.now()
    return one(con, f"""SELECT g.* FROM chess_games g
        WHERE g.id = ? AND (g.ended_at IS NULL OR g.ended_at > ?) AND {_TOURNAMENT_HISTORY}""", gid, now - GAME_LIFE, now)


def _game_row(con, uid: int, gid: int):
    r = _available_game(con, gid)
    return r if r and uid in (r["white_id"], r["black_id"]) else None


def game_notice_allowed(con, uid: int, gid: int, kind: str) -> bool:
    game = _game_row(con, uid, gid)
    p = _player(con, uid)
    if not game or not p or not p["game_alerts"] or not _pair(con, game["white_id"], game["black_id"], True):
        return False
    if kind == "chess_started":
        return game["result"] is None and game["deadline"] > now_ms()
    return (game["result"] not in (None, "aborted") and game["ended_at"] > core.now() - 86400
            and one(con, """SELECT 1 FROM bot_outbox WHERE user_id = ? AND kind = 'chess_started'
                AND ref = ? AND sent_at IS NOT NULL AND error IS NULL""", uid, f"cg:{gid}") is not None)


def _game(con, uid: int, gid: int):
    r = _game_row(con, uid, gid)
    if not r:
        raise ApiError("not_found")
    return r


def _elo_delta(r, result: str) -> int:
    score = {"w": 1, "b": 0, "draw": 0.5}[result]
    gap = max(-800, min(800, r["black_rating"] - r["white_rating"]))
    return round(32 * (score - 1 / (1 + 10 ** (gap / 400))))


def _finish(con, r, result: str, reason: str, t: int):
    delta = _elo_delta(r, result) if r["ranked"] and result != "aborted" else None
    finished = con.execute("""UPDATE chess_games SET result = ?, reason = ?, ended_at = ?, white_delta = ?,
        draw_by = NULL, version = version + 1 WHERE id = ? AND result IS NULL""",
        (result, reason, t // 1000, delta, r["id"])).rowcount
    if finished:
        from . import chess_tournament
        chess_tournament.record_result(con, r["id"], result, reason)
        if result != "aborted" and _pair(con, r["white_id"], r["black_id"], True):
            _notify_game(con, r["id"], "chess_finished", r["white_id"], r["black_id"])
    if finished and delta is not None:
        con.executemany("""INSERT INTO chess_ratings (user_id, mode, rating, played) VALUES (?, ?, ?, 1)
            ON CONFLICT(user_id, mode) DO UPDATE SET rating = chess_ratings.rating + excluded.rating - ?,
            played = chess_ratings.played + 1""",
            ((uid, r["rating_mode"], START_RATING + change, START_RATING)
             for uid, change in ((r["white_id"], delta), (r["black_id"], -delta))))
    con.execute("UPDATE chess_players SET active_game = NULL WHERE active_game = ?", (r["id"],))
    return one(con, "SELECT * FROM chess_games WHERE id = ?", r["id"])


def _can_mate(board: Game, side: str) -> bool:
    pieces = [(p if side == "w" else p.swapcase(), i)
              for i in range(64) if (p := board.board.get_piece(i)) != " "]
    ours = [p for p, _ in pieces if p.isupper() and p != "K"]
    if not ours:
        return False
    if set(ours) == {"N"}:
        return len(ours) > 1 or any(p in "prbn" for p, _ in pieces)
    if set(ours) == {"B"}:
        bishop_colors = {(i // 8 + i % 8) % 2 for p, i in pieces if p.lower() == "b"}
        return len(bishop_colors) > 1 or any(p.lower() in "pn" for p, _ in pieces)
    return True


def _tick(con, r, t: int, *, check_pair: bool = True):
    if r["result"]:
        return r
    if t >= r["deadline"]:
        t = r["deadline"]
        side = r["fen"].split()[1]
        winner = "b" if side == "w" else "w"
        clock = "white_ms" if side == "w" else "black_ms"
        con.execute(f"UPDATE chess_games SET {clock} = 0 WHERE id = ?", (r["id"],))
        if r["ply"] < 2:
            if r["tournament_id"] is not None:
                return _finish(con, r, winner, "flag", t)
            return _finish(con, r, "aborted", "no_start", t)
        if not _can_mate(Game(r["fen"]), winner):
            return _finish(con, r, "draw", "flag_draw", t)
        return _finish(con, r, winner, "flag", t)
    if check_pair and not _pair(con, r["white_id"], r["black_id"], False):
        # A block makes the match private immediately. After both players moved,
        # the player who ended contact forfeits any rated game.
        w, b = r["white_id"], r["black_id"]
        blockers = {p[0] for p in rows(con, """SELECT user_id FROM blocks
            WHERE (user_id = ?1 AND blocked_id = ?2) OR (user_id = ?2 AND blocked_id = ?1)""", w, b)}
        available = {p[0] for p in rows(con, f"""SELECT u.id FROM users u JOIN students s ON s.user_id = u.id
            WHERE u.id IN (?, ?) AND {ELIGIBLE}""", w, b)} - blockers
        if r["ranked"] and r["ply"] >= 2 and len(available) == 1:
            return _finish(con, _freeze(con, r, t), "w" if w in available else "b", "resign", t)
        return _finish(con, r, "aborted", "unavailable", t)
    return r


def _view(con, r, uid: int, *, spectator: bool = False) -> dict:
    side = "w" if spectator or uid == r["white_id"] else "b"
    allowed = _pair(con, r["white_id"], r["black_id"], False)
    if not allowed:
        raise ApiError("not_found")
    people = {p["id"]: _person(p) for p in rows(con, core.PERSON + " WHERE u.id IN (?, ?)", r["white_id"], r["black_id"])}
    if len(people) != 2:
        raise ApiError("not_found")
    own, rival, rival_id = ("white", "black", r["black_id"]) if side == "w" else ("black", "white", r["white_id"])
    rival_theme = r[f"{rival}_theme"]
    if rival_theme == CLUB_BOARD:
        club = _larpers(con, rival_id)
        if not club or club["members_hidden"] or club["status"] != "active":
            rival_theme = "slate"
    if spectator:
        for person in people.values():
            person.pop("birthdayToday", None)
    return {"id": r["id"], "version": r["version"], "fen": r["fen"], "side": side, "spectator": spectator,
            "white": people[r["white_id"]], "black": people[r["black_id"]],
            "whiteRating": None if spectator else r["white_rating"], "blackRating": None if spectator else r["black_rating"],
            "theme": "sage" if spectator else r[f"{own}_theme"], "opponentTheme": "sage" if spectator else rival_theme,
            # a spectator gets the clock relative to now only: no exact start or deadline beyond the watch consent
            "startedAt": 0 if spectator else r["started_at"],
            "tournament": r["tournament_id"] is not None,
            "ranked": bool(r["ranked"]), "control": r["time_control"], "whiteMs": r["white_ms"], "blackMs": r["black_ms"],
            "now": 0 if spectator else now_ms(), "deadline": (0 if r["result"] else max(0, r["deadline"] - now_ms())) if spectator else r["deadline"], "drawBy": None if spectator else r["draw_by"], "result": r["result"], "reason": r["reason"],
            "delta": r["white_delta"] * (1 if side == "w" else -1) if not spectator and r["white_delta"] is not None else None,
            "moves": [m[0] for m in rows(con, "SELECT move FROM chess_moves WHERE game_id = ? AND ply <= ? ORDER BY ply",
                                      r["id"], r["ply"])]}


def game(con, v: Viewer, gid: int, version: int | None) -> dict | None:
    _student(con, v)
    from . import chess_tournament

    def access():
        r = _available_game(con, gid)
        if not r:
            raise ApiError("not_found")
        spectator = v.id not in (r["white_id"], r["black_id"])
        if spectator and not chess_tournament.can_watch(con, r, v.id):
            raise ApiError("not_found")
        return r, spectator

    r, spectator = access()
    if not r["result"] and (r["deadline"] <= now_ms() or not _pair(con, r["white_id"], r["black_id"], False)):
        with tx(con):
            r, spectator = access()
            r = _tick(con, r, now_ms())
    if not _pair(con, r["white_id"], r["black_id"], False):
        raise ApiError("not_found")
    return None if r["version"] == version else _view(con, r, v.id, spectator=spectator)


def _move(con, r, uci: object, side: str, t: int):
    if not isinstance(uci, str) or not MOVE.fullmatch(uci):
        raise ApiError("bad_input", "chess_move")
    before = r["fen"]
    if before.split()[1] != side:
        raise ApiError("conflict", "chess_turn")
    board = Game(before)
    try:
        board.apply_move(uci)
    except InvalidMove:
        raise ApiError("bad_input", "chess_move") from None
    fen = str(board)
    position = fen.split()[:4]
    legal = board.get_moves()
    ep = position[3]
    if ep != "-" and not any(m[2:] == ep and m[0] != ep[0]
                             and board.board.get_piece(Game.xy2i(m[:2])).lower() == "p" for m in legal):
        position[3] = "-"
    key = " ".join(position)
    ply = r["ply"] + 1
    con.execute("INSERT INTO chess_moves (game_id, ply, move, position) VALUES (?, ?, ?, ?)", (r["id"], ply, uci, key))
    _, increment = _clock(r["time_control"])
    left = r["deadline"] - t + increment
    clock, other_clock = ("white_ms", "black_ms") if side == "w" else ("black_ms", "white_ms")
    con.execute(f"""UPDATE chess_games SET fen = ?, ply = ?, version = version + 1, {clock} = ?, deadline = ?,
        draw_by = CASE WHEN draw_by = ? THEN draw_by ELSE NULL END WHERE id = ?""",
        (fen, ply, left, t + r[other_clock], side, r["id"]))
    r = one(con, "SELECT * FROM chess_games WHERE id = ?", r["id"])
    if not legal:
        return _finish(con, r, side, "mate", t) if board.status == Game.CHECKMATE else _finish(con, r, "draw", "stalemate", t)
    if not (_can_mate(board, "w") or _can_mate(board, "b")):
        return _finish(con, r, "draw", "material", t)
    if board.state.ply >= 100:
        return _finish(con, r, "draw", "fifty", t)
    start = " ".join(Game.default_fen.split()[:4])
    if one(con, "SELECT COUNT(*) FROM chess_moves WHERE game_id = ? AND position = ?", r["id"], key)[0] + (key == start) >= 3:
        return _finish(con, r, "draw", "repetition", t)
    return r


def play(con, v: Viewer, gid: int, action: str, version: int, ply: int, uci: str | None) -> dict:
    with tx(con):
        _student(con, v)
        t = now_ms()
        r = _tick(con, _game(con, v.id, gid), t)
        # A move names its ply; resign stands whatever the board; a draw answer must see the current offer.
        fresh = r["ply"] == ply if action == "move" else action == "resign" or r["version"] == version
        if not r["result"] and not fresh and action in ("draw", "decline"):
            raise ApiError("conflict", "chess_stale")
        if not r["result"] and fresh:
            side = "w" if v.id == r["white_id"] else "b"
            other = "b" if side == "w" else "w"
            if action == "move":
                r = _move(con, r, uci, side, t)
            elif action == "resign":
                # Freeze the running clock at resignation, even off-turn.
                r = _freeze(con, r, t)
                if r["ply"] < 2:
                    if r["tournament_id"] is not None:
                        r = _finish(con, r, other, "resign", t)
                    else:
                        r = _finish(con, r, "aborted", "no_start", t)
                elif not _can_mate(Game(r["fen"]), other):
                    r = _finish(con, r, "draw", "material", t)
                else:
                    r = _finish(con, r, other, "resign", t)
            elif action == "draw":
                if r["draw_by"] == other:
                    r = _finish(con, _freeze(con, r, t), "draw", "agreement", t)
                elif r["ply"] >= 2 and r["draw_by"] is None:
                    last = r[f"{side}_draw_ply"]
                    if last is not None and r["ply"] - last < DRAW_GAP:
                        raise ApiError("conflict", "chess_draw_soon")
                    con.execute(f"UPDATE chess_games SET draw_by = ?, {side}_draw_ply = ply, version = version + 1 WHERE id = ?",
                                (side, gid))
                    r = _game(con, v.id, gid)
            elif r["draw_by"] == other:
                con.execute("UPDATE chess_games SET draw_by = NULL, version = version + 1 WHERE id = ?", (gid,))
                r = _game(con, v.id, gid)
    return _view(con, r, v.id)


def _freeze(con, r, t: int):
    clock = "white_ms" if r["fen"].split()[1] == "w" else "black_ms"
    con.execute(f"UPDATE chess_games SET {clock} = ? WHERE id = ?", (max(0, r["deadline"] - t), r["id"]))
    return r


def round_due(con) -> None:
    t = now_ms()
    if one(con, "SELECT 1 FROM chess_games WHERE deadline <= ? AND ended_at IS NULL LIMIT 1", t):
        with tx(con):
            for r in rows(con, "SELECT * FROM chess_games WHERE deadline <= ? AND ended_at IS NULL LIMIT 50", t):
                _tick(con, r, t)


def sweep(con) -> None:
    from . import chess_tournament
    t = core.now()
    with tx(con):
        con.execute("DELETE FROM chess_invites WHERE at <= ?", (t - INVITE_LIFE,))
        con.execute("DELETE FROM chess_invite_limits WHERE at <= ? AND (declined_at IS NULL OR declined_at <= ?)",
                    (t - INVITE_LIFE, t - DECLINE_LIFE))
        con.execute("DELETE FROM chess_search_attempts WHERE at <= ?", (t - INVITE_LIFE,))
        con.execute("UPDATE chess_players SET search_until = NULL WHERE search_until <= ?", (t,))
        chess_tournament.sweep(con, t)
        con.execute("DELETE FROM chess_games WHERE ended_at <= ?", (t - GAME_LIFE,))
        con.execute("DELETE FROM bot_outbox WHERE kind IN (?, ?) AND send_after <= ?", (*GAME_NOTICES, t - 86400))
