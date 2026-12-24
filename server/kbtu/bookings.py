"""A consultation with KBTU's psychological service, booked on its own public Microsoft Bookings page: the app shows
that page's free hours and fills its form in, with the same calls the page makes (no sign-in). Nothing about the
person is kept but the reminder: one bot_outbox row (KIND, the hour in its ref), dropped once the hour has passed
(sweep) and left out of the database's copies (db.copy). Never a name, an answer or an error's words in a log.

python -m kbtu.bookings: today's form, its free hours and the request a booking would send, for a made-up person,
without sending it."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import random
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone

import httpx

from . import db, logic
from .logic import core
from .logic.core import ApiError, Viewer, one
from .logic.oversight import _owner

PAGE = "https://outlook.office365.com/book/Bookings7@kbtu.kz/"
_BOX = "Bookings7@kbtu.kz"
_BASE = f"https://outlook.office365.com/BookingsService/api/V1/bookingBusinessesc2/{_BOX}"
_ZONE = "Qyzylorda Standard Time"  # the page's own time zone, UTC+5
CONSENT = "psy1"        # sent with each booking by the button under the consent line; not kept, as the booking isn't
KIND = db.UNCOPIED      # the reminder's bot_outbox kind; its words say "your appointment", never with whom
REMIND = 3600           # the reminder goes this long before the hour
FORM_FOR, FRESH, STALE = 3600, 60, 900  # seconds: their form is kept, free hours are new enough, are still shown while new ones load
PAUSE = 60              # after their page failed, the next try waits this long
CLAIM = 300             # a booking in flight holds its person's place this long (their page: up to 60 s a call, three calls)
# ponytail: a worker's own count; a cap across workers and by the day if one person's tries over workers ever matter
A_MINUTE = 4            # bookings one person may try in a minute
log = logging.getLogger(__name__)

_form: dict | None = None
_free: dict[int, list[str]] = {}    # an hour (unix seconds) -> the staff free then
_form_at = _free_at = _failed_at = float("-inf")
_loading: asyncio.Task | None = None
_tries: dict[int, list[float]] = {}


def on(con, mode: str, v: Viewer) -> bool:
    """PSYCH=1: every student; unset: the creator alone; 0: nobody."""
    return bool(v.student) and (mode == "1" or mode == "" and _owner(con, v))


# ------------------------------------------------------------ their page

def _span(iso: str) -> int:
    """PT50M, PT2H, P10D in seconds."""
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:\d+S)?)?", iso)
    if not m:
        raise ValueError("duration")
    d, h, mi = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60


def read_form(services: dict, questions: dict) -> dict:
    """What a booking needs, of their first open service. Raises once the form asks for something we can't fill in."""
    s = next(x for x in services["service"] if not x.get("isHiddenFromCustomers") and x["staffMemberIds"])
    need = s["bookingsCustomerInformationRequirements"]
    if any(need.get(k) == "REQUIREMENT_LEVEL_REQUIRED" for k in ("address", "notes", "guestEmails")):
        raise ValueError("form")
    rules, known = s["bookingsSchedulingPolicy"], {q["id"]: q for q in questions["questions"]}
    # a choice only: their question in free text ("what troubles you?") is one the policy doesn't name
    if any(q["required"] and not known[q["questionGuid"]].get("answerOptions") for q in s["customQuestions"]):
        raise ValueError("form")
    asked = [known[q["questionGuid"]] for q in s["customQuestions"] if q["required"]]
    return {"id": s["serviceId"], "staff": s["staffMemberIds"], "online": bool(s.get("isLocationOnline")),
            "price": s.get("defaultPrice"), "price_type": s.get("defaultPriceType"),
            "lasts": _span(s["defaultDuration"]), "step": _span(rules["timeSlotInterval"]),
            "lead": _span(rules["minimumLeadTime"]), "ahead": _span(rules["maximumAdvance"]),
            "email": need.get("email") == "REQUIREMENT_LEVEL_REQUIRED",
            "questions": [{"id": q["id"], "text": q["questionText"], "options": q["answerOptions"]} for q in asked]}


def read_free(form: dict, staff: list[dict], now: int) -> dict[int, list[str]]:
    """The starts a consultation fits in, each with who is free then. `staff`: their answer, asked in UTC."""
    ts = lambda x: int(datetime.fromisoformat(x["dateTime"]).replace(tzinfo=timezone.utc).timestamp())  # noqa: E731
    out: dict[int, set[str]] = {}
    for s in staff:
        for i in s["availabilityItems"]:
            if i["status"] != "BOOKINGSAVAILABILITYSTATUS_AVAILABLE":
                continue
            a = max(ts(i["startDateTime"]), now + form["lead"])
            a += -a % form["step"]
            while a + form["lasts"] <= ts(i["endDateTime"]) and a <= now + form["ahead"]:
                out.setdefault(a, set()).add(s["staffId"])
                a += form["step"]
    return {a: sorted(out[a]) for a in sorted(out)}


def payload(form: dict, at: int, staff: list[str], who: dict) -> dict:
    """The page's own request for one appointment."""
    local = lambda t: {"dateTime": (datetime.fromtimestamp(t, timezone.utc) + timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": _ZONE}  # noqa: E731
    answers = [{"customQuestion": {"id": q["id"], "questionText": q["text"], "answerOptions": q["options"],
                                   "answerInputType": "ANSWER_INPUT_TYPE_RADIO_BUTTON"},
                "answer": a, "isRequired": True, "selectedOptions": [str(q["options"].index(a))]}
               for q, a in zip(form["questions"], who["answers"])]
    return {"appointment": {
        "startTime": local(at), "endTime": local(at + form["lasts"]), "serviceId": form["id"], "staffMemberIds": [random.choice(staff)],
        "customers": [{"name": who["name"], "emailAddress": who["email"], "phone": who["phone"], "notes": "", "timeZone": _ZONE,
                       "answeredCustomQuestions": answers, "location": {"displayName": "", "address": {"street": "", "type": "Other"}},
                       "smsNotificationsEnabled": False, "instanceId": "", "price": form["price"], "priceType": form["price_type"]}],
        "isLocationOnline": form["online"], "smsNotificationsEnabled": False, "verificationCode": who["code"], "customerTimeZone": _ZONE,
        "trackingDataId": "", "bookingFormInfoList": [], "price": form["price"], "priceType": form["price_type"], "isAllDay": False,
        "additionalRecipients": [], **({"preferences": {"staffCandidates": staff}} if len(staff) > 1 else {})}}


async def _ask(http: httpx.AsyncClient, method: str, path: str, body: dict | None = None) -> dict:
    r = await http.request(method, f"{_BASE}/{path}", json=body, headers={"X-AnchorMailbox": _BOX})
    r.raise_for_status()
    return r.json()


async def _load() -> None:
    global _form, _form_at, _free, _free_at
    async with httpx.AsyncClient(timeout=60) as http:
        if _form is None or time.monotonic() - _form_at > FORM_FOR:
            _form = read_form(*await asyncio.gather(_ask(http, "POST", "services", {}), _ask(http, "GET", "customQuestions")))
            _form_at = time.monotonic()
        now = datetime.now(timezone.utc)
        utc = lambda t: {"dateTime": t.strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": "UTC"}  # noqa: E731
        got = await _ask(http, "POST", "GetStaffAvailability", {"serviceId": _form["id"], "staffIds": _form["staff"], "startDateTime": utc(now),
                                                                 "endDateTime": utc(now + timedelta(seconds=_form["ahead"]))})
        _free, _free_at = read_free(_form, got["staffAvailabilityResponse"], int(now.timestamp())), time.monotonic()


async def _hours() -> None:
    """Their free hours in _free: asked of them (about 20 s) when there are none newer than STALE, else asked again
    behind the answer. One load at a time in a worker."""
    global _loading, _form, _failed_at
    if time.monotonic() - _failed_at < PAUSE:
        raise ApiError("unavailable", "slots")
    age = time.monotonic() - _free_at
    if age > FRESH and (_loading is None or _loading.done()):
        _loading = asyncio.create_task(_load())
        _loading.add_done_callback(lambda t: t.cancelled() or t.exception())  # read: a background failure is no warning
    if age <= STALE:
        return
    try:
        await asyncio.shield(_loading)
    except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError, StopIteration, RuntimeError) as exc:
        log.warning("bookings: %s", type(exc).__name__)
        _form, _failed_at = None, time.monotonic()
        raise ApiError("unavailable", "slots") from None  # their page is down or changed: the app gives the link


# ------------------------------------------------------------ ours

def booked(con, uid: int) -> int | None:
    r = one(con, """SELECT ref FROM bot_outbox WHERE user_id = ? AND kind = ? AND ref LIKE 'sl:%'
            AND CAST(substr(ref, 4) AS INTEGER) > ?""",
            uid, KIND, core.now())
    return int(r["ref"][3:]) if r else None


def _claim(con, uid: int) -> str:
    """A booking in flight, held in the database (sp:<until>, the reminder's kind: in no copy) so a second one from
    another worker (a second device, a retry) can't book a second hour over there meanwhile. Its ref, to let go."""
    t = core.now()
    with db.tx(con):
        if one(con, "SELECT ref FROM bot_outbox WHERE user_id = ? AND kind = ? AND CAST(substr(ref, 4) AS INTEGER) > ?", uid, KIND, t):
            raise ApiError("conflict", "booked") if booked(con, uid) else ApiError("rate_limited", "busy")
        ref = f"sp:{t + CLAIM}"
        con.execute("INSERT OR REPLACE INTO bot_outbox (user_id, kind, ref, send_after) VALUES (?, ?, ?, ?)", (uid, KIND, ref, t + CLAIM))
    return ref


def forget(con, uid: int) -> None:
    with db.tx(con):
        con.execute("DELETE FROM bot_outbox WHERE user_id = ? AND kind = ? AND ref LIKE 'sl:%'", (uid, KIND))


def sweep(con) -> None:
    con.execute("DELETE FROM bot_outbox WHERE kind = ? AND CAST(substr(ref, 4) AS INTEGER) <= ?", (KIND, core.now()))


async def state(con, v: Viewer) -> dict:
    if at := booked(con, v.id):
        return {"booked": at}
    try:
        await _hours()
    except ApiError:
        return {"booked": None, "slots": None}  # not a 503: the app would ask again and again
    s = one(con, "SELECT first_name, last_name, phone, email FROM students WHERE user_id = ?", v.id)
    now = core.now()
    return {"booked": None, "slots": [a for a in _free if a >= now + _form["lead"]], "questions": _form["questions"], "needEmail": _form["email"],
            "name": f"{s['first_name']} {s['last_name']}", "phone": s["phone"] or "", "email": s["email"] or ""}


def _person(form: dict, body: dict) -> dict:
    """The form's answers as the person confirmed them."""
    text = lambda k, n: x.strip() if isinstance(x := body.get(k, ""), str) and len(x) <= n and x.isprintable() and not set(x) & set("<>") else None  # noqa: E731
    name, phone, email, code, answers = text("name", 100), text("phone", 30), text("email", 100), text("code", 10), body.get("answers")
    phone = re.sub(r"[\s()-]", "", phone or "")
    if not name or code is None or email is None or not re.fullmatch(r"\+?\d{10,15}", phone) \
            or (email or form["email"]) and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise ApiError("bad_input")
    if not isinstance(answers, dict):
        raise ApiError("bad_input")
    got = [answers.get(q["id"]) for q in form["questions"]]
    if not all(a in q["options"] for q, a in zip(form["questions"], got)):
        raise ApiError("bad_input")
    return {"name": name, "phone": phone, "email": email, "code": code, "answers": got}


async def book(con, v: Viewer, body: dict) -> dict:
    """One try, never repeated by itself: an answer that didn't come may still be a booking ("unsure")."""
    if body.get("consent") != CONSENT:
        raise ApiError("forbidden", "psy_consent")
    core.per_minute(_tries, v.id, A_MINUTE, time.monotonic())
    claim = _claim(con, v.id)
    keep = False
    try:
        await _hours()
        form, at = _form, body.get("at")
        who = _person(form, body)
        if type(at) is not int or at not in _free or at < core.now() + form["lead"]:
            raise ApiError("full", "taken")
        request = payload(form, at, _free[at], who)
        # The initial claim can have aged while waiting for the form. Renew it under the account guard before
        # sending. Once the POST may reach Microsoft, a missing answer can mean it booked.
        t = core.now()
        until = t + CLAIM
        pending = f"sp:{until}"
        with db.tx(con):
            if not con.execute("""UPDATE bot_outbox SET ref = ?, send_after = ? WHERE user_id = ? AND kind = ? AND ref = ?
                AND CAST(substr(ref, 4) AS INTEGER) > ?""", (pending, until, v.id, KIND, claim, t)).rowcount:
                raise ApiError("rate_limited", "busy")
        claim, keep = pending, True
        try:
            await _post(request, at)
        except ApiError as e:
            keep = e.message == "unsure"
            raise
        with contextlib.suppress(sqlite3.Error):  # the appointment is confirmed even if the reminder write fails
            with db.tx(con):
                if con.execute("DELETE FROM bot_outbox WHERE user_id = ? AND kind = ? AND ref = ?", (v.id, KIND, claim)).rowcount:
                    logic.notify(con, v.id, KIND, f"sl:{at}", after=at - REMIND)
        return {"booked": at}
    finally:
        if not keep:
            with contextlib.suppress(sqlite3.Error):  # abandoned claims expire even if this delete fails
                con.execute("DELETE FROM bot_outbox WHERE user_id = ? AND kind = ? AND ref = ?", (v.id, KIND, claim))


async def _post(request: dict, at: int) -> None:
    try:
        async with httpx.AsyncClient(timeout=60) as http:
            r = await http.post(f"{_BASE}/appointments", json=request, headers={"X-AnchorMailbox": _BOX})
        got = r.json()
    except (httpx.ConnectError, httpx.ConnectTimeout):
        raise ApiError("unavailable", "slots") from None
    except (httpx.HTTPError, ValueError):  # never logged: the line's time would be someone's booking
        raise ApiError("unavailable", "unsure") from None
    if not r.is_success:  # what they say first, whatever its status
        said = str(got.get("message", "")) if isinstance(got, dict) else ""
        if "OverBooking" in said:
            _free.pop(at, None)
            raise ApiError("full", "taken")
        if "EmailVerificationRequired" in said:  # they mailed a code
            raise ApiError("conflict", "code")
        if "InvalidCode" in said:
            raise ApiError("conflict", "code_bad")
        raise ApiError("unavailable", "unsure" if r.status_code >= 500 else "slots")
    if not (isinstance(got, dict) and isinstance(got.get("appointment"), dict)):
        raise ApiError("unavailable", "unsure")
    _free.pop(at, None)


if __name__ == "__main__":
    import json
    asyncio.run(_load())
    made_up = {"name": "Test Student", "phone": "+77000000000", "email": "", "code": "", "answers": [q["options"][0] for q in _form["questions"]]}
    print(json.dumps(_form, ensure_ascii=False, indent=1))
    print("free:", [datetime.fromtimestamp(a + 5 * 3600, timezone.utc).strftime("%a %d %b %H:%M") for a in _free])
    print("NOT SENT:", json.dumps(payload(_form, (a := next(iter(_free))), _free[a], made_up), ensure_ascii=False, indent=1))
