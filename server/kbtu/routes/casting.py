"""A club's recruitment round: applications, votes (casting.py), interview slots (casting_slots.py)."""
from __future__ import annotations

from fastapi import APIRouter, Body

from .. import casting, casting_slots
from ..app import Con, Me
from .shared import Setup


def add(api: APIRouter, s: Setup) -> None:

    # ------------------------------------------------------------ casting: a club's recruitment round (casting.py)

    @api.get("/api/orgs/{oid}/round")
    def round_view(oid: int, con: Con, v: Me):
        return casting.view(con, v, oid)

    @api.post("/api/orgs/{oid}/round")
    def round_open(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.open_round(con, v, oid, body)

    @api.patch("/api/rounds/{rid}")
    def round_update(rid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.update_round(con, v, rid, body)

    @api.post("/api/rounds/{rid}/apply")
    def round_apply(rid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.apply(con, v, rid, body)

    @api.delete("/api/rounds/{rid}/apply")
    def round_withdraw(rid: int, con: Con, v: Me):
        return casting.withdraw(con, v, rid)

    @api.get("/api/rounds/{rid}/apps")
    def round_apps(rid: int, con: Con, v: Me):
        return casting.apps(con, v, rid)

    @api.post("/api/round-apps/{aid}/vote")
    def round_vote(aid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.vote(con, v, aid, body)

    @api.post("/api/round-apps/{aid}/decide")
    def round_decide(aid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.decide(con, v, aid, body)

    @api.get("/api/rounds/{rid}/slots")
    def round_slots(rid: int, con: Con, v: Me):
        return casting_slots.slots(con, v, rid)

    @api.post("/api/rounds/{rid}/slots")
    def round_add_slots(rid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting_slots.add_slots(con, v, rid, body)

    @api.delete("/api/round-slots/{sid}")
    def round_drop_slot(sid: int, con: Con, v: Me):
        return casting_slots.drop_slot(con, v, sid)

    @api.patch("/api/round-slots/{sid}")
    def round_slot_place(sid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting_slots.set_place(con, v, sid, body)

    @api.post("/api/round-slots/{sid}/call")
    def round_slot_call(sid: int, con: Con, v: Me):
        return casting_slots.call_slot(con, v, sid)

    @api.post("/api/rounds/{rid}/invite")
    def round_invite(rid: int, con: Con, v: Me):
        return casting_slots.invite(con, v, rid)

    @api.post("/api/rounds/{rid}/book")
    def round_book(rid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting_slots.book(con, v, rid, body)

    @api.post("/api/round-apps/{aid}/came")
    def round_came(aid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting_slots.showed(con, v, aid, body)

    @api.post("/api/rounds/{rid}/send")
    def round_send(rid: int, con: Con, v: Me, body: dict = Body(...)):
        return casting.send(con, v, rid, body.get("final", True) is not False)
