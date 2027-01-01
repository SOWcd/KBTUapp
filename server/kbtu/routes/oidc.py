"""Sign in with KBTU App for outside sites (logic/oidc.py): discovery, keys, token, userinfo and the consent screen's
API. The authorize page itself is in pages.py, beside GPA Quest's old browser door."""
from urllib.parse import parse_qsl

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from ..app import Con, Me, _visitor_ip, json_body, read_upload
from ..db import tx
from ..logic import ApiError, oidc
from .shared import Setup

_NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}
read_json = json_body(4096)


def add(api: APIRouter, s: Setup) -> None:
    cfg = s.cfg

    @api.get("/.well-known/openid-configuration")
    def discovery():
        return JSONResponse(oidc.discovery(), headers={"Cache-Control": "public, max-age=300"})

    @api.get("/oauth/jwks")
    def jwks():
        return JSONResponse(oidc.jwks(), headers={"Cache-Control": "public, max-age=300"})

    def oauth_error(e: oidc.OAuthError) -> JSONResponse:
        extra = {"WWW-Authenticate": 'Basic realm="oauth"'} if e.status == 401 else {}
        return JSONResponse({"error": e.error}, status_code=e.status, headers={**_NO_STORE, **extra})

    @api.post("/oauth/token")
    async def token(request: Request, con: Con):
        # shortcut: no CORS, so only servers and native apps redeem codes; a browser-only public app needs it first
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/x-www-form-urlencoded":
            return oauth_error(oidc.OAuthError("invalid_request"))
        try:
            pairs = parse_qsl((await read_upload(request, 4096)).decode(), keep_blank_values=True, strict_parsing=True, max_num_fields=12)
        except (ApiError, ValueError):
            return oauth_error(oidc.OAuthError("invalid_request"))
        form = dict(pairs)
        if len(form) != len(pairs):
            return oauth_error(oidc.OAuthError("invalid_request"))  # a parameter twice
        try:
            answer = await run_in_threadpool(oidc.exchange, con, request.headers.get("authorization", ""), form, _visitor_ip(request))
        except oidc.OAuthError as e:
            return oauth_error(e)
        except ApiError as e:  # rate_limited
            return JSONResponse({"error": "slow_down" if e.code == "rate_limited" else "invalid_request"}, status_code=e.status, headers=_NO_STORE)
        return JSONResponse(answer, headers=_NO_STORE)

    @api.api_route("/oauth/userinfo", methods=["GET", "POST"])
    def userinfo(request: Request, con: Con):
        if who := oidc.userinfo(con, request.headers.get("authorization", "")):
            return JSONResponse(who, headers=_NO_STORE)
        return JSONResponse({"error": "invalid_token"}, status_code=401,
                            headers={**_NO_STORE, "WWW-Authenticate": 'Bearer error="invalid_token"'})

    def checked(request: Request) -> oidc.Ask:
        """The request this page was opened with; Broken: 400 (the page shows its own error, never a redirect)."""
        if oidc.embedded(request.headers.get("user-agent", "")):
            raise ApiError("forbidden", "embedded")
        try:
            return oidc.parse(request.url.query)
        except oidc.Broken:
            raise ApiError("bad_input", "signin") from None

    @api.get("/api/signin/app")
    def app_of(request: Request):
        """For the page before anyone signs in: the app's name and where Cancel and a failure go."""
        try:
            ask = checked(request)
        except oidc.Refused as e:
            return JSONResponse({"redirect": e.url}, headers=_NO_STORE)
        a = ask.app
        return JSONResponse({"id": a.id, "name": a.name, "icon": a.icon, "privacy": a.privacy, "terms": a.terms, "profile": ask.profile,
                             "deny": oidc.back(a, ask.redirect_uri, ask.state, error="access_denied"),
                             "fail": oidc.back(a, ask.redirect_uri, ask.state, error="temporarily_unavailable")}, headers=_NO_STORE)

    @api.get("/api/signin/account")
    def account(request: Request, con: Con, v: Me):
        """Whose account the screen names, and whether my yes to this app stands; 404: this person may not sign in."""
        if not getattr(request.state, "web_token", "") or not v.student:
            raise ApiError("not_found")
        try:
            ask = checked(request)
        except oidc.Refused:
            raise ApiError("bad_input", "signin") from None
        with tx(con, write=False):
            name = oidc.shown(con, ask.app, v.id)
            if not name:
                raise ApiError("not_found")
            r = oidc.mine(con, ask.app, v.id)
            return JSONResponse({"account": v.id, "name": name, "agreed": bool(r) and r["version"] == ask.app.consent}, headers=_NO_STORE)

    @api.post("/api/signin/approve")
    async def approve(request: Request, con: Con, v: Me):
        token = getattr(request.state, "web_token", "")
        body = await read_json(request)
        if not token or not isinstance(body, dict) or oidc.embedded(request.headers.get("user-agent", "")):
            raise ApiError("bad_input")
        try:
            url = await run_in_threadpool(oidc.approve, con, v, token, cfg.admins, body)
        except oidc.Broken:
            raise ApiError("bad_input", "signin") from None
        except oidc.Refused as e:
            url = e.url
        return JSONResponse({"redirect": url}, headers=_NO_STORE)

    @api.delete("/api/signin/apps/{app_id}", status_code=204)
    def withdraw(con: Con, v: Me, app_id: str):
        """My yes to one app taken back, whatever is switched on."""
        if app_id not in oidc.APPS:
            raise ApiError("not_found")
        oidc.withdraw(con, v.id, app_id)
