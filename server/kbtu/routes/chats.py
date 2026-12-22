"""Chats: a club's own chats and the chats directory (logic/chatlist.py)."""
from __future__ import annotations

import httpx
from fastapi import APIRouter, Body
from fastapi.concurrency import run_in_threadpool

from .. import bot, bot_dm, bot_groups, logic, media, texts
from ..app import Con, Me, log
from ..logic import ApiError
from .shared import Setup


def add(api: APIRouter, s: Setup) -> None:
    cfg, photos, chat_peek = s.cfg, s.photos, s.chat_peek

    @api.get("/api/orgs/{oid}/chats")
    def org_chats(oid: int, con: Con, v: Me):
        """Studio's list: the invite links too, and whether our bot keeps each card."""
        logic.may_chats(con, v, oid)
        return logic.org_chats(con, oid, True)

    @api.post("/api/orgs/{oid}/chats")
    async def add_org_chat(oid: int, con: Con, v: Me, body: dict = Body(...)):
        """A chat for the org's page: @name, a t.me link or an invite link, looked up on t.me. Errors: bad_input (notchat:
        a person, a bot, no such chat), conflict taken (another org's) / limit, unavailable (Telegram didn't answer)."""
        logic.may_chats(con, v, oid)  # before going to Telegram
        url = logic.chat_link(str(body.get("link") or "")[:200])
        if not url:
            raise logic.ApiError("bad_input")
        await run_in_threadpool(logic.core.rate_attempt, con, v.id, "studio_chat", 12)
        peek = await chat_peek(url)

        def save() -> dict:
            try:
                out, gone = logic.add_org_chat(con, v, oid, url, peek)
            except logic.ApiError:
                media.drop(photos, [peek["photo"]] if peek.get("photo") and logic.photo_free(con, peek["photo"]) else [])
                raise
            media.drop(photos, gone)
            return out
        return await run_in_threadpool(save)

    @api.post("/api/orgs/{oid}/chats/pick")
    def pick_org_chat(oid: int, con: Con, v: Me, body: dict = Body(...)):
        """Telegram's own picker for the org's group or channel: our bot added there as an admin (inviting, so its link;
        a group's also what the guard bot needs) links it (logic.pick_claim)."""
        kind = body.get("kind")
        if kind not in ("group", "channel"):
            raise logic.ApiError("bad_input")
        with logic.tx(con):
            logic.chat_pick(con, v, oid)
        bot_url = f"https://t.me/{cfg.bot_username}"
        return {"url": f"{bot_url}?startchannel&admin=invite_users+post_messages+edit_messages+delete_messages" if kind == "channel"
                else f"{bot_url}?startgroup=pick&admin=invite_users+delete_messages+restrict_members+pin_messages"}

    async def both_admins(chat: int, me: int) -> None:
        """Telegram says now that our bot and I are the chat's admins; else conflict rights."""
        async with httpx.AsyncClient(timeout=10) as http:
            ours = await bot._call(cfg, http, "getChatMember", {"chat_id": chat, "user_id": int(cfg.bot_token.split(":")[0])}, 0)
            mine = await bot._call(cfg, http, "getChatMember", {"chat_id": chat, "user_id": me}, 0)
        if not ours or not mine:
            raise logic.ApiError("unavailable")
        if (ours.get("result") or {}).get("status") != "administrator" or (mine.get("result") or {}).get("status") not in ("creator", "administrator"):
            raise logic.ApiError("conflict", "rights")

    @api.get("/api/orgs/{oid}/chats/waiting")
    def org_chat_waits(oid: int, con: Con, v: Me):
        """Chats I made our bot an admin in, no club's yet (logic.bot_admin): mine to link here, ten minutes."""
        return logic.my_waits(con, v, oid)

    @api.post("/api/orgs/{oid}/chats/waiting/{wid}")
    async def org_chat_wait_claim(oid: int, wid: int, con: Con, v: Me):
        """«Link» on one of them: Telegram says now that our bot and I are still its admins, then logic.claim_wait."""
        chat, me = await run_in_threadpool(logic.wait_target, con, v, oid, wid)
        await run_in_threadpool(logic.core.rate_attempt, con, v.id, "studio_chat", 12)
        await both_admins(chat, me)
        return await run_in_threadpool(logic.claim_wait, con, v, oid, wid)

    @api.put("/api/orgs/{oid}/chats/{cid}/main")
    def main_org_chat(oid: int, cid: int, con: Con, v: Me):
        return logic.main_org_chat(con, v, oid, cid)

    @api.put("/api/orgs/{oid}/chats/{cid}/mirror")
    def mirror_org_chat(oid: int, cid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.mirror_org_chat(con, v, oid, cid, body.get("on"))

    @api.put("/api/orgs/{oid}/chats/{cid}/news")
    def news_org_chat(oid: int, cid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.news_org_chat(con, v, oid, cid, body.get("topic"))


    @api.put("/api/orgs/{oid}/chats/{cid}/swear")
    async def swear_org_chat(oid: int, cid: int, con: Con, v: Me, body: dict = Body(...)):
        """The group's swear filter (logic/chatmod.py), its President's or Vice's. On only where our bot may delete and
        restrict (conflict rights, `missing`: "delete", "ban"); a change, and the bot tells the chat in one template line."""
        on = body.get("on")
        if not isinstance(on, bool):
            raise ApiError("bad_input")
        tg = await run_in_threadpool(logic.chatmod.target, con, v, oid, cid)
        await run_in_threadpool(logic.core.rate_attempt, con, v.id, "chat_filter", 6)
        async with httpx.AsyncClient(timeout=10) as http:
            if on:
                miss = await bot_groups.swear_rights(cfg, http, tg)
                if miss is None:
                    raise ApiError("unavailable", "telegram")
                if miss:
                    raise ApiError("conflict", "rights", {"missing": miss})
            if await run_in_threadpool(logic.chatmod.switch, con, v, oid, cid, on):
                u = logic.one(con, "SELECT lang FROM users WHERE id = ?", v.id)
                r = (await bot._send(cfg, http, {"chat_id": tg, "text": texts.swear(u["lang"] if u else "ru", "on" if on else "off"), "parse_mode": "HTML"})).json()
                if not r.get("ok"):
                    log.warning("swear switch: %s", str(r.get("description"))[:120])
        return logic.org_chats(con, oid, True)

    @api.get("/api/orgs/{oid}/chats/tree")
    def chat_tree(oid: int, con: Con, v: Me):
        """Studio -> Chats: the club's groups as a tree (logic/chattree.py); counts only."""
        return logic.chattree.club(con, v, oid)

    @api.put("/api/orgs/{oid}/chats/{cid}/place")
    def chat_place(oid: int, cid: int, con: Con, v: Me, body: dict = Body(...)):
        """Where a group goes in the club's tree: a label only, never the sync (no member added or removed)."""
        return logic.chattree.place(con, v, oid, cid, body.get("place"), body.get("tag"))

    @api.put("/api/orgs/{oid}/chats/{cid}/follow")
    async def chat_follow(oid: int, cid: int, con: Con, v: Me, body: dict = Body(...)):
        """The club's members follow this group (logic/chatsync.py), or stop; on: whoever asks is the group's admin."""
        chat, me = await run_in_threadpool(logic.chattree.follow_target, con, v, oid, cid)
        if body.get("on"):
            await run_in_threadpool(logic.core.rate_attempt, con, v.id, "studio_chat", 12)
            await both_admins(chat, me)
        return await run_in_threadpool(logic.chattree.follow, con, v, oid, cid, body.get("on"))

    @api.get("/api/orgs/{oid}/chats/swear")
    def swear_report(oid: int, con: Con, v: Me):
        """The club's groups' swear warnings, 30 days: its President, Vice and Heads."""
        return logic.chatmod.report(con, v, oid)

    @api.get("/api/orgs/{oid}/chats/{cid}/roles")
    async def chat_roles(oid: int, cid: int, con: Con, v: Me):
        """Studio → Chats → Roles and admins (logic/chatroles.py): the group's admins and the club's roles side by side,
        asked of Telegram now (paced, capped, kept a few minutes a worker); read-only, no Telegram id leaves."""
        tg = await run_in_threadpool(logic.chatroles.target, con, v, oid, cid)
        people = [p["tg_id"] for p in await run_in_threadpool(logic.chatroles.leaders, con, oid)]
        async with httpx.AsyncClient(timeout=10) as http:
            got = await logic.chatroles.ask(lambda m, p: bot._call(cfg, http, m, p), int(cfg.bot_token.split(":")[0]), tg, people)
        return await run_in_threadpool(logic.chatroles.hint, con, oid, got)

    @api.delete("/api/orgs/{oid}/chats/{cid}")
    def drop_org_chat(oid: int, cid: int, con: Con, v: Me):
        out, gone = logic.drop_org_chat(con, v, oid, cid)
        media.drop(photos, gone)
        return out

    # ------------------------------------------------------------ the chats directory

    @api.get("/api/chats")
    def list_chats(con: Con, v: Me):
        return logic.chats(con, v)

    @api.post("/api/chats/suggest")
    async def suggest_chat(con: Con, v: Me, body: dict = Body(...)):
        """A chat suggested from the app's own sheet (not through the bot's chat): @name, a t.me link or an
        invite link. {status: sent | waiting | exists | limit | later | slow | notchat | bad, title}."""
        if not v.student:
            raise logic.ApiError("forbidden")
        url = logic.chat_link(str(body.get("link") or "")[:200])
        if not url:
            return {"status": "bad", "title": ""}
        async with httpx.AsyncClient(timeout=10) as http:
            status, title, _ = await bot_dm.suggest(cfg, http, con, v.id, url)
        return {"status": status, "title": title}

    @api.post("/api/chats/{cid}/opened", status_code=204)
    def chat_opened(cid: int, con: Con, v: Me):
        logic.chat_opened(con, v, cid)
