"""The forum channel's posts from the app (logic/fchannel.py and its parts)."""
from __future__ import annotations

import secrets
from typing import Literal

from fastapi import APIRouter, Body, Request, Response
from fastapi.concurrency import run_in_threadpool

from .. import ai, logic, media
from ..app import Con, FChan, FChanWrite, NoStore, _ai_eu, _picture, read_upload
from ..logic import ApiError, fchannel_comment_photos as comment_photos, fchannel_plus
from .shared import Setup


def add(api: APIRouter, s: Setup) -> None:
    cfg, photos, ai_http = s.cfg, s.photos, s.ai_http

    # ------------------------------------------------------------ the forum channel (logic/fchannel.py): posts from the app
    F = logic.fchannel
    comment_dir = comment_photos.directory(cfg.db_path)

    @api.get("/api/forum-posts/revealed")
    def fchan_revealed(con: Con, v: FChan):
        return {"revealed": F.revealed(con), "next": F.next_post(con, v.id)}  # next: when I may post again (the pace), null: now

    @api.get("/api/forum-posts/feed/page")
    def fchan_page(con: Con, v: FChan, _: NoStore, order: Literal["for_you", "new", "advice"] = "for_you", cursor: str | None = None,
                   tag: str | None = None):
        # one order, the newest first; `order`: what older app copies still send; tag: one topic's posts (ai.POST_TAGS)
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
    async def fchan_new(con: Con, v: FChanWrite, body: dict = Body(...)):
        head = logic.subjects.review_topic(cfg.subjects_file, body.get("topic"))  # a review: a real subject's card
        pid, text = await run_in_threadpool(F.reserve, con, v, body, head, plus=cfg.forum_plus)
        verdict, tag = ai.split_tag(await ai.screen_post(cfg, ai_http(), text, **_ai_eu()))
        p = await run_in_threadpool(F.settle, con, v, pid, verdict, tag)  # live: the bot's round publishes it within seconds
        if p["status"] == "gone":  # the AI saw no message in it, or an ad: said, never silently (the app gives the words back)
            raise ApiError("bad_input", "ad" if verdict == "ad" else "noise", {"post": pid, "appeal": body.get("poll") is None  # a poll: written anew
                                                                                   and await run_in_threadpool(F.appeals_left, con, v.id) > 0})
        return p | {"ai": verdict in ("person", "flag")}  # held by the AI's word: the app asks why (/why)

    @api.post("/api/forum-posts/{pid}/edit")
    async def fchan_edit(pid: int, con: Con, v: FChanWrite, body: dict = Body(...)):
        """My live post's new words (and photos): the same gates and AI look as a new post, the pace counting it; its
        yes changes the post and the bot edits the channel message in place; a doubt waits for a moderator."""
        eid, text = await run_in_threadpool(F.edit_reserve, con, v, pid, body)
        # ponytail: the post keeps the topic its first words got; an edit's would need a column on fchan_edits
        verdict, _ = ai.split_tag(await ai.screen_post(cfg, ai_http(), text, **_ai_eu()))
        e = await run_in_threadpool(F.edit_settle, con, v, eid, verdict)
        if e["state"] == "refused":  # no message in it, or an ad: said, the post as it was (the app gives the words back)
            raise ApiError("bad_input", "ad" if verdict == "ad" else "noise", {"edit": eid})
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
    def fchan_appeal(pid: int, con: Con, v: FChanWrite, body: dict = Body(...)):
        return F.appeal(con, v, pid, body, cfg.subjects_file)  # to a moderator, the words given back (the refusal wiped them)

    # why the AI refused or held my post or reply, in its own words (ai.explain, phase 2): asked by the app once the
    # outcome is on screen, so nobody waits on it; once each; null: the app keeps its template words
    @api.post("/api/forum-posts/{pid}/why")
    async def fchan_why(pid: int, con: Con, v: FChanWrite, body: dict = Body(default={})):
        text, verdict = await run_in_threadpool(F.why_post, con, v, pid, body, cfg.subjects_file)
        got = await ai.explain(cfg, ai_http(), text, verdict, **_ai_eu())
        await run_in_threadpool(F.said, con, "fchan_posts", pid, got)  # the moderator's queue reads it too
        return {"explain": got}

    @api.post("/api/forum-replies/{rid}/why")
    async def fchan_reply_why(rid: int, con: Con, v: FChanWrite):
        text, verdict = await run_in_threadpool(F.why_reply, con, v, rid)
        got = await ai.explain(cfg, ai_http(), text, verdict, **_ai_eu())
        await run_in_threadpool(F.said, con, "fchan_replies", rid, got)
        return {"explain": got}

    @api.delete("/api/forum-posts/{pid}", status_code=204)
    def fchan_drop(pid: int, con: Con, v: FChan):
        F.delete(con, v, pid)

    @api.get("/api/forum-posts/mod")
    def fchan_mod(con: Con, v: FChan):
        return F.mod_queue(con, v)

    @api.post("/api/forum-posts/{pid}/mod", status_code=204)
    def fchan_mod_decide(pid: int, con: Con, v: FChan, body: dict = Body(...)):
        F.mod_decide(con, v, pid, body.get("ok"), body.get("again", False))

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
    async def fchan_reply(pid: int, con: Con, v: FChanWrite, body: dict = Body(...)):
        rid, text = await run_in_threadpool(F.reply_reserve, con, v, pid, body)  # held, inside the caps, before the AI is asked
        verdict = await ai.screen_reply(cfg, ai_http(), text, **_ai_eu()) if text else "ok"
        return await run_in_threadpool(F.reply_settle, con, v, pid, rid, verdict) | {"ai": verdict in ("person", "flag")}  # held by the AI: /why

    # a signed comment written in the app (fchannel.comment_*): the same AI look and moderators as a reply, sent by the bot
    # under the person's short name; the thread shows what was written in the app
    @api.get("/api/forum-posts/{pid}/thread")
    def fchan_thread(pid: int, con: Con, v: FChan, _: NoStore, before: int | None = None):
        return F.thread(con, v, pid, before, plus=cfg.forum_plus, chat=cfg.tgc_chat)

    @api.post("/api/forum-posts/{pid}/thread")  # not /comments: /api/{kind}s/{tid}/comments takes that path
    async def fchan_comment(pid: int, con: Con, v: FChanWrite, body: dict = Body(...)):
        rid, text = await run_in_threadpool(F.comment_reserve, con, v, pid, body)
        verdict = await ai.screen_reply(cfg, ai_http(), text, **_ai_eu()) if text else "ok"
        return await run_in_threadpool(F.reply_settle, con, v, pid, rid, verdict) | {"ai": verdict in ("person", "flag")}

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

    # Report from the thread: an app comment as a /report on the bot's message; a Telegram one through tgcomments.report
    # and its AI look (tgc._judge), as a /report in the group
    @api.post("/api/forum-replies/{rid}/report", status_code=204)
    def fchan_reply_report(rid: int, con: Con, v: FChanWrite):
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
        F.reply_mod_decide(con, v, rid, body.get("ok"), body.get("again", False))

    @api.post("/api/forum-replies/{rid}/restore", status_code=204)
    def fchan_reply_restore(rid: int, con: Con, v: FChan):
        F.reply_mod_restore(con, v, rid)
