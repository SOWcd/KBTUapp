"""Club roster claims and their decisions."""
from __future__ import annotations

from fastapi import APIRouter, Body

from .. import logic, roster
from ..app import Con, Me
from ..logic import ApiError


def register(router: APIRouter) -> None:
    @router.post("/api/roster/seen", status_code=204)
    def roster_seen(con: Con, v: Me):
        roster.seen(con, v.id)

    @router.post("/api/roster/{rid}/claim", status_code=204)
    def roster_claim(rid: int, con: Con, v: Me):
        logic.need_student(v)
        roster.claim(con, v.id, rid)

    @router.get("/api/roster/requests")
    def roster_requests(con: Con, v: Me, org: int | None = None):
        return logic.roster_requests(con, v, org)

    @router.post("/api/roster/requests/{rid}", status_code=204)
    def roster_decide(rid: int, con: Con, v: Me, body: dict = Body(...)):
        if not isinstance(body.get("ok"), bool):
            raise ApiError("bad_input")
        roster.decide(con, v, rid, body["ok"])
