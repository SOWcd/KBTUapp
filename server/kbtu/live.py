"""Open phones hear a change within about a second (GET /api/live, routes/live.py). One request per phone waits here,
at most HOLD seconds, until live_log (migration 340's triggers) has a row it hasn't seen; the answer carries the changed
forum cards as this viewer sees them, and only the names of the other things that changed.

What a waiting phone costs: a socket and a small task, no thread and no database connection. Each worker looks at the
log's last number TICK apart for all its phones together, and not at all with none waiting. SQLite is what the workers
share, so nothing else has to run beside them."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import sqlite3

from . import db, logic
from .logic import Viewer

log = logging.getLogger("kbtu.app")

HOLD = 25       # seconds an answer may take: under Cloudflare's 100 and a phone network's idle cut
TICK = 0.4      # seconds between looks at the log
PER_PERSON = 6  # one account's waiting phones and tabs per worker
CARDS = 30      # more changed posts than this: the feed's first page is the smaller answer


class Live:
    """One worker's waiting phones."""

    def __init__(self, pool: db.Pool) -> None:
        self.pool, self.seq, self.closed = pool, 0, False
        self.waits: dict[asyncio.Future, tuple[int, int]] = {}  # each wait, oldest first: whose, since what number
        self.task: asyncio.Task | None = None

    async def wait(self, uid: int, since: int) -> None:
        """Until the log is past `since`, HOLD, or the worker stops. Past PER_PERSON a person's newest wait lets the oldest
        go: that one is most likely a line its phone dropped (nothing says so here), never a reason to refuse the phone."""
        if self.closed or self.seq > since:
            return
        mine = [f for f, (who, _) in self.waits.items() if who == uid]
        for old in mine[:max(0, len(mine) - PER_PERSON + 1)]:
            _let_go(old)
        fut = asyncio.get_running_loop().create_future()
        self.waits[fut] = uid, since
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self._watch())
        try:
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(HOLD):
                    await fut
        finally:
            del self.waits[fut]

    async def _watch(self) -> None:
        with self.pool.conn() as con:
            while self.waits and not self.closed:
                try:
                    self.seq = head(con)
                except sqlite3.Error as exc:  # the next look tries again
                    log.warning("live: %s", type(exc).__name__)
                for fut, (_, since) in self.waits.items():
                    if since < self.seq:
                        _let_go(fut)
                await asyncio.sleep(TICK)

    def close(self) -> None:
        """The worker is stopping: every phone is answered now (it asks again, the next worker answers), or uvicorn
        would wait HOLD for them and the bot's own wind-down would start too late."""
        self.closed = True
        for fut in self.waits:
            _let_go(fut)


def _let_go(fut: asyncio.Future) -> None:
    if not fut.done():
        fut.set_result(None)


def head(con) -> int:
    return con.execute("SELECT COALESCE(MAX(seq), 0) FROM live_log").fetchone()[0]


def news(con, v: Viewer, since: int | None, *, forum: bool, plus: bool = False) -> dict:
    """What changed after `since`: seq to ask from next; posts and gone (forum cards, and ids no longer in this
    viewer's feed); topics: ids by topic (fc a post's comments, ce and cp an event's and a news post's), 0 for a list
    as a whole (ev, po); latest: the forum's newest message (the tab's dot), when a post changed. reset: `since` is none, too old or too far behind, so the screens read their lists again."""
    with db.tx(con, write=False):  # the number and the cards from one moment
        seq = head(con)
        first = logic.one(con, "SELECT COALESCE(MIN(seq), 1) FROM live_log")[0]
        latest = {"latest": logic.one(con, "SELECT COALESCE(MAX(tg_msg), 0) FROM fchan_posts WHERE status = 'live' AND tg_msg > 0 AND topic IS NOT 'mc'")[0]} if forum else {}
        if since is None or not first - 1 <= since <= seq:
            return {"seq": seq, "reset": True} | latest
        topics: dict[str, list[int]] = {}
        for r in logic.rows(con, "SELECT DISTINCT topic, ref FROM live_log WHERE seq > ? ORDER BY topic, ref", since):
            topics.setdefault(r["topic"], []).append(r["ref"])
        # a post's comments too: one taken down takes its face off the card at once, the count only once it left the group
        ids = sorted({*topics.pop("fp", []), *topics.get("fc", [])})
        if not forum:
            ids = []
            topics.pop("fc", None)
        if len(ids) > CARDS:
            return {"seq": seq, "reset": True} | latest
        posts = logic.fchannel.feed_cards(con, v, ids, plus=plus)
        shown = {p["id"] for p in posts}
        return {"seq": seq, "posts": posts, "gone": [i for i in ids if i not in shown], "topics": topics} | (latest if ids else {})
