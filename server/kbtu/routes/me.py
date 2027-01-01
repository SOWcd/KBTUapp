"""A person's own things: /api/me and its settings, consent, deleting the account, donations, calendars and the Wallet
pass, search and share cards (logic/account.py)."""
from __future__ import annotations

import secrets
import time
from typing import Annotated

import httpx
from fastapi import APIRouter, BackgroundTasks, Body, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response

from .. import bookings, bot, calpage, db, logic, media, receipt, texts, wallet
from ..app import Con, Me, NoStore, _mini_app_only, _picture, board_on, forum_viewer, is_demo, log, read_upload
from ..logic import ApiError, Viewer, chess_tournament, donations, mc_smp
from .shared import Setup


def add(api: APIRouter, s: Setup) -> None:
    app, cfg, receipts, passes, policy = s.app, s.cfg, s.receipts, s.passes, s.policy
    ai_http, kri_google = s.ai_http, s.kri_google
    # the areas this deployment switched off (ENABLE_*=0), as the app names them: it hides their tabs and rows
    off = [name for name, on in (("timetable", cfg.enable_timetable), ("map", cfg.enable_campus_map), ("assistant", cfg.enable_kri),
                                 ("forum", cfg.enable_forum), ("portal", cfg.enable_kbtu_signin), ("penpal", cfg.enable_penpal),
                                 ("chessTournaments", cfg.enable_chess_tournaments), ("mc", cfg.enable_mc_smp),
                                 ("mutualNames", cfg.enable_mutual_names), ("importantNews", cfg.important_news),
                                 ("translate", cfg.enable_translate), ("springBuilder", cfg.enable_spring_builder)) if not on]

    def me_payload(request: Request, con: Con, v: Me, *, report_log: bool = False):
        demo = is_demo(request)  # the reviewer sees no real person: no support contacts, no donation number
        web = bool(getattr(request.state, "web_token", ""))
        lg = logic.apple.logins(con, v.id)
        reports = {}
        if cfg.reports:
            with db.tx(con, write=False):
                summary = logic.evreports.summary(con, v)
                reports = {"reports": summary}
                if report_log:
                    reports["reportLog"] = logic.evreports.own_log(con, v) if summary["consent"] else []
        mine = logic.me(con, v)
        # the New Year pen pal takes nobody new: only who still has a pair sees its row, until penpal.SEASON_END
        my_off = off if "penpal" in off or logic.penpal._pair(con, v.id) else [*off, "penpal"]
        return mine | {"consentNow": policy, "board": board_on(app.state.cfg, v), "support": [] if demo else logic.account.support(con),
                                   **({"consentAccepted": True, "demo": True} if demo else {}),
                                   # outside Telegram: which sign-ins reach this account (Settings links the other one)
                                   **({"logins": lg} if web or lg["apple"] else {}),  # the Mini App too once Apple is linked: a link from a borrowed session is seen and undone there
                                   **({"forumChannel": True} if app.state.cfg.forum_channel else {}),
                                   **({"forumPlus": True} if cfg.forum_plus and cfg.forum_channel else {}),
                                   **({"forumTags": True} if cfg.forum_tags and cfg.forum_channel else {}),
                                   **({"forumMc": True} if cfg.forum_mc and cfg.forum_channel else {}),
                                   **({"forumClubs": x} if not demo and cfg.forum_channel and (x := logic.fchannel.club.mine(con, v)) else {}),  # whom I may write as in the Forum
                                   **({"off": my_off} if my_off else {}),
                                   **({"outsideEvents": True} if logic.outside.shown(con) else {}),  # Settings shows their switch
                                   **({"mcOrg": mc_smp.org_id(con, cfg)} if cfg.enable_mc_smp else {}),
                                   # GPA Quest's entries (web screens/afisha/GpaQuest.svelte): absent, none are drawn
                                   **({"gpaquest": True} if cfg.enable_gpaquest and not demo and mine["tg"]["id"] in cfg.gpaquest_testers else {}),
                                   # its sign-in (logic/gpaquest.py): gqSignin, the frame may ask for a pass; gqConsent, my yes kept (false: to older words; Settings takes it back)
                                   **({"gqSignin": True} if not demo and v.student and logic.gpaquest.on(cfg, con, v.id) else {}),
                                   **({"gqConsent": x} if not demo and (x := logic.gpaquest.yes(con, v.id)) is not None else {}),
                                   # the apps I signed in to with the app (logic/oidc.py), GPA Quest too: Settings takes each back
                                   **({"signins": x} if not demo and (x := logic.oidc.signed_in(con, v.id)) else {}),
                                   # its notices (logic/gpaquest_notices.py) may reach me: Settings shows their switches
                                   **({"gqNotices": True} if not demo and v.student and mine["tg"]["id"] in logic.gpaquest_notices.TESTERS
                                      and logic.one(con, "SELECT 1 FROM students WHERE user_id = ? AND manual = 0", v.id) else {}),  # as gpaquest_notices._WHO
                                   # a client deployment's own verification: the sign-in sheet asks for the listed e-mail
                                   **({"memberList": True} if logic.memberlist.on(cfg) else {}),
                                   # my badge as an Apple Wallet pass: a link to it (no link: no button)
                                   **({"wallet": x} if passes and not demo and (x := wallet.link(cfg, con, v.id)) else {}),
                                   **({"subjects": True} if cfg.enable_forum and v.student and logic.subjects.on(cfg.subjects_file) else {}),  # the subjects' cards
                                   **({"recap": True} if not demo and logic.recap.on(con, v) else {}),  # the semester recap is open to me
                                   **({"friendWrite": True} if not demo and logic.friend_contact.enabled(con) else {}),  # Write on a friend's profile
                                   # the birthday card (logic/bday.py): absent, the switch is off
                                   **({"bday": x} if not demo and (x := logic.bday.summary(con, v)) else {}),
                                   **reports,
                                   "teams": logic.evteams.summary(con, v),  # team events' own consent (evteams.CONSENT)
                                   # Google may answer my assistant first: absent, it can't; else my own yes (assistant.GOOGLE_YES)
                                   **({"kriGoogle": logic.assistant.google_yes(con, v.id)} if kri_google(con, v) else {}),
                                   # the assistant's mic: absent, no speech-to-text here; else my own yes (assistant.VOICE_YES)
                                   **({"kriVoice": logic.assistant.voice_yes(con, v.id)} if cfg.stt_url and cfg.enable_kri and v.student and board_on(app.state.cfg, v) else {}),
                                   # my timetable from pictures: absent, off here; else my own yes (timetable_photo.PHOTO_YES)
                                   **({"timetablePhoto": logic.timetable_photo.yes(con, v.id)} if logic.timetable_photo.on(cfg) and v.student and not demo else {}),
                                   # my choice for the assistant's 👎: null, not asked yet (assistant.DISLIKE_YES)
                                   **({"kriDislike": logic.assistant.dislike_choice(con, v.id)} if cfg.enable_kri and v.student and board_on(app.state.cfg, v) else {}),
                                   # the voluntary support page's number: shown, never recorded (no env: no key, no row)
                                   **({"donate": app.state.cfg.donate_phone} if app.state.cfg.donate_phone and not demo and not logic.core.in_ios() else {}),
                                   **({"terms": True} if logic.apple.terms_due(con, v.id) else {}),  # the iPhone app asks once, before a first post
                                   **({"tgComment": True} if cfg.tgc_chat and logic.tgcomments.saved(con, v) else {}),
                                   **({"vol": x} if (x := logic.vol.summary(con, v)) else {}),
                                   **({"appeals": True} if logic.appeals.has_old(con, v.id) else {}),  # an old appeal to the Student Government of mine
                                   **({"ask": logic.appeals.ask_summary(con, v)} if logic.appeals.ask_on(con, cfg.ask, v) else {}),
                                   **({"library": logic.library.summary(con, v)} if logic.library.on(app.state.cfg.library, v) else {}),
                                   **({"psych": True} if bookings.on(con, app.state.cfg.psych, v) else {})}  # booking KBTU's psychologist here

    async def app_chats(uid: int, tg: int) -> None:
        """After /api/me's answer: am I in the app's channel and group (logic/appchats.py, once a day at most)."""
        got = await logic.appchats.look(lambda m, p: bot._call(cfg, ai_http(), m, p, 0), tg)
        if got:
            with app.state.pool.conn() as con:
                await run_in_threadpool(logic.appchats.save, con, uid, got, tg)

    @api.get("/api/me")
    def get_me(request: Request, con: Con, v: Me, response: Response, later: BackgroundTasks,
               report_log: Annotated[bool, Query(alias="reportLog")] = True, platform: str | None = None, app: str | None = None):
        if not is_demo(request):
            logic.account.seen_platform(con, v.id, platform, app)  # demo visits never enter platform counts
        if not is_demo(request) and cfg.background and cfg.bot_token and not logic.appchats.looked(con, v.id, int(time.time())) \
                and (tg := db.maybe(con, logic.appchats.due, con, v.id)):
            later.add_task(app_chats, v.id, tg)
        if cfg.reports:
            response.headers["Cache-Control"] = "private, no-store"
        if not hasattr(request.state, "web_token"):  # Telegram's signed data, never a browser session's stored username
            logic.account.dmp_bind(con, request.state.tg)
            logic.guests.claim_username(con, v.id, request.state.tg)  # a guest list's ticket by Telegram username, at once
        return me_payload(request, con, v, report_log=report_log)

    @api.patch("/api/me")
    def patch_me(request: Request, con: Con, v: Me, body: dict = Body(...)):
        logic.update_me(con, v, body)
        return me_payload(request, con, v)

    @api.get("/api/me/delete")
    def delete_info(con: Con, v: Me):
        return logic.delete_info(con, v)

    @api.post("/api/me/delete")
    def ask_delete(con: Con, v: Me, later: BackgroundTasks, body: dict | None = Body(None)):
        """Deleting my account: in a week, with the way back meanwhile (logic.ask_delete); the bot's round runs it (outbox.send_due).
        appleCode (the iPhone app): Apple's fresh code, to end Sign in with Apple at Apple at once; signing in again meanwhile still works."""
        body = body or {}
        out = logic.ask_delete(con, v, body.get("photos") is True)
        if isinstance(code := body.get("appleCode"), str) and 0 < len(code) < 2000:
            later.add_task(logic.apple.revoke, cfg, code)
        return out

    @api.post("/api/me/consent")
    def consent(request: Request, con: Con, v: Me, body: dict = Body(...)):
        logic.consent(con, v, body.get("version"), policy)
        return me_payload(request, con, v)  # the app replaces its Me, while the personal report log lives separately

    @api.post("/api/me/terms", status_code=204)
    def terms(con: Con, v: Me, body: dict = Body(...)):
        """The iPhone app's "I accept the Terms", before an Apple-made account's first post or comment (logic/apple.py)"""
        with db.tx(con):
            logic.apple.accept_terms(con, v.id, body.get("version"), policy, logic.now())

    @api.post("/api/me/claims")
    def claim(request: Request, con: Con, v: Me, body: dict = Body(...)):
        """My answer to an organisation's list ("is this you?"): yes, no or not_me (logic/claims.py)."""
        logic.claims.answer(con, v, body)
        return me_payload(request, con, v)

    @api.post("/api/me/dm")
    def dm_on(request: Request, con: Con, v: Me, body: dict | None = Body(None)):
        _mini_app_only(request)
        return logic.dm_on(con, v, (body or {}).get("event"))

    @api.post("/api/donate/stars")
    async def donate_stars(request: Request, con: Con, v: Me, body: dict = Body(...)):
        lang = logic.one(con, "SELECT lang FROM users WHERE id = ?", v.id)[0]
        return {"url": await logic.stars.invoice(cfg, ai_http(), request.state.tg["id"], lang, body.get("amount"))}

    @api.get("/api/donate")
    def donate_mine(con: Con, v: Me, _: NoStore):
        return donations.mine(con, v)

    @api.get("/api/sponsors")
    def sponsors(con: Con, v: Me, _: NoStore):
        return [] if logic.core.in_ios() else donations.listing(con)  # nothing about money given in the iPhone app (App Store 3.1.1)

    @api.put("/api/donate/consent")
    def sponsor_consent(request: Request, con: Con, v: Me, _: NoStore, body: dict = Body(...)):
        return donations.answer(con, v, request.state.tg["id"], body)

    @api.put("/api/donate/amount")
    def sponsor_amount(request: Request, con: Con, v: Me, _: NoStore, body: dict = Body(...)):
        return donations.answer(con, v, request.state.tg["id"], body, "amount")

    @api.post("/api/donate/receipt")
    async def donate_receipt(request: Request, con: Con, v: Me, _: NoStore, consent: str = ""):
        payer = request.state.tg["id"]
        await run_in_threadpool(donations.receipt_open, con, v, payer, cfg, consent)
        data = await read_upload(request)
        saved, read = await _picture(receipt.take, data, receipts, secrets.token_bytes(32))

        def keep():
            try:
                out = donations.add_receipt(con, v, payer, cfg, saved, read, consent)
            except Exception:
                media.drop(receipts, [] if logic.one(con, "SELECT 1 FROM files WHERE path = ? AND kind = 'receipt'", saved["path"]) else [saved["path"]])
                raise
            if not logic.one(con, "SELECT 1 FROM files WHERE path = ? AND kind = 'receipt'", saved["path"]):
                media.drop(receipts, [saved["path"]])  # a resend of a receipt already in: this copy isn't kept
            return out
        return await run_in_threadpool(keep)

    @api.get("/api/donate/receipts/{did}/image")
    def donation_image(did: int, con: Con, v: Me):
        return FileResponse(receipts / f"{donations.image_path(con, v, did)}.webp", media_type="image/webp",
                            headers={"Cache-Control": "private, no-store"})

    @api.post("/api/me/join", status_code=204)  # an ask to come into the app's channel, group or the Forum's channel: drawn, answered
    def join_said(request: Request, con: Con, v: Me, body: dict = Body(...)):
        if not is_demo(request):
            logic.appchats.said(con, v.id, str(body.get("kind")), str(body.get("what")), body.get("offer") is True)

    @api.post("/api/me/join/show")
    def join_show(request: Request, con: Con, v: Me, _: NoStore, body: dict = Body(...)):
        if is_demo(request):
            return []
        eid, kind = body.get("event"), body.get("kind")
        if type(eid) is int and 0 < eid < 2**63 and v.student:
            return logic.appchats.draw_offer(con, v.id, eid)
        return [kind] if isinstance(kind, str) and kind in logic.appchats.CHATS and logic.appchats.draw(con, v.id, kind) else []

    @api.post("/api/me/dmp-hi", status_code=204)  # DMP's one-time hello left for Microsoft (me.dmpHi)
    def dmp_hi(con: Con, v: Me):
        logic.account.dmp_greeted(con, v)

    @api.post("/api/me/keep")
    def keep_me(con: Con, v: Me):
        return logic.keep_me(con, v)

    @api.post("/api/me/unlocked")
    def seen_unlock(con: Con, v: Me, body: dict = Body(...)):
        logic.seen_unlock(con, v, body.get("code"), body.get("level"))
        return {"unlocked": logic.unlocked(con, v)}

    @api.post("/api/me/anthem")  # heard start to finish without skipping (the anthem sheet): the award, once
    def anthem_heard(con: Con, v: Me):
        return {"unlocked": logic.anthem_heard(con, v)}

    @api.post("/api/me/sunday")  # the tap "I'm at KBTU": the phone's location, checked and forgotten (logic/sunday.py)
    def sunday_here(con: Con, v: Me, body: dict = Body(...)):
        return {"unlocked": logic.sunday.here(con, v, body)}

    @api.post("/api/referral", status_code=204)
    def refer(con: Con, v: Me, body: dict = Body(...)):
        logic.refer(con, v, body.get("code"), body.get("link", ""))

    @api.post("/api/me/calendar")
    def my_calendar(con: Con, v: Me):
        """My calendar feed: the page that subscribes any phone (calpage.py) and the feed itself ("add by URL")."""
        t = logic.cal_token(con, v)
        return {"page": f"https://{cfg.domain}/cal/{t}", "feed": f"webcal://{cfg.domain}/cal/{t}.ics"}

    @api.delete("/api/me/calendar", status_code=204)
    def reset_my_calendar(con: Con, v: Me):
        logic.reset_cal_token(con, v)

    @api.get("/wallet/{uid:int}-{sig}.pkpass")
    def wallet_pass(uid: int, sig: str, con: Con):
        # no session: Telegram hands the link to Safari, which hands the file to Wallet; the link is the key (wallet.link)
        body = passes and wallet.build(cfg, passes, con, uid, sig)
        if not body:
            raise ApiError("not_found")
        return Response(body, media_type="application/vnd.apple.pkpass",
                        headers={"Content-Disposition": 'attachment; filename="kbtu-badge.pkpass"', "Cache-Control": "no-store"})

    @api.get("/cal/{token}.ics")
    def calendar_feed(token: str, con: Con):
        body = logic.cal_feed(con, token, lambda eid: f"https://t.me/{cfg.bot_username}?startapp=ev_{eid}")
        return Response(body, media_type="text/calendar; charset=utf-8", headers={"Cache-Control": "no-store"})

    @api.get("/cal/{token}")
    def calendar_page(token: str, request: Request, con: Con):
        """Opened from the app in the phone's browser: Apple's calendar subscribes at once, the rest through Google (calpage.py)."""
        logic.calendar_owner(con, token)
        lang = next((x for x in ("ru", "kk", "en") if x in request.headers.get("accept-language", "")[:5].lower()), "ru")
        page = calpage.render(cfg.domain, token, lang, request.headers.get("user-agent", ""))
        # the token is in the address: no Referer carries it on
        return Response(page, media_type="text/html; charset=utf-8",
                        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "Content-Security-Policy": calpage.CSP})

    @api.post("/api/teams/consent")
    def team_agree(con: Con, v: Me, body: dict = Body(...)):
        return logic.evteams.agree(con, v, body)

    @api.delete("/api/teams/consent")
    def team_withdraw(con: Con, v: Me):
        return logic.evteams.withdraw(con, v)

    # Sign in to GPA Quest (logic/gpaquest.py): 404 unless its switch is on for me; taking the yes back always works
    def gq_on(con, v) -> None:
        if not logic.gpaquest.on(cfg, con, v.id):
            raise ApiError("not_found")

    @api.post("/api/gpaquest/consent", status_code=204)
    def gq_agree(con: Con, v: Me, _: NoStore, body: dict = Body(...)):
        gq_on(con, v)
        logic.gpaquest.agree(con, v, body.get("consent"))

    @api.post("/api/gpaquest/pass")
    def gq_pass(con: Con, v: Me, _: NoStore):
        gq_on(con, v)
        return {"pass": logic.gpaquest.issue(con, v, cfg.token_key)}

    @api.delete("/api/gpaquest/consent", status_code=204)
    def gq_withdraw(con: Con, v: Me):
        logic.gpaquest.withdraw(con, v)

    # the game's server tells of an event for one of its players (logic/gpaquest_notices.py): no session, its signature
    # is the proof; 204 whoever it names (known or not), 400 a bad claim, 401 a bad signature or an expired one
    @api.post("/api/gpaquest/event", status_code=204)
    def gq_event(con: Con, _: NoStore, body: dict = Body(...)):
        if logic.gpaquest_notices.KEY is None:
            raise ApiError("not_found")
        logic.gpaquest_notices.receive(con, body.get("event"), logic.gpaquest_notices.KEY)

    # who is named changes with a person's own answer: never kept by a cache, the phone's or one on the way
    @api.get("/api/credits")
    def credits_list(con: Con, v: Me, _: NoStore):
        return logic.credits.listing(con, v)

    @api.put("/api/credits/consent")
    def credits_answer(con: Con, v: Me, _: NoStore, body: dict = Body(...)):
        return logic.credits.answer(con, v, body)

    @api.post("/api/me/tg-comment")
    def tg_comment(con: Con, v: Me):
        """My own comment the bot deleted in the channel's group, under an hour old: shown to the Telegram account that
        wrote it (the signed initData), never by a link; null for anyone else, the same as for nothing."""
        return logic.tgcomments.take_saved(con, v)

    # the one search (logic/search.py): events and clubs by any of their names, what the searcher may see (Admin: all)
    @api.get("/api/search")
    def find_all(con: Con, v: Me, q: str = ""):
        return {"events": logic.search.events(con, v, q[:80]), "clubs": logic.search.clubs(con, v, q[:80])}

    # the app's global search, what it doesn't hold: findable people and the forum channel's posts (logic/search.more)
    @api.get("/api/search/more")
    def find_more(request: Request, con: Con, v: Me, q: str = ""):
        try:
            forum = bool(forum_viewer(request, v, con))
        except ApiError:
            forum = False
        return logic.search.more(con, v, q[:80], forum=forum, channel=request.app.state.cfg.forum_channel)

    # ------------------------------------------------------------ the semester recap (logic/recap.py)

    recaps = s.photos.parent / "recap"

    def recap_open(con: Con, v: Me) -> Viewer:
        if not logic.recap.on(con, v):
            raise ApiError("not_found")
        return v

    @api.get("/api/recap")
    def semester_recap(con: Con, _: NoStore, v: Viewer = Depends(recap_open)):
        return {"mine": logic.recap.mine(con, v, cfg.enable_forum), "campus": logic.recap.campus(con, cfg.enable_forum)}

    @api.post("/api/recap/picture")
    async def recap_picture(request: Request, con: Con, v: Viewer = Depends(recap_open)):
        """The picture drawn on the phone, for Telegram's story editor or its download: a public address for ten minutes."""
        logic.need_student(v)
        if not logic.account.accepted(con, v.id, request.app.state.policy):
            raise ApiError("forbidden", "consent")
        _mini_app_only(request)
        await run_in_threadpool(logic.core.rate_attempt, con, v.id, "recap_picture", 5)
        name = await _picture(logic.recap.keep_picture, await read_upload(request, logic.recap.PICTURE_BYTES), recaps)
        return {"url": f"https://{cfg.domain}/recap/{name}.jpg"}

    @api.get("/recap/{name}.jpg")
    def shared_recap(name: str, con: Con):
        f = logic.one(con, "SELECT 1 FROM meta WHERE key = ?", logic.recap.SWITCH) and logic.recap.picture(recaps, name)
        if not f:
            return Response(status_code=404, headers={"Cache-Control": "no-store"})
        # Telegram asks for the last two to let its downloadFile save it
        return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex",
                            "Content-Disposition": 'attachment; filename="kbtu-recap.jpg"', "Access-Control-Allow-Origin": "https://web.telegram.org"})

    # ------------------------------------------------------------ share card

    def share_card(request: Request, con, v: Viewer, body: dict):
        """A card for shareMessage (Bot API 8.0), built by the server from its own templates, so nothing the client
        sends ends up in a message from our bot: an event (a photo card), my friend invite, a club's invite, a live forum post or
        one of my achievements (a line of text and our bot's button; no bare links in chats)."""
        kind = body.get("kind")
        if kind == "fp" and not cfg.enable_forum:
            raise ApiError("not_found")
        try:
            ref = int(body.get("id") or 0)
        except (TypeError, ValueError, OverflowError):
            raise ApiError("bad_input") from None
        if not 0 <= ref < 2**63:  # SQLite's integer range
            raise ApiError("bad_input")
        lang = logic.one(con, "SELECT lang FROM users WHERE id = ?", v.id)[0]
        stamp = time.time_ns() // 1_000_000
        # a student's event, post and award cards carry their share code (seats.ev_ref, never the friend link's code nor
        # an id): an open of it is their referral (account.refer), a sign-up by it a club member's "Who brought"
        by = f"_{logic.seats.ev_ref(v.id)}" if v.student else ""
        if kind == "ev":
            e = logic.event(con, v, ref)
            if e["status"] != "published":
                raise ApiError("closed")
            caption, button = texts.share_event(lang, e["title"], e["startsAt"], texts.where(e["place"], e["online"], lang),
                                                  texts.event_org(e, lang), e["price"], e["taken"])
            # the photo, else the video's poster (a photo of the same name)
            cover = logic.one(con, """SELECT COALESCE(f.path, x.path) AS path, COALESCE(f.width, x.width) AS w, COALESCE(f.height, x.height) AS h FROM events e LEFT JOIN files f ON f.id = e.cover_file_id
                LEFT JOIN videos x ON x.id = e.video_id AND x.status = 'ready' WHERE e.id = ? AND COALESCE(f.path, x.path) IS NOT NULL""", ref)
            # no photo: the event's own poster (its colour and emoji, as in the app)
            photo = f"https://{cfg.domain}/media/{cover['path']}.jpg" if cover else \
                f"https://{cfg.domain}/og/poster.jpg?c={(e['color'] or e['tint'] or '#3B6BFF').lstrip('#')}&e={e['emoji'] or 'sparkles_3d'}"
            start = f"ev_{ref}{by}"
            # declared size: without it Telegram lays out a guess and shows a grey block under the picture (poster is 512x320)
            size = {"photo_width": cover["w"], "photo_height": cover["h"]} if cover and cover["w"] and cover["h"] else {} if cover else {"photo_width": 512, "photo_height": 320}
            result = {"type": "photo", "id": f"ev-{ref}-{stamp}", "photo_url": photo, "thumbnail_url": photo, **size, "caption": caption, "parse_mode": "HTML",
                      "reply_markup": {"inline_keyboard": [[{"text": button, "url": f"https://t.me/{cfg.bot_username}?startapp={start}"}]]}}
        elif kind in ("rf", "join", "pres", "rc", "gl", "cht"):
            if kind == "gl":  # the admin's award link (logic.grant_link): up to `uses` people (null: no cap) for `days`
                code = body.get("code")
                uses, days = body.get("uses", 1), body.get("days", 7)
                token = logic.grant_link(con, v, code, uses, days)
                start = f"gl_{token}"
                fields = {"award": texts.pick(texts.BADGE_TITLES if code in logic.BADGE_OF else texts.ACH_NAMES, lang)[code],
                          "until": texts.when(logic.one(con, "SELECT expires_at FROM grant_links WHERE token = ?", token)[0], lang).split(",")[0]}
                # a badge's variant: its own card, "Get it"; for many, "pass it on"
                kind = ("gb" if uses == 1 else "gm") if code in logic.BADGE_OF else "gl"
            elif kind == "rc":  # a club's open recruitment round (casting.py): anyone may pass it on
                r = logic.one(con, "SELECT r.closes_at, o.name FROM rounds r JOIN orgs o ON o.id = r.org_id WHERE r.org_id = ? AND o.status = 'active' AND r.status = 'open' AND r.closes_at > ?",
                              ref, logic.now())
                if not r:
                    raise ApiError("closed")
                start, fields = f"rc_{ref}", {"club": r["name"], "until": texts.when(r["closes_at"], lang)}
            elif kind == "cht":
                if not cfg.enable_chess_tournaments:
                    raise ApiError("not_found")
                start, fields = f"chess_t_{chess_tournament.share_code(con, v, ref)}", {}
            elif kind == "rf":  # my one invite link (referral and friends): my link code, never my ID nor my badge's secret
                logic.need_student(v)
                start = f"r_{logic._qr_code(con, v.id, 'link_code')}"
                fields = {"name": logic.shown_name(logic.one(con, logic.PERSON + " WHERE u.id = ?", v.id))}
            elif kind == "join":  # Roster: a fresh one-time member link, or the team's 7-day link
                link = logic.team_link(con, v, ref) if body.get("many") is True else logic.invite(con, v, ref, body.get("dept"))
                start = f"join_{ref}_{link['token']}"
                fields = {"club": logic.one(con, "SELECT name FROM orgs WHERE id = ?", ref)["name"]}
                if "expiresAt" in link:
                    kind, fields["until"] = "jm", texts.when(link["expiresAt"], lang).split(",")[0]
            else:  # a new club's one-time President link, the admin; each card is a fresh link
                start = f"pres_{ref}_{logic.president_link(con, v, ref)['token']}"
                fields = {"club": logic.one(con, "SELECT name FROM orgs WHERE id = ?", ref)["name"]}
            title, text, button = texts.share_invite(kind, lang, **fields)
            result = {"type": "article", "id": f"{kind}-{ref}-{stamp}", "title": title,
                      "input_message_content": {"message_text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}},
                      "reply_markup": {"inline_keyboard": [[{"text": button, "url": f"https://t.me/{cfg.bot_username}?startapp={start}"}]]}}
        elif kind == "aw":  # an achievement of mine: the reader's button opens their own progress toward it
            code = body.get("code")
            a = next((x for x in logic.achievements(con, v.id) if x["code"] == code and x["level"] > 0), None) if v.student and code not in logic.PRIVATE and code != "activist" else None  # Chief activist counts anonymous posts: never shared
            if not a:
                raise ApiError("bad_input")
            title, text, button = texts.share_award(lang, a.get("variant") or code, a["level"], len(a["levels"]), a["levels"][a["level"] - 1]["rarity"])
            result = {"type": "article", "id": f"aw-{code}-{stamp}", "title": title,
                      "input_message_content": {"message_text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}},
                      "reply_markup": {"inline_keyboard": [[{"text": button, "url": f"https://t.me/{cfg.bot_username}?startapp=aw_{code}{by}"}]]}}
        elif kind == "recap":  # "see your own semester": no number of mine, and no picture (the bot sends templates only)
            if not logic.recap.on(con, v):
                raise ApiError("not_found")
            title, text, button = texts.pick(texts.SHARE_RECAP, lang)
            result = {"type": "article", "id": f"recap-{stamp}", "title": title,
                      "input_message_content": {"message_text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}},
                      "reply_markup": {"inline_keyboard": [[{"text": button, "url": f"https://t.me/{cfg.bot_username}?startapp=recap"}]]}}
        elif kind == "fp":  # a forum post live in the public channel: anyone may pass it on; the link carries its id and the share code
            # (on nobody's card of an anonymous post: left off its author's alone, the missing code named them)
            p = cfg.forum_channel and logic.one(con, "SELECT body, anon, user_id FROM fchan_posts WHERE id = ? AND status = 'live' AND tg_msg > 0", ref)
            if not p:  # one answer for every refusal (held, hidden, gone, unknown, not out yet, the channel off): nothing to tell apart
                raise ApiError("closed")
            title, text, button, words = texts.share_post(lang, p["body"])
            result = {"type": "article", "id": f"fp-{ref}-{stamp}", "title": title, **({"description": words} if words else {}),
                      "input_message_content": {"message_text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}},
                      "reply_markup": {"inline_keyboard": [[{"text": button, "url": f"https://t.me/{cfg.bot_username}?startapp=fp_{ref}{'' if p['anon'] else by}"}]]}}
        else:
            raise ApiError("bad_input")
        url = result["reply_markup"]["inline_keyboard"][0][0]["url"]
        words = texts.plain(result["caption"] if result["type"] == "photo" else result["input_message_content"]["message_text"])
        if body.get("handoff") is True:  # outside Telegram (a browser, the phone apps): the card waits for the bot, which hands it
            # to Telegram's chat picker (bot_dm._share_start); an account with no Telegram gets the words and the button's link
            tg = request.state.tg.get("id")
            return {"open": f"https://t.me/{cfg.bot_username}?start=sh_{logic.share_hold(con, v.id, tg, result)}"} if tg else {"link": url, "text": words}
        if body.get("link") is True:  # no card here (an old Telegram, an older web build): its words, the button's link under them
            return {"link": url, "text": words}
        logic.core.rate_attempt(con, v.id, "prepared_share", 60)
        return result

    @api.post("/api/share")
    async def share(request: Request, con: Con, v: Me, body: dict = Body(...)):
        result = await run_in_threadpool(share_card, request, con, v, body)
        if body.get("handoff") is True or body.get("link") is True:
            return result
        try:
            async with httpx.AsyncClient(timeout=10) as http:
                r = (await bot._tg(cfg, http, "savePreparedInlineMessage", {
                    "user_id": request.state.tg["id"], "result": result,
                    "allow_user_chats": True, "allow_group_chats": True, "allow_channel_chats": True})).json()
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("share card: %s", type(exc).__name__)
            raise ApiError("unavailable", "telegram") from None
        if not r.get("ok"):
            log.warning("share card: %s", r.get("description"))
            raise ApiError("unavailable", "telegram")
        return {"id": r["result"]["id"]}
