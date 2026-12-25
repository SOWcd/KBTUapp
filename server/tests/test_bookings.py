"""KBTU's psychologist (bookings.py): the creator's flag, their page's free hours, one booking over a faked page, the
reminder alone kept (no copy of the database has it) and gone after the hour."""
from __future__ import annotations

import asyncio
import dataclasses
import json

import httpx
import pytest

from kbtu import bookings, db, outbox
from helpers import env, login, set_clock, tma  # noqa: F401  (env: the fixture)

NOW = 1765440000  # a whole hour, in seconds
SERVICE = {"service": [{"serviceId": "s", "staffMemberIds": ["a", "b"], "isHiddenFromCustomers": False, "isLocationOnline": True,
    "defaultDuration": "PT50M", "defaultPrice": 0, "defaultPriceType": "SERVICEDEFAULTPRICETYPES_NOT_SET",
    "bookingsCustomerInformationRequirements": {"name": "REQUIREMENT_LEVEL_REQUIRED", "phone": "REQUIREMENT_LEVEL_REQUIRED",
                                                "email": "REQUIREMENT_LEVEL_OPTIONAL", "notes": "REQUIREMENT_LEVEL_HIDDEN"},
    "bookingsSchedulingPolicy": {"timeSlotInterval": "PT1H", "minimumLeadTime": "PT2H", "maximumAdvance": "P10D"},
    "customQuestions": [{"questionGuid": "q", "required": True}]}]}
QUESTIONS = {"questions": [{"id": "q", "questionText": "Format", "answerOptions": ["Online", "Offline"]}, {"id": "x", "questionText": "?", "answerOptions": []}]}


def _iso(t: int) -> dict:
    return {"dateTime": bookings.datetime.fromtimestamp(t, bookings.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": "UTC"}


def _open(who: str, a: int, b: int, status: str = "AVAILABLE") -> dict:
    return {"staffId": who, "availabilityItems": [{"status": f"BOOKINGSAVAILABILITYSTATUS_{status}", "startDateTime": _iso(a), "endDateTime": _iso(b)}]}


def test_their_form_and_free_hours():
    form = bookings.read_form(SERVICE, QUESTIONS)
    assert form["questions"] == [{"id": "q", "text": "Format", "options": ["Online", "Offline"]}] and form["lead"] == 7200
    h = 3600
    free = bookings.read_free(form, [_open("a", NOW, NOW + 4 * h), _open("b", NOW + 3 * h, NOW + 4 * h),
                                     _open("b", NOW + 5 * h, NOW + 6 * h, "BUSY"), _open("a", NOW + 7 * h + 3000, NOW + 8 * h)], NOW)
    assert free == {NOW + 2 * h: ["a"], NOW + 3 * h: ["a", "b"]}
    s = {**SERVICE["service"][0], "bookingsCustomerInformationRequirements": {"notes": "REQUIREMENT_LEVEL_REQUIRED"}}
    with pytest.raises(ValueError):  # a field we don't ask
        bookings.read_form({"service": [s]}, QUESTIONS)
    with pytest.raises(ValueError):  # a question in free text
        bookings.read_form(SERVICE, {"questions": [{**QUESTIONS["questions"][0], "answerOptions": []}]})


@pytest.fixture
def page(monkeypatch):
    """Their page, faked: what it was sent, and what it answers next."""
    sent, says = [], {"status": 200, "json": {"appointment": {}}}

    def handle(req: httpx.Request) -> httpx.Response:
        sent.append(req)
        return httpx.Response(says["status"], json=says["json"])
    real = httpx.AsyncClient
    monkeypatch.setattr(bookings.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handle), **kw))
    monkeypatch.setattr(bookings, "_form", bookings.read_form(SERVICE, QUESTIONS))
    monkeypatch.setattr(bookings, "_free", {NOW + 10800: ["a"]})
    monkeypatch.setattr(bookings, "_free_at", bookings.time.monotonic())
    monkeypatch.setattr(bookings, "_tries", {})
    monkeypatch.setattr(bookings, "_failed_at", float("-inf"))
    set_clock(monkeypatch, lambda: NOW)
    return sent, says


BODY = {"at": NOW + 10800, "name": "Ann Testova", "phone": "+7 (701) 234-56-78", "email": "", "answers": {"q": "Offline"}, "code": "", "consent": bookings.CONSENT}


def test_booking(env, con, page, monkeypatch, tmp_path, caplog):
    c, cfg = env
    sent, says = page
    ann = login(c, 2, "ann")
    assert c.get("/api/slots", headers=tma(2)).status_code == 404 and "psych" not in c.get("/api/me", headers=tma(2)).json()  # the creator alone
    c.app.state.cfg = dataclasses.replace(cfg, psych="1")
    assert c.get("/api/me", headers=tma(2)).json()["psych"] is True
    got = c.get("/api/slots", headers=tma(2)).json()
    assert got["slots"] == [NOW + 10800] and got["name"] == "Ann Testov" and not sent
    post = lambda **x: c.post("/api/slots", headers=tma(2), json=BODY | x)  # noqa: E731
    assert post(consent="").status_code == 403 and post(answers={"q": "Maybe"}).status_code == 400
    assert post(at=NOW + 14400).json()["message"] == "taken" and not sent
    bookings._tries.clear()
    says.update(status=500, json={"message": "SelfServiceBookingEmailVerificationRequiredException"})
    assert post().json()["message"] == "code"
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = ?", (bookings.KIND,)).fetchone()
    bookings._tries.clear()
    for status, json_ in ((500, {"message": "?"}), (200, {})):  # it may be booked: never said so, nor that it is not
        says.update(status=status, json=json_)
        assert post().json()["message"] == "unsure"
        bookings._tries.clear()
        assert post().json()["message"] == "busy"  # held: no second hour over there until the claim lapses
        set_clock(monkeypatch, lambda: NOW + bookings.CLAIM)
        bookings.sweep(con)
        set_clock(monkeypatch, lambda: NOW)
        bookings._tries.clear()
    says.update(status=200, json={"appointment": {}})
    assert post().json() == {"booked": NOW + 10800}
    a = json.loads(sent[-1].content)["appointment"]
    assert a["staffMemberIds"] == ["a"] and a["customers"][0]["phone"] == "+77012345678"
    assert a["customers"][0]["answeredCustomQuestions"][0]["selectedOptions"] == ["1"]
    n = len(sent)
    assert post().json()["message"] == "booked" and len(sent) == n
    # kept: the account and the hour, nowhere else
    row = con.execute("SELECT * FROM bot_outbox WHERE kind = ?", (bookings.KIND,)).fetchone()
    assert (row["user_id"], row["ref"], row["payload"], row["send_after"]) == (ann["id"], f"sl:{NOW + 10800}", "{}", NOW + 7200)
    assert "Testova" not in caplog.text and "bookings" not in caplog.text
    db.copy(con, str(tmp_path / "copy.db"))
    new = db.connect(str(tmp_path / "copy.db"))
    assert not new.execute("SELECT 1 FROM bot_outbox WHERE kind = ?", (bookings.KIND,)).fetchone() and new.execute("SELECT 1 FROM users").fetchone()
    new.close()
    m = dict(row) | {"lang": "ru", "tg_id": 2}
    text, _, start = outbox._render(con, m)
    assert "\u043f\u0441\u0438\u0445" not in text.lower() and start == "slot"  # the button opens the booking; the link never names it
    assert c.get("/api/slots", headers=tma(2)).json() == {"booked": NOW + 10800}
    set_clock(monkeypatch, lambda: NOW + 10800)
    assert outbox._render(con, m) is None
    bookings.sweep(con)
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = ?", (bookings.KIND,)).fetchone()
    con.close()


def test_forget_and_a_lost_answer(env, con, page, monkeypatch):
    c, cfg = env
    login(c, 2, "ann")
    c.app.state.cfg = dataclasses.replace(cfg, psych="1")
    assert c.post("/api/slots", headers=tma(2), json=BODY).status_code == 200
    assert c.delete("/api/slots", headers=tma(2)).status_code == 204
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = ?", (bookings.KIND,)).fetchone()
    monkeypatch.setattr(bookings, "_free", {NOW + 10800: ["a"]})

    monkeypatch.setattr(bookings.httpx, "AsyncClient", lambda **kw: _Lost())
    r = c.post("/api/slots", headers=tma(2), json=BODY)
    assert r.status_code == 503 and r.json()["message"] == "unsure"
    # the answer that never came may be a booking: its claim stays, so a retry can't book a second hour, then lapses
    assert [r[0] for r in con.execute("SELECT ref FROM bot_outbox WHERE kind = ?", (bookings.KIND,))] == [f"sp:{NOW + bookings.CLAIM}"]
    assert c.delete("/api/slots", headers=tma(2)).status_code == 204
    bookings._tries.clear()
    r = c.post("/api/slots", headers=tma(2), json=BODY)
    assert (r.status_code, r.json()["message"]) == (429, "busy")
    set_clock(monkeypatch, lambda: NOW + bookings.CLAIM)
    bookings.sweep(con)
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = ?", (bookings.KIND,)).fetchone()
    con.close()


class _Lost:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        pass

    async def post(self, *a, **kw):
        raise httpx.ReadTimeout("x")


def test_cancelled_post_keeps_its_claim(env, con, page, monkeypatch):
    c, cfg = env
    uid = login(c, 2, "ann")["id"]
    c.app.state.cfg = dataclasses.replace(cfg, psych="1")
    v = bookings.Viewer(uid, "user", True)

    class Cancelled(_Lost):
        async def post(self, *a, **kw):
            raise asyncio.CancelledError

    monkeypatch.setattr(bookings.httpx, "AsyncClient", lambda **kw: Cancelled())
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(bookings.book(con, v, BODY))
    assert c.post("/api/slots", headers=tma(2), json=BODY).json()["message"] == "busy"


def test_account_move_during_post_keeps_claim_but_writes_no_reminder(env, con, page, monkeypatch):
    c, cfg = env
    uid = login(c, 2, "ann")["id"]
    c.app.state.cfg = dataclasses.replace(cfg, psych="1")

    class Moved(_Lost):
        async def post(self, *a, **kw):
            with db.connect(cfg.db_path) as moved:
                moved.execute("UPDATE users SET tg_id = 3 WHERE id = ?", (uid,))
            moved.close()
            return httpx.Response(200, json={"appointment": {}})

    monkeypatch.setattr(bookings.httpx, "AsyncClient", lambda **kw: Moved())
    r = c.post("/api/slots", headers=tma(2), json=BODY)
    assert (r.status_code, r.json()["message"]) == (403, "web_login")
    assert [r[0] for r in con.execute("SELECT ref FROM bot_outbox WHERE user_id = ? AND kind = ?", (uid, bookings.KIND))] == [f"sp:{NOW + bookings.CLAIM}"]


def test_one_booking_at_a_time_across_workers(env, con, page, monkeypatch):
    """Another worker's booking in flight (a second device): no second appointment over there; the claim is never a
    booking, never a message, and lapses by itself if its worker died."""
    c, cfg = env
    sent, _ = page
    ann = login(c, 2, "ann")
    c.app.state.cfg = dataclasses.replace(cfg, psych="1")
    claim = bookings._claim(con, ann["id"])  # what the other worker holds while their page answers
    r = c.post("/api/slots", headers=tma(2), json=BODY)
    assert (r.status_code, r.json()["message"]) == (429, "busy") and not sent
    assert c.get("/api/slots", headers=tma(2)).json()["slots"] == [NOW + 10800]  # not shown as booked
    m = dict(con.execute("SELECT * FROM bot_outbox WHERE ref = ?", (claim,)).fetchone()) | {"lang": "ru", "tg_id": 2}
    assert outbox._render(con, m) is None
    set_clock(monkeypatch, lambda: NOW + bookings.CLAIM)
    bookings.sweep(con)
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE ref = ?", (claim,)).fetchone()
    set_clock(monkeypatch, lambda: NOW)
    bookings._tries.clear()
    assert c.post("/api/slots", headers=tma(2), json=BODY).json() == {"booked": NOW + 10800} and len(sent) == 1
    assert [r[0] for r in con.execute("SELECT ref FROM bot_outbox WHERE kind = ?", (bookings.KIND,))] == [f"sl:{NOW + 10800}"]  # its claim let go
    r = c.post("/api/slots", headers=tma(2), json=BODY)
    assert (r.status_code, r.json()["message"]) == (409, "booked") and len(sent) == 1
    con.close()
