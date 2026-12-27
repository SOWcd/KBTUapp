"""An event in a club's Studio: create and edit, publish, co-hosts, crew, the door, attendees, reports, tournaments
(logic/organizing.py and its parts)."""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool

from .. import logic, media, texts
from ..app import GUEST_LIST_BYTES, MATCH_SCORE_ROUTE, Con, Me, NoStore, Reports, _img, board_on, json_body, read_upload
from ..logic import ApiError, mc_smp
from .shared import Setup


def add(api: APIRouter, s: Setup) -> None:
    app, cfg, photos, one_upload, send_file = s.app, s.cfg, s.photos, s.one_upload, s.send_file

    @api.get("/api/events/{eid}/teams")
    def teams_list(eid: int, con: Con, v: Me):
        return logic.evteams.teams_list(con, v, eid)

    @api.post("/api/events/{eid}/teams/form")
    def teams_form(eid: int, con: Con, v: Me, body: dict = Body(default={})):
        return logic.evteams.form(con, v, eid, body.get("all", False))  # all: every short team, open or not

    @api.put("/api/events/{eid}/teams/people/{uid}")
    def teams_move(eid: int, uid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.evteams.move(con, v, eid, uid, body.get("team"))

    @api.post("/api/events/{eid}/teams/people/{uid}/remind")
    def teams_remind(eid: int, uid: int, con: Con, v: Me):
        return logic.evteams.remind(con, v, eid, uid)

    @api.get("/api/events/{eid}/groups")
    def event_groups(eid: int, con: Con, v: Me):
        return logic.tournament.groups_board(con, v, eid)

    @api.post("/api/events/{eid}/groups")
    def draw_groups(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.tournament.groups_draw(con, v, eid, body)

    @api.put("/api/events/{eid}/groups/{gid}/teams")
    def move_group_teams(eid: int, gid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.tournament.groups_move(con, v, eid, gid, body)

    @api.put(MATCH_SCORE_ROUTE)
    async def score_match(mid: int, request: Request, con: Con, v: Me, body: dict | None = Body(None)):
        if body is None and not await request.body():
            raise ApiError("bad_input")
        return await run_in_threadpool(logic.tournament.score, con, v, mid, body)

    @api.delete("/api/events/{eid}/groups", status_code=204)
    def remove_groups(eid: int, con: Con, v: Me):
        logic.tournament.groups_remove(con, v, eid)

    @api.get("/api/events/{eid}/bracket")
    def event_bracket(eid: int, con: Con, v: Me):
        return logic.tournament.bracket_board(con, v, eid)

    @api.post("/api/events/{eid}/bracket")
    def draw_bracket(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.tournament.bracket_draw(con, v, eid, body)

    @api.get("/api/events/{eid}/people/{uid}/contact")
    def attendee_contact(eid: int, uid: int, con: Con, v: Me, _: NoStore):  # a handle never kept after the right to it is gone
        return logic.attendee_contact(con, v, eid, uid)  # one person's @username at a time, audited, capped

    @api.post("/api/events/{eid}/people/{uid}/ask")
    def attendee_ask(eid: int, uid: int, request: Request, con: Con, v: Me):
        # The bot's button needs the organizer's username from their signed Mini App data.
        nick = None if getattr(request.state, "web_token", "") else request.state.tg.get("username")
        return logic.attendee_ask(con, v, eid, uid, nick)

    @api.delete("/api/events/{eid}/people/{uid}", status_code=204)
    def remove_person(eid: int, uid: int, con: Con, v: Me):
        logic.remove_seats(con, v, eid, uid=uid)

    @api.delete("/api/events/{eid}/teams/{tid}", status_code=204)
    def remove_team(eid: int, tid: int, con: Con, v: Me, body: dict = Body(default={})):
        logic.remove_seats(con, v, eid, team=tid, people=body.get("people"))  # the roster the confirm showed

    @api.get("/api/orgs/{oid}/memo")
    def org_memo(oid: int, con: Con, v: Me, later: bool = False):
        return logic.memo(con, v, oid, later)

    @api.post("/api/orgs/{oid}/memo/item")
    def memo_item(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return {"text": logic.memo_item(con, v, oid, body)}

    @api.post("/api/orgs/{oid}/memo/opened", status_code=204)
    def memo_opened(oid: int, con: Con, v: Me):
        logic.memo_opened(con, v, oid)

    @api.post("/api/orgs/{oid}/memo/sent", status_code=204)
    def memo_sent(oid: int, con: Con, v: Me, body: dict = Body(...)):
        logic.memo_sent(con, v, oid, body.get("ids"))

    @api.post("/api/orgs/{oid}/memo/again/{eid}", status_code=204)
    def memo_again(oid: int, eid: int, con: Con, v: Me):
        logic.memo_again(con, v, oid, eid)

    @api.put("/api/orgs/{oid}/memo/sign")
    def memo_sign(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.memo_sign(con, v, oid, body)

    @api.post("/api/events/{eid}/place")
    def change_place(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.change_place(con, v, eid, body.get("place"))

    @api.get("/api/orgs/{oid}/events")
    def org_events(oid: int, con: Con, v: Me):
        return logic.org_events(con, v, oid)

    @api.post("/api/orgs/{oid}/events")
    def create_event(oid: int, con: Con, v: Me, body: dict = Body(...)):
        body = body if board_on(app.state.cfg, v) else {k: x for k, x in body.items() if k != "form"}  # questions: BOARD's policy
        return (logic.staff_create_event if v.staff_org else logic.create_event)(con, v, oid, body)

    @api.get("/api/events/{eid}/volunteers")
    def volunteers(eid: int, con: Con, v: Me):
        return logic.volunteers_list(con, v, eid)

    @api.put("/api/events/{eid}/volunteers/{uid}")
    def volunteer_decide(eid: int, uid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.volunteer_decide(con, v, eid, uid, body.get("yes"))

    @api.put("/api/events/{eid}/team-asks/{uid}", status_code=204)
    def team_decide(eid: int, uid: int, con: Con, v: Me, body: dict = Body(...)):
        logic.team_decide(con, v, eid, uid, body.get("yes"))

    @api.post("/api/events/{eid}/chat")
    def chat_start(eid: int, con: Con, v: Me):
        token = logic.chat_start(con, v, eid)  # the bot comes in as an admin that may add people, pin and delete
        return {"url": f"https://t.me/{cfg.bot_username}?startgroup=ec_{token}&admin=invite_users+pin_messages+delete_messages+restrict_members"}

    @api.put("/api/events/{eid}/chat")
    def chat_set(eid: int, con: Con, v: Me, body: dict = Body(...)):
        """The organizers' own group by its link (any t.me or invite link); null removes it. Errors: bad_input, closed."""
        return {"chat": logic.chat_set(con, v, eid, str(body["link"]) if body.get("link") else None)}

    @api.post("/api/events/{eid}/publish")
    def publish(eid: int, con: Con, v: Me):
        return logic.publish_event(con, v, eid)

    # a member's own draft to the club's President and Vices, and their answer (organizing.submit_event)
    @api.post("/api/events/{eid}/submit")
    def submit_event(eid: int, con: Con, v: Me):
        return logic.submit_event(con, v, eid)

    @api.post("/api/events/{eid}/review")
    def review_event(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.review_event(con, v, eid, body.get("ok"), body.get("reason"))

    @api.post("/api/events/{eid}/cancel")
    def cancel(eid: int, con: Con, v: Me):
        return logic.cancel_event(con, v, eid)

    # the event's one document (its rules): the PDF is the body, as in /api/photos; only its pages' pictures are kept
    @api.put("/api/events/{eid}/doc")
    async def put_event_doc(eid: int, request: Request, con: Con, v: Me, title: str | None = Query(None, max_length=200)):
        with one_upload(v.id):  # 30 pages hold a picture thread a while
            await run_in_threadpool(logic.doc_check, con, v, eid)  # a plain no costs no upload
            await run_in_threadpool(logic.core.upload_attempt, con, v, "document")
            data = await read_upload(request, logic.DOC_BYTES)
            try:
                pages = await _img(logic.render_doc, data, photos)  # the pages render in a child process (pdfpages.py)
            except media.BadImage as exc:
                raise ApiError("bad_input", str(exc)) from None
            try:
                out, gone = await run_in_threadpool(logic.put_doc, con, v, eid, title, pages)
            except BaseException:  # the event went meanwhile, or anything else: no files left behind without a row
                media.drop(photos, [p["path"] for p in pages])
                raise
            media.drop(photos, gone)
            return out

    @api.delete("/api/events/{eid}/doc", status_code=204)
    def drop_event_doc(eid: int, con: Con, v: Me):
        media.drop(photos, logic.drop_doc(con, v, eid))

    # a co-host club (logic/cohosts.py): the host invites one, its Vice+ answers in Studio, either side ends it
    @api.put("/api/events/{eid}/cohost")
    def cohost_invite(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.cohosts.invite(con, v, eid, body.get("orgId"))

    @api.delete("/api/events/{eid}/cohost", status_code=204)
    def cohost_end(eid: int, con: Con, v: Me):
        logic.cohosts.end(con, v, eid)

    @api.put("/api/events/{eid}/cohost/place")
    def cohost_place(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.cohosts.place(con, v, eid, body)

    @api.post("/api/events/{eid}/cohost/answer")
    def cohost_answer(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.cohosts.answer(con, v, eid, body.get("yes"), body.get("mute", False))

    @api.delete("/api/orgs/{oid}/mutes/{muted}", status_code=204)
    def cohost_unmute(oid: int, muted: int, con: Con, v: Me):
        logic.cohosts.unmute(con, v, oid, muted)

    # an event's temporary door helpers (logic/crew.py): a running club's President or Vice gives and takes back
    @api.put("/api/events/{eid}/crew")
    def crew_put(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.crew.put(con, v, eid, body.get("userId"), body.get("kind"))

    @api.delete("/api/events/{eid}/crew/{uid}")
    def crew_drop(eid: int, uid: int, con: Con, v: Me):
        return logic.crew.drop(con, v, eid, uid)

    # a club's report after its event (logic/evreports.py, REPORTS=1): the club's people with the "reports" right
    @api.get("/api/events/{eid}/report")
    def report_get(eid: int, con: Con, v: Reports, _: NoStore, org: int | None = None):  # org: whose report (the co-host's; the host's by default)
        return logic.evreports.get(con, v, eid, org)

    @api.patch("/api/events/{eid}/report")
    def report_save(eid: int, con: Con, v: Reports, _: NoStore, body: dict = Body(...), org: int | None = None):
        return logic.evreports.save(con, v, eid, body, org)

    @api.put("/api/events/{eid}/report/marks/{uid}")
    def report_mark(eid: int, uid: int, con: Con, v: Reports, _: NoStore, body: dict = Body(...), org: int | None = None):
        return logic.evreports.mark(con, v, eid, uid, body, org)

    @api.post("/api/orgs/{oid}/reports/export", status_code=204)
    async def export_team_log(oid: int, con: Con, v: Reports, request: Request):
        tg_id = request.state.tg["id"]
        lang, org, people = await run_in_threadpool(logic.evreports.export, con, v, oid, tg_id)
        await send_file(tg_id, *texts.team_log_csv(lang, org, people))

    @api.get("/api/orgs/{oid}/cohosts")
    def cohost_invites(oid: int, con: Con, v: Me):
        return logic.cohosts.invites(con, v, oid)

    @api.get("/api/events/{eid}/attendees")
    def attendees(eid: int, con: Con, v: Me):
        return logic.attendees(con, v, eid)

    @api.post("/api/events/{eid}/checkin")
    def checkin(eid: int, con: Con, v: Me, body: dict = Body(...)):
        """A scanned or typed code, or {userId}: by name from the door list (no QR)."""
        uid, code = body.get("userId"), body.get("code")
        if isinstance(uid, int) and not isinstance(uid, bool):
            return logic.checkin_by_name(con, v, eid, uid, body.get("admit") is True)
        if not isinstance(code, str) or len(code) > 64:
            raise ApiError("bad_input")
        return logic.checkin(con, v, eid, code, body.get("admit") is True)

    @api.get("/api/events/{eid}/door-pending")
    def door_pending(eid: int, con: Con, v: Me):
        return logic.organizing.pending_count(con, v, eid)

    @api.post("/api/events/{eid}/door-pending/tick")
    def door_tick(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.organizing.tick_pending(con, v, eid, body.get("key"), body.get("adult"), body.get("came", True), body.get("at"))

    @api.post("/api/events/{eid}/door-pending/walk-in")
    def door_walk_in(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.organizing.add_walk_in(con, v, eid, body.get("name"), body.get("team"), body.get("adult"))

    # the organizers' own guest list from Studio: {rows: [[name, student ID, 18+, username, team]], save}; a preview without save
    @api.post("/api/events/{eid}/guest-list")
    def guest_list(eid: int, con: Con, v: Me, body: object = Depends(json_body(GUEST_LIST_BYTES))):
        if not isinstance(body, dict):
            raise ApiError("bad_input")
        return logic.organizing.guest_list(con, v, eid, body.get("rows"), body.get("save"), body.get("dropped", 0))

    @api.post("/api/events/{eid}/guest-list/export", status_code=204)
    async def export_guest_list(eid: int, con: Con, v: Me):
        """Like the attendees' CSV: the bot sends it to the asker's own chat."""
        e, people = await run_in_threadpool(logic.organizing.guest_list_export, con, v, eid)
        u = logic.one(con, "SELECT tg_id, lang FROM users WHERE id = ?", v.id)
        await send_file(u["tg_id"], *texts.guest_list_csv(u["lang"], e["title"], people))

    @api.post("/api/events/{eid}/age")
    def mark_age(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.organizing.mark_age(con, v, eid, body.get("user_id"), body.get("adult"))

    @api.post("/api/events/{eid}/age/notify")
    def notify_minors(eid: int, con: Con, v: Me):
        return logic.organizing.notify_minors(con, v, eid)

    @api.post("/api/events/{eid}/updates")
    def post_update(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.post_update(con, v, eid, body.get("body") if isinstance(body.get("body"), str) else "")

    @api.delete("/api/events/{eid}/updates/{uid}", status_code=204)
    def delete_update(eid: int, uid: int, con: Con, v: Me):
        logic.delete_update(con, v, eid, uid)

    @api.delete("/api/events/{eid}/checkin/{uid}", status_code=204)
    def undo_checkin(eid: int, uid: int, con: Con, v: Me, at: int | None = None):
        logic.undo_checkin(con, v, eid, uid, at)

    @api.get("/api/events/{eid}/door")
    def door(eid: int, con: Con, v: Me):
        return logic.door(con, v, eid)

    # ------------------------------------------------------------ attendee list as a file

    @api.post("/api/events/{eid}/attendees/export", status_code=204)
    async def export_attendees(eid: int, con: Con, v: Me):
        """The bot sends the CSV to the organizer's own chat: it opens on any phone and can be forwarded (a download
        link would need the app's sign-in, which Telegram's downloader doesn't carry)."""
        e, people = await run_in_threadpool(logic.attendees_export, con, v, eid)
        count = await run_in_threadpool(mc_smp.event_applications_count, con, v, cfg, e["org_id"])
        smp = (count, f"https://t.me/{cfg.bot_username}?startapp=mc_apps") if count is not None else None
        u = logic.one(con, "SELECT tg_id, lang FROM users WHERE id = ?", v.id)
        await send_file(u["tg_id"], *texts.attendees_csv(u["lang"], e["title"], people, smp=smp))

    @api.put("/api/events/{eid}/reg-until")
    def set_reg_until(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.set_reg_until(con, v, eid, body.get("until"))

    # Secret Santa (logic/santa.py): the one draw. No route reads pairs: each giver's own is on the event's page
    @api.post("/api/orgs/{oid}/santa")  # Studio's one button: the club's game, made and published (or the running one)
    def santa_start(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.santa.start(con, v, oid, body)

    @api.post("/api/events/{eid}/santa/draw")
    def santa_draw(eid: int, con: Con, v: Me):
        return logic.santa.draw(con, v, eid)

    @api.put("/api/events/{eid}/santa")  # the game's budget and deadline, until the draw
    def santa_settings(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.santa.settings(con, v, eid, body)

    @api.post("/api/events/{eid}/santa/remind")  # "Remind those not in yet", once a day
    def santa_remind(eid: int, con: Con, v: Me):
        return logic.santa.remind(con, v, eid)

    @api.post("/api/events/{eid}/door-open")
    def open_door(eid: int, con: Con, v: Me):
        return logic.open_door(con, v, eid)
