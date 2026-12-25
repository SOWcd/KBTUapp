"""The iPhone app (ios/): Sign in with Apple, linked sign-ins and its push tokens. One account, many sign-ins.

Telegram stays users.tg_id (the whole app keys people by it); every other sign-in is a row in identities. An account
Apple makes first gets a synthetic tg_id of SYNTH + 1 or more: Telegram documents its user IDs as 52 bits at most, so no
Telegram account is behind it, can_dm stays 0 and the bot never writes (2**52 itself is the Play demo's). Linking
Telegram later puts the real ID in its place. A Telegram ID that already has its own account is never merged into
another one: the person is told to use that account (merging two people's histories is a support case, not a tap); only
an empty guest, from opening the Mini App first, gives way.
One KBTU person is one account (students.ms_oid is unique). Confirming KBTU in the iPhone app with an account that is in
Telegram already moves the Apple sign-in onto it (account/signin.py ms_join); confirming it in Telegram with one made on
the iPhone only says where to link it: the Telegram is given by the phone (link_telegram), never by a KBTU password.

Apple's identity token is checked here: RS256 against Apple's published keys, our bundle ID as the audience, fresh, and
its nonce the SHA-256 of one the app made for this tap, spent once (web_login_used): a token copied out of a log or
another app's flow signs nobody in. Only Apple's "sub" is kept; the app asks Apple for no name and no email."""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import secrets
import threading
import time

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from .. import apns
from . import core
from .core import ApiError, one

log = logging.getLogger("kbtu.apple")

ISSUER = "https://appleid.apple.com"
JWKS = "https://appleid.apple.com/auth/keys"
CONSENT = "ios1"     # the policy's "iPhone app and Sign in with Apple" (section 2): at the Apple button, at notifications on
SYNTH = 2**52        # tg_id at or above: no Telegram behind the account
FRESH = 600          # an identity token older than this (by its iat) is refused
NONCE = re.compile(r"[A-Za-z0-9_-]{32,128}")
SUBJECT = re.compile(r"[A-Za-z0-9._-]{1,255}")
DEVICE = re.compile(r"[0-9a-f]{64,200}")  # an APNs token in hex (32 bytes today, Apple says it may grow)
DEVICES = 8          # phones one account keeps push tokens for: a new one past it pushes the longest unseen out

_keys: dict[str, rsa.RSAPublicKey] = {}
_keys_at = 0.0
_keys_lock = threading.Lock()


def _b64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _load_keys(kid: str) -> rsa.RSAPublicKey | None:
    """Apple's key by id: cached for a day, fetched again for an unknown id (Apple rotates them) at most once a minute."""
    global _keys_at
    with _keys_lock:
        if (kid not in _keys and time.time() - _keys_at > 60) or time.time() - _keys_at > 86400:
            try:
                r = httpx.get(JWKS, timeout=10)
                r.raise_for_status()
                fresh = {k["kid"]: rsa.RSAPublicNumbers(int.from_bytes(_b64(k["e"]), "big"), int.from_bytes(_b64(k["n"]), "big")).public_key()
                         for k in r.json()["keys"] if k.get("kty") == "RSA" and k.get("alg", "RS256") == "RS256"}
                _keys.clear()
                _keys.update(fresh)
            except Exception as exc:  # Apple unreachable: the keys we had stay; a sign-in now fails, never a 500
                log.warning("apple keys: %s", type(exc).__name__)
            _keys_at = time.time()
        return _keys.get(kid)


def subject(token: object, nonce: object, audience: str, now: int) -> str | None:
    """Apple's "sub" for a valid identity token minted for this tap (its nonce), else None."""
    if not audience or not isinstance(token, str) or not isinstance(nonce, str) or not NONCE.fullmatch(nonce) or len(token) > 8000:
        return None
    try:
        head, body, sig = token.split(".")
        h, c = json.loads(_b64(head)), json.loads(_b64(body))
        if not isinstance(h, dict) or not isinstance(c, dict) or h.get("alg") != "RS256" or not isinstance(h.get("kid"), str):
            return None
        key = _load_keys(h["kid"])
        if key is None:
            return None
        key.verify(_b64(sig), f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())
    except (ValueError, TypeError, RecursionError, InvalidSignature):  # malformed base64, JSON (or absurdly nested) or parts; a wrong signature
        return None
    aud = c.get("aud")
    sub, iat, exp = c.get("sub"), c.get("iat"), c.get("exp")
    if c.get("iss") != ISSUER or (aud != audience and not (isinstance(aud, list) and audience in aud)):
        return None
    if not all(type(x) is int for x in (iat, exp)) or not now - FRESH <= iat <= now + 60 or exp <= now:
        return None
    if c.get("nonce") != hashlib.sha256(nonce.encode()).hexdigest():
        return None
    return sub if isinstance(sub, str) and SUBJECT.fullmatch(sub) else None


def _spend(con, nonce: str, now: int) -> None:
    """One tap, one sign-in: the nonce is spent with the transaction that uses it."""
    digest = hashlib.sha256(b"apple " + nonce.encode()).digest()
    if not con.execute("INSERT OR IGNORE INTO web_login_used VALUES (?, ?)", (digest, now + FRESH + 60)).rowcount:
        raise ApiError("forbidden", "web_login")


def _consent(body: dict) -> None:
    if body.get("consent") != CONSENT:
        raise ApiError("forbidden", "apple_consent")  # not "consent": the web's main policy gate answers that one


def revoke(cfg, code: str) -> None:
    """Sign in with Apple ended at Apple as the account goes (App Store 5.1.1(v)): the fresh authorization code of that tap
    buys a refresh token, which is revoked at once and never stored. The push key signs for it too (ios/README.md step 4).
    A failure is logged: the deletion never waits for Apple, and the person can stop it in their Apple Account settings."""
    if not apns.on(cfg):
        return log.warning("apple revoke: no key")
    now = int(time.time())
    try:
        app = {"client_id": cfg.ios_bundle, "client_secret": apns.es256(cfg.apns_key, {"kid": cfg.apns_key_id}, {
            "iss": cfg.apns_team_id, "iat": now, "exp": now + 300, "aud": ISSUER, "sub": cfg.ios_bundle})}
        r = httpx.post(f"{ISSUER}/auth/token", data={**app, "grant_type": "authorization_code", "code": code}, timeout=10)
        r.raise_for_status()
        httpx.post(f"{ISSUER}/auth/revoke", data={**app, "token": r.json()["refresh_token"], "token_type_hint": "refresh_token"},
                   timeout=10).raise_for_status()
    except (httpx.HTTPError, ValueError, KeyError) as exc:  # ValueError: a key that doesn't load, an answer that isn't JSON
        log.warning("apple revoke: %s", type(exc).__name__)  # never the code nor the token


def owner(con, sub: str) -> int | None:
    r = one(con, "SELECT user_id FROM identities WHERE provider = 'apple' AND subject = ?", sub)
    return r[0] if r else None


def sign_in(con, body: dict, sub: str, lang: str, now: int) -> int:
    """The account this Apple ID signs into, made now when it has none (inside the caller's transaction)."""
    _consent(body)
    _spend(con, body["nonce"], now)
    if (uid := owner(con, sub)) is not None:
        return uid
    while True:
        tg = SYNTH + 1 + secrets.randbelow(SYNTH - 1)  # below 2**53: still exact in the web's numbers
        if not one(con, "SELECT 1 FROM users WHERE tg_id = ?", tg):
            break
    uid = con.execute("""INSERT INTO users (tg_id, lang, can_dm, created_at, seen_at) VALUES (?, ?, 0, ?, ?)""",
                      (tg, lang if lang in ("ru", "kk", "en") else "ru", now, now)).lastrowid
    con.execute("INSERT INTO identities (provider, subject, user_id, consent, created_at) VALUES ('apple', ?, ?, ?, ?)",
                (sub, uid, CONSENT, now))
    from .daily import visit  # it imports the domains that import this module: here, not at the top
    visit(con, uid, now)
    return uid


def link_apple(con, uid: int, body: dict, sub: str, now: int) -> bool:
    """Apple added to my account (True: just now); an Apple ID already behind another account is refused (never moved).
    "Sign out of all browsers" takes it off again (routes/signin.py web_logout_all). An empty guest it made gives way, as
    in link_telegram."""
    from . import account, web_auth  # they import this module: here, not at the top
    _consent(body)
    _spend(con, body["nonce"], now)
    held = owner(con, sub)
    if held == uid:
        return False
    if one(con, "SELECT 1 FROM identities WHERE provider = 'apple' AND user_id = ?", uid):
        raise ApiError("conflict", "apple_taken" if held is not None else "apple_linked")  # another Apple ID already: unlink it first
    if held is not None:
        if not one(con, """SELECT 1 FROM users WHERE id = ? AND tg_id > ? AND role = 'user' AND banned_at IS NULL AND delete_at IS NULL
                AND id NOT IN (SELECT user_id FROM students)""", held, SYNTH) or account.move.holds(con, held, True, ("identities",)):
            raise ApiError("conflict", "apple_taken")
        account.move.fold_into(con, uid, held)
        account.move.drop_offers(con, held)
        con.execute("DELETE FROM identities WHERE user_id = ?", (held,))
        web_auth.revoke_all(con, held)
    con.execute("INSERT INTO identities (provider, subject, user_id, consent, created_at) VALUES ('apple', ?, ?, ?, ?)",
                (sub, uid, CONSENT, now))
    core.log_action(con, uid, "login_link", f"user:{uid}", '{"provider": "apple"}')
    return True


def link_id(subject: str, uid: int, created_at: int) -> str:
    """This very link in the deletion journal; the same Apple ID linked again is another one."""
    return f"apple:{subject}:{uid}:{created_at}"


def drop_links(con, uid: int, since: int = -1) -> None:
    """The account's Apple ID off (one linked after `since`), in a copy restored later too. Inside the caller's transaction."""
    from .account.journal import gone_log  # the package imports this module: here, not at the top
    gone = con.execute("DELETE FROM identities WHERE provider = 'apple' AND user_id = ? AND created_at > ? RETURNING subject, user_id, created_at",
                       (uid, since)).fetchall()
    if gone:
        gone_log(con, [link_id(*g) for g in gone])


def unlink_apple(con, uid: int, keep: bytes | None) -> None:
    """Apple taken off my account: only while Telegram still signs me in (never the last way in). Every other session
    of mine ends with it (and its push tokens, by the foreign key): a session doesn't record which sign-in opened it,
    and one opened through a stolen Apple ID must not outlive the unlink, nor may the calendar link
    copied there. keep: the session doing it (None: the Mini App); not on an account a KBTU password joined
    (signin.ms_join): that session may be the joined phone, hiding its Apple ID to stay."""
    if not telegram_linked(con, uid):
        raise ApiError("forbidden", "last_login")
    drop_links(con, uid)
    from .account.signin import end_joined, end_tokens  # imports this module: here, not at the top
    if end_joined(con, uid):
        keep = None
    con.execute("DELETE FROM web_sessions WHERE user_id = ? AND digest IS NOT ?", (uid, keep))
    end_tokens(con, uid)
    core.log_action(con, uid, "login_unlink", f"user:{uid}", '{"provider": "apple"}')


# ---- App Store 1.2, in the iPhone app alone
def may_report(v) -> None:
    """Report and block: a student, or a guest in the iPhone app; else the KBTU sign-in first. in_ios is only the app's
    word, so a guest's report just reaches the moderators: what hides by itself counts students alone
    (fchannel_photos.reported, evextras.PHOTO_SHOWN)."""
    if not v.student and not core.in_ios():
        raise ApiError("need_student")


def terms_due(con, uid: int) -> bool:
    """In the iPhone app, an account Apple made, before its first post or comment: the Terms not accepted yet. Kept as
    meta `terms:<user>` = "<version> <time>"; asked once, whatever version comes later."""
    return core.in_ios() and one(con, """SELECT 1 FROM identities i JOIN users u ON u.id = i.user_id WHERE i.provider = 'apple' AND i.user_id = ?
        AND i.created_at <= u.created_at AND NOT EXISTS (SELECT 1 FROM meta WHERE key = 'terms:' || u.id)""", uid) is not None


def need_terms(con, v) -> None:
    if terms_due(con, v.id):
        raise ApiError("forbidden", "terms")


def accept_terms(con, uid: int, version: object, current: str, now: int) -> None:
    if version != current:
        raise ApiError("bad_input", "consent")  # an app opened before they changed: it says to reopen
    con.execute("INSERT OR IGNORE INTO meta (key, value) VALUES (?, ?)", (f"terms:{uid}", f"{version} {now}"))


def telegram_linked(con, uid: int) -> bool:
    return bool(one(con, "SELECT 1 FROM users WHERE id = ? AND tg_id > 0 AND tg_id < ?", uid, SYNTH))


def logins(con, uid: int) -> dict:
    """/api/me's part: which sign-ins reach this account."""
    return {"telegram": telegram_linked(con, uid),
            "apple": one(con, "SELECT 1 FROM identities WHERE provider = 'apple' AND user_id = ?", uid) is not None}


def link_telegram(con, uid: int, tg: dict, now: int) -> None:
    """A Telegram Login proof (auth.check_widget, already spent) put on my Apple-made account. The caller issues a new
    session after it: changing tg_id signs every session of the account out (migration 216's trigger)."""
    if tg["id"] >= SYNTH:
        raise ApiError("forbidden", "web_login")
    if telegram_linked(con, uid):
        raise ApiError("conflict", "telegram_linked")
    if other := one(con, "SELECT * FROM users WHERE tg_id = ?", tg["id"]):
        from . import account  # imports this module: here, not at the top
        try:  # the Mini App opened before: its guest, with nothing of its own, gives way (what it follows comes along)
            if other["delete_at"] is not None or account.dmp_listed(con, other["id"]):
                raise ValueError("leaving, or DMP's grant is there: it would go to the row left behind")
            account.move.move(con, one(con, "SELECT * FROM users WHERE id = ?", uid), other, fold=True)
        except ValueError:
            raise ApiError("conflict", "telegram_taken") from None  # a person's own account: sign in with it instead
    else:
        con.execute("""UPDATE users SET tg_id = ?, tg_username = ?, tg_first_name = ?, tg_last_name = ? WHERE id = ?""",
                    (tg["id"], tg.get("username"), tg.get("first_name") or "", tg.get("last_name") or "", uid))
    core.log_action(con, uid, "login_link", f"user:{uid}", '{"provider": "telegram"}')


def telegram_start(bot_token: str, domain: str, state: str, app: bool = False) -> str:
    """Telegram's own sign-in page, back to us with #tgAuthResult (the widget's redirect mode, no popup). state: the
    tab's one-time mark (Settings put it in sessionStorage): the page links only a return it started itself, so a link
    with someone else's proof in it can't put their Telegram on my account (WebEntrance.telegramBack).
    app: the iPhone app opened it in the system's sign-in sheet (ASWebAuthenticationSession), so it comes back through
    /tg-back to the app's own scheme, where the tab that holds the state checks it (native.ts telegramProof)."""
    if not NONCE.fullmatch(state):
        raise ApiError("bad_input")
    back = f"https://{domain}/tg-back?state={state}" if app else f"https://{domain}/?link=telegram&state={state}"
    return "https://oauth.telegram.org/auth?" + str(httpx.QueryParams({
        "bot_id": bot_token.split(":")[0], "origin": f"https://{domain}", "request_access": "write", "return_to": back}))


# /tg-back: Telegram's return (its proof in the #fragment, which never reaches a server) handed to the iPhone app's sign-in
# sheet, which closes on its callback scheme. The scheme is fixed here, never taken from the request: no open redirect.
APP_SCHEME = "kbtuapp"
_TG_BACK_JS = f"location.replace('{APP_SCHEME}://tglink'+location.search+location.hash)"
TG_BACK_HTML = f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><script>{_TG_BACK_JS}</script>'
TG_BACK_CSP = ("default-src 'none'; script-src 'sha256-" + base64.b64encode(hashlib.sha256(_TG_BACK_JS.encode()).digest()).decode()
               + "'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def add_device(con, uid: int, session: bytes, body: dict, now: int) -> None:
    """This iPhone's push token, for this signed-in session only (it goes with the session). The app sends it on every
    launch: created_at is when it was last seen (push.STALE), and a token marked dead lives again. One token a session
    (a session is one phone) and DEVICES an account: made-up tokens can't pile up work for the postman."""
    _consent(body)
    token = body.get("token")
    if not isinstance(token, str) or not DEVICE.fullmatch(token):
        raise ApiError("bad_input")
    save_device(con, uid, session, token, "apns", CONSENT, now)


def save_device(con, uid: int, session: bytes, token: str, provider: str, consent: str, now: int) -> None:
    """A checked push token of either app (apns, or webpush for the Android app) for this session; see add_device."""
    con.execute("DELETE FROM push_devices WHERE session = ? AND token != ?", (session, token))
    con.execute("""INSERT INTO push_devices (token, session, user_id, consent, created_at, provider) VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT (token) DO UPDATE SET session = excluded.session, user_id = excluded.user_id,
        consent = excluded.consent, created_at = excluded.created_at, provider = excluded.provider, dead_at = NULL""",
        (token, session, uid, consent, now, provider))
    con.execute("""DELETE FROM push_devices WHERE token IN (SELECT token FROM push_devices WHERE user_id = ? AND token != ?
        ORDER BY created_at DESC, token LIMIT -1 OFFSET ?)""", (uid, token, DEVICES - 1))  # never the one just seen


def drop_device(con, uid: int, session: bytes) -> None:
    """Notifications turned off (in iOS Settings, or the Android app's switch): this session's token goes (the person's
    other phones keep theirs)."""
    con.execute("DELETE FROM push_devices WHERE session = ? AND user_id = ?", (session, uid))


def keep_devices(con, uid: int, old: list, session: bytes, now: int) -> None:
    """The session's push tokens (token, provider, consent rows) carried to its replacement (a Telegram link re-issues
    the session)."""
    for token, provider, consent in old:
        con.execute("""INSERT OR IGNORE INTO push_devices (token, session, user_id, consent, created_at, provider)
            VALUES (?, ?, ?, ?, ?, ?)""", (token, session, uid, consent, now, provider))
