"""The birthday card (logic/bday.py): my date and its yeses, the cards to sign, the chats that greet and who runs them."""
from __future__ import annotations

import httpx
from fastapi import APIRouter, Body
from fastapi.concurrency import run_in_threadpool

from .. import bot, logic
from ..app import Con, Me, NoStore
from ..logic import ApiError, bday
from ..logic.chatsync import in_chat
from .shared import Setup

ADMINS = ("creator", "administrator")


def add(api: APIRouter, s: Setup) -> None:
    cfg = s.cfg
    us = lambda: int(cfg.bot_token.split(":")[0])  # noqa: E731

    async def ask(http: httpx.AsyncClient, method: str, **params):
        """Telegram's answer now; {} when it refuses, `unavailable` when it doesn't answer."""
        r = await bot._call(cfg, http, method, params, 0)
        if r is None:
            raise ApiError("unavailable", "telegram")
        return r.get("result") if r.get("ok") else {}

    async def group(http: httpx.AsyncClient, chat: int) -> tuple[str, int]:
        """A group's title and size, our bot its admin; else conflict rights. Never the channel's discussion group, where
        anyone comments without being in it."""
        if chat == cfg.tgc_chat:
            raise ApiError("conflict", "rights")
        if (await ask(http, "getChatMember", chat_id=chat, user_id=us())).get("status") != "administrator":
            raise ApiError("conflict", "rights")
        card, size = await ask(http, "getChat", chat_id=chat), await ask(http, "getChatMemberCount", chat_id=chat)
        if card.get("type") not in ("group", "supergroup") or not isinstance(size, int):
            raise ApiError("conflict", "rights")
        return str(card.get("title") or ""), size

    @api.get("/api/bday")
    def mine(con: Con, v: Me, _: NoStore):
        return bday.mine(con, v)

    @api.put("/api/bday")
    def save(con: Con, v: Me, _: NoStore, body: dict = Body(...)):
        return bday.save(con, v, body.get("date"), body.get("consent"))

    @api.delete("/api/bday", status_code=204)
    def forget(con: Con, v: Me):
        """Works with the switch off too."""
        bday.forget(con, v.id)

    @api.post("/api/bday/no", status_code=204)
    def refuse(con: Con, v: Me):
        bday.refuse(con, v)

    @api.put("/api/bday/friends")
    def friends(con: Con, v: Me, _: NoStore, body: dict = Body(...)):
        return bday.set_friends(con, v, body.get("on"))

    @api.get("/api/bday/telegram")
    async def telegram(con: Con, v: Me, _: NoStore):
        """The day and month I show in Telegram, to offer; the year is dropped here, nothing is kept."""
        await run_in_threadpool(bday.need_on, con, v)
        await run_in_threadpool(logic.core.rate_attempt, con, v.id, "bday_tg", 10)
        u = await run_in_threadpool(logic.one, con, "SELECT tg_id FROM users WHERE id = ?", v.id)
        async with httpx.AsyncClient(timeout=10) as http:
            born = (await ask(http, "getChat", chat_id=u["tg_id"])).get("birthdate") or {}
        return {"date": f"{int(born['month']):02d}-{int(born['day']):02d}" if born.get("month") and born.get("day") else None}

    @api.put("/api/bday/chats/{chat}")
    async def chat(chat: int, con: Con, v: Me, _: NoStore, body: dict = Body(...)):
        """A chat may greet me ({on, big: the size I was shown}): only one Telegram says I am in."""
        on = body.get("on")
        if not isinstance(on, bool):
            raise ApiError("bad_input")
        if on:
            tg = await run_in_threadpool(bday.chat_of, con, v, chat)
            await run_in_threadpool(logic.core.rate_attempt, con, v.id, "bday_chat", 20)
            async with httpx.AsyncClient(timeout=10) as http:
                if not in_chat(await ask(http, "getChatMember", chat_id=chat, user_id=tg)):
                    raise ApiError("conflict", "notin")
        return await run_in_threadpool(bday.set_chat, con, v, chat, on, body.get("big"))

    # ---- signing ----
    @api.get("/api/bday/cards/{key}")
    def cards(key: str, con: Con, v: Me, _: NoStore):
        return bday.by_key(con, v, key)

    @api.post("/api/bday/sign")
    def sign(con: Con, v: Me, _: NoStore, body: dict = Body(...)):
        return bday.sign(con, v, body.get("card"), body.get("wish"), body.get("key"))

    # ---- who switches the chats on: a club's in Studio, any other from its own admin ----
    @api.get("/api/orgs/{oid}/chats/bday")
    def org_state(oid: int, con: Con, v: Me):
        return bday.org_state(con, v, oid)

    @api.put("/api/orgs/{oid}/chats/{cid}/bday")
    async def org_switch(oid: int, cid: int, con: Con, v: Me, body: dict = Body(...)):
        on = body.get("on")
        if not isinstance(on, bool):
            raise ApiError("bad_input")
        chat = await run_in_threadpool(bday.org_target, con, v, oid, cid)
        if on:
            await run_in_threadpool(logic.core.rate_attempt, con, v.id, "bday_run", 12)
            async with httpx.AsyncClient(timeout=10) as http:
                title, size = await group(http, chat)
            await run_in_threadpool(bday.put_chat, con, v, chat, title, size, oid)
        else:
            await run_in_threadpool(bday.pause, con, v, chat)
        return await run_in_threadpool(bday.org_state, con, v, oid)

    @api.get("/api/bday/run")
    async def run_list(con: Con, v: Me, _: NoStore):
        """The chats no club holds where our bot and I are both admins now."""
        tg, chats = await run_in_threadpool(bday.run_list, con, v)
        await run_in_threadpool(logic.core.rate_attempt, con, v.id, "bday_runs", 10)
        found = {}
        async with httpx.AsyncClient(timeout=10) as http:
            for c in chats:
                if (await ask(http, "getChatMember", chat_id=c, user_id=tg)).get("status") not in ADMINS:
                    continue
                try:
                    found[c], _n = await group(http, c)
                except ApiError as e:
                    if e.code != "conflict":
                        raise
        return await run_in_threadpool(bday.run_state, con, found)

    @api.put("/api/bday/run/{chat}")
    async def run_switch(chat: int, con: Con, v: Me, _: NoStore, body: dict = Body(...)):
        on = body.get("on")
        if not isinstance(on, bool) or not -2 ** 52 < chat < 0:
            raise ApiError("bad_input")
        tg, _ids = await run_in_threadpool(bday.run_list, con, v)
        await run_in_threadpool(logic.core.rate_attempt, con, v.id, "bday_run", 12)
        if on or not await run_in_threadpool(bday.started_by, con, v.id, chat):  # who switched it on may always pause it
            async with httpx.AsyncClient(timeout=10) as http:
                if (await ask(http, "getChatMember", chat_id=chat, user_id=tg)).get("status") not in ADMINS:
                    raise ApiError("forbidden")
                title, size = await group(http, chat) if on else ("", 0)
        if on:
            await run_in_threadpool(bday.put_chat, con, v, chat, title, size, None)
        else:
            await run_in_threadpool(bday.pause, con, v, chat)
        return {"on": on}
