"""Check-in sessions by a rotating QR, the roll call and the door's team (checkin.py, roll.py)."""
from __future__ import annotations

from fastapi import APIRouter, Body, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from .. import checkin as qr
from .. import roll, texts
from ..app import Con, Me
from .shared import Setup


def add(api: APIRouter, s: Setup) -> None:
    cfg = s.cfg

    # ------------------------------------------------------------ check-in sessions (checkin.py): the organizer's phone
    @api.get("/api/screens")
    def screen_sessions(con: Con, v: Me):
        return qr.sessions(con, cfg.token_key, v)

    @api.post("/api/orgs/{oid}/screens")
    def club_screen(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return qr.club_new(con, cfg.token_key, v, oid, body.get("title"), body.get("who", "club"))

    @api.post("/api/events/{eid}/screen")
    def event_screen(eid: int, con: Con, v: Me):
        return qr.for_event(con, cfg.token_key, v, eid)

    # an event's team marked (checkin.crew): the one there is (GET), made with who is expected (POST)
    @api.get("/api/events/{eid}/crew-screen")
    def crew_screen(eid: int, con: Con, v: Me):
        return qr.crew(con, cfg.token_key, v, eid)

    @api.post("/api/events/{eid}/crew-screen")
    def crew_screen_new(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return qr.crew(con, cfg.token_key, v, eid, body.get("who", "club"), body.get("title"))

    # the Mark screen: the team's list by department, marked by hand (checkin.team); whom the event's door records
    @api.get("/api/events/{eid}/door-team")
    def team_list(eid: int, con: Con, v: Me):
        return qr.team(con, v, eid)

    @api.post("/api/events/{eid}/door-team")
    def team_mark(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return qr.team_mark(con, v, eid, body.get("key"), body.get("on") is not False)

    @api.put("/api/events/{eid}/audience")
    def door_audience(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return qr.set_audience(con, v, eid, body.get("audience"))

    # a roll call (roll.py): the one button, its board (each read keeps the QR alive), the list, marks, the CSV to my chat
    @api.post("/api/roll")
    def roll_start(con: Con, v: Me, body: dict = Body(...)):
        return roll.start(con, cfg.token_key, v, body.get("org"), body.get("event"), body.get("title"))

    @api.get("/api/roll/{sid}")
    def roll_board(sid: int, con: Con, v: Me):
        return roll.board(con, cfg.token_key, v, sid)

    @api.post("/api/roll/{sid}/list")
    def roll_list(sid: int, con: Con, v: Me, body: dict = Body(...)):
        return roll.add_list(con, cfg.token_key, v, sid, body.get("text"))

    @api.delete("/api/roll/{sid}/list")
    def roll_clear(sid: int, con: Con, v: Me):
        return roll.clear_list(con, cfg.token_key, v, sid)

    @api.post("/api/roll/{sid}/hand")
    def roll_hand(sid: int, con: Con, v: Me, body: dict = Body(...)):
        return roll.hand(con, cfg.token_key, v, sid, body.get("row"), body.get("on") is not False)

    @api.post("/api/roll/{sid}/link")
    def roll_link(sid: int, con: Con, v: Me, body: dict = Body(...)):
        return roll.link(con, cfg.token_key, v, sid, body.get("user"), body.get("row"))

    @api.post("/api/roll/{sid}/finish")
    def roll_finish(sid: int, con: Con, v: Me):
        return roll.finish(con, cfg.token_key, v, sid)

    @api.post("/api/roll/{sid}/csv", status_code=204)
    async def roll_csv(sid: int, con: Con, v: Me, request: Request):
        lang, title, board = await run_in_threadpool(roll.export, con, cfg.token_key, v, sid)
        await s.send_file(request.state.tg["id"], *texts.roll_csv(lang, title, board))

    @api.post("/api/screens/{sid}/grant")
    def screen_grant(sid: int, con: Con, v: Me, body: dict = Body(...)):
        return qr.grant_all(con, v, sid, body.get("code"))

    @api.post("/api/screens/{sid}/badge")
    def screen_badge(sid: int, con: Con, v: Me, body: dict = Body(...)):
        return qr.badge(con, v, sid, body.get("qr"))

    @api.get("/api/screens/{sid}/people")
    def screen_people(sid: int, con: Con, v: Me):
        return qr.people(con, v, sid)

    @api.post("/api/screens/{sid}/csv")
    def screen_csv_link(sid: int, con: Con, v: Me):
        return qr.csv_link(con, cfg.token_key, v, sid)

    @api.post("/api/screens/{sid}/{act}")
    def screen_act(sid: int, act: str, con: Con, v: Me):
        return qr.control(con, cfg.token_key, v, sid, act)

    @api.get("/api/screen/{sid}/csv")
    def screen_csv(sid: int, e: int, k: str, con: Con):
        return Response(qr.export(con, cfg.token_key, sid, e, k), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="checkin-{sid}.csv"', "Cache-Control": "no-store"})

    @api.post("/api/checkin")
    def checkin_scan(con: Con, v: Me, body: dict = Body(...)):
        return qr.mark(con, cfg.token_key, v, str(body.get("p") or ""))
