"""Chess Larpers registration, fixtures and tie-breaks. All mutations use the chess database transaction."""
from __future__ import annotations

from collections import defaultdict
from itertools import combinations
from secrets import SystemRandom, token_urlsafe

from ..db import tx
from . import chess, core
from .core import ApiError, one, rows

JOIN_CONSENT = "chess_tournament1"
TIE_CONTROL = "3+2"
READY_SECONDS = 120
MAX_KNOCKOUT_LEGS = 10
ARCHIVE_LIFE = 30 * 86400


def _club(con):
    clubs = rows(con, f"""SELECT o.id FROM orgs o
        WHERE o.kind = 'club' AND o.status = 'active' AND {chess.LARPERS_SLUG}""")
    if clubs:
        return clubs[0]["id"] if len(clubs) == 1 else None
    legacy = rows(con, """SELECT id FROM orgs WHERE kind = 'club' AND status = 'active'
        AND lower(trim(name)) = 'chess larpers'""")
    alias = one(con, "SELECT CAST(value AS INTEGER) FROM meta WHERE key = 'slug:chesslarpers'")
    return legacy[0]["id"] if len(legacy) == 1 and alias and alias[0] == legacy[0]["id"] else None


def _role_title(role):
    source = role["src"]
    return role[f"name_{source}"] if source in ("en", "kk") and role[f"name_{source}"] else role["name"]


def privileged_title(con, oid, title):
    return title.strip().casefold() in ("tech lead", "head of tournaments") and _club(con) == oid


def privileged_role(con, oid, role):
    return privileged_title(con, oid, _role_title(role))


def organizer(con, uid: int):
    oid = _club(con)
    if oid is not None:
        if one(con, "SELECT 1 FROM org_members WHERE org_id = ? AND user_id = ? AND role = 'president'", oid, uid):
            return oid
        role = one(con, """SELECT r.* FROM org_members m
            JOIN org_roles r ON r.id = m.role_id AND r.org_id = m.org_id
            WHERE m.org_id = ? AND m.user_id = ?""", oid, uid)
        if role and privileged_role(con, oid, role):
            title = _role_title(role).strip().casefold()
            if sum(_role_title(r).strip().casefold() == title for r in rows(con, "SELECT * FROM org_roles WHERE org_id = ?", oid)) == 1:
                return oid
    return None


def _get(con, code: str):
    row = one(con, "SELECT * FROM chess_tournaments WHERE code = ?", code)
    if not row:
        raise ApiError("not_found")
    return row


def _manage(con, v, tournament):
    if tournament["created_by"] != v.id or organizer(con, v.id) != tournament["org_id"]:
        raise ApiError("forbidden")


def share_code(con, v, tid: int):
    chess._student(con, v)
    row = one(con, "SELECT * FROM chess_tournaments WHERE id = ?", tid)
    if not row:
        raise ApiError("not_found")
    _manage(con, v, row)
    return row["code"]


def listing(con, v):
    chess._student(con, v)
    return {"canCreate": organizer(con, v.id) is not None,
            "items": [dict(r) for r in rows(con, """SELECT t.code, t.name, t.format, t.state
                FROM chess_tournaments t LEFT JOIN chess_tournament_entries e ON e.tournament_id = t.id AND e.user_id = ?1
                WHERE t.created_by = ?1 OR e.user_id IS NOT NULL ORDER BY t.id DESC LIMIT 50""", v.id)]}


def create(con, v, name: str, format: str, capacity: int, control: str, legs: int, invited: list[tuple[int, str | None]]):
    name = " ".join(name.split())
    if not name or len(name) > 80 or not 2 <= capacity <= 32 or len(invited) > 32:
        raise ApiError("bad_input")
    if not 1 <= legs <= (MAX_KNOCKOUT_LEGS if format == "knockout" else 2):
        raise ApiError("bad_input")
    chess._clock(control)
    with tx(con):
        chess._student(con, v)
        org = organizer(con, v.id)
        if org is None:
            raise ApiError("forbidden")
        invitees = set()
        for uid, username in invited:
            if not chess._pair(con, v.id, uid, False) or not (chess._pair(con, v.id, uid, True) or username and one(
                    con, "SELECT 1 FROM users WHERE id = ? AND can_friend = 1 AND lower(tg_username) = lower(?)",
                    uid, username.lstrip("@"))):
                raise ApiError("not_found")
            invitees.add(uid)
        code = token_urlsafe(15)
        tid = con.execute("""INSERT INTO chess_tournaments
            (org_id, created_by, code, name, format, capacity, control, legs, created_at, knockout_legs)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (org, v.id, code, name, format, capacity, control, min(legs, 2),
                                                       core.now(), legs if legs > 2 else None)).lastrowid
        con.executemany("INSERT INTO chess_tournament_entries VALUES (?, ?, 'invited', NULL)",
                        ((tid, uid) for uid in invitees))
    return detail(con, v, code)


def apply(con, v, code: str, consent: str):
    with tx(con):
        chess._student(con, v)
        t = _get(con, code)
        if t["state"] != "open":
            raise ApiError("closed")
        if t["created_by"] and t["created_by"] != v.id and not chess._pair(con, t["created_by"], v.id, False):
            raise ApiError("not_found")
        if consent != JOIN_CONSENT:
            raise ApiError("bad_input", "chess_tournament_consent")
        if not chess._player(con, v.id):
            raise ApiError("forbidden", "chess_consent")
        con.execute("""INSERT INTO chess_tournament_entries VALUES (?, ?, 'pending', ?)
            ON CONFLICT(tournament_id, user_id) DO UPDATE SET status = 'pending', consent_at = excluded.consent_at
            WHERE status = 'invited'""", (t["id"], v.id, core.now()))
    return detail(con, v, code)


def decide(con, v, code: str, uid: int, accept: bool):
    with tx(con):
        chess._student(con, v)
        t = _get(con, code)
        _manage(con, v, t)
        if t["state"] != "open":
            raise ApiError("closed")
        e = one(con, "SELECT status FROM chess_tournament_entries WHERE tournament_id = ? AND user_id = ?", t["id"], uid)
        target = "confirmed" if accept else "declined"
        if not e or e["status"] not in ("pending", target):
            raise ApiError("not_found")
        if e["status"] == "pending":
            if uid != v.id and not chess._pair(con, v.id, uid, False):
                raise ApiError("not_found")
            if accept:
                if not chess._player(con, uid):
                    raise ApiError("forbidden", "chess_consent")
                if len(_entrants(con, t["id"])) >= t["capacity"]:
                    raise ApiError("conflict", "chess_tournament_full")
            con.execute("UPDATE chess_tournament_entries SET status = ? WHERE tournament_id = ? AND user_id = ?",
                        (target, t["id"], uid))
    return detail(con, v, code)


def _entrants(con, tid: int):
    return [r[0] for r in rows(con, """SELECT user_id FROM chess_tournament_entries
        WHERE tournament_id = ? AND status = 'confirmed' ORDER BY user_id""", tid)]


def _legs(con, match, count):
    con.executemany("INSERT INTO chess_tournament_games (match_id, leg) VALUES (?, ?)",
                    ((match, leg) for leg in range(1, count + 1)))


def _fixture(con, tid, tie, round_no, slot, a=None, b=None, legs=0):
    mid = con.execute("""INSERT INTO chess_tournament_matches (tournament_id, tie_id, round, slot, a, b)
        VALUES (?, ?, ?, ?, ?, ?)""", (tid, tie, round_no, slot, a, b)).lastrowid
    if a and b:
        _legs(con, mid, legs)
    return mid


def _round_robin(con, tid, people, legs, tie=None):
    rotation = list(people)
    if len(rotation) % 2:
        rotation.append(None)
    for round_no in range(1, len(rotation)):
        for i, (a, b) in enumerate(zip(rotation[:len(rotation)//2], reversed(rotation[len(rotation)//2:]))):
            if a and b:
                if (round_no + i) % 2:
                    a, b = b, a
                _fixture(con, tid, tie, round_no, i + 1, a, b, legs)
        rotation.insert(1, rotation.pop())


def _knockout(con, tid, people, legs):
    count = 1 << (len(people) - 1).bit_length()
    for i in range(count // 2):
        j = count - 1 - i
        b = people[j] if j < len(people) else None
        mid = _fixture(con, tid, None, 1, i + 1, people[i], b, legs)
        if b is None:
            con.execute("UPDATE chess_tournament_matches SET done = 1, winner = a WHERE id = ?", (mid,))
    round_no = 2
    count //= 4
    while count:
        for slot in range(1, count + 1):
            _fixture(con, tid, None, round_no, slot)
        round_no += 1
        count //= 2


def start(con, v, code):
    with tx(con):
        chess._student(con, v)
        t = _get(con, code)
        _manage(con, v, t)
        if t["state"] == "open":
            people = _entrants(con, t["id"])
            if len(people) < 2:
                raise ApiError("conflict", "chess_tournament_players")
            confirmed = "SELECT user_id FROM chess_tournament_entries WHERE tournament_id = ?1 AND status = 'confirmed'"
            eligible = one(con, f"""SELECT COUNT(*) FROM chess_players p JOIN users u ON u.id = p.user_id
                JOIN students s ON s.user_id = u.id
                WHERE {chess.ELIGIBLE} AND p.consent = ?2 AND p.user_id IN ({confirmed})""", t["id"], chess.CONSENT)[0]
            if eligible != len(people):
                raise ApiError("forbidden", "chess_consent")
            if one(con, f"SELECT 1 FROM blocks WHERE user_id IN ({confirmed}) AND blocked_id IN ({confirmed}) LIMIT 1", t["id"]):
                raise ApiError("conflict", "chess_tournament_pair")
            SystemRandom().shuffle(people)
            con.execute("UPDATE chess_tournaments SET state = 'running' WHERE id = ?", (t["id"],))
            schedule = _round_robin if t["format"] == "round_robin" else _knockout
            schedule(con, t["id"], people, t["knockout_legs"] or t["legs"])
            _advance(con, t)
    return detail(con, v, code)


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


def _advance(con, t):
    tid = t["id"]
    matches = _board(con, tid)
    ties = _ties(con, tid)
    entrants = set(_entrants(con, tid))
    if not entrants:
        con.execute("UPDATE chess_tournaments SET state = 'cancelled', finished_at = ? WHERE id = ?", (core.now(), tid))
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
        con.execute("UPDATE chess_tournaments SET state = 'finished', finished_at = ? WHERE id = ? AND state = 'running'", (core.now(), tid))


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
        con.execute("UPDATE chess_tournament_games SET game_id = ? WHERE id = ?", (game, gid))
        return {"game": game}


def _forfeit(con, mid, a, winner):
    con.execute("UPDATE chess_tournament_matches SET done = 1, winner = ? WHERE id = ? AND NOT done", (winner, mid))
    first = "void" if winner is None else "w" if winner == a else "b"
    second = {"void": "void", "w": "b", "b": "w"}[first]
    con.execute("""UPDATE chess_tournament_games SET result = CASE leg % 2 WHEN 1 THEN ? ELSE ? END
        WHERE match_id = ? AND result IS NULL""", (first, second, mid))


def _unavailable(con, t, mid, a, b):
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
        WHERE g.game_id = ? AND g.result IS NULL AND NOT m.done""", gid)
    if not game:
        return
    if result == "aborted":
        if reason == "unavailable":
            _unavailable(con, game, game["match_id"], game["a"], game["b"])
        else:
            con.execute("""UPDATE chess_tournament_games SET game_id = NULL, a_ready = NULL, b_ready = NULL WHERE game_id = ?""", (gid,))
        return
    con.execute("UPDATE chess_tournament_games SET result = ? WHERE game_id = ?", (result, gid))
    if game["state"] == "running":
        _advance(con, game)


def is_tournament_game(con, gid):
    return one(con, "SELECT 1 FROM chess_tournament_games WHERE game_id = ?", gid) is not None


def withdraw(con, uid, *, account_deleted=False):
    """A departing player forfeits pending fixtures, releasing an active clock and vacant bracket slots."""
    con.execute("""UPDATE chess_tournament_games SET a_watch = 0, b_watch = 0
        WHERE game_id IN (SELECT id FROM chess_games WHERE white_id = ?1 UNION ALL
            SELECT id FROM chess_games WHERE black_id = ?1) AND (a_watch OR b_watch)""", (uid,))
    if account_deleted:
        con.execute("""UPDATE chess_tournaments SET state = 'cancelled', finished_at = ?
            WHERE created_by = ? AND state IN ('open', 'running')""", (core.now(), uid))
    tournaments = rows(con, """SELECT t.* FROM chess_tournaments t JOIN chess_tournament_entries e ON e.tournament_id = t.id
        WHERE e.user_id = ? AND e.status = 'confirmed' AND t.state != 'finished'""", uid)
    active = one(con, """SELECT c.* FROM chess_games c JOIN chess_players p ON p.active_game = c.id
        JOIN chess_tournament_games g ON g.game_id = c.id WHERE p.user_id = ? AND c.result IS NULL""", uid)
    for t in tournaments:
        tid = t["id"]
        con.execute("UPDATE chess_tournament_entries SET status = 'declined' WHERE tournament_id = ? AND user_id = ?", (tid, uid))
        for m in rows(con, """SELECT id, a, b FROM chess_tournament_matches
            WHERE tournament_id = ? AND ? IN (a, b) AND NOT done""", tid, uid):
            _forfeit(con, m["id"], m["a"], m["b"] if m["a"] == uid else m["a"])
        if t["state"] == "running":
            _advance(con, t)
    if active:
        now = chess.now_ms()
        winner = "b" if active["white_id"] == uid else "w"
        chess._finish(con, chess._freeze(con, active, now), winner, "resign", now)


def can_watch(con, r, uid):
    t = one(con, """SELECT t.id, t.created_by, t.org_id FROM chess_tournament_games g
        JOIN chess_tournament_matches m ON m.id = g.match_id JOIN chess_tournaments t ON t.id = m.tournament_id
        WHERE g.game_id = ? AND g.a_watch AND g.b_watch""", r["id"])
    if not t:
        return False
    enrolled = one(con, """SELECT 1 FROM chess_tournament_entries
        WHERE tournament_id = ? AND user_id = ? AND status = 'confirmed'""", t["id"], uid)
    return bool(enrolled or t["created_by"] == uid and organizer(con, uid) == t["org_id"]) and all(
        chess._pair(con, uid, player, False) for player in (r["white_id"], r["black_id"]))


def save_accuracy(con, v, gid, accuracy):
    with tx(con):
        chess._student(con, v)
        r = one(con, """SELECT c.white_id, c.black_id FROM chess_games c
            JOIN chess_tournament_games g ON g.game_id = c.id AND g.result IN ('w', 'b', 'draw')
            WHERE c.id = ? AND c.ply >= 2 AND ? IN (c.white_id, c.black_id)""", gid, v.id)
        if not r or not chess._pair(con, r["white_id"], r["black_id"], False):
            raise ApiError("not_found")
        col = "white_accuracy" if v.id == r["white_id"] else "black_accuracy"
        con.execute(f"UPDATE chess_tournament_games SET {col} = ? WHERE game_id = ? AND {col} IS NULL", (accuracy, gid))


def _visible_people(con, v, ids):
    if not ids:
        return {}
    marks = ",".join("?" for _ in ids)
    profiles = rows(con, core.PERSON + f""" WHERE u.id IN ({marks})
        AND u.banned_at IS NULL AND u.delete_at IS NULL AND NOT EXISTS (SELECT 1 FROM blocks
        WHERE (user_id = u.id AND blocked_id = ?) OR (user_id = ? AND blocked_id = u.id))""", *ids, v.id, v.id)
    return {p["id"]: {key: value for key, value in chess._person(p).items() if key != "birthdayToday"} for p in profiles}


# The fixture retains the result, scores and accuracy after its replay is removed.
_ARCHIVE_GAMES = """SELECT g.game_id FROM chess_tournament_games g
    JOIN chess_tournament_matches m ON m.id = g.match_id
    JOIN chess_tournaments t ON t.id = m.tournament_id
    WHERE g.game_id IS NOT NULL"""


def clear_archive(con, v, code):
    with tx(con):
        chess._student(con, v)
        t = _get(con, code)
        _manage(con, v, t)
        con.execute(f"""DELETE FROM chess_games WHERE ended_at IS NOT NULL
            AND id IN ({_ARCHIVE_GAMES} AND t.id = ?)""", (t["id"],))
    return detail(con, v, code)


def sweep_archive(con, now):
    con.execute(f"""DELETE FROM chess_games WHERE ended_at IS NOT NULL
        AND id IN ({_ARCHIVE_GAMES} AND t.finished_at <= ?)""", (now - ARCHIVE_LIFE,))


def detail(con, v, code):
    chess._student(con, v)
    t = _get(con, code)
    tid = t["id"]
    managing = t["created_by"] == v.id and organizer(con, v.id) == t["org_id"]
    people = _entrants(con, tid)
    mine = one(con, "SELECT status FROM chess_tournament_entries WHERE tournament_id = ? AND user_id = ?", tid, v.id)
    out = {"id": tid, "code": code, "name": t["name"], "state": t["state"], "format": t["format"], "capacity": t["capacity"],
           "control": t["control"], "legs": t["knockout_legs"] or t["legs"], "confirmed": len(people), "manage": managing,
           "recordings": 0, "archiveExpiresAt": None,
           "mine": mine[0] if mine else None, "consent": JOIN_CONSENT, "enrolled": chess._player(con, v.id) is not None,
           "entries": [], "players": [], "matches": [], "ties": [], "tieRequests": [], "standings": [], "winner": None}
    if not managing and v.id not in people:
        return out
    entries = rows(con, "SELECT user_id, status FROM chess_tournament_entries WHERE tournament_id = ? ORDER BY user_id", tid) if managing else []
    visible = _visible_people(con, v, set(people) | {e["user_id"] for e in entries})
    out["entries"] = [{"person": visible[e["user_id"]], "status": e["status"]} for e in entries if e["user_id"] in visible]
    out["players"] = [visible[uid] for uid in people if uid in visible]
    matches = _board(con, tid)
    out["recordings"] = sum(g["ended_at"] is not None for m in matches for g in m["games"])
    if t["finished_at"] is not None and out["recordings"]:
        out["archiveExpiresAt"] = t["finished_at"] + ARCHIVE_LIFE
    ties = _ties(con, tid)
    if t["format"] == "round_robin":
        ranks, points, wins, need, finished = _round_result(people, matches, ties[0])
        if need and managing:
            out["tieRequests"].append({**need, "players": [uid for uid in need["players"] if uid in visible]})
        if finished:
            out["winner"] = ranks[0][0] if ranks[0][0] in visible else None
    else:
        ranks, points, wins = [[uid for uid in people]], {}, {}
        for match in matches:
            if match["tie_id"] or match["done"]:
                continue
            _, need, _ = _match_result(match, matches, ties[match["id"]])
            if need and managing:
                out["tieRequests"].append({**need, "players": [uid for uid in need["players"] if uid in visible]})
        main = [m for m in matches if not m["tie_id"]]
        if main and main[-1]["done"] and main[-1]["winner"] in visible:
            out["winner"] = main[-1]["winner"]
    accuracy = defaultdict(list)
    now = core.now()
    for m in matches:
        a, b = m["a"], m["b"]
        games = []
        for g in m["games"]:
            white, black = (a, b) if g["leg"] % 2 == 1 else (b, a)
            for uid, field in ((white, "white_accuracy"), (black, "black_accuracy")):
                if g[field] is not None and g['result'] != 'void':
                    accuracy[uid].append(g[field])
            mine = v.id in (a, b) and bool(a and b)
            my_game = mine and a in visible and b in visible
            watch = not mine and a in visible and b in visible and g["a_watch"] and g["b_watch"]
            games.append({"id": g["id"], "leg": g["leg"], "result": g["result"],
                          "game": g["game_id"] if my_game or watch else None, "watch": bool(watch),
                          "white": white if white in visible else None, "black": black if black in visible else None,
                          "active": bool(g["game_id"] and not g["result"]),
                          "canReady": mine and t["state"] == "running" and not g["result"] and not m["done"]
                                      and not g["game_id"] and all(p["result"] for p in games),
                          "ready": mine and (g["a_ready" if v.id == a else "b_ready"] or 0) > now - READY_SECONDS})
        out["matches"].append({"id": m["id"], "round": m["round"], "slot": m["slot"], "tie": m["tie_id"],
                               "a": a if a in visible else None, "b": b if b in visible else None,
                               "winner": m["winner"] if m["winner"] in visible else None, "done": bool(m["done"]),
                               "score": [p / 2 for p in _score(m)], "games": games})
    out["ties"] = sorted(({"id": t["id"], "target": t["target"], "control": t["control"], "legs": t["legs"]}
                          for seq in ties.values() for t in seq), key=lambda t: t["id"])
    place = 1
    for group in ranks:
        for uid in group:
            if uid not in visible:
                continue
            scores = accuracy[uid]
            out["standings"].append({"person": visible[uid], "place": place if t["format"] == "round_robin" and matches else None,
                                     "points": points.get(uid, 0) / 2, "wins": wins.get(uid, 0),
                                     "accuracy": sum(scores)/len(scores) if scores else None, "analyzed": len(scores)})
        place += len(group)
    return out
