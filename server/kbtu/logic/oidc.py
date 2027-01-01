"""Sign in with KBTU App: OpenID Connect for outside sites, the authorization code flow alone (routes/oidc.py, pages.py).

Apps are added only here (APPS), each with its exact https return addresses; a confidential app's secret exists only
as its SHA-256 in the environment (SIGNIN_SECRET_<ID>, >= 256 bits). ID tokens are RS256 with SIGNIN_KEY (a PEM;
SIGNIN_KEY_OLD stays in the JWKS during a change). ENABLE_SIGNIN=1 and a key: on, for SIGNIN_TESTERS unless an app is
for everyone; otherwise every route is 404. What a site gets: a random number made for it alone at my yes (sub) and,
with `profile`, "First L."; never mail, student ID, school, phone or Telegram. The yes and the number go together
(Settings, the account's end), in a restored copy too (the deletion journal, "si:<app>:<sub>"). GPA Quest keeps its
yes and number in gpaquest_people (logic/gpaquest.py): players who said yes in the frame keep their account.
A code: one use, 60 s, kept as SHA-256, bound to app, return address, PKCE challenge, person and web session."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote_plus, urlencode

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from ..db import tx
from . import account, core, gpaquest, web_auth
from .core import ApiError, Viewer, one, per_minute, rows
from .gpaquest import _b64, game_name
from .gpaquest_web import _DIGEST_TEXT, _VERIFIER

log = logging.getLogger(__name__)
CONSENT = "si1"       # the words of the consent screen for an app (web si.*); GPA Quest keeps its sheet's (gpaquest.CONSENT)
CODE_LIFE = 60
TOKEN_LIFE = 300
PERSON_MINUTE = 6     # codes issued to one person a minute, spent or not
APP_MINUTE = 600      # codes issued for one app a minute
TOKEN_MINUTE = 600    # token requests per app a minute, per worker, before the database
_VS = re.compile(r"[\x20-\x7e]{1,1024}")  # RFC 6749 VSCHAR
_EMBEDDED = re.compile(r"; wv\)|FBAN|FBAV|Instagram")  # Android's WebView, Facebook's and Instagram's in-app views


@dataclass(frozen=True)
class App:
    id: str
    name: str
    redirects: tuple[str, ...]   # exact, whole strings: https only
    confidential: bool           # True: a secret (SIGNIN_SECRET_<ID>); False: PKCE S256 always
    consent: str = CONSENT
    everyone: bool = False       # False: SIGNIN_TESTERS alone
    on: bool = True
    icon: str = ""               # a picture on our origin; empty: a plain glyph
    privacy: str = ""
    terms: str = ""


APPS = {a.id: a for a in (
    # Firebase (Identity Platform) returns to its own handler; its OIDC client sends no PKCE, so it has a secret
    App("gpaquest", "GPA Quest", ("https://gpaquest.firebaseapp.com/__/auth/handler", "https://gpaquest.web.app/__/auth/handler"),
        confidential=True, consent=gpaquest.CONSENT, privacy="https://gpaquest.web.app/privacy/", terms="https://gpaquest.web.app/pravila/"),
    App("try", "Sow.kz", ("https://sow.kz/signin-try",), confidential=False),  # our own page outside the app, to try the whole way
)}

ON = False
GAME = False
ISSUER = ""
TESTERS: frozenset[int] = frozenset()
SECRETS: dict[str, str] = {}
KEYS: list[tuple[str, rsa.RSAPublicKey]] = []   # (kid, public key); the first is SIGNING's
SIGNING: rsa.RSAPrivateKey | None = None
_asks: dict = {}


class Broken(Exception):
    """An unknown app or return address: our own error page, never a redirect."""


class Refused(Exception):
    """An error the verified site hears at its verified address."""
    def __init__(self, url: str):
        super().__init__("refused")
        self.url = url


class OAuthError(Exception):
    def __init__(self, error: str, status: int = 400):
        super().__init__(error)
        self.error, self.status = error, status


def _kid(k: rsa.RSAPublicKey) -> str:
    """RFC 7638 thumbprint: a key's id that no one assigns."""
    n = k.public_numbers()
    jwk = {"e": _b64(n.e.to_bytes((n.e.bit_length() + 7) // 8, "big")), "kty": "RSA", "n": _b64(n.n.to_bytes((n.n.bit_length() + 7) // 8, "big"))}
    return _b64(hashlib.sha256(json.dumps(jwk, separators=(",", ":"), sort_keys=True).encode()).digest())


def _public(pem: str) -> rsa.RSAPublicKey:
    try:
        k = serialization.load_pem_public_key(pem.encode())
    except ValueError:
        k = serialization.load_pem_private_key(pem.encode(), None).public_key()
    if not isinstance(k, rsa.RSAPublicKey) or k.key_size < 2048:
        raise ValueError("not an RSA key of 2048 bits or more")
    return k


def setup(cfg) -> bool:
    """app.create: the switch, the issuer, the keys, the secrets; a key missing or wrong is one log line and all off."""
    global ON, ISSUER, TESTERS, SECRETS, KEYS, SIGNING, GAME
    GAME = bool(cfg.enable_gpaquest and cfg.enable_gpaquest_signin)  # GPA Quest's own switches close both its doors
    ON, KEYS, SIGNING = False, [], None
    ISSUER, TESTERS, SECRETS = f"https://{cfg.domain}", cfg.signin_testers, dict(cfg.signin_secrets)
    if not cfg.enable_signin:
        return False
    try:
        k = serialization.load_pem_private_key(cfg.signin_key.encode(), None)
        if not isinstance(k, rsa.RSAPrivateKey) or k.key_size < 2048:
            raise ValueError
        KEYS = [(_kid(k.public_key()), k.public_key())] + ([(_kid(o), o)] if cfg.signin_key_old and (o := _public(cfg.signin_key_old)) else [])
    except (ValueError, TypeError, UnsupportedAlgorithm):
        log.warning("ENABLE_SIGNIN is on but SIGNIN_KEY (or SIGNIN_KEY_OLD) is not an RSA PEM of 2048 bits or more: sign-in stays off")
        KEYS = []
        return False
    SIGNING, ON = k, True
    return True


def app_on(app: App | None) -> bool:
    return bool(ON and app and app.on and (not app.confidential or app.id in SECRETS))


def embedded(agent: str) -> bool:
    """A third party's web view, where it can be told (RFC 8252 8.12); an iPhone's without Safari's mark, but never our
    own iOS shell (KBTUApp/)."""
    # shortcut: an iPhone home-screen web app has no Safari/ either and is refused here; outside links open in Safari anyway
    if "KBTUApp/" in agent:
        return False
    return bool(_EMBEDDED.search(agent)) or ("AppleWebKit" in agent and "Mobile/" in agent and "Safari/" not in agent)


@dataclass(frozen=True)
class Ask:
    app: App
    redirect_uri: str
    state: str | None
    nonce: str | None
    challenge: str | None
    profile: bool
    max_age: int | None


def back(app: App, uri: str, state: str | None, **params: str) -> str:
    """The site's verified address with our answer; state untouched, and our name (RFC 9207)."""
    return uri + ("&" if "?" in uri else "?") + urlencode({**params, **({"state": state} if state is not None else {}), "iss": ISSUER})


def parse(query: str) -> Ask:
    """An authorization request, checked whole. Broken before the app and its address are known; Refused after."""
    try:
        pairs = parse_qsl(query.removeprefix("?"), keep_blank_values=True, strict_parsing=bool(query.strip("?")), max_num_fields=40)
    except ValueError:
        raise Broken from None
    q: dict[str, list[str]] = {}
    for k, v in pairs:
        q.setdefault(k, []).append(v)
    cid, uri = q.get("client_id", []), q.get("redirect_uri", [])
    app = APPS.get(cid[0]) if len(cid) == 1 else None
    if not app_on(app) or len(uri) != 1 or uri[0] not in app.redirects:
        raise Broken
    uri = uri[0]
    states = q.get("state", [])
    state = states[0] if len(states) == 1 and _VS.fullmatch(states[0]) else None

    def refuse(error: str):
        raise Refused(back(app, uri, state, error=error))
    if len(states) > 1 or (states and state is None) or any(len(v) > 1 for v in q.values()):
        refuse("invalid_request")
    get = lambda k: q[k][0] if k in q else None  # noqa: E731
    if "request" in q:
        refuse("request_not_supported")
    if "request_uri" in q:
        refuse("request_uri_not_supported")
    if get("response_type") != "code" or get("response_mode") not in (None, "query"):
        refuse("unsupported_response_type")
    scopes = set((get("scope") or "").split(" "))
    if "openid" not in scopes:
        refuse("invalid_scope")
    prompt = set((get("prompt") or "").split())
    if "none" in prompt:
        refuse("interaction_required")  # the yes is always one tap on our page
    if "login" in prompt:
        refuse("login_required")  # ponytail: no sign-in again in place; the site can sign the person out of us first
    max_age = get("max_age")
    if max_age is not None and not (max_age.isascii() and max_age.isdigit() and len(max_age) < 10):
        refuse("invalid_request")
    nonce, challenge, method = get("nonce"), get("code_challenge"), get("code_challenge_method")
    if nonce is not None and not _VS.fullmatch(nonce):
        refuse("invalid_request")
    if challenge is None:
        # RFC 9700 2.1.1: without PKCE only a confidential app, and then the nonce is its replay guard
        if method is not None or not app.confidential or nonce is None:
            refuse("invalid_request")
    elif method != "S256" or not _DIGEST_TEXT.fullmatch(challenge):
        refuse("invalid_request")
    return Ask(app, uri, state, nonce, challenge, "profile" in scopes, int(max_age) if max_age is not None else None)


def shown(con, app: App, uid: int) -> str:
    """"First L." when this person may sign in to this app now; "" when not (banned, leaving, demo, not a confirmed
    student, not on the current policy, not among the testers)."""
    if not account.accepted(con, uid):
        return ""
    r = one(con, """SELECT u.tg_id, s.first_name, s.last_name FROM students s JOIN users u ON u.id = s.user_id
        WHERE u.id = ? AND s.manual = 0 AND u.tg_id != ? AND u.banned_at IS NULL AND u.delete_at IS NULL""", uid, web_auth.DEMO_TG_ID)
    if not r or not (app.everyone or r["tg_id"] in TESTERS) or (app.id == "gpaquest" and not GAME):
        return ""
    return game_name(r["first_name"], r["last_name"])


def mine(con, app: App, uid: int):
    """My yes to this app: (sub, version, at), or None."""
    if app.id == "gpaquest":
        return one(con, "SELECT sub, version, at FROM gpaquest_people WHERE user_id = ?", uid)
    return one(con, "SELECT sub, version, at FROM signin_people WHERE user_id = ? AND app = ?", uid, app.id)


def agree(con, v: Viewer, app: App, consent: object) -> None:
    """The consent screen's yes, the number made once (a yes again keeps it); inside the caller's transaction."""
    if consent != app.consent:
        raise ApiError("bad_input")
    if app.id == "gpaquest":
        return gpaquest.agree(con, v, consent)  # the same yes as the game's frame, its number kept
    if one(con, "SELECT 1 FROM users WHERE id = ? AND delete_at IS NOT NULL", v.id):
        raise ApiError("conflict", "deleting")
    con.execute("""INSERT INTO signin_people (user_id, app, sub, version, at) VALUES (?, ?, ?, ?, ?)
        ON CONFLICT (user_id, app) DO UPDATE SET version = excluded.version, at = excluded.at""",
                (v.id, app.id, secrets.token_urlsafe(24), consent, core.now()))


def signed_in(con, uid: int) -> list[dict]:
    """The apps I said yes to (Settings, to take back), whatever is switched on; old: a yes to older words."""
    have = {r["app"]: r["version"] for r in rows(con, "SELECT app, version FROM signin_people WHERE user_id = ?", uid)}
    if g := one(con, "SELECT version FROM gpaquest_people WHERE user_id = ?", uid):
        have["gpaquest"] = g[0]
    return [{"id": a.id, "name": a.name, **({"old": True} if have[a.id] != a.consent else {})} for a in APPS.values() if a.id in have]


def withdraw(con, uid: int, app_id: str) -> None:
    """My yes to one app taken back, whatever is switched on: its number goes with it, in a restored copy too."""
    with tx(con):
        if app_id == "gpaquest":
            gpaquest.forget(con, uid)
        else:
            _forget(con, uid, "AND app = ?", (app_id,))


def forget(con, uid: int) -> None:
    """Every yes and number gone, in the journal too: in the caller's transaction, before the student row goes or
    changes its ID (the triggers delete the rows but cannot write the journal)."""
    gpaquest.forget(con, uid)
    _forget(con, uid, "", ())


def _forget(con, uid: int, more: str, args: tuple) -> None:
    from .account.journal import gone_log
    if gone := rows(con, f"SELECT app, sub FROM signin_people WHERE user_id = ? {more}", uid, *args):
        gone_log(con, [f"si:{r['app']}:{r['sub']}" for r in gone])
        con.execute(f"DELETE FROM signin_people WHERE user_id = ? {more}", (uid, *args))


def export_account(con, uid: int) -> dict:
    return {"signin": [dict(r) for r in rows(con, "SELECT app, sub, version, at FROM signin_people WHERE user_id = ?", uid)]}


def restored(con) -> None:
    """As gpaquest.restored: everyone asked again, the numbers kept (but not one taken back since the copy)."""
    with tx(con):
        con.execute("DELETE FROM signin_codes")
        con.execute("UPDATE signin_people SET version = ''")


def replay(con, erased) -> None:
    for r in rows(con, "SELECT user_id, app, sub FROM signin_people"):
        if erased(f"si:{r['app']}:{r['sub']}"):
            con.execute("DELETE FROM signin_people WHERE user_id = ? AND app = ?", (r["user_id"], r["app"]))


def _issued(con, t: int, uid: int, app: App) -> None:
    """Codes issued in the last minute, spent or not (spent ones stay until their minute ends)."""
    if (one(con, "SELECT COUNT(*) FROM signin_codes WHERE user_id = ? AND at > ?", uid, t - 60)[0] >= PERSON_MINUTE
            or one(con, "SELECT COUNT(*) FROM signin_codes WHERE app = ? AND at > ?", app.id, t - 60)[0] >= APP_MINUTE):
        raise ApiError("rate_limited")


def approve(con, v: Viewer, token: str, admins: frozenset[int], body: dict) -> str:
    """The consent screen's Continue: the site's address with a new code. Raises Broken or Refused as parse does."""
    if not v.student or type(body.get("account")) is not int or body["account"] != v.id or not isinstance(body.get("query"), str):
        raise ApiError("forbidden")
    ask = parse(body["query"])
    t = core.now()
    _issued(con, t, v.id, ask.app)  # the cheap refusals, before the writer lock
    name = shown(con, ask.app, v.id)
    yes = mine(con, ask.app, v.id)
    if not name or body.get("name") != name or ("consent" not in body and (not yes or yes["version"] != ask.app.consent)):
        raise ApiError("forbidden")
    if ask.max_age is not None and t - web_auth.lookup(con, token, admins)["session_created_at"] > ask.max_age:
        raise Refused(back(ask.app, ask.redirect_uri, ask.state, error="login_required"))
    with tx(con):
        session = web_auth.lookup(con, token, admins)
        if session["id"] != v.id or shown(con, ask.app, v.id) != name:
            raise ApiError("forbidden")
        core.need_current_student(con, v)
        if "consent" in body:
            agree(con, v, ask.app, body["consent"])
        if not (r := mine(con, ask.app, v.id)) or r["version"] != ask.app.consent:
            raise ApiError("forbidden")
        con.execute("DELETE FROM signin_codes WHERE expires_at <= ?", (t,))
        _issued(con, t, v.id, ask.app)
        code = secrets.token_urlsafe(32)
        con.execute("""INSERT INTO signin_codes (digest, app, user_id, session, redirect_uri, challenge, nonce, profile, auth_time, at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (hashlib.sha256(code.encode()).digest(), ask.app.id, v.id, session["session_digest"],
                                                         ask.redirect_uri, ask.challenge, ask.nonce, int(ask.profile),
                                                         session["session_created_at"] if ask.max_age is not None else None, t, t + CODE_LIFE))
    return back(ask.app, ask.redirect_uri, ask.state, code=code)


def _client(authorization: str, form: dict[str, str]) -> tuple[App, str | None]:
    """Who asks: client_secret_basic or _post (never both), or a public app's client_id alone."""
    cid, secret = form.get("client_id"), form.get("client_secret")
    if authorization[:6].lower() == "basic ":
        if secret is not None:
            raise OAuthError("invalid_request")
        try:
            user, _, pw = base64.b64decode(authorization[6:].strip(), validate=True).decode().partition(":")
        except ValueError:
            raise OAuthError("invalid_client", 401) from None
        if cid is not None and cid != unquote_plus(user):
            raise OAuthError("invalid_request")
        cid, secret = unquote_plus(user), unquote_plus(pw)
    app = APPS.get(cid or "")
    if not app_on(app):
        raise OAuthError("invalid_client", 401)
    return app, secret


def _secret_ok(app: App, secret: str | None) -> bool:
    if not app.confidential:
        return secret is None
    return (isinstance(secret, str) and len(secret) >= 43
            and hmac.compare_digest(hashlib.sha256(secret.encode()).hexdigest(), SECRETS[app.id].lower()))


def _jwt(claims: dict, typ: str) -> str:
    enc = lambda d: _b64(json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode())  # noqa: E731
    body = enc({"alg": "RS256", "typ": typ, "kid": KEYS[0][0]}) + "." + enc(claims)
    return body + "." + _b64(SIGNING.sign(body.encode(), padding.PKCS1v15(), hashes.SHA256()))


def _check(con, app: App, secret: str | None, form: dict[str, str], r, t: int):
    if r["expires_at"] <= t:
        return OAuthError("invalid_grant"), "", None
    if not _secret_ok(app, secret):
        return OAuthError("invalid_client", 401), "", None
    verifier = form.get("code_verifier")
    if r["challenge"] is None:
        pkce = verifier is None  # RFC 9700 4.8.2: a verifier with no challenge is a downgrade
    else:
        pkce = (isinstance(verifier, str) and bool(_VERIFIER.fullmatch(verifier))
                and hmac.compare_digest(r["challenge"], _b64(hashlib.sha256(verifier.encode()).digest())))
    if r["app"] != app.id or form.get("redirect_uri") != r["redirect_uri"] or not pkce:
        return OAuthError("invalid_grant"), "", None
    name, yes = shown(con, app, r["user_id"]), mine(con, app, r["user_id"])
    if not name or not yes or yes["version"] != app.consent:
        return OAuthError("invalid_grant"), "", None
    return None, name, yes


def exchange(con, authorization: str, form: dict[str, str], ip: str = "") -> dict:
    """The token endpoint: a code for an ID token (and a short access token for userinfo). Every refusal after the code
    is found spends it; a miss never takes the writer lock."""
    app, secret = _client(authorization, form)
    # a caller with the app's secret has the app's own bound; anyone else shares one per address, so junk never starves the app
    per_minute(_asks, app.id if app.confidential and _secret_ok(app, secret) else f"{app.id} {ip}", TOKEN_MINUTE, time.monotonic())
    if form.get("grant_type") != "authorization_code":
        raise OAuthError("unsupported_grant_type")
    code = form.get("code")
    if not isinstance(code, str) or not _DIGEST_TEXT.fullmatch(code):
        raise OAuthError("invalid_grant")
    digest = hashlib.sha256(code.encode()).digest()
    if not one(con, "SELECT 1 FROM signin_codes WHERE digest = ? AND spent = 0", digest):
        raise OAuthError("invalid_grant")
    # a refusal must not roll the spending back: the transaction ends first, the error is raised after it
    with tx(con):
        r = con.execute("UPDATE signin_codes SET spent = 1 WHERE digest = ? AND spent = 0 RETURNING *", (digest,)).fetchone()
        t = core.now()
        err, name, yes = _check(con, app, secret, form, r, t) if r else (OAuthError("invalid_grant"), "", None)
    if err:
        raise err
    profile = {"name": name} if r["profile"] else {}
    claims = {"iss": ISSUER, "sub": yes["sub"], "iat": t, "exp": t + TOKEN_LIFE}
    # auth_time only for a site that asked max_age: the same second at two sites would link one person's numbers
    asked = {k: r[k] for k in ("nonce", "auth_time") if r[k] is not None}
    id_token = _jwt({**claims, "aud": app.id, **asked, **profile}, "JWT")
    access = _jwt({**claims, "aud": ISSUER + "/oauth/userinfo", "client_id": app.id, "jti": secrets.token_urlsafe(18), "profile": bool(r["profile"])}, "at+jwt")
    return {"access_token": access, "token_type": "Bearer", "expires_in": TOKEN_LIFE, "id_token": id_token,
            "scope": "openid profile" if r["profile"] else "openid"}


def userinfo(con, authorization: str) -> dict | None:
    """The sub, and the name with `profile`, if the access token is ours and alive and the person's yes still stands."""
    if authorization[:7].lower() != "bearer ":
        return None
    try:
        head, body, sig = authorization[7:].strip().split(".")
        pad = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))  # noqa: E731
        h, c = json.loads(pad(head)), json.loads(pad(body))
        key = dict(KEYS).get(h.get("kid"))
        if h.get("alg") != "RS256" or h.get("typ") != "at+jwt" or key is None:
            return None
        key.verify(pad(sig), f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())
    except (ValueError, TypeError, AttributeError, InvalidSignature):
        return None
    if c.get("iss") != ISSUER or c.get("aud") != ISSUER + "/oauth/userinfo" or not isinstance(c.get("exp"), int) or c["exp"] <= core.now():
        return None
    app = APPS.get(c.get("client_id"))
    if not app_on(app):
        return None
    table, more, args = ("gpaquest_people", "", ()) if app.id == "gpaquest" else ("signin_people", "AND app = ?", (app.id,))
    r = one(con, f"SELECT user_id FROM {table} WHERE sub = ? AND version = ? {more}", c["sub"], app.consent, *args)
    name = shown(con, app, r["user_id"]) if r else ""
    return {"sub": c["sub"], **({"name": name} if c["profile"] else {})} if name else None


def discovery() -> dict:
    return {"issuer": ISSUER, "authorization_endpoint": ISSUER + "/oauth/authorize", "token_endpoint": ISSUER + "/oauth/token",
            "jwks_uri": ISSUER + "/oauth/jwks", "userinfo_endpoint": ISSUER + "/oauth/userinfo",
            "response_types_supported": ["code"], "response_modes_supported": ["query"], "grant_types_supported": ["authorization_code"],
            "subject_types_supported": ["pairwise"], "id_token_signing_alg_values_supported": ["RS256"],
            "scopes_supported": ["openid", "profile"], "claims_supported": ["sub", "name", "iss", "aud", "exp", "iat", "auth_time", "nonce"],
            "token_endpoint_auth_methods_supported": ["client_secret_basic", "client_secret_post", "none"],
            "code_challenge_methods_supported": ["S256"], "authorization_response_iss_parameter_supported": True,
            "request_parameter_supported": False, "request_uri_parameter_supported": False, "claims_parameter_supported": False}


def jwks() -> dict:
    out = []
    for kid, k in KEYS:
        n = k.public_numbers()
        out.append({"kty": "RSA", "use": "sig", "alg": "RS256", "kid": kid,
                    "n": _b64(n.n.to_bytes((n.n.bit_length() + 7) // 8, "big")), "e": _b64(n.e.to_bytes((n.e.bit_length() + 7) // 8, "big"))})
    return {"keys": out}
