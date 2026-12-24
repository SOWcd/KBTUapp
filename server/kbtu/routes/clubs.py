"""Clubs: the list and one club, following, joining, members, roles, tags, links, invites, starting a club and the
path to the official ✓ (logic/clubs.py)."""
from __future__ import annotations

import httpx
from fastapi import APIRouter, Body, Request
from fastapi.concurrency import run_in_threadpool

from .. import bot, bot_groups, logic, texts
from ..app import Con, Me, is_demo, log
from ..logic import ApiError
from .shared import Setup


def add(api: APIRouter, s: Setup) -> None:
    cfg, send_file = s.cfg, s.send_file

    # ------------------------------------------------------------ orgs and news

    @api.get("/api/orgs")
    def list_orgs(con: Con, v: Me):
        return logic.orgs(con, v)

    @api.get("/api/orgs/{oid}")
    def get_org(request: Request, oid: int, con: Con, v: Me):
        return {**logic.org(con, v, oid, demo=is_demo(request)), "clubChat": logic.chattree.offers_chat(con, v, oid)}

    @api.get("/api/orgs/{oid}/lent")  # the creator's Studio of a club he isn't in (X-Staff-Org): its President's membership
    def lent_studio(oid: int, con: Con, v: Me):
        return logic.lent_studio(con, v, oid)

    @api.put("/api/orgs/{oid}/subscription")
    def subscribe(oid: int, con: Con, v: Me):
        return logic.subscribe(con, v, oid, True)

    @api.delete("/api/orgs/{oid}/subscription")
    def unsubscribe(oid: int, con: Con, v: Me):
        return logic.subscribe(con, v, oid, False)

    @api.delete("/api/orgs/{oid}")
    def delete_org(oid: int, con: Con, v: Me):
        """The President's own empty club, made by mistake (logic.delete_org)."""
        logic.delete_org(con, v, oid)
        return {"ok": True}

    @api.post("/api/orgs/{oid}/join-requests")
    def apply(oid: int, con: Con, v: Me, body: dict | None = Body(None)):
        return logic.apply(con, v, oid, body)

    @api.delete("/api/orgs/{oid}/join-requests/mine")
    def withdraw(oid: int, con: Con, v: Me):
        return logic.withdraw(con, v, oid)

    @api.post("/api/orgs/{oid}/invites")
    def invite(oid: int, con: Con, v: Me, body: dict | None = Body(None)):
        return logic.invite(con, v, oid, body.get("dept") if isinstance(body, dict) else None)

    @api.post("/api/orgs/{oid}/team-link")  # the member link for the whole team, 7 days: the live one, else a new one
    def team_link(oid: int, con: Con, v: Me):
        return logic.team_link(con, v, oid)

    @api.delete("/api/orgs/{oid}/team-link", status_code=204)
    def team_link_off(oid: int, con: Con, v: Me):
        logic.team_link_off(con, v, oid)

    @api.post("/api/orgs/{oid}/team-link/back")  # Undo of turning it off: the same link again, moments later
    def team_link_back(oid: int, con: Con, v: Me):
        return logic.team_link_back(con, v, oid)

    @api.post("/api/invites/{token}")
    def accept_invite(token: str, con: Con, v: Me):
        return logic.accept_invite(con, v, token)

    @api.get("/api/orgs/{oid}/members")
    def team(oid: int, con: Con, v: Me):
        return logic.team(con, v, oid)

    @api.post("/api/orgs/{oid}/members/export", status_code=204)
    async def export_members(oid: int, con: Con, v: Me):
        """The roster as a CSV into the asker's chat with the bot, like the attendees' (send_file)."""
        o, people = await run_in_threadpool(logic.members_export, con, v, oid)
        u = logic.one(con, "SELECT tg_id, lang FROM users WHERE id = ?", v.id)
        await send_file(u["tg_id"], *texts.members_csv(u["lang"], o["name"], people))

    @api.post("/api/guard")
    async def guard(con: Con, v: Me, body: dict = Body(...)):
        """A stranger's join request held by our guard bot (bot._join): signed up now, they're let in. Only the person
        the request is theirs, and only as a student."""
        chat, who, qid = logic.guard_read(bot.guard_key(cfg), str(body.get("t") or ""))
        u = logic.one(con, "SELECT tg_id FROM users WHERE id = ?", v.id)
        if not v.student or not u or u["tg_id"] != who or logic.guard_join(con, chat, who) != "approve":
            raise ApiError("forbidden")  # the same rule as at the door, again now (an event's group since, unlinked, banned)
        await run_in_threadpool(logic.core.rate_attempt, con, v.id, "guard", 8)
        async with httpx.AsyncClient(timeout=15) as http:
            r = (await bot._tg(cfg, http, "answerChatJoinRequestQuery", {"chat_join_request_query_id": qid, "result": "approve"})).json()
            if not r.get("ok"):  # the query ran out: the request itself may still wait
                r = (await bot._tg(cfg, http, "approveChatJoinRequest", {"chat_id": chat, "user_id": who})).json()
        if not r.get("ok"):
            log.warning("guard: %s", str(r.get("description"))[:200])
            raise ApiError("conflict", "expired")
        return {"ok": True}

    @api.post("/api/orgs/{oid}/chat-link")
    async def club_chat_link(oid: int, con: Con, v: Me):
        """"Join the chat" (the bot's "you're in", the club's page): made at the tap, so one removed or banned since gets none."""
        chat = await run_in_threadpool(logic.chattree.main_chat, con, v, oid)
        if not chat:
            raise ApiError("forbidden")
        await run_in_threadpool(logic.core.rate_attempt, con, v.id, "club_chat", 6)
        async with httpx.AsyncClient(timeout=15) as http:
            url = await bot_groups.one_time_link(cfg, http, chat)
            if not url:  # no right to invite: remembered, and the button goes
                await bot_groups.may_invite(cfg, http, con, chat)
        if not url:
            raise ApiError("unavailable", "telegram")
        return {"url": url}

    @api.get("/api/orgs/{oid}/people")
    def people(oid: int, con: Con, v: Me):
        return logic.people(con, v, oid)

    @api.patch("/api/orgs/{oid}/members/{uid}")
    def update_member(oid: int, uid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.update_member(con, v, oid, uid, body)

    # Team 2.0: the club's roles and tags, probation, removal by request, bans
    @api.get("/api/orgs/{oid}/team")
    def team_setup(oid: int, con: Con, v: Me):
        return logic.team_setup(con, v, oid)

    @api.post("/api/orgs/{oid}/roles")
    def add_role(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.save_role(con, v, oid, body)

    @api.patch("/api/orgs/{oid}/roles/{rid}")
    def edit_role(oid: int, rid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.save_role(con, v, oid, body, rid)

    @api.put("/api/orgs/{oid}/roles/{rid}/people")
    def assign_role(oid: int, rid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.assign_role(con, v, oid, rid, body)

    @api.delete("/api/orgs/{oid}/roles/{rid}")
    def delete_role(oid: int, rid: int, con: Con, v: Me):
        return logic.delete_role(con, v, oid, rid)

    @api.post("/api/orgs/{oid}/tags")
    def add_tag(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.save_tag(con, v, oid, body)

    @api.patch("/api/orgs/{oid}/tags/{tid}")
    def edit_tag(oid: int, tid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.save_tag(con, v, oid, body, tid)

    @api.delete("/api/orgs/{oid}/tags/{tid}")
    def delete_tag(oid: int, tid: int, con: Con, v: Me):
        return logic.delete_tag(con, v, oid, tid)

    @api.post("/api/orgs/{oid}/members/{uid}/remove")
    def remove(oid: int, uid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.remove(con, v, oid, uid, body)

    @api.post("/api/orgs/{oid}/members/{uid}/back", status_code=204)  # still in the club's Telegram group: a Member again
    def add_back(oid: int, uid: int, con: Con, v: Me):
        logic.chatsync.add_back(con, v, oid, uid)

    @api.post("/api/removals/{rid}", status_code=204)
    def decide_removal(rid: int, con: Con, v: Me, body: dict = Body(...)):
        logic.decide_removal(con, v, rid, body.get("approve"))

    @api.delete("/api/orgs/{oid}/bans/{uid}", status_code=204)
    def unban(oid: int, uid: int, con: Con, v: Me):
        logic.unban(con, v, oid, uid)

    @api.delete("/api/orgs/{oid}/members/{uid}", status_code=204)
    def remove_member(oid: int, uid: int, con: Con, v: Me):
        logic.remove_member(con, v, oid, uid)

    @api.post("/api/orgs/{oid}/transfer")
    def transfer(oid: int, con: Con, v: Me, body: dict = Body(...)):
        uid = body.get("userId")
        if type(uid) is not int or not 0 < uid < 2**63:  # SQLite's integer range; a bool is not an id
            raise ApiError("bad_input")
        return logic.transfer(con, v, oid, uid)

    # ------------------------------------------------------------ a club's word on a member (logic/marks.py)

    @api.get("/api/orgs/{oid}/members/{uid}/marks")
    def member_marks(oid: int, uid: int, con: Con, v: Me):
        return logic.marks.club_marks(con, v, oid, uid)

    @api.put("/api/orgs/{oid}/members/{uid}/marks/{quality}")
    def give_mark(oid: int, uid: int, quality: str, con: Con, v: Me):
        return logic.marks.mark(con, v, oid, uid, quality, True)

    @api.delete("/api/orgs/{oid}/members/{uid}/marks/{quality}")
    def take_mark(oid: int, uid: int, quality: str, con: Con, v: Me):
        return logic.marks.mark(con, v, oid, uid, quality, False)

    @api.get("/api/me/marks")
    def my_marks(con: Con, v: Me):
        return logic.marks.mine(con, v)

    @api.patch("/api/me/marks")
    def hide_mark(con: Con, v: Me, body: dict = Body(...)):
        return logic.marks.hide(con, v, body)

    @api.get("/api/orgs/{oid}/join-requests")
    def join_requests(oid: int, con: Con, v: Me):
        return logic.join_requests(con, v, oid)

    @api.post("/api/join-requests/{rid}/accept", status_code=204)
    def accept(rid: int, con: Con, v: Me):
        logic.decide_join(con, v, rid, True)

    @api.post("/api/join-requests/{rid}/reject", status_code=204)
    def reject(rid: int, con: Con, v: Me):
        logic.decide_join(con, v, rid, False)

    @api.patch("/api/orgs/{oid}")
    def update_org(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.update_org(con, v, oid, body)

    @api.get("/api/orgs/{oid}/links")
    def org_links(oid: int, con: Con, v: Me):
        return logic.org_links(con, v, oid)

    @api.post("/api/orgs/{oid}/links")
    def add_link(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.add_link(con, v, oid, body)

    @api.delete("/api/links/{slug}", status_code=204)
    def drop_link(slug: str, con: Con, v: Me):
        logic.drop_link(con, v, slug)  # the club's Vice+, or the admin revoking it

    # ------------------------------------------------------------ starting a club

    @api.get("/api/club-applications/mine")
    def my_club_application(con: Con, v: Me):
        return {"application": logic.my_club_application(con, v)}

    @api.post("/api/club-applications")
    def apply_club(con: Con, v: Me, body: dict = Body(...)):
        return logic.apply_club(con, v, body)

    # ------------------------------------------------------------ the path to the official ✓ (logic/clubs.py)

    @api.get("/api/orgs/{oid}/official-path")
    def official_path(oid: int, con: Con, v: Me):
        return {"path": logic.official_path(con, v, oid)}

    @api.post("/api/orgs/{oid}/official-path")
    def ask_official(oid: int, con: Con, v: Me):
        return {"path": logic.ask_official(con, v, oid)}
