"""The Admin sheet's API: clubs and their teams, staff, grants and awards, stats, the chats directory's review, Inbox,
donations (logic/oversight.py, logic/inbox.py, logic/grants.py)."""
from __future__ import annotations

import contextlib

import httpx
from fastapi import APIRouter, Body, Request
from fastapi.concurrency import run_in_threadpool

from .. import download, eventpage, llm, logic, media
from ..app import Con, Me, NoStore, _img, _visitor_ip
from ..logic import ApiError, donations
from ..logic.moderation import FORUM_TARGETS
from .shared import Setup


def add(api: APIRouter, s: Setup) -> None:
    cfg, photos, chat_peek = s.cfg, s.photos, s.chat_peek

    @api.get("/api/admin/donations")
    def donation_queue(con: Con, v: Me, _: NoStore):
        return donations.queue(con, v)

    @api.post("/api/admin/donations/{did}/review", status_code=204)
    def donation_review(did: int, con: Con, v: Me, body: dict = Body(...)):
        donations.review(con, v, did, body)

    # ------------------------------------------------------------ admin: clubs and their teams

    @api.get("/api/admin/orgs")
    def admin_orgs(con: Con, v: Me):
        return logic.admin_orgs(con, v)

    @api.get("/api/admin/orgs/{oid}/events")
    def admin_org_events(oid: int, con: Con, v: Me):
        return logic.admin_org_events(con, v, oid)

    @api.post("/api/admin/orgs")
    def admin_create_org(con: Con, v: Me, body: dict = Body(...)):
        return logic.admin_create_org(con, v, body)

    @api.post("/api/admin/orgs/{oid}/president-link")
    def admin_president_link(oid: int, con: Con, v: Me):
        return logic.president_link(con, v, oid)  # the QR the admin shows a President face to face

    @api.put("/api/admin/orgs/{oid}/hidden")
    def admin_hide_org(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.admin_hide_org(con, v, oid, bool(body.get("hidden")))

    @api.put("/api/admin/orgs/{oid}/award")
    def admin_set_award(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.admin_set_award(con, v, oid, body)  # KBTU Awards: {year, title, on}

    @api.put("/api/admin/orgs/{oid}/role")
    def admin_set_role(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.admin_set_role(con, v, oid, body)

    @api.post("/api/admin/taken-down/{target}/{tid}/restore", status_code=204)
    def restore(target: str, tid: int, con: Con, v: Me):
        if not cfg.enable_forum and target in FORUM_TARGETS:
            raise ApiError("not_found")
        media.drop(photos, logic.restore(con, v, target, tid))  # a kept photo nothing shows after the undo

    @api.post("/api/admin/reports/{target}/{tid}", status_code=204)
    def resolve_report(target: str, tid: int, con: Con, v: Me, body: dict = Body(...)):
        if not cfg.enable_forum and target in FORUM_TARGETS:
            raise ApiError("not_found")
        if target == "tgc":  # a comment in the channel's Telegram group: remove, keep, or keep and call the reports abuse
            logic.tgcomments.resolve(con, v, tid, "remove" if body.get("remove") else "abuse" if body.get("abuse") else "keep", body.get("rule"))
            return
        media.drop(photos, logic.resolve_report(con, v, target, tid, bool(body.get("remove")), body.get("seen"), body.get("photoRevision", False)))

    @api.post("/api/admin/club-applications/{aid}")
    def decide_club_application(aid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.decide_club_application(con, v, aid, bool(body.get("approve")), body.get("reason"))

    @api.post("/api/admin/official-requests/{rid}")
    def decide_official(rid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.decide_official(con, v, rid, bool(body.get("approve")), body.get("reason"))

    @api.post("/api/admin/grants")
    def grant(con: Con, v: Me, body: dict = Body(...)):
        return logic.grant(con, v, body.get("userId"), body.get("code"), body.get("orgId"), body.get("reason"))

    @api.get("/api/admin/staff")
    def staff(con: Con, v: Me):
        return logic.staff(con, v)

    @api.post("/api/admin/staff")
    def staff_set(con: Con, v: Me, body: dict = Body(...)):
        return logic.set_staff(con, v, body.get("userId"), body.get("role"), cfg.admins)

    @api.post("/api/admin/ban")
    def ban(con: Con, v: Me, body: dict = Body(...)):
        return logic.set_ban(con, v, body.get("userId"), body.get("on"), body.get("reason"))

    @api.get("/api/admin/audit")
    def audit(con: Con, v: Me):
        return logic.audit(con, v)

    @api.post("/api/stats", status_code=204)
    def usage_stats(con: Con, v: Me, body: dict = Body(...)):
        logic.stats.add(con, v.id, body)

    @api.post("/api/stats/andr", status_code=204)
    def android_page_stats(request: Request, con: Con, k: str = ""):
        """kbtu.sow.kz/android.html's steps and the entrance's two (a sendBeacon, signed out): counts, no person
        (the address only throttles, in memory, this minute)"""
        logic.stats.page_hit(con, k, _visitor_ip(request))

    @api.get("/api/admin/stats")
    def admin_stats(con: Con, v: Me):
        return logic.admin_stats(con, v)

    @api.get("/api/smp")
    def deck_stats(con: Con, v: Me):
        return logic.deck_stats(con, v)

    @api.post("/api/admin/grants/scan")
    def grant_scan(con: Con, v: Me, body: dict = Body(...)):
        return logic.grant_scan(con, v, body.get("qr"), body.get("code"), body.get("run"))

    @api.post("/api/grant-links/{token}")
    def use_grant_link(token: str, con: Con, v: Me):
        return logic.use_grant_link(con, v, token)

    @api.post("/api/admin/grants/take-back")
    def take_back(con: Con, v: Me, body: dict = Body(...)):
        return logic.take_back(con, v, body.get("userId"), body.get("code"))

    @api.delete("/api/admin/grants/{gid}", status_code=204)
    def ungrant(gid: int, con: Con, v: Me):
        logic.ungrant(con, v, gid)

    @api.post("/api/admin/grants/undo")
    def undo_batch(con: Con, v: Me, body: dict = Body(...)):
        return {"undone": logic.undo_batch(con, v, body.get("batch"))}

    @api.get("/api/admin/grants/of/{uid}")
    def awards_of(uid: int, con: Con, v: Me):
        return logic.awards_of(con, v, uid)

    @api.get("/api/admin/awards")
    def award_counts(con: Con, v: Me):
        return logic.award_counts(con, v)

    @api.get("/api/admin/awards/{award}/people")
    def award_people(award: str, con: Con, v: Me):
        return logic.award_people(con, v, award)

    @api.get("/api/admin/grant-links")
    def my_links(con: Con, v: Me):
        return logic.my_links(con, v)

    @api.delete("/api/admin/grant-links/{token}", status_code=204)
    def revoke_link(token: str, con: Con, v: Me):
        logic.revoke_link(con, v, token)

    # Admin → Awards → Show QR: open one (its first code), then the current code every slot; closing it: revoke above
    @api.post("/api/admin/badge-qr")
    def open_qr(con: Con, v: Me, body: dict = Body(...)):
        return logic.open_qr(con, v, body.get("code"))

    @api.get("/api/admin/badge-qr/{token}")
    def qr_code(token: str, con: Con, v: Me):
        return logic.qr_code(con, v, token)

    @api.post("/api/badge-qr")
    def claim_qr(con: Con, v: Me, body: dict = Body(...)):
        return logic.claim_qr(con, v, body.get("p"))

    # Admin → Awards: find a student with their awards; everyone counted in a check-in session (the owner)
    @api.get("/api/admin/badges/sessions")
    def badge_sessions(con: Con, v: Me):
        return logic.badge_sessions(con, v)

    @api.get("/api/admin/stats/{day}")
    def admin_day(day: int, con: Con, v: Me):
        return logic.admin_day(con, v, day)

    @api.get("/api/admin/ai")
    async def admin_ai(con: Con, v: Me):
        out = logic.admin_ai(con, v, [x.name for x in llm.links(cfg, llm.GOOGLE) + llm.links(cfg)], kri=cfg.enable_kri)
        async with httpx.AsyncClient() as http:
            out["accounts"] = await llm.munito_account(cfg, http)  # Munito's usage and limits per key
        return out

    @api.post("/api/admin/ai/retry", status_code=204)
    def admin_ai_retry(con: Con, v: Me):
        logic.ai_retry(con, v)

    @api.post("/api/admin/chats")
    async def add_chat(con: Con, v: Me, body: dict = Body(...)):
        peek = await chat_peek(logic.chat_input(v, body))  # checked before going to Telegram

        def save() -> dict:
            try:
                return logic.add_chat(con, v, body, peek)
            finally:  # a club's row joined the catalog with its own avatar, or the add was refused
                if peek.get("photo") and logic.photo_free(con, peek["photo"]):
                    media.drop(photos, [peek["photo"]])
        return await run_in_threadpool(save)

    @api.put("/api/admin/chats/{cid}/org")
    def chat_org(cid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.set_chat_org(con, v, cid, body.get("orgId"))

    @api.put("/api/admin/chats/{cid}/section")
    def chat_section(cid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.set_chat_section(con, v, cid, body.get("section"))

    @api.post("/api/admin/chats/{cid}/approve")
    def approve_chat(cid: int, con: Con, v: Me):
        return logic.approve_chat(con, v, cid)

    @api.delete("/api/admin/chats/{cid}", status_code=204)
    def delete_chat(cid: int, con: Con, v: Me):
        logic.delete_chat(con, v, cid)  # with an Undo: its avatar goes in the bot's round a week later (chats_gone)

    @api.get("/api/admin/groups")
    def read_groups(con: Con, v: Me):
        return logic.groupfind.groups(con, v, cfg.tgc_chat)

    @api.put("/api/admin/groups/{chat}", status_code=204)
    def read_group(chat: int, con: Con, v: Me, body: dict = Body(...)):
        logic.groupfind.switch(con, v, chat, body.get("on") is True, cfg.tgc_chat)

    @api.post("/api/admin/found/{fid}/org")
    def found_org(fid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.groupfind.give(con, v, fid, body.get("orgId"))

    @api.put("/api/admin/found/{fid}", status_code=204)
    def found_drop(fid: int, con: Con, v: Me, body: dict = Body(...)):
        logic.groupfind.drop(con, v, fid, body.get("dropped") is True)

    # ------------------------------------------------------------ Admin → Inbox, Done, People (logic/inbox.py)

    @api.get("/api/admin/inbox")
    def admin_inbox(con: Con, v: Me):
        return logic.inbox.inbox(con, v, forum=cfg.enable_forum, campus_map=cfg.enable_campus_map)

    @api.post("/api/admin/done/{aid}/undo", status_code=204)
    def admin_undo(aid: int, con: Con, v: Me):
        media.drop(photos, logic.inbox.undo(con, v, aid, forum=cfg.enable_forum))

    @api.get("/api/admin/notifications")
    def admin_notifications(con: Con, v: Me):
        return logic.staff_mutes(con, v)

    @api.put("/api/admin/notifications/{kind}")
    def admin_set_notification(kind: str, con: Con, v: Me, body: dict = Body(...)):
        return logic.set_staff_mute(con, v, kind, body.get("on"))

    @api.get("/api/admin/people")
    def admin_people(con: Con, v: Me, q: str = ""):
        return logic.find_people(con, v, q)

    @api.get("/api/admin/santa-reports")  # the app's staff: the reported threads, whole, with both their people
    def santa_reports(con: Con, v: Me):
        return logic.santa.reports(con, v)

    @api.post("/api/admin/santa-reports/{rid}/done", status_code=204)
    def santa_report_done(rid: int, con: Con, v: Me):
        logic.santa.report_done(con, v, rid)

    @api.delete("/api/admin/events/{eid}", status_code=204)
    def admin_delete_event(eid: int, con: Con, v: Me):
        logic.admin_delete_event(con, v, eid)  # hidden now, gone a day later (the Undo's day)

    # events outside KBTU (logic/outside.py): a pasted link read into drafts, each published or dropped by hand
    @api.get("/api/admin/outside")
    def outside_queue(con: Con, v: Me, _: NoStore):
        return logic.outside.queue(con, v)

    @api.post("/api/admin/outside/import")
    async def outside_import(con: Con, v: Me, body: dict = Body(...)):
        logic.core._admin(v)
        await run_in_threadpool(logic.core.rate_attempt, con, v.id, "outside_import", 20)
        cover = None
        # strangers' sites: never the AI calls' client (its cookies would travel between them), nor a proxy (it would
        # connect by the name, past download.py's checked address)
        async with httpx.AsyncClient(trust_env=False) as http:
            page = await eventpage.read(http, body.get("url"))
            found = await eventpage.ask(cfg, con, s.ai_http(), page)
            if len(found) == 1 and page.image:  # a digest's picture is no single event's
                data = await download.fetch(http, page.image, download.ANYWHERE, media.MAX_BYTES, types=("image/",), seconds=15)
                with contextlib.suppress(media.BadImage):
                    cover = await _img(media.save, data, photos) if data else None

        def keep() -> dict:
            try:
                return logic.outside.take(con, v, page.url, found, cover)
            finally:
                if cover and logic.photo_free(con, cover["path"]):  # no new card wears it, or nothing was kept
                    media.drop(photos, [cover["path"]])
        return await run_in_threadpool(keep)

    @api.put("/api/admin/outside/{eid}")
    def outside_save(eid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.outside.save(con, v, eid, body)

    # the pen pal's reports (logic/penpal.py): the app's staff; read while the area is off too, so none is left unhandled
    @api.get("/api/admin/penpal-reports")
    def penpal_reports(con: Con, v: Me):
        return logic.penpal.reports(con, v)

    @api.post("/api/admin/penpal-reports/{pid}/done", status_code=204)
    def penpal_report_done(pid: int, con: Con, v: Me):
        logic.penpal.report_done(con, v, pid)

    @api.post("/api/admin/penpal-reports/{pid}/ban", status_code=204)  # {side: a|b, on: bool}; off is the undo
    def penpal_ban(pid: int, con: Con, v: Me, body: dict = Body(...)):
        logic.penpal.ban(con, v, pid, body)
