"""Help and safety: comments, reports, appeals to the Student Government, the help desk, the assistant, research,
helpus (logic/appeals.py, logic/assistant.py, logic/moderation.py)."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from contextlib import closing
from typing import Annotated

import anyio
import httpx
from fastapi import APIRouter, BackgroundTasks, Body, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response, StreamingResponse

from .. import ai, bookings, db, formimport, llm, logic
from ..app import Appeals, Asker, BoardWrite, Con, Me, NoStore, Reports, _ai_only, json_body, read_upload, same_account
from ..logic import ApiError, eventfill
from ..logic.assistant_live import Live
from ..logic.stats import kri_unavailable
from .shared import Setup

log = logging.getLogger("kbtu.app")
LOOKS_AT_ONCE = 2  # the AI's looks at comments a worker runs together (routes/fchannel.py has the Forum's own)
IMPORTS_A_MINUTE = 3  # each one fetches from Google or Microsoft
form_imports: dict[int, list[float]] = {}
VOICE_AT_ONCE = 3  # recordings at the speech-to-text service or waiting for it
KRI_TRY = 6.0      # wall-clock seconds per link, with staggered parallel attempts
PING = 10.0       # a stream silent this long says a comment line, so nothing on the way takes it for dead
voice_asks: dict[int, list[float]] = {}
voice_now: list[int] = []


async def _live_jobs(con: Con):
    """A streamed answer's work, ended with its request (answered, stopped or lost) and before the connection goes to the
    next one. A scope, not Task.cancel(): that would leave a thread still reading on the connection."""
    jobs: list[tuple[anyio.CancelScope, asyncio.Task]] = []
    try:
        yield jobs
    finally:
        for scope, task in jobs:
            scope.cancel()
            await asyncio.wait([task])


def add(api: APIRouter, s: Setup) -> None:
    app, cfg, assist_only, ai_http, kri_google, screen = s.app, s.cfg, s.assist_only, s.ai_http, s.kri_google, s.screen
    send_file = s.send_file
    looks = asyncio.Semaphore(LOOKS_AT_ONCE)

    @api.post("/api/reports/consent")
    def report_agree(con: Con, v: Reports, _: NoStore, body: dict = Body(...)):
        return logic.evreports.agree(con, v, body)

    @api.delete("/api/reports/consent")
    def report_withdraw(con: Con, v: Reports):
        return logic.evreports.withdraw(con, v)

    # comments under posts and events, reports
    @api.get("/api/{kind}s/{tid}/comments")
    def get_comments(kind: str, tid: int, con: Con, v: Me):
        return logic.comments(con, v, kind, tid)

    @api.post("/api/{kind}s/{tid}/comments")
    def add_comment(kind: str, tid: int, con: Con, v: Me, later: BackgroundTasks, body: dict = Body(...)):
        out, cid = logic.add_comment(con, v, kind, tid, body.get("body"), body.get("asOrg"), body.get("replyTo"), look=s.ai_on)
        if cid:  # the answer has left: the look delays nobody (moderation.comment_settle)
            only = s.screen_only if logic.account.accepted(con, v.id, s.policy) else ai.EU_ONLY
            later.add_task(look, cid, str(body["body"]).strip(), only)
        return out

    async def look(cid: int, text: str, only: tuple[str, ...]) -> None:
        logic.core.CALLER.set(None)  # not the caller's any more (db.tx): the words of an account deleted since need the look too
        try:
            async with looks:
                with closing(db.connect(cfg.db_path)) as con:  # (con: the links known to be down are skipped)
                    verdict = await ai.screen_reply(cfg, ai_http(), text, con, only=only, anon=False)
            if verdict:
                with closing(db.connect(cfg.db_path)) as con:
                    await run_in_threadpool(logic.moderation.comment_settle, con, cid, verdict)
        except Exception as exc:  # noqa: BLE001 - it stays as it stands, for a moderator, as with no answer
            log.warning("comment look: %s", type(exc).__name__)  # the type alone: never the words

    @api.patch("/api/{kind}s/{tid}/comments")
    def switch_comments(kind: str, tid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.set_comments_on(con, v, kind, tid, body.get("on"))

    @api.delete("/api/comments/{cid}", status_code=204)
    def delete_comment(cid: int, con: Con, v: Me):
        logic.delete_comment(con, v, cid)

    @api.post("/api/reports", status_code=204)
    async def report(con: Con, v: Me, body: dict = Body(...)):
        def file_it():
            target, tid = body.get("target"), body.get("id")
            if not cfg.enable_forum and target in ("ask", "fpost"):
                raise ApiError("not_found")
            ask = target == "ask" and type(tid) is int
            with db.tx(con):
                enough = ask and logic.reported_enough(con, tid)
                logic.report(con, v, target, tid, body.get("reason"), body.get("note"))
                # Only crossing the threshold starts an AI look. The rest is for a moderator.
                if ask and not enough and logic.reported_enough(con, tid):
                    return logic.one(con, "SELECT title, body, user_id, created_at FROM asks WHERE id = ? AND expires_at > ?", tid, logic.now())
        a = await run_in_threadpool(file_it)
        if a and await screen(con, a["user_id"], f"{a['title']}\n{a['body']}") is False:  # the very row the AI read, or nothing
            await run_in_threadpool(lambda: logic.hide_ask(con, body["id"], "reports", made=(a["user_id"], a["created_at"])))

    async def eu_ai(con, msgs: list[dict], whole: float, **kw) -> str:
        """The model call for editing tasks, within the time allowed for the whole form."""
        only = _ai_only(assist_only)
        # a bad answer is asked once more (with one provider down, another's one malformed reply would be "busy")
        try:
            async with asyncio.timeout(whole):  # the whole chain: a link's own timeout is 25 s, and two may be slow
                for last in (False, True):
                    try:
                        return (await llm.chat(cfg, ai_http(), msgs, con=con, only=only, chain=ai.chain(cfg), log_response=False, **kw))[0]
                    except llm.BadAnswers:
                        if last:
                            raise
        except (llm.BadAnswers, llm.Busy, TimeoutError):
            raise ApiError("unavailable", "assistant") from None

    # appeals to the Student Government (logic/appeals.py): mine (with the Solved feed), a new one, delete mine; AI help on a draft; SG's queue
    @api.get("/api/appeals")
    def my_appeals(con: Con, v: Appeals):
        return logic.appeals.mine(con, v)

    @api.post("/api/appeals")
    def new_appeal(con: Con, v: Appeals, body: dict = Body(...)):
        return logic.appeals.send(con, v, body)

    @api.delete("/api/appeals/{aid}", status_code=204)
    def drop_appeal(con: Con, v: Appeals, aid: int):
        logic.appeals.delete(con, v, aid)

    @api.post("/api/appeals/help")
    async def appeal_help(con: Con, v: Appeals, request: Request, body: dict = Body(...)):
        """2-3 tips on what's missing, never a rewrite; the AI down: 503 and sending still works (the app says so).
        Signs of self-harm: the helplines, with or without the model."""
        lang = body.get("lang") if body.get("lang") in ("ru", "kk", "en") else "ru"
        if logic.assistant.distress(body.get("text")):  # first, past every limit and the consent: the helplines (nothing kept)
            return {"tips": [], **await run_in_threadpool(logic.assistant.care, con, lang)}
        text = await run_in_threadpool(logic.appeals.help_ok, con, v, body)
        try:
            answer = await eu_ai(con, logic.appeals.help_prompt(text, lang), whole=40, max_tokens=400, temperature=0.2,
                                 check=logic.appeals.tips_usable, timeout=20, race=True, effort="none")
        except ApiError:
            if logic.assistant.distress(text):
                return {"tips": [], **await run_in_threadpool(logic.assistant.care, con, lang)}
            raise
        return await run_in_threadpool(logic.appeals.help_reply, con, answer, text, lang)

    @api.get("/api/sg/appeals")
    def sg_queue(con: Con, v: Appeals):
        return logic.appeals.queue(con, v)

    @api.get("/api/sg/appeals/{aid}")
    def sg_appeal(con: Con, v: Appeals, aid: int):
        return logic.appeals.detail(con, v, aid)

    @api.post("/api/sg/appeals/{aid}")
    def sg_act(con: Con, v: Appeals, aid: int, body: dict = Body(...)):
        return logic.appeals.act(con, v, aid, body)

    # "Solved by your appeals": SG's people add and delete (undo: restore); everyone reads it with /api/appeals
    @api.post("/api/sg/solved")
    def sg_solved_add(con: Con, v: Appeals, body: dict = Body(...)):
        return logic.appeals.solved_add(con, v, body)

    @api.delete("/api/sg/solved/{sid}", status_code=204)
    def sg_solved_drop(con: Con, v: Appeals, sid: int):
        logic.appeals.solved_delete(con, v, sid)

    @api.post("/api/sg/solved/{sid}/restore")
    def sg_solved_restore(con: Con, v: Appeals, sid: int):
        return logic.appeals.solved_restore(con, v, sid)

    # the help desk (logic/appeals.py, desk "help"): KRI's question handed to a person; mine, a new one, delete mine; its queue
    @api.get("/api/ask")
    def my_asks(con: Con, v: Asker):
        return logic.appeals.mine(con, v, "help")

    @api.post("/api/ask")
    def new_ask(con: Con, v: Asker, body: dict = Body(...)):
        return logic.appeals.send(con, v, body, "help")

    @api.delete("/api/ask/{aid}", status_code=204)
    def drop_ask(con: Con, v: Asker, aid: int):
        logic.appeals.delete(con, v, aid, "help")

    @api.get("/api/help/appeals")
    def help_queue(con: Con, v: Asker):
        return logic.appeals.queue(con, v, "help")

    @api.get("/api/help/appeals/{aid}")
    def help_appeal(con: Con, v: Asker, aid: int):
        return logic.appeals.detail(con, v, aid, "help")

    @api.post("/api/help/appeals/{aid}")
    def help_act(con: Con, v: Asker, aid: int, body: dict = Body(...)):
        return logic.appeals.act(con, v, aid, body, "help")

    # the students' assistant (logic/assistant.py): the current policy gates the choice of providers
    async def kri(con, v, request: Request, body: dict, live: Live | None = None) -> dict:
        lang = logic.one(con, "SELECT lang FROM users WHERE id = ?", v.id)[0] or "ru"
        if logic.assistant.distress(body.get("q")):  # the helplines at once: no model, no reads, none of the day's 30 spent
            logic.core.need_student(v)
            return {"text": "", "actions": [], **await run_in_threadpool(logic.assistant.care, con,
                    logic.assistant.reply_language(body.get("q"), lang))}
        cause = "empty_reply"
        step = live.step if live else lambda *_: None
        try:
            now_cfg = request.app.state.cfg  # the forum's and the subjects' switches: their buttons only where they're on
            logic.core.need_student(v)
            at_once = await run_in_threadpool(lambda: logic.assistant.quick(con, v, body, lang, campus_map=now_cfg.enable_campus_map))
            if at_once:  # hello, "what's my name", "TB1", "where is 305": no model, no documents, none of the day's 30
                return at_once
            msgs, ok = await run_in_threadpool(logic.assistant.prompt, con, v, body, lang, cfg.ask, bool(now_cfg.forum_channel),
                                               logic.subjects.on(now_cfg.subjects_file), timetable=now_cfg.enable_timetable,
                                               campus_map=now_cfg.enable_campus_map, rooms_file=now_cfg.rooms_file,
                                               psych=bookings.on(con, now_cfg.psych, v), step=step)
            if logic.assistant.DOCS:
                year = logic.assistant.intake(logic.one(con, "SELECT course FROM students WHERE user_id = ?", v.id))
                msgs = await run_in_threadpool(logic.assistant.with_docs, msgs, logic.assistant.docs_query(body),
                                               year, ok=ok, step=step)
            only = _ai_only(assist_only)
            yes = only == ai.ASSIST_PROVIDERS and await run_in_threadpool(
                lambda: kri_google(con, v) and logic.assistant.google_yes(con, v.id))
            step("thinking")
            said_in = logic.assistant.reply_language(msgs[-1]["content"], lang)
            mine = logic.assistant.filler(con, v, said_in)
            if live:
                live.facts, live.own = logic.assistant.contacts(ok["facts"]), mine
            # words of distress in the question: the answer is the help card whatever the model writes, so nothing is shown early;
            # nor for a line that asks nothing: only the answer's first line stays (assistant.reply)
            hear = live.hear if live and not logic.assistant.distress(msgs[-1]["content"]) and not logic.assistant.aside(msgs[-1]["content"]) else None
            try:
                text, _ = await llm.chat(cfg, ai_http(), logic.assistant.with_lang(msgs), con=con, only=only,
                                         chain=ai.chain(cfg, assistant=True), max_tokens=700, temperature=0.3,
                                         check=lambda text: logic.assistant.usable(text, ok.get("facts", "")),
                                         timeout=KRI_TRY, race=True, effort="none", exhaustive=True, log_response=False,
                                         lead=llm.GOOGLE if yes else None,
                                         lead_ok=lambda: logic.assistant.google_yes_now(cfg.db_path, v.id), live=hear)
            except llm.ChatFailure as e:
                cause = e.reason
                raise ApiError("unavailable", "assistant") from None
            return await run_in_threadpool(logic.assistant.reply, con, text, ok, lang, msgs[-1]["content"], mine)
        except ApiError as e:  # no model answer (down, or the day's 30 used): the helplines still come to one in distress
            if e.code in ("unavailable", "rate_limited") and logic.assistant.distress(body.get("q")):
                return {"text": "", "actions": [], **await run_in_threadpool(logic.assistant.care, con,
                    logic.assistant.reply_language(body.get("q"), lang))}
            if e.code == "unavailable":
                await run_in_threadpool(kri_unavailable, con, cause)
            raise

    @api.post("/api/assistant")
    async def assistant(con: Con, v: BoardWrite, request: Request, body: dict = Body(...)):
        return await kri(con, v, request, body)

    # the same answer as it is written: server-sent events (Cloudflare's tunnel passes only that type unbuffered), each a
    # `data:` line of JSON (logic/assistant_live.py). A refusal before the first event is the usual JSON error; the app
    # closing the request is its stop
    @api.post("/api/assistant/stream")
    async def assistant_stream(con: Con, v: BoardWrite, request: Request, jobs: Annotated[list, Depends(_live_jobs)], body: dict = Body(...)):
        loop, events, scope = asyncio.get_running_loop(), asyncio.Queue(), anyio.CancelScope()
        send = lambda x: loop.call_soon_threadsafe(events.put_nowait, x)  # noqa: E731  the steps come from a thread
        live = Live(send, lambda: same_account(request))

        async def work() -> None:
            with scope:
                try:
                    live.done(await kri(con, v, request, body, live))
                except Exception as e:  # noqa: BLE001 - raised or sent by the reader below
                    send(e)

        jobs.append((scope, asyncio.create_task(work())))
        first = await events.get()
        if isinstance(first, Exception):
            raise first

        async def out():
            x = first
            while True:
                if isinstance(x, ApiError):
                    x = {**x.extra, "type": "error", "error": x.code, "message": x.message}
                elif isinstance(x, Exception):
                    yield 'data: {"type": "error", "error": "internal", "message": ""}\n\n'
                    raise x  # to the server's error record
                yield f"data: {json.dumps(x)}\n\n" if x else ": ping\n\n"
                if x and x["type"] in ("done", "error"):
                    return
                try:
                    x = await asyncio.wait_for(events.get(), PING)
                except TimeoutError:
                    x = None
        return StreamingResponse(out(), media_type="text/event-stream", headers={"Cache-Control": "private, no-store"})

    # its feedback (logic/assistant_votes.py): a 👍/👎 on an answer's signed topic; a 👎 sends that one question and answer
    # Google's own yes (assistant.GOOGLE_YES): given only where kri_google allows it; withdrawn always
    @api.post("/api/assistant/google")
    def assistant_google_yes(con: Con, v: Me, body: dict = Body(...)):
        if not kri_google(con, v):
            raise ApiError("not_found")
        p = app.state.policy
        return logic.assistant.google_agree(con, v, body, (p, p + logic.account.CONSENT_VOL), lambda: kri_google(con, v))

    @api.delete("/api/assistant/google")
    def assistant_google_no(con: Con, v: Me):
        return logic.assistant.google_withdraw(con, v)

    # voice input: the recording goes to our own speech-to-text (STT_URL) and comes back as text for the field; held in
    # memory for that one call, never written anywhere by us. Its own yes first (assistant.VOICE_YES), then the cap
    # and the body, so a stranger's or an unconsented recording is never read
    @api.post("/api/assistant/voice")
    async def assistant_voice(con: Con, v: BoardWrite, request: Request, _: NoStore, consent: str = ""):
        if not cfg.stt_url:
            raise ApiError("not_found")
        logic.core.need_student(v)
        await run_in_threadpool(logic.assistant.voice_agree, con, v, consent)
        # ponytail: both caps per worker process (one worker a core: times the cores at worst), as form_imports; the
        # service's own queue if that is ever too many
        logic.core.per_minute(voice_asks, v.id, logic.assistant.VOICE_A_MINUTE, time.monotonic())
        audio = await read_upload(request, logic.assistant.VOICE_BYTES)
        if not audio:
            raise ApiError("bad_input")
        if len(voice_now) >= VOICE_AT_ONCE:  # the service takes one at a time: a short line, never a pile-up (no await till the append)
            await run_in_threadpool(kri_unavailable, con, "voice_busy")
            raise ApiError("unavailable")
        voice_now.append(v.id)
        try:
            # shortcut: the size caps the length only for honest codecs (a crafted low-bitrate file runs minutes);
            # give the speech-to-text service its own max duration if that is ever abused
            r = await ai_http().post(cfg.stt_url, content=audio, headers={"Content-Type": "application/octet-stream"}, timeout=25)
            if r.status_code not in (200, 400):  # 400: not audio it could read; anything else is the service's own trouble
                raise ApiError("unavailable")
            text = r.json().get("text") if r.status_code == 200 else None
        except (ApiError, httpx.HTTPError, ValueError, AttributeError):
            await run_in_threadpool(kri_unavailable, con, "voice_failed")
            raise ApiError("unavailable") from None
        finally:
            voice_now.remove(v.id)
        if not isinstance(text, str):
            raise ApiError("bad_input")  # not audio it could read
        return {"text": text[:300]}

    @api.delete("/api/me/voice")  # under /api/me: taken back whatever is switched off
    def assistant_voice_no(con: Con, v: Me):
        return logic.assistant.voice_withdraw(con, v)

    @api.delete("/api/me/dislike")  # under /api/me, as the voice's
    def assistant_dislike_no(con: Con, v: Me):
        return logic.assistant.dislike_withdraw(con, v)

    @api.post("/api/assistant/vote")
    def assistant_vote(con: Con, v: BoardWrite, body: dict = Body(...)):
        return logic.assistant.vote(con, v, body)

    # a new event filled from its announcement (logic/eventfill.py): the same switch, host and allowance
    @api.post("/api/orgs/{oid}/events/fill")
    async def event_fill(oid: int, con: Con, v: BoardWrite, body: dict = Body(...)):
        msgs, source, local = eventfill.fill_prompt(con, v, oid, body.get("text"), body.get("have"), body.get("question"))
        if not msgs:
            return local
        chat = body.get("question") is not None
        # a long announcement's form is long (1500 tokens cut it, then no time is left to ask again): room for both
        text = await eu_ai(con, msgs, whole=70, max_tokens=3500, temperature=0.1, check=lambda answer: eventfill.fill_answered(answer, chat, source), timeout=30, race=True, effort="none")  # a person waits: a slow first host races another
        patch = eventfill.filled(text, source, chat=chat)
        return {**local, **patch}

    # Native research: verified students answer once; proposals are reviewed only in Admin.
    research_body = Depends(json_body(logic.research.BODY_MOST))

    @api.get("/api/research")
    def research_surveys(con: Con, v: Me, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return logic.research.surveys(con, v)

    @api.post("/api/research/requests", status_code=204)
    def research_propose(con: Con, v: Me, body: object = research_body):
        logic.research.propose(con, v, body)

    # a public Google or Microsoft form's questions as a draft for the builder (formimport.py); nothing is stored
    @api.post("/api/research/import")
    async def research_import(v: Me, body: object = Depends(json_body(4096))):  # a link: read capped, after Me
        logic.core.need_student(v)
        # ponytail: per worker process; a table count if several workers ever let one person past the cap
        logic.core.per_minute(form_imports, v.id, IMPORTS_A_MINUTE, time.monotonic())
        return await formimport.fetch(ai_http(), body.get("url") if isinstance(body, dict) else None)

    @api.post("/api/research/{slug}/answers", status_code=204)
    def research_answer(slug: str, con: Con, v: Me, body: object = Depends(json_body(logic.forms.MOST))):
        logic.research.answer(con, v, slug, body)

    # the author's own survey: answers without names, the CSV into their chat with the bot, closing it
    @api.get("/api/research/{slug}/results")
    def research_results(slug: str, con: Con, v: Me, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return logic.research.results(con, v, slug)

    @api.post("/api/research/{slug}/export", status_code=204)
    async def research_export(slug: str, con: Con, v: Me):
        u = logic.one(con, "SELECT tg_id, lang FROM users WHERE id = ?", v.id)
        await send_file(u["tg_id"], *await run_in_threadpool(logic.research.export, con, v, slug, u["lang"]))

    @api.post("/api/research/{slug}/close", status_code=204)
    def research_close(slug: str, con: Con, v: Me):
        logic.research.close(con, v, slug)

    @api.get("/api/admin/research")
    def research_requests(con: Con, v: Me, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return logic.research.requests(con, v)

    @api.post("/api/admin/research/{rid}", status_code=204)
    def research_approve(rid: int, con: Con, v: Me, body: object = research_body):
        logic.research.approve(con, v, rid, body)

    # to the creator (logic/helpus.py): an anonymous line (no author kept), a signed offer to help; the admin's list
    helpus_body = Depends(json_body(logic.helpus.BODY_MOST))

    @api.post("/api/helpus/anon", status_code=204)
    def helpus_anon(con: Con, v: Me, body: object = helpus_body):
        logic.helpus.send_anon(con, v, body)

    @api.post("/api/helpus/offer", status_code=204)
    def helpus_offer(con: Con, v: Me, body: object = helpus_body):
        logic.helpus.offer(con, v, body)

    @api.get("/api/helpus")
    def helpus_list(con: Con, v: Me, _: NoStore):  # contacts and notes never kept on the device
        return logic.helpus.listing(con, v)

    @api.post("/api/helpus/seen", status_code=204)
    def helpus_seen(con: Con, v: Me, body: object = helpus_body):
        logic.helpus.seen(con, v, body)
