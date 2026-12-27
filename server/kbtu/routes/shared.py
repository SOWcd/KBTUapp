"""What create() makes once per app for the routers (app.py includes them): the config, the paths, the policy in force
and its AI choices, and the few helpers several areas call."""
from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from fastapi import FastAPI

from .. import ai, bot, config, db, logic, media
from ..app import _img, board_on
from ..logic import ApiError, Viewer

log = logging.getLogger("kbtu.app")


@dataclass
class Setup:
    app: FastAPI
    cfg: config.Config
    pool: db.Pool
    dist: Path                  # the built frontend
    photos: Path                # next to the database: one volume to back up
    receipts: Path              # private: never under /media, only through the API
    passes: object              # Apple Wallet's badge pass signer (wallet.signer); None: off
    policy: str                 # the version in force (logic/account.py)
    ai_on: bool
    assist_only: tuple[str, ...]
    screen_only: tuple[str, ...]
    posting: set[int] = field(default_factory=set)  # people with a Gallery or document upload under way

    def ai_http(self) -> httpx.AsyncClient:
        """One client for the AI calls (keep-alive: a new one per request pays DNS and TLS each time)."""
        if getattr(self.app.state, "http", None) is None:
            self.app.state.http = httpx.AsyncClient()
        return self.app.state.http

    def kri_google(self, con, v: Viewer) -> bool:
        """Google may answer this student's assistant first, once they say yes: its key, ASSIST_LEAD unset or google
        (off: the operator's kill switch), the assistant open to them, the policy that names Google in force (ai_on) and
        agreed to by them (an earlier version stays on the EU host, board_writer). eu_ai checks the host list again."""
        cfg = self.cfg
        return cfg.enable_kri and bool(cfg.gemini_key) and cfg.assist_lead in ("", "google") and self.ai_on and bool(v.student) \
            and board_on(self.app.state.cfg, v) and logic.account.accepted(con, v.id, self.app.state.policy)

    @contextlib.contextmanager
    def one_upload(self, uid: int) -> Iterator[None]:
        """One upload at a time per person (the picture workers are shared with receipts and avatars), counted before the work.
        ponytail: per worker process; a meta row as the lock if one person's parallel uploads over workers ever matter"""
        if uid in self.posting:
            raise ApiError("rate_limited", "busy")
        self.posting.add(uid)
        try:
            yield
        finally:
            self.posting.discard(uid)

    async def chat_peek(self, url: str) -> dict:
        """A chat's card on t.me, its avatar saved as "photo" when it is a picture."""
        async with httpx.AsyncClient(timeout=10) as http:
            peek = await media.chat_peek(http, url)
        if peek["image"]:
            with contextlib.suppress(media.BadImage):
                peek["photo"] = (await _img(media.save, peek["image"], self.photos))["path"]
        return peek

    async def send_file(self, tg_id: int, name: str, data: bytes, caption: str, mime: str = "text/csv") -> None:
        """A file (a CSV, the library's stickers) into the person's own chat with the bot (asked for by them): it opens
        on any phone and can be forwarded."""
        if account := (logic.core.CALLER.get() or {}).get("account"):
            with self.pool.conn() as con:
                if tg_id != account[1] or not logic.one(con, "SELECT 1 FROM users WHERE id = ? AND tg_id = ?", *account):
                    raise ApiError("forbidden", "web_login")  # the account moved while the file was being prepared
        try:
            async with httpx.AsyncClient(timeout=60) as http:
                r = await bot._tg(self.cfg, http, "sendDocument", {"chat_id": str(tg_id), "caption": caption}, files={"document": (name, data, mime)})
            answer = r.json()
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("file: %s", type(exc).__name__)
            raise ApiError("unavailable", "telegram") from None
        # blocked the bot, or never started it (an Apple sign-in has no Telegram at all)
        if r.status_code == 403 or r.status_code == 400 and "chat not found" in str(answer.get("description")):
            raise ApiError("forbidden", "no_dm")
        if not answer.get("ok"):
            log.warning("file: %s", answer.get("description"))
            raise ApiError("unavailable", "telegram")

    async def screen(self, con, author: int, text: str) -> bool | None:
        # Reports can resubmit someone else's words. Only their own agreement covers those words.
        current = logic.account.accepted(con, author, self.app.state.policy)
        return await ai.screen(self.cfg, self.ai_http(), text, only=self.screen_only if current else ai.EU_ONLY)
