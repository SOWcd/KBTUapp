"""Club recruitment rounds, applications and interview slots."""
from __future__ import annotations

from fastapi import APIRouter, Body

from .. import casting
from ..app import Con, Me


def register(router: APIRouter) -> None:
    @router.get("/api/orgs/{oid}/round")
    def round_view(oid: int, con: Con, v: Me):
        return casting.view(con, v, oid)

    @router.post("/api/orgs/{oid}/round")
    def round_open(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.open_round(con, v, oid, body)

    @router.patch("/api/rounds/{rid}")
    def round_update(rid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.update_round(con, v, rid, body)

    @router.post("/api/rounds/{rid}/apply")
    def round_apply(rid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.apply(con, v, rid, body)

    @router.delete("/api/rounds/{rid}/apply")
    def round_withdraw(rid: int, con: Con, v: Me):
        return casting.withdraw(con, v, rid)

    @router.get("/api/rounds/{rid}/apps")
    def round_apps(rid: int, con: Con, v: Me):
        return casting.apps(con, v, rid)

    @router.post("/api/round-apps/{aid}/vote")
    def round_vote(aid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.vote(con, v, aid, body)

    @router.post("/api/round-apps/{aid}/decide")
    def round_decide(aid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.decide(con, v, aid, body)

    @router.get("/api/rounds/{rid}/slots")
    def round_slots(rid: int, con: Con, v: Me):
        return casting.slots(con, v, rid)

    @router.post("/api/rounds/{rid}/slots")
    def round_add_slots(rid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.add_slots(con, v, rid, body)

    @router.delete("/api/round-slots/{sid}")
    def round_drop_slot(sid: int, con: Con, v: Me):
        return casting.drop_slot(con, v, sid)

    @router.patch("/api/round-slots/{sid}")
    def round_slot_place(sid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.set_place(con, v, sid, body)

    @router.post("/api/round-slots/{sid}/call")
    def round_slot_call(sid: int, con: Con, v: Me):
        return casting.call_slot(con, v, sid)

    @router.post("/api/rounds/{rid}/invite")
    def round_invite(rid: int, con: Con, v: Me):
        return casting.invite(con, v, rid)

    @router.post("/api/rounds/{rid}/book")
    def round_book(rid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.book(con, v, rid, body)

    @router.post("/api/round-apps/{aid}/came")
    def round_came(aid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.showed(con, v, aid, body)

    @router.post("/api/rounds/{rid}/send")
    def round_send(rid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.send(con, v, rid, body.get("final", True) is not False)
