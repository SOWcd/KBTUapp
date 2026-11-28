"""News posts, their casting announcements, videos and reactions."""
from __future__ import annotations

from pathlib import Path

import httpx
from fastapi import APIRouter, Body

from .. import logic, media, mirror
from ..app import Con, Me
from ..logic import ApiError


def register(router: APIRouter, photos: Path) -> None:
    @router.get("/api/posts")
    def list_posts(con: Con, v: Me, scope: str = "all"):
        if scope.startswith("org:") and not (scope[4:].isascii() and scope[4:].isdigit()):  # a superscript two is a digit to isdigit, not to int()
            raise ApiError("bad_input")
        return logic.posts(con, v, scope)

    @router.get("/api/castings")
    def list_castings(con: Con, v: Me):
        return logic.castings(con, v)

    @router.post("/api/posts/{pid}/casting/cancel")
    def cancel_casting(pid: int, con: Con, v: Me):
        return logic.cancel_casting(con, v, pid)

    @router.get("/api/posts/{pid}/video")
    async def post_video(pid: int, con: Con, v: Me):
        """A mirrored channel post's video file for the app's own player (mirror.video); not_found: the app frames
        Telegram's widget instead."""
        async with httpx.AsyncClient(timeout=6) as http:
            return await mirror.video(con, v.id, pid, http)

    @router.post("/api/orgs/{oid}/posts")
    def create_post(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.create_post(con, v, oid, body)

    @router.patch("/api/posts/{pid}")
    def update_post(pid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.update_post(con, v, pid, body)

    @router.delete("/api/posts/{pid}", status_code=204)
    def hide_post(pid: int, con: Con, v: Me):
        media.drop(photos, [p for p in logic.hide_post(con, v, pid) if logic.photo_free(con, p)])

    @router.post("/api/posts/read", status_code=204)
    def read_posts(con: Con, v: Me, body: dict = Body(...)):
        logic.read_posts(con, v, body.get("ids") if isinstance(body.get("ids"), list) else [])

    @router.put("/api/posts/{pid}/reactions/{kind}")
    def react(pid: int, kind: str, con: Con, v: Me):
        return logic.react(con, v, pid, kind, True)

    @router.delete("/api/posts/{pid}/reactions/{kind}")
    def unreact(pid: int, kind: str, con: Con, v: Me):
        return logic.react(con, v, pid, kind, False)
