"""Friends, people you may know, the invite link, a person's page (logic/profiles.py, logic/friends.py)."""
from __future__ import annotations

from fastapi import APIRouter, Body, Query, Response

from .. import logic
from ..app import Con, Me, NoStore
from ..db import tx
from ..logic import ApiError, friend_contact
from .shared import Setup


def add(api: APIRouter, s: Setup) -> None:
    cfg = s.cfg

    @api.get("/api/users/{uid}")
    def person(uid: int, con: Con, v: Me, _: NoStore):
        out = logic.person(con, v, uid)
        if cfg.forum and v.role in ("admin", "moderator") and (profile := logic.forum.public_profile(con, v, uid)):
            out["forum"] = profile
        if card := logic.bday.of_friend(con, v, uid):  # their birthday today, for the friends they allowed: a card to sign
            out["bday"] = card
        return out

    @api.post("/api/friends/{uid}/contact")
    def contact(uid: int, con: Con, v: Me, _: NoStore):
        return friend_contact.contact(con, v, uid)

    @api.delete("/api/friends/{uid}/contact", status_code=204)
    def contact_take_back(uid: int, con: Con, v: Me, _: NoStore):
        friend_contact.take_back(con, v, uid)

    @api.get("/api/friends/contact/export")
    def contact_export(con: Con, v: Me, _: NoStore):
        logic.need_student(v)
        return friend_contact.export_account(con, v.id)

    @api.post("/api/friends/contact/{rid}/answer", status_code=204)
    def contact_answer(rid: int, con: Con, v: Me, _: NoStore, body: dict = Body(...)):
        if not isinstance(body.get("yes"), bool):
            raise ApiError("bad_input")
        asker = body.get("asker", 0)
        if type(asker) is not int or not 0 <= asker < 2**63:
            raise ApiError("bad_input")
        friend_contact.answer(con, v, rid, body["yes"], asker)

    # ---- friends ----
    @api.get("/api/friends")
    def friends(con: Con, v: Me, _: NoStore):
        with tx(con, write=False):
            return logic.friends(con, v)

    @api.get("/api/streaks/board")  # the app-wide streak board: the first 50 and my place
    def streak_board(con: Con, v: Me):
        return logic.profiles.board(con, v)

    @api.get("/api/awards/ranking")
    def medal_ranking(con: Con, v: Me, _: NoStore):
        return logic.profiles.medal_ranking(con, v)

    @api.get("/api/friends/find")
    def find_friend(con: Con, v: Me, username: str = ""):
        return logic.find_student(con, v, username)

    @api.post("/api/friends/requests")
    def ask_friend(con: Con, v: Me, body: dict = Body(...)):
        uid = body.get("userId")
        if not isinstance(uid, int) or isinstance(uid, bool) or not 0 < uid < 2 ** 53:
            raise ApiError("bad_input")
        return logic.ask_friend(con, v, uid, body.get("cv"), body.get("cvConsent"))

    @api.get("/api/friends/requests/{uid}/cv")
    def request_cv(uid: int, con: Con, v: Me, _: NoStore):
        return logic.friend_cv.show(con, v, uid)

    @api.delete("/api/friends/requests/{uid}/cv", status_code=204)
    def hide_request_cv(uid: int, con: Con, v: Me, _: NoStore):
        logic.friend_cv.hide(con, v, uid)

    @api.post("/api/friends/requests/{uid}/{answer}")
    def answer_friend(uid: int, answer: str, con: Con, v: Me):
        if answer not in ("accept", "decline"):
            raise ApiError("not_found")
        return logic.answer_friend(con, v, uid, answer == "accept")

    @api.delete("/api/friends/requests/{uid}", status_code=204)
    def take_back_request(uid: int, con: Con, v: Me):
        logic.take_back_request(con, v, uid)

    @api.delete("/api/friends/{uid}", status_code=204)
    def unfriend(uid: int, con: Con, v: Me):
        logic.unfriend(con, v, uid)

    @api.post("/api/pymk/dismiss", status_code=204)  # People you may know: the card's x (logic/pymk.py)
    def pymk_dismiss(con: Con, v: Me, body: dict = Body(...)):
        logic.pymk.dismiss(con, v, body.get("id"))

    @api.get("/api/friends/joined")  # my invite QR on screen: who has just become my friend
    def friend_joined(con: Con, v: Me, since: int = 0):
        return logic.friend_joined(con, v, since)

    @api.get("/api/invite/{code}")  # my one invite link r_<link code> opened: whose it is (adds nobody)
    def link_card(code: str, con: Con, v: Me):
        return logic.link_card(con, v, code)

    @api.post("/api/invite/{code}")  # its "Add as a friend": friends at once
    def add_by_link(code: str, con: Con, v: Me):
        return logic.add_by_link(con, v, code)

    # ---- the anonymous New Year pen pal (logic/penpal.py) (ENABLE_PENPAL off: app._DisabledAreas answers 404) ----

    @api.get("/api/penpal")  # my consent, the queue or my pair (masks and words), why I may not take part
    def penpal(con: Con, v: Me, _: NoStore, version: str | None = Query(None, alias="v", max_length=24)):
        state = logic.penpal.view(con, v, version)
        return Response(status_code=204, headers={"Cache-Control": "private, no-store"}) if state is None else state

    @api.post("/api/penpal/join")  # the rules' box and "I am 18" ticked: into the day's batch
    def penpal_join(con: Con, v: Me, body: dict = Body(...)):
        return logic.penpal.join(con, v, body)

    @api.post("/api/penpal/leave")  # out of the queue or the pair (the other side sees "left"), or done with an ended one
    def penpal_leave(con: Con, v: Me, body: dict | None = Body(None)):  # {waiting: true}: the queue alone
        return logic.penpal.leave(con, v, (body or {}).get("waiting") is True)

    @api.post("/api/penpal/msgs")
    def penpal_write(con: Con, v: Me, body: dict = Body(...)):
        return logic.penpal.write(con, v, body)

    @api.post("/api/penpal/reveal")  # my answer to "show my Telegram if they agree too" (logic/penpal.py vote)
    def penpal_reveal(con: Con, v: Me, body: dict = Body(...)):
        return logic.penpal.vote(con, v, body)

    @api.post("/api/penpal/report")  # the pair shuts for both and goes, whole, to the app's staff
    def penpal_report(con: Con, v: Me):
        return logic.penpal.report(con, v)
