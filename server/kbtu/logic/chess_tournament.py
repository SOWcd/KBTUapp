"""Chess Larpers registration, fixtures and tie-breaks. All mutations use the chess database transaction.
A tournament under way (board, rounds, ready checks, results) lives in chess_tournament_play.py, re-exported at the end."""
from __future__ import annotations

from secrets import SystemRandom, token_urlsafe

from ..db import tx
from . import chess, core
from .core import ApiError, one, rows

JOIN_CONSENT = "chess_tournament1"
TIE_CONTROL = "3+2"
READY_SECONDS = 120
MAX_KNOCKOUT_LEGS = 10
ARCHIVE_LIFE = 30 * 86400
MAX_OPEN_LIFE = 90 * 86400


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
    row = one(con, "SELECT * FROM chess_tournaments WHERE code = ? AND expires_at > ?", code, core.now())
    if not row:
        raise ApiError("not_found")
    return row


def _manages(con, uid, tournament):
    """Any current organizer of the club manages its tournaments, so a creator's lost role strands nothing."""
    return organizer(con, uid) == tournament["org_id"]


def _manage(con, v, tournament):
    if not _manages(con, v.id, tournament):
        raise ApiError("forbidden")


def share_code(con, v, tid: int):
    chess._student(con, v)
    row = one(con, "SELECT * FROM chess_tournaments WHERE id = ? AND expires_at > ?", tid, core.now())
    if not row:
        raise ApiError("not_found")
    _manage(con, v, row)
    return row["code"]


def listing(con, v):
    chess._student(con, v)
    org = organizer(con, v.id)
    return {"canCreate": org is not None,
            "items": [dict(r) for r in rows(con, """SELECT t.code, t.name, t.format, t.state
                FROM chess_tournaments t LEFT JOIN chess_tournament_entries e ON e.tournament_id = t.id AND e.user_id = ?1
                WHERE (t.org_id = ?3 OR e.user_id IS NOT NULL) AND t.expires_at > ?2
                ORDER BY t.id DESC LIMIT 50""", v.id, core.now(), org)]}


def create(con, v, name: str, format: str, capacity: int, control: str, legs: int):
    name = " ".join(name.split())
    if not name or len(name) > 80 or not 2 <= capacity <= 32:
        raise ApiError("bad_input")
    if not 1 <= legs <= (MAX_KNOCKOUT_LEGS if format == "knockout" else 2):
        raise ApiError("bad_input")
    chess._clock(control)
    with tx(con):
        chess._student(con, v)
        org = organizer(con, v.id)
        if org is None:
            raise ApiError("forbidden")
        code = token_urlsafe(15)
        now = core.now()
        con.execute("""INSERT INTO chess_tournaments
            (org_id, created_by, code, name, format, capacity, control, legs, created_at, knockout_legs, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (org, v.id, code, name, format, capacity, control, min(legs, 2),
                                                          now, legs if legs > 2 else None, now + ARCHIVE_LIFE))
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
            ON CONFLICT(tournament_id, user_id) DO NOTHING""", (t["id"], v.id, core.now()))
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
        if not e or e["status"] not in ("pending", target) and (accept or e["status"] != "confirmed"):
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
            _touch(con, t["id"])
            schedule = _round_robin if t["format"] == "round_robin" else _knockout
            schedule(con, t["id"], people, t["knockout_legs"] or t["legs"])
            _advance(con, t)
    return detail(con, v, code)


def _erase_entry(con, t, uid):
    tid = t["id"]
    if not con.execute("DELETE FROM chess_tournament_entries WHERE tournament_id = ? AND user_id = ?", (tid, uid)).rowcount:
        return
    affected = "SELECT id FROM chess_tournament_matches WHERE tournament_id = ?1 AND ?2 IN (a, b)"
    con.execute("DELETE FROM chess_games WHERE tournament_id = ? AND ? IN (white_id, black_id)", (tid, uid))
    con.execute(f"DELETE FROM chess_tournament_games WHERE match_id IN ({affected})", (tid, uid))
    # A bracket keeps its shape. Remove played results and marks of readiness with the player.
    # An unfinished pairing can advance the remaining entrant as a bye.
    con.execute(f"""UPDATE chess_tournament_matches SET
        winner = CASE WHEN NOT done AND tie_id IS NULL AND ?3 THEN CASE WHEN a = ?2 THEN b ELSE a END
                      WHEN winner = ?2 THEN NULL ELSE winner END,
        a = NULLIF(a, ?2), b = NULLIF(b, ?2), done = 1
        WHERE id IN ({affected})""", (tid, uid, t["format"] == "knockout"))
    if t["state"] == "running":
        _advance(con, t)


def leave(con, v, code):
    with tx(con):
        chess._student(con, v)
        _erase_entry(con, _get(con, code), v.id)
    return detail(con, v, code)


def withdraw(con, uid, *, account_deleted=False):
    if account_deleted:
        con.execute("DELETE FROM chess_tournaments WHERE created_by = ?", (uid,))
    for t in rows(con, """SELECT t.* FROM chess_tournaments t JOIN chess_tournament_entries e ON e.tournament_id = t.id
        WHERE e.user_id = ?""", uid):
        _erase_entry(con, t, uid)


def can_watch(con, r, uid):
    t = one(con, """SELECT t.id, t.created_by, t.org_id FROM chess_tournament_games g
        JOIN chess_tournament_matches m ON m.id = g.match_id JOIN chess_tournaments t ON t.id = m.tournament_id
        WHERE g.game_id = ? AND g.a_watch AND g.b_watch AND t.expires_at > ?""", r["id"], core.now())
    if not t:
        return False
    enrolled = one(con, """SELECT 1 FROM chess_tournament_entries
        WHERE tournament_id = ? AND user_id = ? AND status = 'confirmed'""", t["id"], uid)
    return bool(enrolled or _manages(con, uid, t)) and all(
        chess._pair(con, uid, player, False) for player in (r["white_id"], r["black_id"]))


def _visible_people(con, v, ids):
    if not ids:
        return {}
    marks = ",".join("?" for _ in ids)
    profiles = rows(con, core.PERSON + f""" WHERE u.id IN ({marks})
        AND u.banned_at IS NULL AND u.delete_at IS NULL AND NOT EXISTS (SELECT 1 FROM blocks
        WHERE (user_id = u.id AND blocked_id = ?) OR (user_id = ? AND blocked_id = u.id))""", *ids, v.id, v.id)
    return {p["id"]: {key: value for key, value in chess._person(p).items() if key != "birthdayToday"} for p in profiles}


def clear_archive(con, v, code):
    with tx(con):
        chess._student(con, v)
        t = _get(con, code)
        _manage(con, v, t)
        con.execute("DELETE FROM chess_games WHERE tournament_id = ? AND ended_at IS NOT NULL", (t["id"],))
    return detail(con, v, code)


def sweep(con, now):
    con.execute("DELETE FROM chess_tournaments WHERE expires_at <= ?", (now,))


def detail(con, v, code):
    chess._student(con, v)
    t = _get(con, code)
    tid = t["id"]
    managing = _manages(con, v.id, t)
    people = _entrants(con, tid)
    mine = one(con, "SELECT status FROM chess_tournament_entries WHERE tournament_id = ? AND user_id = ?", tid, v.id)
    out = {"id": tid, "code": code, "name": t["name"], "state": t["state"], "format": t["format"], "capacity": t["capacity"],
           "control": t["control"], "legs": t["knockout_legs"] or t["legs"], "confirmed": len(people), "manage": managing,
           "recordings": 0, "expiresAt": t["expires_at"],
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
    ties = _ties(con, tid)
    if t["format"] == "round_robin":
        ranks, points, wins, need, finished = _round_result(people, matches, ties[0])
        if need and managing and t["state"] == "running":
            out["tieRequests"].append({**need, "players": [uid for uid in need["players"] if uid in visible]})
        if finished:
            out["winner"] = ranks[0][0] if ranks[0][0] in visible else None
    else:
        ranks, points, wins = [[uid for uid in people]], {}, {}
        for match in matches:
            if match["tie_id"] or match["done"]:
                continue
            _, need, _ = _match_result(match, matches, ties[match["id"]])
            if need and managing and t["state"] == "running":
                out["tieRequests"].append({**need, "players": [uid for uid in need["players"] if uid in visible]})
        main = [m for m in matches if not m["tie_id"]]
        if main and main[-1]["done"] and main[-1]["a"] and main[-1]["b"] and main[-1]["winner"] in visible:
            out["winner"] = main[-1]["winner"]
    now = core.now()
    for m in matches:
        a, b = m["a"], m["b"]
        games = []
        for g in m["games"]:
            white, black = (a, b) if g["leg"] % 2 == 1 else (b, a)
            mine = v.id in (a, b) and bool(a and b)
            my_game = mine and a in visible and b in visible
            watch = not mine and a in visible and b in visible and g["a_watch"] and g["b_watch"]
            games.append({"id": g["id"], "leg": g["leg"], "result": g["result"],
                          "game": g["game_id"] if my_game or watch else None, "watch": bool(watch),
                          "white": white if white in visible else None, "black": black if black in visible else None,
                          "active": bool(g["game_id"] and not g["result"]),
                          # from mine, not my_game: a hidden opponent (blocked, banned, leaving) forfeits on the tap
                          "canReady": mine and t["state"] == "running" and not g["result"] and not m["done"]
                                      and not g["game_id"] and all(p["result"] for p in games),
                          "ready": my_game and (g["a_ready" if v.id == a else "b_ready"] or 0) > now - READY_SECONDS})
        out["matches"].append({"id": m["id"], "round": m["round"], "slot": m["slot"], "tie": m["tie_id"],
                               "a": a if a in visible else None, "b": b if b in visible else None,
                               # one-sided (a bye or an erased player): no result, so a withdrawn opponent's loss stays unpublished
                               "winner": m["winner"] if a and b and m["winner"] in visible else None, "done": bool(m["done"]),
                               "score": [p / 2 for p in _score(m)], "games": games})
    out["ties"] = sorted(({"id": t["id"], "target": t["target"], "control": t["control"], "legs": t["legs"]}
                          for seq in ties.values() for t in seq), key=lambda t: t["id"])
    place = 1
    for group in ranks:
        for uid in group:
            if uid not in visible:
                continue
            out["standings"].append({"person": visible[uid], "place": place if t["format"] == "round_robin" and matches else None,
                                     "points": points.get(uid, 0) / 2, "wins": wins.get(uid, 0)})
        place += len(group)
    return out


# the part beside this module, re-exported: callers keep using chess_tournament.<name>
from .chess_tournament_play import (  # noqa: E402,F401
    _board, _score, _finished, _ranking, _ties, _round_result, _match_result, _close, _touch, _advance, tie_break,
    _slot, ready, _forfeit, _unavailable, record_result,
)
