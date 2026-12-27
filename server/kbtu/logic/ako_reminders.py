"""Interview calendar invites, Telegram binding and reminder delivery claims."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from .. import texts
from ..db import tx
from . import core
from .core import ApiError, one, rows
from .evcal import _calendar, _ics_text
from . import ako


def ics(con, token: str) -> str:
    return _invite(con, ako._app(con, token))


def _title(con, a) -> str:
    """The program's name in the applicant's language, from the org's catalogue (never anyone's typed words)."""
    program = ako._needs(con, a)
    info = (program or {}).get("info", {}).get(a["lang"]) or (program or {}).get("info", {}).get("ru") or {}
    return " ".join(filter(None, (info.get("title"), info.get("sub"))))


def _invite(con, a) -> str:
    """My interview as a calendar invite, its meeting link inside and two alarms (a day and an hour before): the phone
    reminds even when our server is down. One UID per package and a SEQUENCE that only grows: a moved interview,
    opened again, moves the same event."""
    s = ako._found(one(con, "SELECT * FROM ako_slots WHERE id = ?", a["slot_id"]) if a["slot_id"] else None)
    org, lang = ako._org(con, a["org_id"]), a["lang"]
    words = texts.AKO_ICS[lang]
    teams = ako._teams(con, a["org_id"], s)
    utc = lambda ts: time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(ts))  # noqa: E731
    title = words["title"].format(program=_title(con, a), org=org["name"].get(lang) or org["name"]["ru"])
    lines = ["BEGIN:VEVENT", f"UID:ako{a['id']}@kbtu-app", f"SEQUENCE:{max(0, a['updated_at'] - a['created_at'])}", f"DTSTAMP:{utc(core.now())}",
             f"DTSTART:{utc(s['starts_at'])}", f"DTEND:{utc(s['starts_at'] + s['minutes'] * 60)}", "SUMMARY:" + _ics_text(title),
             "LOCATION:" + _ics_text(teams or "Microsoft Teams"), "DESCRIPTION:" + _ics_text(words["body"] + (f"\n{teams}" if teams else "")),
             *([f"URL:{teams}"] if teams else [])]
    for before in ("-P1D", "-PT1H"):
        lines += ["BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + _ics_text(title), f"TRIGGER:{before}", "END:VALARM"]
    return _calendar([*lines, "END:VEVENT"])


def _mac(what: str, a) -> str:
    """A link's signature, bound to the package's current secret: a new link (update_app newLink) stops the old
    one-tap invite and the old Telegram link with it."""
    d = hmac.new(ako.KEY, f"ako-{what}:{a['id']}:".encode() + bytes(a["token"]), hashlib.sha256).digest()[:16]
    return base64.urlsafe_b64encode(d).rstrip(b"=").decode()


def _reach(con, a, slot) -> dict:
    """view()'s ways to be reminded: the invite in one tap (a plain GET a phone hands to its calendar, no header to
    send), the bot's link (only while AKO_REMIND is on), and whether a chat already gets them."""
    return {"ics": f"/api/ako/ics/{a['id']}?s={_mac('ics', a)}" if slot else None,
            "telegram": f"https://t.me/{ako.BOT}?start=ako_{a['id']}_{_mac('tg', a)}" if ako.BOT else None,
            "linked": bool(one(con, "SELECT 1 FROM ako_chats WHERE app_id = ?", a["id"]))}


def signed_ics(con, aid: int, s: object) -> str:
    """The one-tap invite: its signature is the key, and opens nothing but the invite."""
    a = one(con, "SELECT * FROM ako_apps WHERE id = ?", aid) if ako._id(aid) else None
    if not (a and isinstance(s, str) and s.isascii() and hmac.compare_digest(s, _mac("ics", a))):
        raise ApiError("not_found")
    return _invite(con, a)


def bind(con, payload: str, chat: int) -> str | None:
    """/start ako_<id>_<signature>: this private chat gets the package's reminders. The first chat keeps them, so a
    forwarded link takes nothing over (a new link frees them). Returns the package's language, None: not bound."""
    _, aid, mac = (payload.split("_", 2) + ["", ""])[:3]
    if not ako.BOT or not aid.isdigit() or len(aid) > 15:
        return None
    with tx(con):
        a = one(con, "SELECT * FROM ako_apps WHERE id = ?", int(aid))
        if not a or not mac.isascii() or not hmac.compare_digest(mac, _mac("tg", a)) or a["status"] in ("accepted", "declined"):
            return None
        cur = one(con, "SELECT chat FROM ako_chats WHERE app_id = ?", a["id"])
        if cur and cur[0] != chat:
            return None
        con.execute("INSERT OR IGNORE INTO ako_chats (app_id, chat) VALUES (?, ?)", (a["id"], chat))
    return a["lang"]


def message(kind: str, lang: str, program: str, at: int, teams: str | None) -> tuple[str, list | None]:
    """A reminder in the bot (texts.BOT ako_*): the catalogue's program name and the time, the org's Teams link (Microsoft's
    hosts only, _meet) as the one button. BOT_WORDS.md lists the link."""
    text, button = texts.bot_message(lang, kind, program=program, when=texts.when(at, lang))
    return text, [[{"text": button, "url": teams}]] if button and teams else None


def due(con, mail: bool) -> list[dict]:
    """What goes now (AKO_REMIND on): a day's and an hour's reminders in their windows to the linked chat and the
    e-mail, and the invite by e-mail once per interview time. Each is claimed (claim) right before it goes. Only packages sent and undecided, and only their current time."""
    t = core.now()
    out: list[dict] = []
    with tx(con):
        for a in rows(con, """SELECT a.*, s.starts_at, s.teams, c.chat AS tg_chat FROM ako_apps a JOIN ako_slots s ON s.id = a.slot_id
                LEFT JOIN ako_chats c ON c.app_id = a.id WHERE a.status IN ('sent', 'review') AND s.starts_at > ?
                  AND ((? AND a.email != '') OR (c.chat IS NOT NULL AND s.starts_at <= ?))
                ORDER BY s.starts_at""", t, mail, t + ako.D1[0]):
            left = a["starts_at"] - t
            kinds = [k for k, (hi, lo) in (("d1", ako.D1), ("h1", ako.H1)) if lo < left <= hi]
            sends = [(k, "telegram") for k in kinds if a["tg_chat"] is not None]
            if mail and a["email"]:
                sends += [(k, "email") for k in kinds]
                if one(con, "SELECT COUNT(*) FROM ako_sends WHERE app_id = ? AND kind = 'booked' AND at > ?", a["id"], t - 86400)[0] < ako.INVITES_A_DAY:
                    sends.append(("booked", "email"))
                    last = one(con, "SELECT slot_at FROM ako_sends WHERE app_id = ? AND kind = 'booked' ORDER BY at DESC LIMIT 1", a["id"])
                    if last and last[0] != a["starts_at"]:  # moved back to a time invited before: the calendar holds the later one
                        con.execute("DELETE FROM ako_sends WHERE app_id = ? AND kind = 'booked' AND slot_at = ?", (a["id"], a["starts_at"]))
            teams, program = ako._teams(con, a["org_id"], a), None  # the row carries its slot's starts_at and teams
            for kind, channel in sends:
                if one(con, "SELECT 1 FROM ako_sends WHERE app_id = ? AND kind = ? AND channel = ? AND slot_at = ?",
                       a["id"], kind, channel, a["starts_at"]):
                    continue
                program = program if program is not None else _title(con, a)
                org = ako._org(con, a["org_id"])["name"]
                out.append({"app": a["id"], "kind": kind, "channel": channel, "slot": a["slot_id"], "at": a["starts_at"], "lang": a["lang"],
                            "org": org.get(a["lang"]) or org["ru"],
                            "to": a["tg_chat"] if channel == "telegram" else a["email"], "program": program, "teams": teams,
                            "ics": _invite(con, a) if kind == "booked" else None})
    return out


def claim(con, m: dict) -> bool:
    """One of due()'s, taken before it goes: a crash or a second worker never sends it twice, and one cut short leaves
    the rest of its round to the next."""
    return bool(con.execute("""INSERT OR IGNORE INTO ako_sends (app_id, kind, channel, slot_at, at)
        SELECT a.id, :kind, :channel, s.starts_at, :claimed_at
        FROM ako_apps a JOIN ako_slots s ON s.id = a.slot_id LEFT JOIN ako_chats c ON c.app_id = a.id
        WHERE a.id = :app AND a.status IN ('sent', 'review') AND s.id = :slot AND s.starts_at = :at
          AND CASE :channel WHEN 'telegram' THEN c.chat WHEN 'email' THEN a.email END = :recipient""",
        {**m, "claimed_at": core.now(), "recipient": m["to"]}).rowcount)


def sent(con, m: dict, error: str | None) -> None:
    """A send's end. error None: sent; "retry" (the network, a 429, a 5xx): the claim goes, the next round tries again
    inside the window; "blocked" (Telegram 403): the chat is forgotten; anything else: kept as why it never went."""
    with tx(con):
        key = (m["app"], m["kind"], m["channel"], m["at"])
        if error == "retry":
            con.execute("DELETE FROM ako_sends WHERE app_id = ? AND kind = ? AND channel = ? AND slot_at = ?", key)
            return
        con.execute("UPDATE ako_sends SET sent_at = ?, error = ? WHERE app_id = ? AND kind = ? AND channel = ? AND slot_at = ?",
                    (None if error else core.now(), error, *key))
        if error == "blocked":
            con.execute("DELETE FROM ako_chats WHERE app_id = ? AND chat = ?", (m["app"], m["to"]))


def preview(kind: str, lang: str) -> tuple[str, str | None, str | list]:
    """A reminder as its applicant gets it, with sample data (admin ako-preview: the owner's yes before any real send)."""
    if kind == "ako_linked":
        return (*texts.bot_message(lang, kind), "")
    p = json.loads(ako.DATA.read_text(encoding="utf-8"))["programs"][0][lang if lang in ako.LANGS else "ru"]
    text, keys = message(kind, lang, " ".join(filter(None, (p.get("title"), p.get("sub")))), core.now() + 86400,
                         "https://teams.microsoft.com/l/meetup-join/sample")
    return text, None, keys or ""
