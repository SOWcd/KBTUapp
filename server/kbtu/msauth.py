"""Signing in with the KBTU Microsoft account. The app "KBTU App" lives in the owner's own
Entra directory (not KBTU's), as a single-page app with PKCE and no secret. The Mini App asks start() for a link and
opens it outside Telegram (/ms/go puts a random PKCE verifier into that browser's cookie); Microsoft sends the student
back to /ms.html, which takes the verifier from its cookie, trades the code for tokens in the browser (Microsoft redeems a single-page app's code only from a browser)
and hands the access token to finish(). The iPhone app asks for the same link with a signed mark (APP) and opens it in the
system's sign-in sheet; the page then goes back to the app, not to Telegram (ios/README.md, "One KBTU person"). We check it by calling Graph with it (Graph checks the signature, so no crypto
package here), then that it was issued to our app in KBTU's directory. We keep the fields below (ms_profile)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from urllib.parse import urlencode

import httpx

log = logging.getLogger("kbtu.ms")

CLIENT = "7487a9a6-fe85-4d01-882b-ac48b42f45e4"   # "KBTU App" in the owner's directory
KBTU = "57081b5e-e66a-4993-8eaf-15b0b309293f"     # kbtu.kz's directory: the only one let in
SCOPE = "openid profile email User.Read"
TTL = 15 * 60  # a link is good for 15 minutes
SKEW = 5 * 60  # Entra backdates a token's iat (and nbf) 5 minutes for clock skew: a fresh token's iat is now - 300
COOKIE = "__Host-kb-ms"  # PKCE's verifier, set by /ms/go in the browser that will trade the code
# exactly what the privacy policy lists and KBTU fills in (all 35 profiles checked): companyName is the account type
# ("student"), for roles later. Asking for more (phone, department...) would collect what the policy doesn't name the
# day KBTU fills it: a new field goes into the policy first
FIELDS = "id,displayName,givenName,surname,mail,userPrincipalName,userType,companyName,usageLocation,createdDateTime"


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _mac(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


APP = "app-"  # a nonce that starts so: a link the iPhone app asked for, then the mark of the session that did (signed with the rest; from_app)


def state_for(key: bytes, uid: int, tg_id: int, app: str = "") -> str:
    body = f"{uid}.{int(time.time()) + TTL}.{f'{APP}{app}-' if app else ''}{secrets.token_hex(6)}"  # the nonce: two links in one second differ
    return f"{body}.{_b64(_mac(key, f'ms-state {body}.{tg_id}'))}"  # bind the Telegram without putting its ID in the URL


def state_user(con, key: bytes, state: str):
    """The Telegram profile and issue time of a valid state, while the account still belongs to that Telegram."""
    try:
        uid, exp, nonce, sig = state.split(".")
        u, expires = int(uid), int(exp)
        if not 0 < u < 2**63 or expires <= time.time():
            return None
        row = con.execute("SELECT id, tg_id, tg_first_name, tg_last_name, tg_username FROM users WHERE id = ?", (u,)).fetchone()
        if row and hmac.compare_digest(sig, _b64(_mac(key, f"ms-state {uid}.{exp}.{nonce}.{row['tg_id']}"))):
            return row, expires - TTL
    except (ValueError, TypeError):  # TypeError: compare_digest on a non-ASCII string
        return None
    return None


def from_app(state: str) -> str:
    """A valid state's way back: the mark of the iPhone app's session that asked, "" for Telegram (hex never holds an "app-")."""
    nonce = state.split(".")[2]
    return nonce.removeprefix(APP).partition("-")[0] if nonce.startswith(APP) else ""


def start(key: bytes, uid: int, tg_id: int, domain: str, app: str = "") -> str:
    """The app's link: our /ms/go first, which keeps a random verifier in that browser (COOKIE) and goes on to link()"""
    return f"https://{domain}/ms/go?" + urlencode({"state": state_for(key, uid, tg_id, app)})


def link(state: str, verifier: str, domain: str) -> str:
    """Microsoft's sign-in for a state. The verifier is random and lives only in the browser's cookie: was derived from
    the state, which is in this address, so whoever saw the code could take the verifier too (Aldiyar's report)"""
    challenge = _b64(hashlib.sha256(verifier.encode()).digest())
    return f"https://login.microsoftonline.com/{KBTU}/oauth2/v2.0/authorize?" + urlencode({
        "client_id": CLIENT, "response_type": "code", "redirect_uri": f"https://{domain}/ms.html", "scope": SCOPE,
        "state": state, "code_challenge": challenge, "code_challenge_method": "S256", "prompt": "select_account",
        "response_mode": "fragment"})  # after "#": the code never reaches this server's logs


def claims(token: str) -> dict:
    """The token's claims, unchecked: read only after Graph has accepted the token"""
    part = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))


async def identity(token: str) -> dict | None:
    """Who the token is for ({"refused": why} for a token of the wrong kind), when Graph accepts it, it was issued to our app in KBTU's directory, and it is a KBTU
    member with a @kbtu.kz address (a guest in KBTU's directory carries its own outside address)"""
    try:
        async with httpx.AsyncClient(timeout=15) as http:
            r = await http.get("https://graph.microsoft.com/v1.0/me", headers={"authorization": f"Bearer {token}"},
                               params={"$select": FIELDS})
        if r.status_code != 200:
            log.warning("ms: graph %s", r.status_code)
            return None
        c, me = claims(token), r.json()
        # the sign-in name is always the directory's own (s_student@kbtu.kz); "mail" can be a student's own outside
        # address (refused because of it)
        email = (me.get("userPrincipalName") or "").lower()
        why = ("tenant" if c.get("tid") != KBTU else "app" if c.get("appid", c.get("azp")) != CLIENT
               else "guest" if me.get("userType", "Member") != "Member" else "domain" if not email.endswith("@kbtu.kz") else "")
        if why:
            log.warning("ms: refused (%s)", why)  # which check, never who
            return {"refused": why}
        profile = {k: v for k, v in me.items() if not k.startswith("@") and v not in (None, "", [])}
        return {"profile": profile, "oid": me["id"], "email": email, "first": (me.get("givenName") or "").strip(), "last": (me.get("surname") or "").strip(),
                "employeeId": (me.get("employeeId") or "").strip().upper()}
    except Exception as exc:  # a timeout, a malformed token: no sign-in, never a 500
        log.warning("ms: %s", type(exc).__name__)
        return None
