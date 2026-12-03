"""The clubs registry for DMP (logic/clubs.py)."""
from __future__ import annotations

from fastapi import APIRouter, Body
from fastapi.concurrency import run_in_threadpool

from .. import logic, texts
from ..app import Con, Me
from .shared import Setup


def add(api: APIRouter, s: Setup) -> None:
    send_file = s.send_file

    # ------------------------------------------------------------ the clubs registry for DMP

    @api.get("/api/registry/orgs")
    def registry(con: Con, v: Me, back: int = 0):
        return logic.registry(con, v, back)

    @api.get("/api/registry/chats")
    def registry_chats(con: Con, v: Me):
        """DMP's tree of every organisation's groups (DMP Head+ and the admin)."""
        return logic.chattree.all_clubs(con, v)

    @api.get("/api/registry/memos")
    def registry_memos(con: Con, v: Me):
        return logic.registry_memos(con, v)

    @api.get("/api/registry/orgs/{oid}/members")
    def registry_roster(oid: int, con: Con, v: Me):
        return logic.registry_roster(con, v, oid)

    @api.get("/api/registry/search")
    def registry_search(con: Con, v: Me, q: str = ""):
        return logic.registry_search(con, v, q)

    @api.post("/api/registry/orgs/{oid}/official")
    def set_official(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.set_official(con, v, oid, body.get("on"))

    @api.post("/api/registry/export", status_code=204)
    async def registry_export(con: Con, v: Me):
        people = await run_in_threadpool(logic.registry_export, con, v)
        u = logic.one(con, "SELECT tg_id, lang FROM users WHERE id = ?", v.id)
        await send_file(u["tg_id"], *texts.registry_csv(u["lang"], people))
