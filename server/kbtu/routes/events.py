"""Events for a guest: the Afisha, the Gallery, one event, registration and teams, saving, rating, Secret Santa's wish
and chat (logic/seats.py and its parts)."""
from __future__ import annotations

import hmac

from fastapi import APIRouter, Body, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from .. import logic, media
from ..app import Con, Me, _picture, board_on, read_upload
from ..logic import ApiError
from .shared import Setup


def add(api: APIRouter, s: Setup) -> None:
    app, cfg, photos, receipts, one_upload = s.app, s.cfg, s.photos, s.receipts, s.one_upload

    # ------------------------------------------------------------ events

    @api.get("/api/events")
    def list_events(request: Request, con: Con, v: Me, frm: int | None = Query(None, alias="from"), to: int | None = None,
            org: int | None = None):
        if not getattr(request.state, "web_token", ""):
            logic.guests.claim_username(con, v.id, request.state.tg)  # as /api/me: a first launch asks both at once, and the phone keeps its tickets from this one
        return logic.events(con, v, frm, to, org)

    @api.get("/api/events/past")
    def list_past(con: Con, v: Me, org: int | None = None, mine: bool = False, attended: bool = False):
        return logic.past_events(con, v, org, mine, attended)

    # events held outside KBTU (logic/outside.py): a list of their own, never in the two above
    @api.get("/api/events/outside")
    def list_outside(con: Con, v: Me):
        return logic.outside.listed(con, v)

    @api.post("/api/events/outside/{eid}/open", status_code=204)
    def open_outside(eid: int, con: Con, v: Me):
        logic.outside.opened(con, v, eid)

    @api.post("/api/events/outside/{eid}/going")
    def going_outside(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.outside.going(con, v, eid, body.get("on"))

    @api.get("/api/gallery")
    def gallery(con: Con, v: Me, before: int | None = Query(None, ge=0, lt=1 << 62), limit: int = Query(logic.gallery.PAGE, ge=1, le=logic.gallery.PAGE),
            topic: str | None = Query(None, max_length=16)):
        return logic.gallery.feed(con, v, before, limit, topic)

    @api.post("/api/gallery")
    async def post_gallery_photo(request: Request, con: Con, v: Me, event: int | None = Query(None, ge=1, lt=1 << 62),
            topic: str | None = Query(None, max_length=16), place: str | None = Query(None, max_length=8),
            consent: str | None = Query(None, max_length=12)):
        """A photo into the Gallery (GALLERY), the file is the body as in /api/photos; `event`: into its album too;
        `topic` (gallery.TOPICS): an old bundle's theme; `place` (gallery.PLACES): where the phone says it was taken."""
        with one_upload(v.id):
            await run_in_threadpool(logic.gallery.check, con, v, event, topic, place, consent)  # a plain no costs no upload
            data = await read_upload(request)
            await run_in_threadpool(logic.gallery.attempt, con, v, event, topic, place, consent)
            saved = await _picture(media.save_gallery, data, photos)
            try:
                return await run_in_threadpool(logic.gallery.post, con, v, saved, event, topic, place, consent)
            except BaseException:  # refused on the second look (the flag, the album filled), or anything else: no file left behind without a row
                if logic.photo_free(con, saved["path"]):
                    media.drop(photos, [saved["path"]])
                raise

    @api.delete("/api/gallery/{fid}", status_code=204)
    def drop_gallery_photo(fid: int, con: Con, v: Me):
        media.drop(photos, logic.gallery.delete_mine(con, v, fid))

    @api.get("/api/events/{eid}/ics")
    def event_ics(eid: int, con: Con, k: str = ""):
        # no session: Telegram hands the link to the phone's browser, which gives the file to the calendar
        if not hmac.compare_digest(k.encode(), logic.ics_sig(eid).encode()):
            raise ApiError("not_found")
        return Response(logic.event_ics(con, eid, f"https://t.me/{cfg.bot_username}?startapp=ev_{eid}"), media_type="text/calendar; charset=utf-8",
                        headers={"Content-Disposition": f'inline; filename="kbtu-event-{eid}.ics"', "Cache-Control": "no-store"})

    @api.get("/api/events/{eid}")
    def get_event(eid: int, con: Con, v: Me):
        return logic.event(con, v, eid)

    @api.post("/api/events/{eid}/registration")
    def register(eid: int, con: Con, v: Me, body: dict = Body(default={})):
        if body.get("team") is not None or body.get("teamConsent") is not None:  # a team event's sign-up: a team made or joined, the consent line seen (evteams.py)
            return logic.evteams.signup(con, v, eid, body.get("team"), body.get("ref"), body.get("phone"), body.get("answers"), body.get("wish"), body.get("teamConsent"))
        return logic.register(con, v, eid, body.get("ref"), body.get("phone"), body.get("answers"), body.get("wish"))

    # team events (logic/evteams.py): my team (create, join by link, leave; the captain's rename, "find us teammates",
    # a new link, remove), an invite link's team, and the organizer's list, "Form teams" and moves
    @api.post("/api/events/{eid}/team")
    def team_create(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.evteams.create(con, v, eid, body.get("name"))

    @api.post("/api/events/{eid}/team/join")
    def team_join(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.evteams.join(con, v, eid, body.get("token"))

    @api.delete("/api/events/{eid}/team")
    def team_leave(eid: int, con: Con, v: Me):
        return logic.evteams.leave(con, v, eid)

    @api.patch("/api/events/{eid}/team")
    def team_edit(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.evteams.edit(con, v, eid, body)

    @api.post("/api/events/{eid}/team/link")
    def team_new_link(eid: int, con: Con, v: Me):
        return logic.evteams.new_link(con, v, eid)

    @api.delete("/api/events/{eid}/team/members/{uid}")
    def team_remove(eid: int, uid: int, con: Con, v: Me):
        return logic.evteams.remove(con, v, eid, uid)

    @api.get("/api/team-invites/{token}")
    def team_invite(token: str, con: Con, v: Me):
        return logic.evteams.invite(con, v, token)

    @api.delete("/api/events/{eid}/registration")
    def unregister(eid: int, con: Con, v: Me, expected: str | None = None):
        return logic.unregister(con, v, eid, expected)

    @api.put("/api/events/{eid}/saved", status_code=204)
    def save(eid: int, con: Con, v: Me):
        logic.set_saved(con, v, eid, True)

    @api.delete("/api/events/{eid}/saved", status_code=204)
    def unsave(eid: int, con: Con, v: Me):
        logic.set_saved(con, v, eid, False)

    @api.patch("/api/events/{eid}")
    def update_event(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.update_event(con, v, eid, body if board_on(app.state.cfg, v) else {k: x for k, x in body.items() if k != "form"})

    @api.post("/api/events/{eid}/volunteer")
    def volunteer_apply(eid: int, con: Con, v: Me, body: dict = Body(default={})):
        return logic.volunteer_apply(con, v, eid, body.get("note"))

    @api.delete("/api/events/{eid}/volunteer")
    def volunteer_leave(eid: int, con: Con, v: Me):
        return logic.volunteer_leave(con, v, eid)

    # a host club's member asks to come as a guest; its President or a Vice answers (seats.team_ask)
    @api.post("/api/events/{eid}/team-ask")
    def team_ask(eid: int, con: Con, v: Me):
        return logic.team_ask(con, v, eid)

    @api.delete("/api/events/{eid}/team-ask")
    def team_unask(eid: int, con: Con, v: Me):
        return logic.team_unask(con, v, eid)

    @api.get("/api/events/{eid}/team-asks")
    def team_asks(eid: int, con: Con, v: Me):
        return logic.team_asks(con, v, eid)

    @api.delete("/api/events/{eid}", status_code=204)
    def delete_event(eid: int, con: Con, v: Me):
        if v.role == "admin":  # the app's admin: hidden now, gone in a day, audited, with its Undo (Admin → Done)
            return logic.admin_delete_event(con, v, eid)
        gone, photo = logic.delete_event(con, v, eid)
        media.drop(receipts, gone)
        media.drop(photos, photo)

    @api.put("/api/events/{eid}/rating")
    def rate_event(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.rate_event(con, v, eid, body.get("score"), body.get("comment"))

    @api.put("/api/events/{eid}/rating/dismiss", status_code=204)
    def dismiss_event_rating(eid: int, con: Con, v: Me):
        logic.organizing.dismiss_rating(con, v, eid)

    @api.post("/api/events/{eid}/seats")
    def add_seats(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.add_seats(con, v, eid, body.get("add"))

    @api.post("/api/events/{eid}/decline")
    def decline(eid: int, con: Con, v: Me, body: dict | None = Body(None)):
        return logic.decline(con, v, eid, (body or {}).get("note"))

    @api.get("/api/events/{eid}/meeting")
    def meeting_answers(eid: int, con: Con, v: Me):
        return logic.meeting_answers(con, v, eid)

    @api.get("/api/events/{eid}/leaders")
    def leaders_answers(eid: int, con: Con, v: Me):
        return logic.leaders_answers(con, v, eid)

    @api.get("/api/events/{eid}/invites")
    def event_invites(eid: int, con: Con, v: Me):
        return logic.event_invites(con, v, eid)

    @api.post("/api/events/{eid}/invites")
    def invite_friend(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.invite_friend(con, v, eid, body.get("userId"))

    @api.post("/api/events/{eid}/photos")
    async def add_album_photo(eid: int, request: Request, con: Con, v: Me):
        """A photo for the guests' album: the file is the body, like /api/photos. One at a time and counted before the
        body is read: the room check below is only a first look, so parallel uploads would all pass it and be decoded."""
        with one_upload(v.id):
            if not await run_in_threadpool(logic.can_add_album_photo, con, v, eid):  # a plain no costs no upload
                raise ApiError("forbidden")
            await run_in_threadpool(logic.core.upload_attempt, con, v, "album")
            data = await read_upload(request)
            saved = await _picture(lambda d: media.save(d, photos, media.private_name(d), trim=True), data)
            try:
                return await run_in_threadpool(logic.add_album_photo, con, v, eid, saved)
            except BaseException:  # the album filled meanwhile, or anything else: no public file left without a row
                if logic.photo_free(con, saved["path"]):
                    media.drop(photos, [saved["path"]])
                raise

    @api.delete("/api/events/{eid}/photos/{fid}")
    def remove_album_photo(eid: int, fid: int, con: Con, v: Me):
        ev, gone = logic.remove_album_photo(con, v, eid, fid)
        media.drop(photos, gone)
        return ev

    @api.put("/api/events/{eid}/santa/wish")  # my own wishlist, changed while I'm in (before and after the draw)
    def santa_wish(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.santa.rewish(con, v, eid, body.get("wish"))

    @api.get("/api/events/{eid}/santa/chat")  # my two threads (with my person, with my Santa): the pair's own people alone
    def santa_chat(eid: int, con: Con, v: Me):
        return logic.santa.chat(con, v, eid)

    @api.post("/api/events/{eid}/santa/chat")
    def santa_write(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.santa.write(con, v, eid, body)

    @api.post("/api/events/{eid}/santa/chat/report", status_code=204)
    def santa_report(eid: int, con: Con, v: Me, body: dict = Body(...)):
        logic.santa.report(con, v, eid, body)
