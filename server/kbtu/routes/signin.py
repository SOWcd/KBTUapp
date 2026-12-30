"""Signing in: Telegram (the bot; its sign-in page in the iPhone app), Apple, the KBTU Microsoft account, a session's devices and push
(logic/web_auth.py, logic/apple.py, msauth.py)."""
from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets

from fastapi import APIRouter, BackgroundTasks, Body, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, RedirectResponse, Response

from .. import akosend, auth, db, logic, msauth, webpush
from .. import checkin as qr
from ..app import NAME, STUDENT_ID, Con, Me, _app_or_mini, _mini_app_only, _signed_in, _upsert, _viewer_user, _visitor_ip, _web_csrf
from ..logic import ApiError, Viewer, gpaquest, web_auth
from .shared import Setup


def add(api: APIRouter, s: Setup) -> None:
    cfg, pool, policy = s.cfg, s.pool, s.policy

    def telegram_session(request: Request, con, tg: dict, t: int, way: str) -> str:
        v = _upsert(con, tg, cfg.admins)
        logic.guests.claim_username(con, v.id, tg)  # only while Telegram's proof of this username is fresh
        web_auth.bot_cancel(con, request.cookies.get(web_auth.BOT_COOKIE, ""))
        logic.log_action(con, v.id, "web_sign_in", f"user:{v.id}", f'{{"provider": "{way}"}}')
        return web_auth.issue(con, v.id, request.cookies.get(web_auth.COOKIE, ""), t)

    @api.post("/api/web/login", status_code=204)
    def web_login(request: Request, con: Con, body: dict = Body(...)):
        _web_csrf(request, cfg.domain)
        t = logic.now()
        tg = auth.check_widget(body, cfg.bot_token, t)
        if tg is None:
            raise ApiError("forbidden", "web_login")
        with db.tx(con):
            web_auth.consume(con, tg, t)
            token = telegram_session(request, con, tg, t, "telegram")
        return _signed_in(token)

    @api.post("/api/web/bot/start")
    def web_bot_start(request: Request, con: Con):
        _web_csrf(request, cfg.domain)
        nonce, cookie = web_auth.bot_start(con, request.cookies.get(web_auth.BOT_COOKIE, ""),
                                           request.headers.get("user-agent", ""), _visitor_ip(request), cfg.token_key, logic.now())
        response = JSONResponse({"nonce": nonce, "url": f"https://t.me/{cfg.bot_username}?start=login_{nonce}"},
                                headers={"Cache-Control": "no-store"})
        response.set_cookie(web_auth.BOT_COOKIE, cookie, max_age=web_auth.BOT_AGE + web_auth.BOT_RETRY, secure=True, httponly=True, samesite="lax", path="/")
        return response

    @api.post("/api/web/bot/finish", status_code=204)
    def web_bot_finish(request: Request, con: Con, body: dict = Body(...)):
        """Poll from the starting browser; the bot has already signed the session in."""
        _web_csrf(request, cfg.domain)
        t = logic.now()
        with db.tx(con):
            token = web_auth.bot_consume(con, body.get("nonce"), request.cookies.get(web_auth.BOT_COOKIE, ""),
                                         request.cookies.get(web_auth.COOKIE, ""), cfg.token_key, t)
        if not token:
            return JSONResponse({"pending": True}, headers={"Cache-Control": "no-store"})
        response = _signed_in(token)
        response.set_cookie(web_auth.BOT_COOKIE, request.cookies[web_auth.BOT_COOKIE], max_age=web_auth.BOT_RETRY,
                            secure=True, httponly=True, samesite="lax", path="/")
        return response

    @api.post("/api/web/logout", status_code=204)
    def web_logout(request: Request, con: Con):
        _web_csrf(request, cfg.domain)
        web_auth.revoke(con, request.cookies.get(web_auth.COOKIE, ""))
        return _signed_in("")

    @api.post("/api/web/logout-all", status_code=204)
    def web_logout_all(request: Request, con: Con, v: Me):
        _web_csrf(request, cfg.domain)
        with db.tx(con):
            web_auth.revoke_all(con, v.id)
            # and what a stolen session could have left behind to come back with: an Apple ID linked after the account
            # was made (an Apple-made account keeps the one it was made with), tokens
            logic.apple.drop_links(con, v.id, logic.one(con, "SELECT created_at FROM users WHERE id = ?", v.id)[0])
            logic.account.signin.end_tokens(con, v.id)
            logic.account.signin.end_joined(con, v.id)
        if getattr(request.state, "web_token", ""):
            request.state.renew_web_cookie = False
            return _signed_in("")
        return _signed_in(None)

    # ------------------------------------------------------------ the iPhone app (logic/apple.py, ios/)

    def apple_subject(body: dict) -> str:
        if not cfg.ios_bundle:
            raise ApiError("not_found")
        sub = logic.apple.subject(body.get("token"), body.get("nonce"), cfg.ios_bundle, logic.now())
        if sub is None:
            raise ApiError("forbidden", "web_login")
        return sub

    def web_only(request: Request) -> str:
        """The session these routes act on; a Mini App is Telegram already and has no session of ours"""
        if not (token := getattr(request.state, "web_token", "")):
            raise ApiError("forbidden", "telegram")
        return token

    def not_just_let_in(con, token: str, t: int) -> None:
        """A session the bot opened minutes ago may be a login link someone forwarded: it ties no Apple ID and no KBTU
        account to the Telegram that tapped "Yes" yet"""
        bot = logic.one(con, "SELECT s.created_at FROM web_bot_logins b JOIN web_sessions s ON s.digest = b.session WHERE s.digest = ?", web_auth._digest(token))
        if bot and bot[0] > t - web_auth.BOT_LINK_DELAY:
            raise ApiError("forbidden", "web_login")

    def confirming(request: Request, con) -> str:
        """Who confirms KBTU: "" the Mini App, else the iPhone app's session, live and not just let in: the mark its links
        and claims carry, so no other session of the account takes them (msauth.APP)"""
        if not _app_or_mini(request):
            return ""
        token = web_only(request)
        web_auth.lookup(con, token, cfg.admins)
        not_just_let_in(con, token, logic.now())
        return web_auth._digest(token).hex()[:16]

    @api.post("/api/web/apple", status_code=204)
    def web_apple(request: Request, con: Con, body: dict = Body(...)):
        """Sign in with Apple: the account its Apple ID reaches, made now when it has none (its consent at the button)"""
        _web_csrf(request, cfg.domain)
        sub, t = apple_subject(body), logic.now()
        with db.tx(con):
            uid = logic.apple.sign_in(con, body, sub, str(body.get("lang") or ""), t)
            _viewer_user(con, logic.one(con, "SELECT * FROM users WHERE id = ?", uid))  # banned: refused, with why
            web_auth.forget(con, t)
            logic.log_action(con, uid, "web_sign_in", f"user:{uid}", '{"provider": "apple"}')
            token = web_auth.issue(con, uid, request.cookies.get(web_auth.COOKIE, ""), t)
        return _signed_in(token)

    @api.post("/api/me/logins/apple", status_code=204)
    def link_apple(request: Request, con: Con, v: Me, body: dict = Body(...)):
        sub = apple_subject(body)
        with db.tx(con):
            t = logic.now()
            if token := getattr(request.state, "web_token", ""):
                # Recheck under the write lock: a concurrent sign-out must win before an identity is linked.
                web_auth.lookup(con, token, cfg.admins)
                not_just_let_in(con, token, t)
            if logic.apple.link_apple(con, v.id, body, sub, t) and token:
                logic.notify(con, v.id, "apple_linked", f"al:{t}")  # linked from a browser: the account's Telegram hears of it

    @api.delete("/api/me/logins/apple", status_code=204)
    def unlink_apple(request: Request, con: Con, v: Me):
        token = getattr(request.state, "web_token", "")
        with db.tx(con):
            logic.apple.unlink_apple(con, v.id, web_auth._digest(token) if token else None)

    @api.get("/api/me/logins/telegram")
    def telegram_start(request: Request, v: Me, state: str = "", ios: int = 0):
        web_only(request)
        return {"url": logic.apple.telegram_start(cfg.bot_token, cfg.domain, state, bool(ios))}

    @api.get("/api/web/telegram")
    def telegram_sign_in_start(state: str = ""):
        """The iPhone app's entrance: Telegram's sign-in page in the system's sign-in sheet (a popup in the web view loses
        window.opener on iOS 17.5+), back through /tg-back; the proof then signs in at /api/web/login"""
        return {"url": logic.apple.telegram_start(cfg.bot_token, cfg.domain, state, True)}

    @api.get("/tg-back")
    def telegram_back():
        """Telegram's return into the iPhone app's sign-in sheet (logic/apple.py APP_SCHEME); the proof stays in the
        fragment, so no Referer or log carries it"""
        return Response(logic.apple.TG_BACK_HTML, media_type="text/html; charset=utf-8", headers={
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "Content-Security-Policy": logic.apple.TG_BACK_CSP})

    @api.post("/api/me/logins/telegram", status_code=204)
    def link_telegram(request: Request, con: Con, v: Me, body: dict = Body(...)):
        """Telegram's proof (its sign-in page's #tgAuthResult) put on my Apple-made account: the bot can write to me then"""
        old, t = web_only(request), logic.now()
        tg = auth.check_widget(body, cfg.bot_token, t)
        if tg is None:
            raise ApiError("forbidden", "web_login")
        with db.tx(con):
            web_auth.lookup(con, old, cfg.admins)  # under the write lock: a sign-out, or this guest joined to another account, wins
            web_auth.consume(con, tg, t)
            push = logic.rows(con, "SELECT token, provider, consent FROM push_devices WHERE session = ?", web_auth._digest(old))
            logic.apple.link_telegram(con, v.id, tg, t)  # every session of mine ends here (the tg_id trigger)
            logic.account.ms_move_cancel(con, v.id)  # an offer made before it
            token = web_auth.issue(con, v.id, old, t)
            logic.apple.keep_devices(con, v.id, push, web_auth._digest(token), t)
        request.state.renew_web_cookie = False
        return _signed_in(token)

    @api.post("/api/me/devices", status_code=204)
    def add_device(request: Request, con: Con, v: Me, body: dict = Body(...)):
        """This iPhone's push token for my session here (it ends with the session)"""
        if not cfg.ios_bundle:
            raise ApiError("not_found")
        token = web_only(request)
        with db.tx(con):
            logic.apple.add_device(con, v.id, web_auth._digest(token), body, logic.now())

    @api.get("/api/me/webpush")
    def webpush_state(request: Request, con: Con, v: Me):
        """The Android app's push (webpush.py): the key to subscribe with, and whether this session has a subscription"""
        key = webpush.public_key(cfg.vapid_key)
        if not key:
            return {"key": "", "on": False}
        on = logic.one(con, "SELECT 1 FROM push_devices WHERE session = ? AND provider = 'webpush' AND dead_at IS NULL",
                       web_auth._digest(web_only(request)))
        return {"key": key, "on": bool(on)}

    @api.post("/api/me/webpush", status_code=204)
    def add_webpush(request: Request, con: Con, v: Me, body: dict = Body(...)):
        """This browser's push subscription for my session here (it ends with the session), its consent with it"""
        if not webpush.on(cfg):
            raise ApiError("not_found")
        if body.get("consent") != webpush.CONSENT:
            raise ApiError("forbidden", "push_consent")  # not "consent": the web's main policy gate answers that one
        token, sub = web_only(request), webpush.sub_token(body)
        with db.tx(con):
            logic.apple.save_device(con, v.id, web_auth._digest(token), sub, "webpush", webpush.CONSENT, logic.now())

    @api.delete("/api/me/devices", status_code=204)
    def drop_device(request: Request, con: Con, v: Me):
        """Notifications off (iOS Settings, the Android app's switch): this session's push token or subscription goes
        (with its provider off too: a way out)"""
        token = web_only(request)
        with db.tx(con):
            logic.apple.drop_device(con, v.id, web_auth._digest(token))

    @api.post("/api/kbtu/manual")
    def kbtu_manual(request: Request, con: Con, v: Me, body: dict = Body(...)):
        """After Microsoft, someone new types the student ID and year (Microsoft knows neither: KBTU leaves employeeId
        empty), so the ID is the student's word, tied to a real @kbtu.kz account. Microsoft only
        no pending Microsoft sign-in, no account. An ID held by a typed-in row with no Microsoft goes
        to the Microsoft one; held by a Microsoft-confirmed one, it's refused and sorted without admins (id_clash)."""
        _app_or_mini(request)
        consent = str(body.get("consentVersion") or "")
        sid = str(body.get("studentId") or "").strip().upper()
        course = logic.course_of(sid)  # the ID says the year (else a typed "1" takes free first-year seats); None: a year ahead
        ms = logic.ms_pending(con, v.id)
        # the account's names when Microsoft has them (ms_link writes them anyway); typed only where it has none
        names = [(" ".join(str((ms or {}).get(m) or "").split())[:40], " ".join(str(body.get(k) or "").split()))
                 for m, k in (("first", "firstName"), ("last", "lastName"))]
        first, last = (mine or typed for mine, typed in names)
        if consent != policy:
            raise ApiError("bad_input", "consent")  # an app opened before the policy changed: it says to reopen
        if ms and logic.account.staff_ok(con, v.id, ms):  # the creator's staff (kbtu.admin staff-ok): no student ID, the policy accepted
            if not all(mine or NAME.fullmatch(typed) for mine, typed in names):
                raise ApiError("bad_input")
            with db.tx(con):
                confirming(request, con)
                if logic.one(con, "SELECT 1 FROM students WHERE user_id = ?", v.id):
                    raise ApiError("conflict", "verified")
                ms = logic.ms_pending(con, v.id)
                if not ms or not logic.account.staff_ok(con, v.id, ms):
                    raise ApiError("forbidden", "ms_first")
                if logic.one(con, "SELECT 1 FROM students WHERE ms_oid = ?", ms["oid"]):
                    raise ApiError("conflict", "linked")
                logic.account.staff_row(con, v.id, first, last, consent=consent)
                logic.ms_link(con, v.id, ms)
                logic.log_action(con, v.id, "staff_sign_in", f"user:{v.id}")
            return logic.me(con, Viewer(v.id, v.role, True))
        if not (all(mine or NAME.fullmatch(typed) for mine, typed in names) and STUDENT_ID.fullmatch(sid)
                and isinstance(course, int) and not isinstance(course, bool) and 1 <= course <= 6):
            raise ApiError("bad_input")
        if not ms:
            raise ApiError("forbidden", "ms_first")
        now = logic.now()
        with db.tx(con):
            phone = confirming(request, con)
            if logic.one(con, "SELECT 1 FROM students WHERE user_id = ?", v.id):
                raise ApiError("conflict", "verified")  # a row already: Microsoft confirms it, nothing to type
            ms = logic.ms_pending(con, v.id)
            if not ms:
                raise ApiError("forbidden", "ms_first")
            if logic.one(con, "SELECT 1 FROM students WHERE ms_oid = ?", ms["oid"]):
                raise ApiError("conflict", "linked")  # that Microsoft account got linked to another Telegram meanwhile
            taken = logic.one(con, "SELECT user_id, manual, ms_oid FROM students WHERE student_id = ?", sid)
            # the iPhone app: this ID's account was made in Telegram before Microsoft (typed in, or the old portal's). Most likely
            # mine: confirmed there, it opens here (ms_join); never doubled, nor its timetable dropped. The form gives way to the button
            there = bool(phone and taken and taken["ms_oid"] is None)
            held = there or taken and not (taken["manual"] and taken["ms_oid"] is None)
            if there:
                con.execute("DELETE FROM meta WHERE key = ?", (f"ms:{v.id}",))
            elif held:
                logic.id_clash(con, sid, v.id, taken["user_id"])  # the holder asked to check theirs; I hear once it's freed
            if taken and not held:
                gpaquest.forget(con, taken["user_id"])
                for t in ("students", "schedule_classes"):  # typed in, never confirmed: gives way (as admin.py unlink)
                    con.execute(f"DELETE FROM {t} WHERE user_id = ?", (taken["user_id"],))
            if not held:
                con.execute("""INSERT INTO students (user_id, student_id, first_name, last_name, course, consent_version, consent_at, verified_at,
                        synced_at, manual) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)""", (v.id, sid, first, last, course, consent, now, now, now))
                logic.ms_link(con, v.id, ms)
                qr.became_student(con, v.id)  # a QR scan waiting for the sign-up counts now
                logic.stats.bump(con, "verify.complete")
        if there:
            raise ApiError("conflict", "sid_telegram")
        if held:  # after the commit: the admins' message stays
            raise ApiError("conflict", "sid_taken")  # someone with a real account holds it: the admin sorts it out
        return logic.me(con, Viewer(v.id, v.role, True))

    # ------------------------------------------------------------ a client deployment's member list (logic/memberlist.py)

    members = logic.memberlist
    members_key = hmac.new(cfg.token_key, b"kbtu-member-code", hashlib.sha256).digest()

    def members_only(request: Request) -> None:
        if not members.on(cfg):
            raise ApiError("not_found")  # the KBTU deployment (its own sign-in on), or no mail to send a code with
        _mini_app_only(request)  # as the KBTU sign-in: the confirmed row belongs to a Telegram account

    def send_code(msg) -> None:
        try:
            akosend._smtp(cfg, msg)
        except Exception as exc:  # the person asks again in a minute; the address and the code stay out of the log
            logging.getLogger("kbtu.app").warning("member code: mail failed (%s)", type(exc).__name__)

    @api.post("/api/members/code", status_code=204)
    def member_code(request: Request, con: Con, v: Me, later: BackgroundTasks, body: dict = Body(...)):
        """A one-time code to this e-mail if the organiser's list has it. The answer is the same when it doesn't, and the
        mail leaves after the answer, so neither the words nor the wait tell who is listed"""
        members_only(request)
        got = members.ask(con, v, body.get("email"), members_key)
        if got:
            lang = logic.one(con, "SELECT lang FROM users WHERE id = ?", v.id)[0] or ""
            later.add_task(send_code, members.mail(cfg, lang, *got))

    @api.post("/api/members/confirm", status_code=204)
    def member_confirm(request: Request, con: Con, v: Me, body: dict = Body(...)):
        """The code back: confirmed as that listed member, the policy accepted at this button"""
        members_only(request)
        if str(body.get("consentVersion") or "") != policy:
            raise ApiError("bad_input", "consent")  # an app opened before the policy changed: it says to reopen
        members.confirm(con, v, body.get("code"), policy, members_key)

    @api.get("/api/admin/members")
    def member_counts(con: Con, v: Me):
        if not members.on(cfg):
            raise ApiError("not_found")
        return members.counts(con, v)

    @api.post("/api/admin/members")
    def member_load(con: Con, v: Me, body: dict = Body(...)):
        """Admin's member list upload: rows of [name, ID, e-mail], read from the organiser's file in the browser"""
        if not members.on(cfg):
            raise ApiError("not_found")
        return members.load(con, v, body.get("rows"))

    @api.delete("/api/admin/members")
    def member_clear(con: Con, v: Me):
        """Admin's "Clear the waiting list": the rows nobody confirmed; confirmed members stay"""
        if not members.on(cfg):
            raise ApiError("not_found")
        return members.clear(con, v)

    @api.post("/api/ms/start")
    def ms_start(request: Request, con: Con, v: Me):
        """The Microsoft sign-in link for me (msauth.py); the Mini App opens it outside Telegram, the iPhone app in the
        system's sign-in sheet (WebController.swift "mslink")"""
        url = msauth.start(cfg.token_key, v.id, request.state.tg["id"], cfg.domain, confirming(request, con))
        logic.stats.mark(con, logic.stats.road, "ms.start", v.id)
        return {"url": url}

    @api.get("/ms/go")
    def ms_go(request: Request, con: Con, state: str = ""):
        """The app's sign-in link opens here: a random PKCE verifier into this browser's cookie, then on to Microsoft"""
        if not msauth.state_user(con, cfg.token_key, state):
            return RedirectResponse("/ms.html", status_code=302)  # not ours or stale: ms.html says it didn't work
        # the iPhone app's link opened elsewhere was forwarded; there another app could take its way back (kbtuapp://)
        if msauth.from_app(state) and re.search("Android|Windows|Linux|CrOS", request.headers.get("user-agent", "")):
            return RedirectResponse("/ms.html", status_code=302)
        verifier = secrets.token_urlsafe(48)
        r = RedirectResponse(msauth.link(state, verifier, cfg.domain), status_code=302, headers={"Cache-Control": "no-store"})
        r.set_cookie(msauth.COOKIE, verifier, max_age=msauth.TTL, secure=True, httponly=True, samesite="lax", path="/")
        return r

    @api.get("/api/ms/verifier")
    def ms_verifier(request: Request, state: str, con: Con):
        """The PKCE verifier (this browser's, from /ms/go) and whose Telegram the link is for: ms.html asks "link to
        <name>?" first, so a sign-in link forwarded to someone else can't tie their KBTU account to the sender's Telegram unseen"""
        verifier = request.cookies.get(msauth.COOKIE, "")
        signed = msauth.state_user(con, cfg.token_key, state) if verifier else None
        if not signed:
            raise ApiError("not_found")  # a stale link, or a code brought to another browser: ms.html says "expired"
        u, _ = signed
        name = f"{u['tg_first_name']} {u['tg_last_name']}".strip()
        if u["tg_username"]:
            name = f"{name} (@{u['tg_username']})".strip()
        return {"verifier": verifier, "name": name}

    @api.post("/api/ms/finish")
    async def ms_finish(body: dict = Body(...)):
        """/ms.html's last step: the state says who asked, the token who signed in. A student already in the app is
        confirmed; someone new is remembered until they type their student ID and year (kbtu_manual)."""
        state = str(body.get("state") or "")
        token = str(body.get("token") or "")
        signed = await run_in_threadpool(_ms_request, state)
        if not signed:
            raise ApiError("forbidden", "ms")
        _, started = signed
        who = await msauth.identity(token)
        if not who or who.get("refused") == "app":
            raise ApiError("forbidden", "ms")
        if who.get("refused"):
            raise ApiError("forbidden", "not_kbtu")  # a guest in KBTU's directory, or no @kbtu.kz login
        # Graph has verified these claims. A new state alone cannot make an old bearer token a fresh sign-in.
        claims = msauth.claims(token)
        iat, exp = claims.get("iat"), claims.get("exp")
        if type(iat) is not int or type(exp) is not int or not started - msauth.SKEW - 60 <= iat <= logic.now() + 60:
            raise ApiError("forbidden", "ms")
        # The signed header/payload identify the proof even if its signature has another Base64 spelling.
        digest = hashlib.sha256(token.rsplit(".", 1)[0].encode()).hexdigest()
        return await run_in_threadpool(_ms_finish, who, state, digest, min(exp, iat + msauth.TTL))

    def _ms_request(state: str):
        with pool.conn() as con:
            signed = msauth.state_user(con, cfg.token_key, state)
            if signed and not logic.one(con, "SELECT 1 FROM meta WHERE key = ?", f"ms_used:{state[-16:]}"):
                logic.core.rate_attempt(con, signed[0]["id"], "ms_finish", 12)
                return signed

    def _ms_finish(who: dict, state: str, digest: str, until: int) -> dict:
        with pool.conn() as con, db.tx(con):
            signed = msauth.state_user(con, cfg.token_key, state)
            if not signed or until <= logic.now():
                raise ApiError("forbidden", "ms")  # includes time spent waiting for Graph and the write lock
            for proof in (state[-16:], digest):
                if not con.execute("INSERT OR IGNORE INTO meta (key, value) VALUES (?, ?)", (f"ms_used:{proof}", str(logic.now()))).rowcount:
                    raise ApiError("forbidden", "ms")  # each link and each token once, even with another fresh state
            # not applied here: the Mini App of the Telegram that started it takes it (/api/ms/claim)
            app = msauth.from_app(state)
            claim = logic.ms_hold(con, signed[0]["id"], who, app)
            logic.stats.road(con, "ms.finish", signed[0]["id"])
            return {"claim": claim, **({"app": True} if app else {})}

    @api.post("/api/ms/release", status_code=204)
    def ms_release(con: Con, body: dict = Body(...)):
        """/ms.html's "Doesn't open?" then "Link": the browser holds the one-time secret, so only who signed in can say it"""
        logic.ms_release(con, str(body.get("claim") or ""))

    @api.post("/api/ms/claim")
    def ms_claim(request: Request, con: Con, v: Me, body: dict = Body(...)):
        """The app's ms_<secret> start link from /ms.html: the sign-in lands only on the Telegram that asked for it. With
        no secret (the app, back in sight): mine that the browser released. The iPhone app: what its own sheet brought"""
        logic.ms_claim(con, v, str(body.get("claim") or ""), lambda: confirming(request, con))
        logic.stats.mark(con, logic.stats.road, "ms.claim", v.id)
        return {"ok": True}

    @api.post("/api/ms/move", status_code=204)
    def ms_move(request: Request, con: Con, v: Me, body: dict = Body(default={})):
        """The rebind screen's red button: after a Microsoft sign-in on this Telegram whose KBTU account sits on another
        one, with that offer's one-time token (logic/account/signin.py ms_move)"""
        _mini_app_only(request)
        logic.account.ms_move(con, v, body.get("token"), cfg.admins)

    @api.post("/api/ms/join", status_code=204)
    def ms_join(request: Request, con: Con, v: Me, body: dict = Body(default={})):
        """The iPhone app's "Join": my Apple sign-in goes onto the account this KBTU person already has, and this phone is
        signed in to it (logic/account/signin.py ms_join)"""
        if not _app_or_mini(request):
            raise ApiError("forbidden", "ms")
        old, t = web_only(request), logic.now()
        with db.tx(con):
            session = confirming(request, con)  # under the write lock: a concurrent sign-out wins
            push = logic.rows(con, "SELECT token, provider, consent FROM push_devices WHERE session = ?", web_auth._digest(old))
            uid = logic.account.signin.ms_join(con, v, body.get("token"), t, session, cfg.admins)
            token = web_auth.issue(con, uid, "", t)
            logic.apple.keep_devices(con, uid, push, web_auth._digest(token), t)
        request.state.renew_web_cookie = False
        return _signed_in(token)

    @api.delete("/api/ms/move", status_code=204)
    def ms_move_cancel(request: Request, con: Con, v: Me):
        """The rebind screen's "Not now": the offer goes; another Microsoft sign-in brings it back"""
        _app_or_mini(request)
        logic.account.ms_move_cancel(con, v.id)
