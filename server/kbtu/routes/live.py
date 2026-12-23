"""What changed while the app is open (kbtu/live.py)."""
from __future__ import annotations

import contextlib

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool

from .. import live, logic
from ..app import NoStore, viewer
from .shared import Setup


def add(api: APIRouter, s: Setup) -> None:
    forum = bool(s.cfg.forum_channel) and s.cfg.enable_forum

    def look(request: Request, since: int | None) -> tuple[int, dict]:
        # not Me and Con: theirs hold a database connection until the answer, 25 s for every open phone. Twice per
        # wait, so an account banned or moved meanwhile gets nothing
        with s.pool.conn() as con, contextlib.contextmanager(viewer)(request, con) as v:
            return v.id, live.news(con, v, since, forum=forum, plus=s.cfg.forum_plus)

    @api.get("/api/live")
    async def changes(request: Request, _: NoStore, since: int | None = None):
        logic.core.CALLER.set({})  # as app.conn: on the loop, so both looks share it
        uid, got = await run_in_threadpool(look, request, since)
        if got["seq"] != since:
            return got
        await request.app.state.live.wait(uid, since)
        return (await run_in_threadpool(look, request, since))[1]
