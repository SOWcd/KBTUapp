"""Check-in by a QR on a big screen (/show) and the door's team (checkin.py)."""
from __future__ import annotations

from fastapi import APIRouter, Body, Header, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from .. import checkin as qr
from .. import roll, texts
from ..app import Con, Me, _visitor_ip
from .shared import Setup


def add(api: APIRouter, s: Setup) -> None:
    cfg = s.cfg

    # ------------------------------------------------------------ check-in by a QR on a big screen (checkin.py)

    # the laptop (no Telegram): a pairing code, then what to show; its secret in a header, never in a URL
    @api.post("/api/screen/pair")
    def screen_pair(request: Request, con: Con):
        return {**qr.pair(con, cfg.token_key, _visitor_ip(request)), "bot": f"https://t.me/{cfg.bot_username}?startapp="}

    @api.get("/api/screen")
    def screen_show(con: Con, x_screen: str = Header("")):
        return {**qr.screen(con, cfg.token_key, x_screen), "bot": f"https://t.me/{cfg.bot_username}?startapp="}

    # the organizer's phone: pair a screen, run the session, the list
    @api.get("/api/screens")
    def screen_sessions(con: Con, v: Me):
        return qr.sessions(con, cfg.token_key, v)

    @api.post("/api/screens/bind")
    def screen_bind(con: Con, v: Me, body: dict = Body(...)):
        sid = body.get("session")
        return qr.bind(con, cfg.token_key, v, str(body.get("code") or ""), int(sid) if isinstance(sid, int) else None)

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

    @api.get("/api/screens/{sid}")
    def meetup_session(sid: int, con: Con, v: Me):
        return qr.meetup_session(con, cfg.token_key, v, sid)

    @api.get("/api/screens/{sid}/scans")
    def meetup_scans(sid: int, con: Con, v: Me, before: int | None = None):
        return qr.meetup_scans(con, v, sid, before)

    @api.post("/api/screens/{sid}/scans/{uid}")
    def meetup_decide(sid: int, uid: int, con: Con, v: Me, body: dict = Body(...)):
        return qr.meetup_decide(con, v, sid, uid, body.get("add"))

    @api.post("/api/screens/{sid}/csv")
    def screen_csv_link(sid: int, con: Con, v: Me):
        return qr.csv_link(con, cfg.token_key, v, sid)

    # helpers, let in by a QR (checkin.py)
    @api.post("/api/screens/helper")
    def screen_helper(con: Con, v: Me, body: dict = Body(...)):
        return qr.helper(con, cfg.token_key, v, str(body.get("p") or ""), body.get("join") is True)

    @api.post("/api/screens/{sid}/helpers")
    def screen_hand(sid: int, con: Con, v: Me):
        return qr.hand(con, cfg.token_key, v, sid)

    @api.delete("/api/screens/{sid}/helpers")
    def screen_hands_off(sid: int, con: Con, v: Me):
        return qr.hands_off(con, cfg.token_key, v, sid)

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
