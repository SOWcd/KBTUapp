"""KBTU chess: verified players, private challenges, timed matches and Elo.

SQLite is authoritative across workers. A move names the ply it was made on.
Clock deadlines are absolute milliseconds. A ranked result and both players'
Elo changes are recorded in the same transaction.

Challenges live in chess_invites.py, games in chess_game.py; both are re-exported at the end.
"""
from __future__ import annotations

import re
import secrets
import time
from typing import Literal

from Chessnut import Game

from ..db import tx
from . import core
from .core import ApiError, Viewer, one, rows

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


def _free(con, uid: int, p):
    """The player's row with a finished or vanished (expired tournament) active game let go; None while a game is on."""
    if not p["active_game"]:
        return p
    r = _game_row(con, uid, p["active_game"])
    if not r:
        con.execute("UPDATE chess_players SET active_game = NULL WHERE user_id = ?", (uid,))
    elif not _tick(con, r, now_ms())["result"]:
        return None
    return _player(con, uid)


def _ready(con, uid: int):
    p = _player(con, uid)
    if not p:
        raise ApiError("forbidden", "chess_consent")
    p = _free(con, uid, p)
    if p is None:
        raise ApiError("conflict", "chess_playing")
    return p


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
        elif p := _free(con, v.id, p):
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


# the parts beside this module, re-exported: callers keep using chess.<name>
from .chess_game import (  # noqa: E402,F401
    _notify_game, _available_game, _game_row, game_notice_allowed, _game, _elo_delta, _finish, _can_mate, _tick,
    _view, game, _move, play, _freeze, round_due, sweep,
)
from .chess_invites import (  # noqa: E402,F401
    set_invite_mute, _invite_muted, invitation_sender, _stranger_ok, _daily_invites, invite, answer,
)
