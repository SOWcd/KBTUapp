"""A club's news posts and their reactions."""
from __future__ import annotations

import httpx
from fastapi import APIRouter, Body

from .. import logic, media, mirror
from ..app import Con, Me
from ..logic import ApiError
from .shared import Setup


def add(api: APIRouter, s: Setup) -> None:
    photos = s.photos

    @api.get("/api/posts")
    def list_posts(con: Con, v: Me, scope: str = "all"):
        if scope.startswith("org:") and not (scope[4:].isascii() and scope[4:].isdigit() and len(scope[4:]) <= 18):  # ASCII digits (a superscript two is a digit to isdigit), small enough for SQLite
            raise ApiError("bad_input")
        return logic.posts(con, v, scope)

    @api.get("/api/castings")
    def list_castings(con: Con, v: Me):
        return logic.castings(con, v)

    @api.post("/api/posts/{pid}/casting/cancel")
    def cancel_casting(pid: int, con: Con, v: Me):
        return logic.cancel_casting(con, v, pid)

    @api.get("/api/posts/{pid}")
    def get_post(pid: int, con: Con, v: Me):
        return logic.get_post(con, v, pid)

    @api.get("/api/posts/{pid}/video")
    async def post_video(pid: int, con: Con, v: Me):
        """A mirrored channel post's video file for the app's own player (mirror.video); not_found: the app frames
        Telegram's widget instead."""
        async with httpx.AsyncClient(timeout=6) as http:
            return await mirror.video(con, v.id, pid, http)

    @api.post("/api/orgs/{oid}/posts")
    def create_post(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.create_post(con, v, oid, body)

    @api.patch("/api/posts/{pid}")
    def update_post(pid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.update_post(con, v, pid, body)

    @api.delete("/api/posts/{pid}", status_code=204)
    def hide_post(pid: int, con: Con, v: Me):
        media.drop(photos, [p for p in logic.hide_post(con, v, pid) if logic.photo_free(con, p)])

    @api.post("/api/posts/read", status_code=204)
    def read_posts(con: Con, v: Me, body: dict = Body(...)):
        logic.read_posts(con, v, body.get("ids") if isinstance(body.get("ids"), list) else [])

    @api.put("/api/posts/{pid}/reactions/{kind}")
    def react(pid: int, kind: str, con: Con, v: Me):
        return logic.react(con, v, pid, kind, True)

    @api.delete("/api/posts/{pid}/reactions/{kind}")
    def unreact(pid: int, kind: str, con: Con, v: Me):
        return logic.react(con, v, pid, kind, False)
