"""A bounded local Stockfish review after a rated game, with one engine per database."""
from __future__ import annotations

import logging
import os
import re
import secrets
import selectors
import shutil
import subprocess
import time

from .. import db
from . import chess, core
from .core import one, rows

log = logging.getLogger(__name__)
SCORE = re.compile(rb"\bscore (cp|mate) (-?\d+)")
ENGINE_TIMEOUT = 5
LEASE = 15


def _analyze(moves: list) -> list[dict]:
    binary = os.environ.get("STOCKFISH") or shutil.which("stockfish") or "/usr/games/stockfish"
    ends = time.monotonic() + ENGINE_TIMEOUT
    buffer = b""
    with subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as engine:
        try:
            with selectors.DefaultSelector() as select:
                select.register(engine.stdout, selectors.EVENT_READ)

                def command(s: str) -> None:
                    engine.stdin.write(s.encode("ascii") + b"\n")
                    engine.stdin.flush()

                def read(until: bytes) -> tuple[int | None, bytes]:
                    nonlocal buffer
                    value = None
                    while True:
                        if b"\n" in buffer:
                            line, buffer = buffer.split(b"\n", 1)
                            if line.startswith(until):
                                return value, line
                            match = SCORE.search(line)
                            if match:
                                unit, raw = match.groups()
                                score = int(raw)
                                if unit == b"cp":
                                    value = max(-950, min(950, score))
                                else:
                                    value = 1000 if score > 0 else -1000
                            continue
                        remaining = ends - time.monotonic()
                        if remaining <= 0 or not select.select(remaining):
                            raise TimeoutError
                        part = os.read(engine.stdout.fileno(), 4096)
                        if not part:
                            raise OSError("Stockfish exited")
                        buffer += part

                command("uci")
                read(b"uciok")
                command("isready")
                read(b"readyok")

                results = []
                for move in moves:
                    command("position fen " + move["before_fen"])
                    command("go nodes 12000")
                    best, line = read(b"bestmove ")
                    if best is None:
                        raise OSError("Stockfish returned no score")
                    played = best
                    if line.split()[1].decode("ascii") != move["move"]:
                        command("go nodes 12000 searchmoves " + move["move"])
                        played, _ = read(b"bestmove ")
                        if played is None:
                            raise OSError("Stockfish returned no move score")
                    results.append({"ply": move["ply"], "loss": max(0, min(400, best - played))})
                return results
        finally:
            if engine.poll() is None:
                engine.kill()


def _sample(con, r) -> list:
    plies = []
    for start in (9, 10):
        eligible = list(range(start, r["ply"] + 1, 2))
        mid = len(eligible) // 2
        plies += [secrets.choice(eligible[:mid]), secrets.choice(eligible[mid:])]
    return rows(con, """SELECT ply, before_fen, move FROM chess_moves WHERE game_id = ?
                       AND ply IN (?, ?, ?, ?) ORDER BY ply""", r["id"], *plies)


def _pending(con):
    return one(con, """SELECT * FROM chess_games WHERE ranked = 1 AND white_delta IS NULL
        AND result IN ('w', 'b', 'draw') ORDER BY ended_at, id LIMIT 1""")


def run(con) -> None:
    pending = _pending(con)
    t = core.now()
    if not pending or (pending["review_lease"] or 0) > t:
        return
    with db.tx(con):
        t = core.now()
        r = _pending(con)
        if not r or (r["review_lease"] or 0) > t:
            return
        claim = t + LEASE
        con.execute("UPDATE chess_games SET review_lease = ? WHERE id = ?", (claim, r["id"]))
    samples = []
    try:
        moves = _sample(con, r)
        if len(moves) == 4:
            samples = _analyze(moves)
    except (OSError, TimeoutError):
        # The game's result still counts if the optional engine cannot score its sample.
        log.warning("Stockfish review unavailable")
    white = sum(s["loss"] for s in samples if s["ply"] % 2)
    black = sum(s["loss"] for s in samples if not s["ply"] % 2)
    quality = max(-4, min(4, round((black - white) / 100)))
    with db.tx(con):
        if one(con, "SELECT 1 FROM chess_games WHERE id = ? AND review_lease = ?", r["id"], claim):
            chess._settle(con, r, quality, samples)


def background(path: str) -> None:
    con = db.connect(path)
    try:
        run(con)
    finally:
        con.close()


def round_due(con) -> None:
    t = chess.now_ms()
    if one(con, "SELECT 1 FROM chess_games WHERE deadline <= ? AND ended_at IS NULL LIMIT 1", t):
        with db.tx(con):
            for r in rows(con, "SELECT * FROM chess_games WHERE deadline <= ? AND ended_at IS NULL LIMIT 50", t):
                chess._tick(con, r, t)
    run(con)
