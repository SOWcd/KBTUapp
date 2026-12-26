"""Chess games, split from chess: the board, clocks, moves, results with Elo, and the rounds that end late games.
Time is chess.now_ms(), read through chess so one clock serves every part."""
from __future__ import annotations

from Chessnut import Game
from Chessnut.game import InvalidMove

from ..db import tx
from . import chess, core
from .core import ApiError, Viewer, one, rows
from .seats import notify
from .chess import (CLUB_BOARD, DECLINE_LIFE, DRAW_GAP, ELIGIBLE, GAME_LIFE, GAME_NOTICES, GAME_NOTICE_DAILY, INVITE_LIFE,
    MOVE, START_RATING, _TOURNAMENT_HISTORY, _clock, _larpers, _pair, _person, _player, _student)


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
        return game["result"] is None and game["deadline"] > chess.now_ms()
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
            "now": 0 if spectator else chess.now_ms(), "deadline": (0 if r["result"] else max(0, r["deadline"] - chess.now_ms())) if spectator else r["deadline"], "drawBy": None if spectator else r["draw_by"], "result": r["result"], "reason": r["reason"],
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
    if not r["result"] and (r["deadline"] <= chess.now_ms() or not _pair(con, r["white_id"], r["black_id"], False)):
        with tx(con):
            r, spectator = access()
            r = _tick(con, r, chess.now_ms())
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
        t = chess.now_ms()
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
    t = chess.now_ms()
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
