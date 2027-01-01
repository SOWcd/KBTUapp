"""The pages around the app: health, store links, the demo sign-in, legal pages, public forms, media files and the
built frontend with its SPA fallback (last: it matches every path)."""
from __future__ import annotations

import hmac
import json
import mimetypes
import re
from html import escape
from pathlib import Path

from fastapi import APIRouter, Body, Depends, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from .. import db, logic, media, msauth, releases, texts
from ..app import ANDROID_PACKAGE, Con, _signed_in, _visitor_ip, _web_cookie, _web_csrf, json_body
from ..config import BRAND_NAME
from ..logic import ApiError, held, web_auth
from .shared import Setup

BRAND_HTML = escape(BRAND_NAME)  # the pages' titles

# headers Cloudflare keeps copies apart by, which no page of ours sends for a picture: such a copy a purge would miss
KEYED = ("origin", "x-http-method-override", "x-http-method", "x-method-override", "x-host", "x-original-url", "x-rewrite-url", "forwarded")


def add(api: APIRouter, s: Setup) -> None:
    cfg, pool, dist, photos = s.cfg, s.pool, s.dist, s.photos

    # ------------------------------------------------------------ the frontend

    @api.get("/healthz")
    async def health():  # on the loop: a busy thread pool must not read as a dead server
        if s.app.state.stopping:  # a deploy stops this container (app.py leave): no new requests here
            return Response("stopping", status_code=503, media_type="text/plain")
        return Response("ok", media_type="text/plain")

    @api.get("/.well-known/assetlinks.json")
    def assetlinks():
        """The Android app (android/) opens this site full screen only while its signing certificates are listed here
        (Digital Asset Links): ANDROID_CERT_SHA256, the upload key's and Play's app signing key's"""
        if not cfg.android_certs:
            raise ApiError("not_found")
        return JSONResponse([{"relation": ["delegate_permission/common.handle_all_urls"],
                              "target": {"namespace": "android_app", "package_name": ANDROID_PACKAGE,
                                         "sha256_cert_fingerprints": list(cfg.android_certs)}}],
                            headers={"Cache-Control": "public, max-age=300"})

    def demo_token(request: Request, con, k: object) -> str | None:
        """The stores' reviewers sign in without Telegram (android/README.md): PLAY_DEMO's code opens the made-up demo
        account (web_auth.demo_user). A new session's token, or None where a real person is signed in already (a
        leaked code mustn't sign them out: a new profile for the reviewer); a wrong or missing code is a plain 404"""
        if not cfg.play_demo or not isinstance(k, str) or not hmac.compare_digest(k.encode(), cfg.play_demo.encode()):
            raise ApiError("not_found")
        old = request.cookies.get(web_auth.COOKIE, "")
        try:
            if web_auth.lookup(con, old, cfg.admins)["tg_id"] != web_auth.DEMO_TG_ID:
                return None
        except ApiError as e:
            if e.code != "unauthorized":
                raise
        t = logic.now()
        with db.tx(con):
            return web_auth.issue(con, web_auth.demo_user(con, t), old, t)

    @api.get("/play-demo")
    def play_demo(request: Request, con: Con, k: str = ""):
        """The reviewer's link (admin play-demo): the code in the address"""
        token = demo_token(request, con, k)
        response = RedirectResponse("/", status_code=303, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
        if token:
            _web_cookie(response, token)
        return response

    @api.post("/api/web/demo", status_code=204)
    def web_demo(request: Request, con: Con, body: dict = Body(...)):
        """The sign-in page's visible "Sign in with a code" (App Review 2.5.19: no hidden doors): the same code typed"""
        _web_csrf(request, cfg.domain)
        return _signed_in(demo_token(request, con, body.get("code")) or None)

    @api.get("/exit")
    def exit_link():
        """kbtu.sow.kz/exit: the short "help me get out" link for posters and chats."""
        return RedirectResponse(f"https://t.me/{cfg.bot_username}?startapp=exit")

    @api.get("/ms.html")
    def ms_page():
        """Where Microsoft sends a student back (msauth.py): the code is traded in this browser (a single-page app's must
        be), the token goes to /api/ms/finish, then back to Telegram"""
        return Response(MS_HTML.replace("__T__", json.dumps(texts.MS_PAGE, ensure_ascii=False)).replace("__CLIENT__", msauth.CLIENT)
                        .replace("__TENANT__", msauth.KBTU).replace("__BOT__", cfg.bot_username).replace("__BRAND__", BRAND_HTML).replace("__SCHEME__", logic.apple.APP_SCHEME), media_type="text/html",
                        headers={"cache-control": "no-store", "referrer-policy": "no-referrer"})

    legal = Path(__file__).parent.with_name("i18n") / "legal"
    LEGAL_NAMES = {"privacy": {"ru": "\u041f\u043e\u043b\u0438\u0442\u0438\u043a\u0430", "kk": "\u0421\u0430\u044f\u0441\u0430\u0442", "en": "Privacy"},
                   "terms": {"ru": "\u0421\u043e\u0433\u043b\u0430\u0448\u0435\u043d\u0438\u0435", "kk": "\u041a\u0435\u043b\u0456\u0441\u0456\u043c", "en": "Terms"},
                   "delete": {"ru": "\u0423\u0434\u0430\u043b\u0435\u043d\u0438\u0435 \u0430\u043a\u043a\u0430\u0443\u043d\u0442\u0430",
                              "kk": "\u0410\u043a\u043a\u0430\u0443\u043d\u0442\u0442\u044b \u0436\u043e\u044e", "en": "Delete account"}}

    @api.get("/privacy")
    def privacy_page(lang: str = "ru"):
        return legal_page("privacy", lang)

    @api.get("/terms")
    def terms_page(lang: str = "ru"):
        return legal_page("terms", lang)

    @api.get("/delete")
    def delete_page(lang: str = "ru"):
        """How to delete an account, public: Google Play's and the App Store's account-deletion link (android/README.md)"""
        return legal_page("delete", lang)

    def legal_page(doc: str, lang: str) -> Response:
        """kbtu.sow.kz/privacy, /terms and /delete: plain pages anyone can open, in ru, kk or en; the app links
        them from the sign-in consent and Settings → Privacy."""
        lang = lang if lang in ("ru", "kk", "en") else "ru"
        body = (legal / f"{doc}.{lang}.html").read_text(encoding="utf-8").replace('href="privacy"', f'href="privacy?lang={lang}"')
        langs = " ".join(f'<a href="?lang={x}"{" class=on" if x == lang else ""}>{x.upper()}</a>' for x in ("ru", "kk", "en"))
        other = "terms" if doc == "privacy" else "privacy"  # /delete links the policy too
        html = f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{BRAND_HTML}: {LEGAL_NAMES[doc][lang]}</title><style>
:root {{ color-scheme: light dark; --bg: #fff; --text: #14161f; --dim: #5b6170; --accent: #3B6BFF; --line: #e4e7ee; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg: #0b0d14; --text: #eef0f6; --dim: #9aa1b2; --accent: #7d9bff; --line: #23273a; }} }}
body {{ margin: 0; background: var(--bg); color: var(--text); font: 16px/1.55 -apple-system, system-ui, "Segoe UI", Roboto, sans-serif; }}
main {{ max-width: 720px; margin: 0 auto; padding: 20px 16px 48px; }}
nav {{ display: flex; gap: 12px; align-items: center; justify-content: space-between; padding-bottom: 12px; border-bottom: 1px solid var(--line); }}
nav span {{ display: flex; gap: 8px; }} nav a {{ color: var(--dim); text-decoration: none; font-weight: 600; font-size: 14px; }} nav a.on {{ color: var(--text); }}
h1 {{ font-size: 28px; line-height: 1.2; margin: 24px 0 4px; }} h2 {{ font-size: 19px; margin: 28px 0 8px; }}
.ver {{ color: var(--dim); font-size: 14px; margin-top: 0; }} a {{ color: var(--accent); }} li {{ margin: 6px 0; }} ul {{ padding-left: 22px; }}
</style></head><body><main><nav><a href="{other}?lang={lang}">{LEGAL_NAMES[other][lang]}</a><span>{langs}</span></nav>{body}</main></body></html>"""
        return Response(html, media_type="text/html", headers={"Cache-Control": "no-cache"})

    # public forms (logic/forms.py): no account, nothing about the sender kept
    @api.get("/f/{slug}")
    def form_page(con: Con, slug: str):
        status, body = logic.forms.page(con, slug, f"https://t.me/{cfg.bot_username}?startapp=rs_{slug}")  # a research form: that survey in the app
        return Response(body, status_code=status, media_type="text/html", headers={
            "Cache-Control": "no-cache", "Referrer-Policy": "no-referrer", "Content-Security-Policy": logic.forms.CSP})

    @api.post("/api/f/{slug}")  # no account in front: the body is capped before it is parsed
    def form_submit(con: Con, slug: str, request: Request, body: object = Depends(json_body(logic.forms.MOST))):
        logic.forms.submit(con, slug, body, logic.ako.who_of(_visitor_ip(request), cfg.token_key))
        return {"ok": True}

    if cfg.old_dir:
        api.mount("/old", StaticFiles(directory=cfg.old_dir, html=True), name="old")

    def page() -> Response:
        return Response((dist / "index.html").read_text(encoding="utf-8"), media_type="text/html", headers={"Cache-Control": "no-cache"})

    # GPA Quest's first browser door: to be deleted when the game has moved over to /oauth/authorize
    @api.api_route("/gpaquest", methods=["GET", "HEAD"])
    @api.api_route("/gpaquest/", methods=["GET", "HEAD"], include_in_schema=False)
    def gpaquest_page():
        return door_page()

    @api.api_route("/oauth/authorize", methods=["GET", "HEAD"])
    @api.api_route("/oauth/authorize/", methods=["GET", "HEAD"], include_in_schema=False)  # the page itself accepts both
    def authorize_page(request: Request):
        """Sign in with KBTU App (logic/oidc.py): an error the verified site may hear goes back at once (303); an unknown
        app or address still gets the page, which shows its own error and never redirects."""
        try:
            logic.oidc.parse(request.url.query)
        except logic.oidc.Refused as e:
            return RedirectResponse(e.url, status_code=303, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
        except logic.oidc.Broken:
            pass
        return door_page()

    def door_page() -> Response:
        html = (dist / "index.html").read_text(encoding="utf-8")
        # This top-level browser route uses the web entrance, with no third-party script in the approval document.
        html = re.sub(r'<(?:link|script) [^>]*https://telegram\.org[^>]*>(?:</script>)?', "", html)
        html = html.replace("<head>", '<head><base href="/">', 1)  # the built assets are relative, also on /gpaquest/
        return Response(html, media_type="text/html", headers={
            "Content-Security-Policy": "frame-ancestors 'none'", "X-Frame-Options": "DENY",
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
        })

    def file(path: str, request: Request, root: Path = dist) -> Response | None:
        f = (root / path).resolve()
        if not path or path == "index.html" or not f.is_file() or root not in f.parents:
            return None
        # Vite puts a content hash into every name under assets/, so those never change; nor do the map's tiles, whose
        # folder names their cut (map/u2/: a new cut gets a new folder). The rest of public/ (emoji, icons, the howto
        # video) changes rarely: a day, then revalidated in the background; a page (.html), the manifest (the home-screen
        # name iOS reads when adding; a stale one kept "KBTU" after the rename) and the service worker (a deploy reaches
        # the next launch, web/src/sw.ts) are always asked again
        cache = ("public, max-age=31536000, immutable" if path.startswith(("assets/", "map/")) else
                 "no-cache" if f.suffix == ".html" or path in ("manifest.json", "sw.js") else "public, max-age=300, stale-while-revalidate=86400")  # art is sometimes replaced in place: 5 min fresh, revalidated after
        if f.suffix in (".mp4", ".webm", ".mov", ".m4a", ".mp3"):
            cache += ", no-transform"  # the CDN gzipped a video and dropped Range: iOS shows it black (owner, Nov 23)
        headers, send = {"Cache-Control": cache}, f
        if path.startswith("assets/"):
            # the build's ready .br / .gz (vite.config.ts precompress()): no gzip of the same bundle on the loop for
            # every new client; a response that already has Content-Encoding passes GZipMiddleware untouched
            headers["Vary"] = "Accept-Encoding"
            took = {e.strip().split(";")[0] for e in request.headers.get("accept-encoding", "").lower().split(",")}
            for enc, ext in (("br", ".br"), ("gzip", ".gz")):
                if enc in took and (z := f.with_name(f.name + ext)).is_file():
                    headers["Content-Encoding"], send = enc, z
                    break
        r = FileResponse(send, stat_result=send.stat(), headers=headers, media_type=mimetypes.guess_type(f.name)[0])
        if StaticFiles.is_not_modified(None, r.headers, request.headers):  # (it uses no self) If-None-Match / -Modified-Since
            return Response(status_code=304, headers={k: r.headers[k] for k in ("etag", "last-modified", "cache-control", "vary") if k in r.headers})
        return r

    @api.get("/og/poster.jpg")
    def og_poster(c: str = "3B6BFF", e: str = "sparkles_3d"):
        """A coverless event's share picture (media.poster_jpg); public, as Telegram fetches it without a session."""
        emoji = dist / "emoji" / f"{e}.webp"
        if not re.fullmatch(r"[0-9a-fA-F]{6}", c) or not re.fullmatch(r"[a-z0-9_]{1,40}", e) or not emoji.is_file():
            raise ApiError("not_found")
        return Response(media.poster_jpg(f"#{c}", emoji), media_type="image/jpeg", headers={"Cache-Control": "public, max-age=31536000, immutable"})

    @api.get("/media/{path:path}")
    def media_file(path: str, request: Request, k: str = "", download: bool = False):
        f = (photos / path).resolve()
        if not f.is_file() or photos not in f.parents or (photos / "forum-comments") in f.parents:
            raise ApiError("not_found")
        # one spelling per file: the CDN keeps "//", "%61" or "?x" apart, and a removed picture is purged by its plain address
        if str(f.relative_to(photos)) != path or request.scope["raw_path"].split(b"?")[0] != f"/media/{path}".encode():
            raise ApiError("not_found")
        rel = held.bare(path)
        with pool.conn() as con:
            if download and (f.suffix != ".jpg" or not logic.one(con, "SELECT 1 FROM files WHERE path = ? AND kind = 'event_photo'", rel)):
                raise ApiError("not_found")
            out = held.held(con, rel)
        if out and not held.lent(rel, k):  # never cached: an Undo brings it back
            return Response(status_code=404, headers={"Cache-Control": "no-store"})
        if download:
            # The same file and access check as viewing it; Telegram Web also needs the attachment and CORS headers.
            return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "private, no-store",
                                "Content-Disposition": 'attachment; filename="kbtu-photo.jpg"',
                                "Access-Control-Allow-Origin": "https://web.telegram.org"})
        play = ", no-transform" if f.suffix == ".mp4" else ""  # as in file() above: an iPhone plays a video only with Range answered
        if out or request.url.query or any(h in request.headers for h in KEYED):
            return FileResponse(f, headers={"Cache-Control": "private, no-store" + play})
        # an event's document's pages go soon after it is replaced or removed; the rest never changes under its name
        return FileResponse(f, headers={"Cache-Control": "public, max-age=3600" if path.startswith("doc/") else
                                        "public, max-age=31536000, immutable" + play})

    # HEAD too: uptime monitors (UptimeRobot) check with HEAD, and a GET-only route answers them 405
    @api.api_route("/{path:path}", methods=["GET", "HEAD"])
    def frontend(path: str, request: Request):
        if path.startswith("api/"):
            raise ApiError("not_found")
        start = request.query_params.get("tgWebAppStartParam")
        if start == "old" and cfg.old_dir:  # t.me/KBTUappBot?startapp=old
            return RedirectResponse(f"/{start}/?" + request.url.query, status_code=302)
        if path == "demo" or path.startswith("demo/"):  # Send bookmarks to the browser demo to the app in Telegram.
            return RedirectResponse(f"https://t.me/{cfg.bot_username}?startapp", status_code=302)
        if f := file(path, request) or (path.isalpha() and file(f"{path}.html", request)):  # kbtu.sow.kz/pitch: pitch.html
            return f
        if path.startswith("assets/") and (f := file(path, request, releases.shared(cfg.db_path))):  # another build's, a deploy apart
            return f
        if m := re.fullmatch(r"map/([a-z]+)\d+(d?)/(.+)", path):  # a tile of another build's cut (k6, k6d): today's of the same map
            # (one grid in all its cuts). Never kept: this may be the old container, asked for the new cut
            cut = next((d.name for d in (dist / "map").iterdir() if re.fullmatch(rf"{m[1]}\d+{m[2]}", d.name)), "") if (dist / "map").is_dir() else ""
            r = file(f"map/{cut}/{m[3]}", request) if cut else None
            r = r or Response(status_code=404)
            r.headers["Cache-Control"] = "no-store"
            return r
        if path.startswith("assets/") or path == "sw.js":  # gone with a deploy: a 404, never the page under a .js name
            # (the service worker would keep it as code; a build without sw.js stops its updates). Never cached: while two
            # releases overlap, the new page asks the old one for its scripts, and the CDN kept that 404 for 4 hours for
            # every browser (Dec 24: the app stood on its opening screen); index.html's own reload then finds the file
            return Response(status_code=404, headers={"Cache-Control": "no-store"})
        to = None
        if logic.SHORT.fullmatch(path.strip("/").lower()):
            with pool.conn() as con:  # only past the files (else every asset takes a connection)
                to = logic.start_by_slug(con, path.strip("/"))
        if to:  # kbtu.sow.kz/<club>: an Instagram bio's link; or a club's own link to itself, an event, its round
            return RedirectResponse(f"https://t.me/{cfg.bot_username}?startapp={to}", status_code=302)
        return page()  # SPA: the app routes itself



MS_HTML = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#101633"><title>__BRAND__</title><style>
*{box-sizing:border-box;margin:0}
html{background:#0b1029;color-scheme:dark}  /* Safari paints its bars with this, not body's (owner, Oct 20: white strips) */
body{background-attachment:fixed;min-height:100vh;min-height:100dvh;display:flex;align-items:center;justify-content:center;padding:24px 16px;color:#fff;
 font:500 16px/1.45 -apple-system,BlinkMacSystemFont,"SF Pro Text","Inter",system-ui,sans-serif;-webkit-font-smoothing:antialiased;
 background:radial-gradient(90% 55% at 15% 0%,rgba(124,77,255,.55),transparent 60%),radial-gradient(70% 45% at 100% 100%,rgba(59,200,255,.18),transparent 60%),
 linear-gradient(165deg,#2443B8,#16205a 55%,#0b1029)}
.card{width:100%;max-width:380px;padding:28px 22px 22px;border-radius:30px;text-align:center;background:rgba(255,255,255,.08);
 -webkit-backdrop-filter:blur(24px) saturate(160%);backdrop-filter:blur(24px) saturate(160%);
 box-shadow:inset 0 1px 0 rgba(255,255,255,.25),inset 0 0 0 1px rgba(255,255,255,.1),0 30px 60px -20px rgba(0,0,0,.6)}
.icon{position:relative;width:76px;height:76px;margin:0 auto 18px}
.icon img{width:76px;height:76px;border-radius:21px;box-shadow:0 12px 28px rgba(0,0,0,.45)}
.badge{position:absolute;right:-8px;bottom:-8px;width:34px;height:34px;border-radius:50%;display:grid;place-items:center;
 box-shadow:0 0 0 4px #1b2566;font:800 18px/1 system-ui}
.badge.ok{background:#2FBF71}.badge.bad{background:#E5484D}.badge[hidden]{display:none}
h1{font:750 26px/1.15 -apple-system,BlinkMacSystemFont,"SF Pro Display","Inter",system-ui,sans-serif;letter-spacing:-.02em;margin-bottom:8px}
p{color:rgba(255,255,255,.78);margin-bottom:22px}
p b{color:#fff;font-weight:650}
.btn{display:block;width:100%;height:54px;border:0;border-radius:16px;font:650 17px/54px -apple-system,BlinkMacSystemFont,"Inter",system-ui,sans-serif;
 text-decoration:none;cursor:pointer;-webkit-tap-highlight-color:transparent;transition:transform .15s}
.btn:active{transform:scale(.97)}
.main{color:#fff;background:radial-gradient(120% 90% at 30% 0%,#7f9dff,#3B6BFF 55%,#2448d8);box-shadow:0 10px 24px -8px rgba(59,107,255,.8),inset 0 1px 0 rgba(255,255,255,.5)}
.ghost{margin-top:8px;color:rgba(255,255,255,.75);background:none}
.btn[hidden],small[hidden]{display:none}
small{display:block;margin-top:12px;font-size:13px;color:rgba(255,255,255,.6)}
.spin{width:30px;height:30px;margin:4px auto 6px;border:3px solid rgba(255,255,255,.2);border-top-color:#fff;border-radius:50%;animation:s .9s linear infinite}
.spin[hidden]{display:none}@keyframes s{to{transform:rotate(1turn)}}
</style></head><body><main class="card">
<div class="icon"><img src="/apple-touch-icon.png" alt=""><span class="badge" id="badge" hidden></span></div>
<h1 id="h"></h1><p id="t"></p><div class="spin" id="w"></div>
<button class="btn main" id="yes" hidden></button><a class="btn main" id="open" hidden href="tg://"></a>
<button class="btn ghost" id="stuck" hidden></button></main><script>
const T = __T__, L = T[(navigator.language || "ru").slice(0, 2)] || T.ru, q = new URLSearchParams(location.hash.slice(1));
const $ = (id) => document.getElementById(id);
history.replaceState(null, "", "/ms.html");  // the code leaves the address bar at once
function show([h, t], mark) { $("h").textContent = h; $("t").textContent = t; $("w").hidden = !!mark || mark === "";
  if (mark) { $("badge").textContent = mark === "ok" ? "\u2713" : "!"; $("badge").className = "badge " + mark; $("badge").hidden = false; } }
function end(state, mark) { show(L[state], mark); $("open").textContent = L.open; $("open").hidden = false; }
show(L.wait);
// the sign-in is done and held for the Mini App: the start link (tried at once unless it already went nowhere from this
// browser: a browser may ask or refuse without a tap), its button, and "Doesn't open?" for a browser where t.me opens
// nothing (Telegram's own on Android shows it as a web page): then "Link to <name>?", and the app takes the sign-in
// when it is back in sight
function done(claim, name, auto, app) {
  if (app) {  // the iPhone app's sign-in sheet: it closes on this address, which only the sheet receives; nothing to release
    const back = "__SCHEME__://mslink?claim=" + claim;
    show(L.okApp, "ok"); $("open").href = back; $("open").textContent = L.openApp; $("open").hidden = false;
    if (auto) location.replace(back);
    return;
  }
  const go = "https://t.me/__BOT__?startapp=ms_" + claim;
  end("ok", "ok"); $("open").href = go; $("stuck").textContent = L.stuck; $("stuck").hidden = false;
  $("stuck").onclick = () => { show([L.ask[0].replace("{name}", () => name), L.ask[1]], ""); $("badge").hidden = $("open").hidden = $("stuck").hidden = true;
    $("yes").textContent = L.yes; $("yes").hidden = false; };
  $("yes").onclick = async () => { $("yes").hidden = true; $("w").hidden = false;
    const r = await fetch("/api/ms/release", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ claim }) }).catch(() => null);
    if (r && r.ok) show(L.here, "ok"); else end("fail", "bad"); };
  if (auto) { try { localStorage.setItem("ms_went", Date.now()); } catch {} location.href = go; }
}
const kept = () => { try { const k = JSON.parse(sessionStorage.getItem("ms") || "null"); return k && Date.now() - k.at < 9e5 ? k : null; } catch { return null; } };
(async () => {
  const code = q.get("code"), state = q.get("state");
  // Microsoft's own refusals come back as error=: a cancel, or an account from outside KBTU (AADSTS50020 a personal or
  // another directory's account, 50034 no such user in KBTU's)
  const nope = (e, d) => /AADSTS500(20|34)/.test(d || "") ? "notKbtu" : e === "access_denied" ? "nope" : "fail";
  if (q.get("error")) return end(nope(q.get("error"), q.get("error_description")), "bad");
  // Back from t.me to this page, or through Microsoft again (the same link: used): the finished sign-in, not "didn't work"
  const k = kept();
  if (k && (!state || state === k.state)) return done(k.claim, k.name, false, k.app);
  if (!code || !state) return end("fail", "bad");
  // the iPhone app's link on a Mac was forwarded, as /ms/go says of the other computers (an iPad calls itself a Macintosh too, with a touch screen)
  if (state.includes(".app-") && navigator.userAgent.includes("Macintosh") && !navigator.maxTouchPoints) return end("expired", "bad");
  const v = await fetch("/api/ms/verifier?state=" + encodeURIComponent(state)).then((r) => r.ok ? r.json() : r.status === 404 ? 404 : null);
  if (v === 404) return end("expired", "bad");  // the link is older than 15 minutes (or not ours)
  if (!v) return end("fail", "bad");
  // no "link to <name>?" tap on the usual way (owner, Nov 13): the claim below lands only on the Telegram that started the
  // sign-in, so a forwarded link ties nothing whoever finishes it here
  const tok = await fetch("https://login.microsoftonline.com/__TENANT__/oauth2/v2.0/token", { method: "POST", body: new URLSearchParams({
    client_id: "__CLIENT__", grant_type: "authorization_code", code, redirect_uri: location.origin + "/ms.html", code_verifier: v.verifier,
    scope: "openid profile email User.Read" }) }).then((r) => r.json()).catch(() => ({}));
  if (!tok.access_token) return end(nope(tok.error, tok.error_description), "bad");
  const r = await fetch("/api/ms/finish", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ state, token: tok.access_token }) });
  const j = await r.json().catch(() => ({}));
  // the app's start link carries a one-time claim that only the Telegram which started the sign-in can take (so a
  // forwarded sign-in link binds nothing). It went nowhere from this browser within the hour: no second try by itself
  if (r.ok) { let went = 0; try { sessionStorage.setItem("ms", JSON.stringify({ state, claim: j.claim, name: v.name, app: j.app, at: Date.now() })); went = +localStorage.getItem("ms_went"); } catch {}
    return done(j.claim, v.name, j.app || !(Date.now() - went < 36e5), j.app); }
  end({ linked: "linked", other_ms: "otherMs", not_kbtu: "notKbtu" }[j.message] || "fail", "bad");
})().catch(() => end("fail", "bad"));
</script></body></html>"""
