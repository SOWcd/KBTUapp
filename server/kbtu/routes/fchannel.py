"""The forum channel's posts from the app (logic/fchannel.py and its parts)."""
from __future__ import annotations

import asyncio
import logging
import secrets
from contextlib import closing
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Body, Request, Response
from fastapi.concurrency import run_in_threadpool

from .. import ai, db, logic, media
from ..app import Con, FChan, FChanWrite, NoStore, _ai_eu, _picture, read_upload
from ..logic import ApiError, fchannel_feed, fchannel_comment_photos as comment_photos, fchannel_plus, fchannel_translate
from .shared import Setup

log = logging.getLogger("kbtu.forum")
LOOKS_AT_ONCE = 4  # the AI's looks a worker runs together: a flood waits its turn instead of using up every provider's minute


def add(api: APIRouter, s: Setup) -> None:
    cfg, photos, ai_http = s.cfg, s.photos, s.ai_http

    # ------------------------------------------------------------ the forum channel (logic/fchannel.py): posts from the app
    F = logic.fchannel
    comment_dir = comment_photos.directory(cfg.db_path)
    looks, queued = asyncio.Semaphore(LOOKS_AT_ONCE), set()  # queued: the looks not begun, so the same words edited back and forth wait once

    def look_after(later: BackgroundTasks, table: str, rid: int, text: str | None) -> None:
        """The AI's look at words already out, once the answer has left: it never delays or blocks their author. In the
        order they came (nothing keyed by person: a look's timing would hint at who wrote an anonymous text). The row
        was written with the note 'check': a look that a restart cut off or no AI answered leaves it, for the moderators."""
        if text and (table, rid, text) not in queued:
            queued.add((table, rid, text))
            later.add_task(look, table, rid, text, _ai_eu())

    async def look(table: str, rid: int, text: str, only: dict) -> None:
        # not the caller's any more: db.tx refuses the writes of an account deleted since, and its words need the look too
        logic.core.CALLER.set(None)
        post = table == "fchan_posts"
        try:
            async with looks:
                queued.discard((table, rid, text))
                with closing(db.connect(cfg.db_path)) as con:
                    if (anon := await run_in_threadpool(F.to_look, con, table, rid, text)) is None:  # edited again while it waited: no answer spent
                        return
                    # (con: the links known to be down are skipped, the others' health counted)
                    if post:
                        verdict, tag = ai.split_tag(await ai.screen_post(cfg, ai_http(), text, con, anon=anon, **only))
                    else:
                        verdict, tag = await ai.screen_reply(cfg, ai_http(), text, con, anon=anon, **only), None
            if verdict is None:
                return
            with closing(db.connect(cfg.db_path)) as con:
                hidden = await run_in_threadpool(F.settle, con, rid, text, verdict, tag) if post else await run_in_threadpool(F.reply_settle, con, rid, verdict)
                if hidden:  # its author reads the AI's own reason once it comes; the harm's name till then
                    await run_in_threadpool(F.said, con, table, rid, await ai.explain(cfg, ai_http(), text, hidden, **only))
        except Exception as exc:  # noqa: BLE001 - it stays up and noted, as with no answer
            log.warning("forum look: %s", type(exc).__name__)  # the type alone: never the words nor whose

    @api.get("/api/forum-posts/revealed")
    def fchan_revealed(con: Con, v: FChan):
        return {"revealed": F.revealed(con), "next": None}  # next: an older app waits for it; there is no pace now

    @api.get("/api/forum-posts/feed/page")
    def fchan_page(con: Con, v: FChan, _: NoStore, order: Literal["for_you", "new", "advice"] = "for_you", cursor: str | None = None,
                   tag: str | None = None):
        # one public order; `order`: what older app copies still send; tag: one topic's posts (ai.POST_TAGS)
        return F.feed_page(con, v, "new", cursor, plus=cfg.forum_plus, tag=tag)

    @api.get("/api/forum-posts/feed/post/{pid}")
    def fchan_post(pid: int, con: Con, v: FChan, _: NoStore):
        return F.feed_post(con, v, pid, plus=cfg.forum_plus)

    @api.get("/api/forum-posts/visit")
    def fchan_visit(con: Con, v: FChan):
        return F.visit(con, v)

    @api.put("/api/forum-posts/visit", status_code=204)
    def fchan_seen(con: Con, v: FChan, body: dict = Body(...)):
        F.mark_seen(con, v, body.get("msg"))

    @api.put("/api/forum-posts/{pid}/heart")
    def fchan_heart(pid: int, con: Con, v: FChanWrite, body: dict = Body(...)):
        return F.set_heart(con, v, pid, body.get("hearted"))  # builds before reactions

    @api.put("/api/forum-posts/{pid}/react")
    def fchan_react(pid: int, con: Con, v: FChanWrite, body: dict = Body(...)):
        return F.set_reaction(con, v, pid, body.get("emoji"))  # one of fchannel.REACTIONS, or null: mine taken back

    @api.put("/api/forum-posts/{pid}/vote")
    def fchan_vote(pid: int, con: Con, v: FChanWrite, body: dict = Body(...)):
        return F.vote(con, v, pid, body.get("choice"))  # final; the poll as my card shows it now

    @api.put("/api/forum-posts/{pid}/coming")
    def fchan_coming(pid: int, con: Con, v: FChanWrite, body: dict = Body(...)):
        return F.set_coming(con, v, pid, body.get("coming"))  # an ask for help: "I'm coming", its author sees who

    @api.post("/api/forum-posts")
    def fchan_new(con: Con, v: FChanWrite, later: BackgroundTasks, body: dict = Body(...)):
        # a review: a real subject's card; a build: its place on the Minecraft server
        head = logic.subjects.review_topic(cfg.subjects_file, body.get("topic")) or F.mc_head(cfg.forum_mc, body)
        pid, text = F.reserve(con, v, body, head, plus=cfg.forum_plus)  # live: the bot's round publishes it within seconds
        look_after(later, "fchan_posts", pid, text)
        return F.own_post(con, pid)

    @api.post("/api/forum-posts/{pid}/edit")
    def fchan_edit(pid: int, con: Con, v: FChanWrite, later: BackgroundTasks, body: dict = Body(...)):
        """My live post's new words (and photos), on it at once; the bot edits the channel message in place."""
        e, text = F.edit(con, v, pid, body)
        look_after(later, "fchan_posts", pid, text)
        return e

    @api.post("/api/forum-edits/{eid}/mod", status_code=204)
    def fchan_edit_mod(eid: int, con: Con, v: FChan, body: dict = Body(...)):
        F.edit_mod_decide(con, v, eid, body.get("ok"))

    @api.post("/api/forum-posts/photos")
    async def fchan_photo(request: Request, con: Con, v: FChanWrite):
        """A photo for my next post (the file itself is the body), re-encoded (no EXIF) under a random name, never the
        content hash: the same picture as an avatar must not tell an anonymous author (fchannel.add_photo)."""
        data = await read_upload(request)
        await run_in_threadpool(F.photo_room, con, v)  # the hour's slot taken before the work
        saved = await _picture(media.save, data, photos, secrets.token_bytes(32))
        try:
            return await run_in_threadpool(F.add_photo, con, v, saved)
        except BaseException:  # refused (its shape), or the write failed: no files without a row (nothing would find them)
            media.drop(photos, [saved["path"]])
            raise

    @api.post("/api/forum-comment-photos")
    async def fchan_comment_photo(request: Request, con: Con, v: FChanWrite, _: NoStore):
        data = await read_upload(request)
        await run_in_threadpool(F.photo_room, con, v)
        saved = await _picture(comment_photos.save, data, comment_dir)
        try:
            return await run_in_threadpool(comment_photos.draft, con, v, saved)
        except BaseException:
            media.drop(comment_dir, [saved["path"]])
            raise

    @api.get("/api/forum-comment-photos/{key}")
    def fchan_comment_picture(key: str, con: Con, v: FChan, _: NoStore, thumb: bool = False):
        path = comment_photos.path_of(key)
        if not comment_photos.valid_key(key) or not comment_photos.readable(con, v, path, cfg.tgc_chat):
            raise ApiError("not_found")
        try:
            data = (comment_dir / (path + (".t.webp" if thumb else ".webp"))).read_bytes()
        except FileNotFoundError:
            raise ApiError("not_found") from None
        return Response(data, media_type="image/webp", headers={"Cache-Control": "private, no-store"})

    @api.delete("/api/forum-comment-photos/{key}", status_code=204)
    def fchan_comment_photo_drop(key: str, con: Con, v: FChanWrite):
        if comment_photos.valid_key(key):
            comment_photos.discard(con, v, key)

    @api.post("/api/forum-posts/{pid}/appeal")
    def fchan_appeal(pid: int, con: Con, v: FChanWrite):
        return F.appeal(con, v, pid)  # the AI hid it: to a moderator, three a day

    @api.delete("/api/forum-posts/{pid}", status_code=204)
    def fchan_drop(pid: int, con: Con, v: FChan):
        F.delete(con, v, pid)

    @api.post("/api/forum-posts/{pid}/keep")
    def fchan_keep(pid: int, con: Con, v: FChanWrite):
        return fchannel_feed.keep_day(con, v, pid)

    @api.get("/api/forum-posts/mod")
    def fchan_mod(con: Con, v: FChan):
        return F.mod_queue(con, v)

    @api.post("/api/forum-posts/{pid}/mod", status_code=204)
    def fchan_mod_decide(pid: int, con: Con, v: FChan, body: dict = Body(...)):
        F.mod_decide(con, v, pid, body.get("ok"), body.get("again", False), body.get("seen"))

    @api.post("/api/forum-posts/{pid}/restore", status_code=204)
    def fchan_mod_restore(pid: int, con: Con, v: FChan):
        F.mod_restore(con, v, pid)

    @api.post("/api/forum-posts/{pid}/republish", status_code=204)
    def fchan_mod_republish(pid: int, con: Con, v: FChan):
        F.mod_republish(con, v, pid)

    # the anonymous author's replies in the comments (fchannel.reply_*): the author's own view and actions; moderators'
    # in the Admin sheet (mod_queue's "replies")
    @api.get("/api/forum-posts/{pid}/replies")
    def fchan_replies(pid: int, con: Con, v: FChan):
        return F.replies(con, v, pid)

    @api.post("/api/forum-posts/{pid}/replies")
    def fchan_reply(pid: int, con: Con, v: FChanWrite, later: BackgroundTasks, body: dict = Body(...)):
        rid, text = F.reply_reserve(con, v, pid, body)
        look_after(later, "fchan_replies", rid, text)
        return F.own_reply(con, rid)

    # a signed comment written in the app (fchannel.comment_*): the same AI look after and moderators as a reply, sent by the bot
    # under the person's short name; the thread shows what was written in the app
    @api.get("/api/forum-posts/{pid}/thread")
    def fchan_thread(pid: int, con: Con, v: FChan, _: NoStore, before: int | None = None, cursor: str | None = None):
        if not before and not cursor and F.untold(con, v.id, pid):  # before the answers are read: one that lands in between queues its notice anew
            db.maybe(con, F.read, con, v.id, pid)
        return F.thread(con, v, pid, before, plus=cfg.forum_plus, chat=cfg.tgc_chat, cursor=cursor)

    @api.post("/api/forum-posts/{pid}/translate")
    async def fchan_translate(pid: int, request: Request, con: Con, v: FChanWrite, _: NoStore, body: dict = Body(...)):
        if not cfg.enable_translate:
            raise ApiError("not_found")
        to, comments = body.get("to"), body.get("comments", False)
        if to not in ai.LANGS or type(comments) is not bool:
            raise ApiError("bad_input", "translate")
        return await fchannel_translate.translate(cfg, ai_http(), con, v, pid, to, comments, request.app.state.policy,
                                                  _ai_eu().get("only", s.screen_only))

    @api.post("/api/forum-posts/{pid}/thread")  # not /comments: /api/{kind}s/{tid}/comments takes that path
    def fchan_comment(pid: int, con: Con, v: FChanWrite, later: BackgroundTasks, body: dict = Body(...)):
        rid, text = F.comment_reserve(con, v, pid, body)
        look_after(later, "fchan_replies", rid, text)
        return F.own_reply(con, rid)

    @api.post("/api/forum-posts/{pid}/private")
    def fchan_private(pid: int, con: Con, v: FChanWrite, _: NoStore, body: dict = Body(...)):
        if not cfg.forum_plus:
            raise ApiError("not_found")
        return fchannel_plus.private_send(con, v, pid, body)

    @api.delete("/api/forum-posts/private/{rid}", status_code=204)
    def fchan_private_drop(rid: int, con: Con, v: FChan):
        if not cfg.forum_plus:
            raise ApiError("not_found")
        fchannel_plus.private_delete(con, v, rid)

    @api.put("/api/forum-posts/{pid}/sensitive", status_code=204)
    def fchan_sensitive(pid: int, con: Con, v: FChan, body: dict = Body(...)):
        if not cfg.forum_plus:
            raise ApiError("not_found")
        fchannel_plus.sensitive(con, v, pid, body.get("sensitive"))

    @api.post("/api/forum-replies/{rid}/edit")
    async def fchan_comment_edit(rid: int, con: Con, v: FChanWrite, _: NoStore, body: dict = Body(...)):
        rev, text, anon = await run_in_threadpool(F.comment_edit_input, con, v, rid, body)
        verdict = "ok"  # removing a caption leaves no words to screen
        if text:
            async with looks:
                verdict = await ai.screen_reply(cfg, ai_http(), text, con, anon=anon, **_ai_eu())
        return await run_in_threadpool(F.comment_edit_save, con, v, rid, body, rev, text, verdict)

    # Report from the thread: an app comment as a /report on the bot's message; a Telegram one through tgcomments.report
    # and its AI look (tgc._judge), as a /report in the group
    @api.post("/api/forum-replies/{rid}/report", status_code=204)
    def fchan_reply_report(rid: int, con: Con, v: FChan):  # a guest of the iPhone app too (apple.may_report)
        F.reply_report(con, v, rid)

    @api.post("/api/forum-posts/{pid}/tg/{mid}/report", status_code=204)
    async def fchan_tg_report(pid: int, mid: int, con: Con, v: FChanWrite):
        from .. import tgc
        cid, fresh = await run_in_threadpool(F.tg_comment_report, con, v, pid, mid, cfg.tgc_chat)
        if cid:
            tgc.spawn(tgc._judge(cfg, ai_http(), cid, fresh))

    @api.delete("/api/forum-posts/{pid}/tg/{mid}", status_code=204)  # my own Telegram comment: out of the app and the group
    def fchan_tg_drop(pid: int, mid: int, con: Con, v: FChanWrite):
        F.tg_comment_delete(con, v, pid, mid)

    @api.delete("/api/forum-replies/{rid}", status_code=204)
    def fchan_reply_drop(rid: int, con: Con, v: FChan):
        F.reply_delete(con, v, rid)

    @api.post("/api/forum-replies/{rid}/mod", status_code=204)
    def fchan_reply_mod(rid: int, con: Con, v: FChan, body: dict = Body(...)):
        F.reply_mod_decide(con, v, rid, body.get("ok"), body.get("again", False), body.get("seen"))

    @api.post("/api/forum-replies/{rid}/restore", status_code=204)
    def fchan_reply_restore(rid: int, con: Con, v: FChan):
        F.reply_mod_restore(con, v, rid)
