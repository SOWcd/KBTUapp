"""A chess tournament under way, split from chess_tournament: the board and standings, rounds and ties advancing,
players' ready checks, forfeits and recorded results."""
from __future__ import annotations

from collections import defaultdict
from itertools import combinations

from ..db import tx
from . import chess, core
from .core import ApiError, one, rows
from .chess_tournament import (ARCHIVE_LIFE, MAX_OPEN_LIFE, READY_SECONDS, TIE_CONTROL, _entrants, _fixture, _get, _legs,
    _manage, _round_robin, detail)


def _board(con, tid):
    matches = [dict(r, games=[]) for r in rows(con, """SELECT * FROM chess_tournament_matches
        WHERE tournament_id = ? ORDER BY COALESCE(tie_id, 0), round, slot""", tid)]
    by_id = {m["id"]: m for m in matches}
    for g in rows(con, """SELECT g.*, c.ended_at FROM chess_tournament_games g
        JOIN chess_tournament_matches m ON m.id = g.match_id LEFT JOIN chess_games c ON c.id = g.game_id
        WHERE m.tournament_id = ? ORDER BY g.leg""", tid):
        by_id[g["match_id"]]["games"].append(g)
    return matches


def _score(match):
    a = b = 0
    for g in match["games"]:
        if g["result"] == "draw":
            a += 1
            b += 1
        elif g["result"] in ("w", "b"):
            if (g["result"] == "w") == (g["leg"] % 2 == 1):
                a += 2
            else:
                b += 2
    return a, b


def _finished(match):
    return bool(match["games"]) and all(g["result"] for g in match["games"])


def _ranking(people, matches):
    """Points and wins are counted in half-points. Head-to-head applies only to a complete tied group."""
    points = dict.fromkeys(people, 0)
    wins = dict.fromkeys(people, 0)
    meetings = {}
    for m in matches:
        a, b = m["a"], m["b"]
        pa, pb = _score(m)
        if a in points:
            points[a] += pa
        if b in points:
            points[b] += pb
        for g in m["games"]:
            if g["result"] in ("w", "b"):
                winner = a if (g["result"] == "w") == (g["leg"] % 2 == 1) else b
                if winner in wins:
                    wins[winner] += 1
        if _finished(m):
            meetings[a, b], meetings[b, a] = pa, pb
    groups = []
    by_points = defaultdict(list)
    for uid in people:
        by_points[points[uid]].append(uid)
    for score in sorted(by_points, reverse=True):
        tied = by_points[score]
        complete = all((a, b) in meetings for a, b in combinations(tied, 2))
        keys = defaultdict(list)
        for a in tied:
            head = sum(meetings[a, b] for b in tied if b != a) if complete else 0
            keys[head, wins[a]].append(a)
        groups.extend(keys[key] for key in sorted(keys, reverse=True))
    return groups, points, wins


def _ties(con, tid):
    outcome = defaultdict(list)
    for row in rows(con, "SELECT * FROM chess_tournament_ties WHERE tournament_id = ? ORDER BY id", tid):
        outcome[row["target"]].append(row)
    return outcome


def _round_result(people, matches, ties):
    main = [m for m in matches if not m["tie_id"]]
    groups, points, wins = _ranking(people, main)
    if not main or not all(m["done"] or _finished(m) for m in main) or not groups:
        return groups, points, wins, None, False
    after = 0
    for tie in ties:
        additional = [m for m in matches if m["tie_id"] == tie["id"]]
        if not all(m["done"] or _finished(m) for m in additional):
            return groups, points, wins, None, False
        ranks, _, _ = _ranking(groups[0], additional)
        groups = ranks + groups[1:]
        after = tie["id"]
    need = {"target": 0, "after": after, "players": groups[0]} if len(groups[0]) > 1 else None
    return groups, points, wins, need, need is None


def _match_result(match, matches, ties):
    if not _finished(match):
        return None, None, False
    current = match
    after = 0
    for tie in ties:
        current = next(m for m in matches if m["tie_id"] == tie["id"])
        after = tie["id"]
    if current["done"]:
        return current["winner"], None, True
    if not _finished(current):
        return None, None, False
    a, b = _score(current)
    if a != b:
        return (current["a"] if a > b else current["b"]), None, True
    return None, {"target": match["id"], "after": after, "players": [match["a"], match["b"]]}, False


def _close(con, tid, state):
    now = core.now()
    con.execute("""UPDATE chess_tournaments SET state = ?, finished_at = ?, expires_at = ?
        WHERE id = ? AND state = 'running' AND expires_at > ?""", (state, now, now + ARCHIVE_LIFE, tid, now))


def _touch(con, tid):
    now = core.now()
    con.execute("""UPDATE chess_tournaments SET expires_at = MIN(?, created_at + ?)
        WHERE id = ? AND state = 'running' AND expires_at > ?""", (now + ARCHIVE_LIFE, MAX_OPEN_LIFE, tid, now))


def _advance(con, t):
    tid = t["id"]
    matches = _board(con, tid)
    ties = _ties(con, tid)
    entrants = set(_entrants(con, tid))
    if not entrants:
        _close(con, tid, "cancelled")
        return
    if t["format"] == "round_robin":
        _, _, _, _, finished = _round_result(sorted(entrants), matches, ties[0])
    else:
        main = [m for m in matches if not m["tie_id"]]
        earlier = {(m["round"], m["slot"]): m for m in main}
        for m in main:
            if m["done"]:
                continue
            if m["round"] > 1 and not m["games"]:
                prev = [earlier[m["round"] - 1, 2 * m["slot"] - offset] for offset in (1, 0)]
                if not all(x["done"] for x in prev):
                    continue
                a, b = (x["winner"] if x["winner"] in entrants else None for x in prev)
                m.update(a=a, b=b)
                con.execute("UPDATE chess_tournament_matches SET a = ?, b = ? WHERE id = ?", (a, b, m["id"]))
                if a and b:
                    _legs(con, m["id"], t["knockout_legs"] or t["legs"])
            winner, _, resolved = _match_result(m, matches, ties[m["id"]])
            if not m["a"] or not m["b"]:
                winner = m["a"] or m["b"]
                m["done"] = True
            elif resolved:
                m["done"] = True
            if m["done"]:
                m["winner"] = winner
                con.execute("UPDATE chess_tournament_matches SET done = 1, winner = ? WHERE id = ?", (winner, m["id"]))
        finished = bool(main and main[-1]["done"])
    if finished:
        _close(con, tid, "finished")


def tie_break(con, v, code, target, after):
    with tx(con):
        chess._student(con, v)
        t = _get(con, code)
        _manage(con, v, t)
        tid = t["id"]
        existing = one(con, "SELECT id FROM chess_tournament_ties WHERE tournament_id = ? AND target = ? AND previous = ?",
                       tid, target, after)
        if existing:
            tie = existing["id"]
        else:
            matches = _board(con, tid)
            ties = _ties(con, tid)
            if t["state"] != "running":
                raise ApiError("closed")
            if t["format"] == "round_robin" and target == 0:
                _, _, _, need, _ = _round_result(_entrants(con, tid), matches, ties[0])
            else:
                match = next((m for m in matches if m["id"] == target and not m["tie_id"] and not m["done"]), None)
                _, need, _ = _match_result(match, matches, ties[target]) if t["format"] == "knockout" and match else (None, None, False)
            if not need or need["after"] != after:
                raise ApiError("conflict", "chess_tournament_tie")
            people = need["players"]
            control, legs = (TIE_CONTROL, 2) if len(people) == 2 else (t["control"], 1)
            tie = con.execute("""INSERT INTO chess_tournament_ties (tournament_id, target, previous, control, legs)
                VALUES (?, ?, ?, ?, ?)""", (tid, target, after, control, legs)).lastrowid
            if legs == 2:
                _fixture(con, tid, tie, 1, 1, *people, legs)
            else:
                _round_robin(con, tid, people, legs, tie)
            _touch(con, tid)
    return {"tie": tie, "tournament": detail(con, v, code)}


def _slot(con, tid, gid):
    s = one(con, """SELECT g.*, m.a, m.b, m.done, m.tie_id, t.control AS tie_control
        FROM chess_tournament_games g JOIN chess_tournament_matches m ON m.id = g.match_id
        LEFT JOIN chess_tournament_ties t ON t.id = m.tie_id
        WHERE g.id = ? AND m.tournament_id = ?""", gid, tid)
    if not s:
        raise ApiError("not_found")
    return s


def ready(con, v, code, gid, watch: bool):
    with tx(con):
        chess._student(con, v)
        t = _get(con, code)
        s = _slot(con, t["id"], gid)
        if v.id not in (s["a"], s["b"]) or not all((s["a"], s["b"])):
            raise ApiError("not_found")
        if s["game_id"]:
            if not chess._pair(con, s["a"], s["b"], False):
                raise ApiError("not_found")
            return {"game": s["game_id"]}
        if t["state"] != "running" or s["result"] or s["done"] or one(con, """SELECT 1
            FROM chess_tournament_games WHERE match_id = ? AND leg < ? AND result IS NULL""", s["match_id"], s["leg"]):
            raise ApiError("closed")
        if not chess._pair(con, s["a"], s["b"], False):
            _unavailable(con, t, s["match_id"], s["a"], s["b"])
            return {"game": None}
        col, other = ("a_ready", "b_ready") if v.id == s["a"] else ("b_ready", "a_ready")
        now = core.now()
        watch_col = "a_watch" if v.id == s["a"] else "b_watch"
        con.execute(f"UPDATE chess_tournament_games SET {col} = ?, {watch_col} = ? WHERE id = ?", (now, watch, gid))
        if (s[other] or 0) <= now - READY_SECONDS:
            return {"game": None}
        a, b = (chess._ready(con, s[k]) for k in ("a", "b"))
        white, black = (a, b) if s["leg"] % 2 == 1 else (b, a)
        game = chess._start(con, white, black, False, s["tie_control"] or t["control"], ordered=True)
        con.execute("UPDATE chess_games SET tournament_id = ? WHERE id = ?", (t["id"], game))
        con.execute("UPDATE chess_tournament_games SET game_id = ? WHERE id = ?", (game, gid))
        _touch(con, t["id"])
        return {"game": game}


def _forfeit(con, mid, a, winner):
    con.execute("UPDATE chess_tournament_matches SET done = 1, winner = ? WHERE id = ? AND NOT done", (winner, mid))
    first = "void" if winner is None else "w" if winner == a else "b"
    second = {"void": "void", "w": "b", "b": "w"}[first]
    con.execute("""UPDATE chess_tournament_games SET result = CASE leg % 2 WHEN 1 THEN ? ELSE ? END
        WHERE match_id = ? AND result IS NULL""", (first, second, mid))


def _unavailable(con, t, mid, a, b):
    """A player who left Chess, was banned or blocked the other forfeits; both gone: the board is void."""
    available = {r[0] for r in rows(con, f"""SELECT u.id FROM users u JOIN students s ON s.user_id = u.id
        JOIN chess_players p ON p.user_id = u.id WHERE u.id IN (?1, ?2) AND {chess.ELIGIBLE}
        AND p.consent = ?3 AND NOT EXISTS (SELECT 1 FROM blocks WHERE user_id = u.id AND blocked_id IN (?1, ?2))""",
        a, b, chess.CONSENT)}
    _forfeit(con, mid, a, next(iter(available)) if len(available) == 1 else None)
    if t["state"] == "running":
        _advance(con, t)


def record_result(con, gid, result, reason):
    """The chess engine calls this in the same transaction as it records a result."""
    game = one(con, """SELECT t.*, m.id AS match_id, m.a, m.b FROM chess_tournament_games g
        JOIN chess_tournament_matches m ON m.id = g.match_id JOIN chess_tournaments t ON t.id = m.tournament_id
        WHERE g.game_id = ? AND g.result IS NULL AND NOT m.done AND t.expires_at > ?""", gid, core.now())
    if not game:
        return
    if result == "aborted":
        if reason == "unavailable":
            _unavailable(con, game, game["match_id"], game["a"], game["b"])
        else:
            con.execute("""UPDATE chess_tournament_games SET game_id = NULL, a_ready = NULL, b_ready = NULL,
                a_watch = 0, b_watch = 0 WHERE game_id = ?""", (gid,))
        return
    con.execute("UPDATE chess_tournament_games SET result = ? WHERE game_id = ?", (result, gid))
    if game["state"] == "running":
        _touch(con, game["id"])
        _advance(con, game)
