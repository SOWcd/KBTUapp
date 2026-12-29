"""Campus life: rosters, the class schedule, volunteers, the library, the map, game rooms and chess (roster.py,
portal.py, logic/vol.py, logic/library.py, logic/chess.py)."""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Body, Depends, Path, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from .. import bookings, checkin as qr
from .. import logic, roster, texts
from ..app import ChessId, Con, Library, LibraryAdmin, Me, NoStore, VolMe, board_viewer, board_writer, json_body, read_upload
from ..logic import ApiError, chess, chess_tournament
from .shared import Setup


TournamentCode = Annotated[str, Path(pattern=r"^[a-zA-Z0-9_-]{20}$")]



def add(api: APIRouter, s: Setup) -> None:
    cfg, send_file = s.cfg, s.send_file

    # ------------------------------------------------------------ KBTU's psychologist (bookings.py); the path doesn't say so

    def slots_viewer(request: Request, con: Con, v: Me) -> logic.Viewer:
        if not bookings.on(con, request.app.state.cfg.psych, v):
            raise ApiError("not_found")
        return v

    @api.get("/api/slots")
    async def slots(con: Con, _: NoStore, v: logic.Viewer = Depends(slots_viewer)):
        return await bookings.state(con, v)

    @api.post("/api/slots")
    async def slots_book(con: Con, _: NoStore, v: logic.Viewer = Depends(slots_viewer), body: dict = Body(...)):
        with s.one_upload(v.id):  # a double tap books once
            return await bookings.book(con, v, body)

    @api.delete("/api/slots", status_code=204)
    def slots_forget(con: Con, v: logic.Viewer = Depends(slots_viewer)):
        bookings.forget(con, v.id)

    # ------------------------------------------------------------ the clubs' rosters (roster.py)

    @api.post("/api/roster/seen", status_code=204)
    def roster_seen(con: Con, v: Me):
        roster.seen(con, v.id)

    @api.post("/api/roster/{rid}/claim", status_code=204)
    def roster_claim(rid: int, con: Con, v: Me):
        logic.need_student(v)
        roster.claim(con, v.id, rid)

    @api.get("/api/roster/requests")
    def roster_requests(con: Con, v: Me, org: int | None = None):
        return logic.roster_requests(con, v, org)

    @api.post("/api/roster/requests/{rid}", status_code=204)
    def roster_decide(rid: int, con: Con, v: Me, body: dict = Body(...)):
        if not isinstance(body.get("ok"), bool):
            raise ApiError("bad_input")
        roster.decide(con, v, rid, body["ok"])

    @api.get("/api/me/schedule")
    def my_schedule(con: Con, v: Me):
        return logic.schedule(con, v)

    @api.delete("/api/me/schedule", status_code=204)
    def drop_my_schedule(con: Con, v: Me):
        logic.drop_my_schedule(con, v)

    # the timetable from pictures (logic/timetable_photo.py, TIMETABLE_PHOTO): one picture a request, read in memory after
    # the student's own yes; nothing reaches their week before the PUT, the week as they checked it
    def photo_reader(v: Me) -> logic.Viewer:
        if not logic.timetable_photo.on(cfg):
            raise ApiError("not_found")
        logic.core.need_student(v)
        return v

    @api.post("/api/me/schedule/picture")
    async def schedule_picture(request: Request, con: Con, _: NoStore, consent: str = "", v: logic.Viewer = Depends(photo_reader)):
        await run_in_threadpool(logic.timetable_photo.agree, con, v.id, consent)  # before the body: with no yes it is never read
        with s.one_upload(v.id):
            rid = await run_in_threadpool(logic.timetable_photo._claim, con, v.id, None)
            return {"result": await logic.timetable_photo.read(cfg, s.ai_http(), con, v.id, await read_upload(request), rid=rid)}

    @api.get("/api/me/schedule/draft")
    def schedule_draft(con: Con, _: NoStore, v: logic.Viewer = Depends(photo_reader)):
        return logic.timetable_photo.draft(con, cfg, v)

    @api.delete("/api/me/schedule/draft", status_code=204)
    def schedule_draft_drop(con: Con, v: logic.Viewer = Depends(photo_reader)):
        logic.timetable_photo.drop_draft(con, v)

    @api.put("/api/me/schedule")
    def schedule_save(con: Con, _: NoStore, v: logic.Viewer = Depends(photo_reader), body: object = Depends(json_body(64_000))):
        return logic.timetable_photo.save(con, v, body)

    @api.delete("/api/me/timetable-photo")  # the yes taken back, whatever is switched off
    def timetable_photo_no(con: Con, v: Me):
        return logic.timetable_photo.withdraw(con, v)

    @api.get("/api/map/graph")
    def map_graph(v: Me, map: str = "main"):
        return logic.map_graph(map == "kbtu")

    @api.get("/api/map/rooms")
    def map_rooms(request: Request, v: Me):
        return logic.map_rooms(request.app.state.cfg.rooms_file)

    # the volunteers ledger of one club (logic/vol.py, VOLUNTEERS): its President and whom she grants; each volunteer their own
    @api.get("/api/vol")
    def vol_ledger(con: Con, v: VolMe):
        return logic.vol.ledger(con, v)

    @api.get("/api/vol/mine")
    def vol_mine(con: Con, v: VolMe):
        return logic.vol.person(con, v, None)

    @api.get("/api/vol/people/{vid}")
    def vol_person(con: Con, v: VolMe, vid: int):
        return logic.vol.person(con, v, vid)

    @api.post("/api/vol/people/{vid}/link")
    def vol_link(con: Con, v: VolMe, vid: int, body: dict = Body(...)):
        return logic.vol.link(con, v, vid, body)

    # hours come from scans alone: no route enters a shift, its times or a balance; this one takes a shift out or back
    @api.patch("/api/vol/shifts/{hid}")
    def vol_edit_shift(con: Con, v: VolMe, hid: int, body: dict = Body(...)):
        return logic.vol.edit_shift(con, v, hid, body)

    @api.post("/api/vol/people/{vid}/misses")
    def vol_add_miss(con: Con, v: VolMe, vid: int, body: dict = Body(...)):
        return logic.vol.add_miss(con, v, vid, body)

    @api.post("/api/vol/misses/{mid}/drop")
    def vol_drop_miss(con: Con, v: VolMe, mid: int, body: dict = Body(...)):
        return logic.vol.drop_miss(con, v, mid, body)

    @api.post("/api/vol/meets/{sid}")
    def vol_team(con: Con, v: VolMe, sid: int, body: dict = Body(...)):
        return logic.vol.set_team(con, v, sid, body)

    # a session's door: who left without checking out (answered after Finish), and the one-time link that hands the door over
    @api.get("/api/vol/meets/{sid}/door")
    def vol_door(con: Con, v: VolMe, sid: int):
        return logic.vol.door(con, v, sid)

    @api.post("/api/vol/shifts/{hid}/resolve")
    def vol_resolve(con: Con, v: VolMe, hid: int, body: dict = Body(...)):
        return logic.vol.resolve(con, v, hid, body)

    @api.post("/api/vol/meets/{sid}/hand")
    def vol_hand(con: Con, v: VolMe, sid: int):
        return logic.vol.hand(con, v, sid)

    @api.delete("/api/vol/meets/{sid}/hand")
    def vol_unhand(con: Con, v: VolMe, sid: int):
        return logic.vol.unhand(con, v, sid)

    @api.post("/api/vol/hand")  # the link opened; the token in the body, never in a URL (the access log)
    def vol_take(con: Con, v: VolMe, body: dict = Body(...)):
        return qr.handed(con, cfg.token_key, v, body.get("token"))

    @api.post("/api/vol/access")
    def vol_access(con: Con, v: VolMe, body: dict = Body(...)):
        return logic.vol.set_access(con, v, body)

    # the map's flaws (logic/mapflaws.py): a long press on the plan reports one, the admin's list fixes them
    @api.post("/api/map/flaws", status_code=204)
    def map_flaw(con: Con, v: Me, request: Request, body: dict = Body(...)):
        student = v.role not in ("admin", "moderator")
        if student and v.student:  # students with the forum's switch and its policy section (agreed to), like a forum post (a guest: 401 below)
            board_writer(request, board_viewer(request, v), con)
        logic.mapflaws.report(con, v, body, student)

    # library seats (logic/library.py, LIBRARY): the sheet, a scanned table, a seat, "nobody here" and its answers;
    # the room's big screen by its key (seat states only); the admin's rooms, tables and sticker sheet
    @api.get("/api/library")
    def library_state(con: Con, v: Library, _: NoStore):
        return logic.library.state(con, v)

    @api.post("/api/library/table")
    def library_table(con: Con, v: Library, body: dict = Body(...)):
        return logic.library.table(con, v, body)

    @api.post("/api/library/sit")
    def library_sit(con: Con, v: Library, body: dict = Body(...)):
        return logic.library.sit(con, v, body)

    @api.post("/api/library/report")
    def library_report(con: Con, v: Library, body: dict = Body(...)):
        return logic.library.report(con, v, body)

    @api.post("/api/library/still")
    def library_still(con: Con, v: Library, body: dict = Body(...)):
        return logic.library.still(con, v, body)

    @api.post("/api/library/here")
    def library_here(con: Con, v: Library):
        return logic.library.here(con, v)

    @api.post("/api/library/leave")
    def library_leave(con: Con, v: Library):
        return logic.library.leave(con, v)

    @api.delete("/api/library/consent", status_code=204)
    def library_withdraw(con: Con, v: Library):
        logic.library.withdraw(con, v)

    @api.get("/api/library/screen/{key}")
    def library_screen(key: str, con: Con, request: Request, response: Response):
        if not request.app.state.cfg.library:
            raise ApiError("not_found")
        response.headers["Cache-Control"] = "no-store"
        return logic.library.screen(con, key)

    @api.get("/api/admin/library")
    def library_rooms(con: Con, v: Library, _: NoStore):
        return logic.library.admin_list(con, v)

    @api.post("/api/admin/library/rooms")
    def library_add_room(con: Con, v: Library, body: dict = Body(...)):
        return logic.library.add_room(con, v, body)

    @api.patch("/api/admin/library/rooms/{rid}")
    def library_edit_room(rid: int, con: Con, v: Library, body: dict = Body(...)):
        return logic.library.edit_room(con, v, rid, body)

    @api.post("/api/admin/library/rooms/{rid}/tables")
    def library_add_tables(rid: int, con: Con, v: Library, body: dict = Body(...)):
        return logic.library.add_tables(con, v, rid, body)

    @api.patch("/api/admin/library/tables/{tid}")
    def library_edit_table(tid: int, con: Con, v: Library, body: dict = Body(...)):
        return logic.library.edit_table(con, v, tid, body)

    @api.post("/api/admin/library/rooms/{rid}/stickers", status_code=204)
    async def library_stickers(rid: int, con: Con, v: LibraryAdmin, request: Request,
                               body: object = Depends(json_body(logic.library.PAGES * logic.library.PAGE_BYTES * 4 // 3 + 4096))):
        """The sticker sheet the app drew, as a PDF into the admin's chat with the bot (it prints from any phone)."""
        room, pdf = await run_in_threadpool(logic.library.stickers, con, v, rid, body)
        lang = logic.one(con, "SELECT lang FROM users WHERE id = ?", v.id)["lang"]
        await send_file(request.state.tg["id"], "stickers.pdf", pdf, texts.pick(texts.BOT, lang)["lib_stickers"][0].format(room=room), "application/pdf")  # a plain caption: no HTML escaping

    @api.get("/api/map/flaws")
    def map_flaws(con: Con, v: Me):
        return logic.mapflaws.listing(con, v)

    @api.get("/api/map/flaws/mine")
    def map_flaws_mine(con: Con, v: Me):
        return logic.mapflaws.mine(con, v)

    @api.post("/api/map/flaws/{fid}/done", status_code=204)
    def map_flaw_done(fid: int, con: Con, v: Me, body: dict = Body(default={})):
        logic.mapflaws.done(con, v, fid, body.get("done", True))

    # game rooms (logic/rooms.py; the games: logic/spy.py): any signed-in person, students or not (a friend's link)
    @api.post("/api/rooms")
    def room_create(con: Con, v: Me, body: dict = Body(...)):
        return logic.rooms.create(con, v, body)

    @api.post("/api/rooms/join")  # by the 4-digit code: typed, or the QR / link startapp=g_<code>
    def room_join(con: Con, v: Me, body: dict = Body(...)):
        return logic.rooms.join(con, v, body.get("code"))

    @api.get("/api/rooms/{rid}")  # ?v=<the version the phone has>: 204 while it is still that one
    def room_get(rid: int, con: Con, v: Me, have: int | None = Query(None, alias="v")):
        r = logic.rooms.get(con, v, rid, have)
        return Response(status_code=204) if r is None else r

    @api.post("/api/rooms/{rid}")  # one move: {id, v, type, ...}
    def room_act(rid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.rooms.act(con, v, rid, body)

    # Verified KBTU chess (logic/chess.py).
    @api.get("/api/chess")
    def chess_lobby(con: Con, v: Me, _: NoStore):
        return chess.lobby(con, v)

    @api.get("/api/chess/challenges")
    def chess_challenges(con: Con, v: Me, _: NoStore):
        return chess.challenges(con, v)

    @api.get("/api/chess/standings")
    def chess_standings(con: Con, v: Me, _: NoStore, offset: int = Query(0, ge=0, le=100_000),
                        mode: chess.RatingMode = "blitz"):
        return chess.standings(con, v, offset, mode)

    @api.put("/api/chess/player", status_code=204)
    def chess_enroll(con: Con, v: Me, consent: str = Body(embed=True, max_length=32)):
        chess.enroll(con, v, consent)

    @api.put("/api/chess/player/theme")
    def chess_theme(con: Con, v: Me, theme: Literal["sage", "slate", "larpers"] = Body(embed=True)):
        return chess.set_theme(con, v, theme)

    @api.put("/api/chess/player/game-alerts", status_code=204)
    def chess_game_alerts(con: Con, v: Me, enabled: bool = Body(embed=True)):
        chess.set_game_alerts(con, v, enabled)

    @api.delete("/api/chess/player", status_code=204)
    def chess_withdraw(con: Con, v: Me):
        chess.withdraw(con, v)

    @api.put("/api/chess/queue")
    def chess_queue(con: Con, v: Me, search: bool = Body(embed=True),
                    control: str = Body(chess.DEFAULT_CONTROL, max_length=6)):
        return chess.queue(con, v, search, control)

    @api.post("/api/chess/invites/{uid}")
    def chess_invite(uid: ChessId, con: Con, v: Me, control: str = Body(chess.DEFAULT_CONTROL, embed=True, max_length=6),
                     ranked: bool = Body(False), username: str | None = Body(None, max_length=33)):
        return chess.invite(con, v, uid, control, ranked, username)

    @api.put("/api/chess/invites/{uid}/mute")
    def chess_mute(uid: ChessId, con: Con, v: Me, muted: bool = Body(embed=True)):
        return chess.set_invite_mute(con, v, uid, muted)

    @api.post("/api/chess/invites/{iid}/{action}")
    def chess_answer(iid: ChessId, action: Literal["accept", "decline", "cancel"], con: Con, v: Me):
        return chess.answer(con, v, iid, action)

    @api.get("/api/chess/history")
    def chess_history(con: Con, v: Me, _: NoStore, before: int = Query(2**63 - 1, ge=1, le=2**63 - 1)):
        return chess.history(con, v, before)

    @api.get("/api/chess/games/{gid}")
    def chess_game(gid: ChessId, con: Con, v: Me, _: NoStore, version: int | None = Query(None, alias="v")):
        game = chess.game(con, v, gid, version)
        return Response(status_code=204, headers={"Cache-Control": "no-store"}) if game is None else game

    @api.post("/api/chess/games/{gid}/{action}")
    def chess_play(gid: ChessId, action: Literal["move", "resign", "draw", "decline"], con: Con, v: Me,
                   version: int = Body(embed=True, ge=1), ply: int = Body(embed=True, ge=0),
                   move: str | None = Body(None, max_length=5)):
        return chess.play(con, v, gid, action, version, ply, move)

    @api.get("/api/chess/tournaments")
    def chess_tournaments(con: Con, v: Me, _: NoStore):
        return chess_tournament.listing(con, v)

    @api.post("/api/chess/tournaments")
    def chess_create_tournament(con: Con, v: Me, name: str = Body(max_length=80),
                                format: Literal["round_robin", "knockout"] = Body(),
                                capacity: int = Body(ge=2, le=32), control: str = Body(max_length=6),
                                legs: int = Body(ge=1, le=chess_tournament.MAX_KNOCKOUT_LEGS)):
        return chess_tournament.create(con, v, name, format, capacity, control, legs)

    @api.get("/api/chess/tournaments/{code}")
    def chess_tournament_page(code: TournamentCode, con: Con, v: Me, _: NoStore):
        return chess_tournament.detail(con, v, code)

    @api.put("/api/chess/tournaments/{code}/application")
    def chess_tournament_application(code: TournamentCode, con: Con, v: Me, consent: str = Body(embed=True, max_length=32)):
        return chess_tournament.apply(con, v, code, consent)

    @api.delete("/api/chess/tournaments/{code}/application")
    def chess_tournament_leave(code: TournamentCode, con: Con, v: Me):
        return chess_tournament.leave(con, v, code)

    @api.put("/api/chess/tournaments/{code}/applications/{uid}")
    def chess_tournament_decide(code: TournamentCode, uid: ChessId, con: Con, v: Me, accept: bool = Body(embed=True)):
        return chess_tournament.decide(con, v, code, uid, accept)

    @api.post("/api/chess/tournaments/{code}/start")
    def chess_tournament_start(code: TournamentCode, con: Con, v: Me):
        return chess_tournament.start(con, v, code)

    @api.delete("/api/chess/tournaments/{code}/archive")
    def chess_tournament_clear_archive(code: TournamentCode, con: Con, v: Me):
        return chess_tournament.clear_archive(con, v, code)

    @api.post("/api/chess/tournaments/{code}/tie-break")
    def chess_tournament_tie(code: TournamentCode, con: Con, v: Me, target: int = Body(ge=0, le=2**63 - 1), after: int = Body(ge=0, le=2**63 - 1)):
        return chess_tournament.tie_break(con, v, code, target, after)

    @api.put("/api/chess/tournaments/{code}/games/{gid}/ready")
    def chess_tournament_ready(code: TournamentCode, gid: ChessId, con: Con, v: Me, watch: bool = Body(False, embed=True)):
        return chess_tournament.ready(con, v, code, gid, watch)
