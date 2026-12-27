"""Paid events: Kaspi receipts, deadlines and the free-first seat."""
from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import sqlite3
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from kbtu import bot_dm, chores, config, db, logic, receipt, app as server, texts
from helpers import delete_now, env, INTAKE, it_club, login, _paid, set_clock, _shot, _status, tma, uid_of  # noqa: F401  (env: the fixture)


def test_paid_events(env):
    """Paid events: an official club's Vice+ sets the price and the Kaspi details; "Going" holds a seat for 30 min; the receipt
    turns it into a ticket at once; the same file twice is flagged and comes first for the organizer (and at the door);
    a rejected receipt ends the ticket and the seat goes on; the image is private; the details lock once someone paid;
    deleting my data deletes my receipts' images."""
    import io
    from pathlib import Path
    from PIL import Image
    c, cfg = env
    for uid, name in ((20, "pres"), (21, "head"), (10, "ali"), (11, "bob")):
        login(c, uid, name)
    con = db.connect(cfg.db_path)
    it_club(con, uid_of(con, 20))
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) SELECT 1, id, 'head', 0 FROM users WHERE tg_id = 21")
    start = int(time.time()) + 3600
    body = {"title": "Gala", "place": "Hall", "startsAt": start, "emoji": "laptop_3d", "color": "#3B6BFF", "seats": 1}
    paid = {**body, "price": 2000, "payToName": " Alikhan  S. ", "payPhone": "8 (707) 123-45-67"}
    assert c.post("/api/orgs/1/events", headers=tma(20), json=paid).json()["message"] == "price"      # a student initiative
    con.execute("UPDATE orgs SET official = 1 WHERE id = 1")
    assert c.post("/api/orgs/1/events", headers=tma(21), json=paid).json()["message"] == "price"      # a Head sets no prices
    assert c.post("/api/orgs/1/events", headers=tma(21), json={**body, "price": None}).status_code == 200  # free stays anyone's
    for bad in ({"price": 0}, {"price": "2000"}, {"price": True}, {"payToName": "A"}, {"payPhone": "12345"}):
        assert c.post("/api/orgs/1/events", headers=tma(20), json={**paid, **bad}).status_code == 400
    ev = c.post("/api/orgs/1/events", headers=tma(20), json=paid).json()
    assert (ev["price"], ev["payToName"], ev["payPhone"]) == (2000, "Alikhan S.", "+77071234567")
    eid = ev["id"]
    c.post(f"/api/events/{eid}/publish", headers=tma(20))

    held = c.post(f"/api/events/{eid}/registration", headers=tma(10), json={}).json()
    assert held["my"]["status"] == "hold" and held["my"]["ticketCode"] is None and held["taken"] == 1
    assert c.post(f"/api/events/{eid}/registration", headers=tma(11), json={}).json()["my"]["status"] == "waitlist"
    shot = io.BytesIO()
    Image.new("RGB", (600, 1200), (240, 240, 240)).save(shot, "PNG")
    assert c.post(f"/api/events/{eid}/receipt", headers=tma(11), content=shot.getvalue()).json()["error"] == "closed"  # no seat held
    assert c.post(f"/api/events/{eid}/receipt", headers=tma(10), content=b"%PDF-1.4").json()["message"] == "not_an_image"
    got = c.post(f"/api/events/{eid}/receipt", headers=tma(10), content=shot.getvalue()).json()
    assert got["my"]["status"] == "going" and got["my"]["ticketCode"] and got["my"]["receipt"] == "accepted"
    home = Path(cfg.db_path).parent
    assert list((home / "receipts").rglob("*.webp")) and not (home / "media").exists()                # private, never under /media

    att = c.get(f"/api/events/{eid}/attendees", headers=tma(20)).json()
    rid = att[0]["receipt"]["id"]
    assert att[0]["receipt"]["flags"] == ["ocr_unavailable"] and att[1]["receipt"] is None
    img = c.get(f"/api/receipts/{rid}/image", headers=tma(21))
    assert img.headers["content-type"] == "image/webp" and "no-store" in img.headers["cache-control"]
    assert c.get(f"/api/receipts/{rid}/image", headers=tma(10)).status_code == 200                     # the sender
    assert c.get(f"/api/receipts/{rid}/image", headers=tma(11)).status_code == 404                     # nobody else
    assert c.patch(f"/api/events/{eid}", headers=tma(20), json={**paid, "price": 3000}).json()["message"] == "paid"
    assert c.patch(f"/api/events/{eid}", headers=tma(21), json={**body, "title": "Gala night"}).status_code == 200  # absent keeps

    assert c.post(f"/api/receipts/{rid}/review", headers=tma(10), json={"reject": True, "why": "unclear"}).status_code == 403
    assert c.post(f"/api/receipts/{rid}/review", headers=tma(21), json={"reject": True, "why": "unclear"}).status_code == 204
    mine = c.get(f"/api/events/{eid}", headers=tma(10)).json()["my"]
    assert (mine["status"], mine["cancelReason"], mine["ticketCode"]) == ("cancelled", "receipt_rejected", None)
    assert c.get(f"/api/events/{eid}", headers=tma(11)).json()["my"]["status"] == "hold"               # the waitlist moves
    assert {"receipt_rejected", "seat_hold"} <= {k for (k,) in con.execute("SELECT kind FROM bot_outbox")}

    ticket = c.post(f"/api/events/{eid}/receipt", headers=tma(11), content=shot.getvalue()).json()["my"]["ticketCode"]
    att = c.get(f"/api/events/{eid}/attendees", headers=tma(20)).json()
    assert att[0]["receipt"]["flags"] == ["duplicate", "ocr_unavailable"] and not att[0]["receipt"]["reviewed"]
    assert c.post(f"/api/events/{eid}/door-open", headers=tma(20)).status_code == 200
    held = c.post(f"/api/events/{eid}/checkin", headers=tma(20), json={"code": ticket}).json()      # warned before admission
    assert held["result"] == "flagged" and held["came"] == 0
    assert c.post(f"/api/events/{eid}/checkin", headers=tma(20), json={"code": ticket, "admit": True}).json()["flagged"] is True
    c.post(f"/api/receipts/{att[0]['receipt']['id']}/review", headers=tma(20), json={"reject": False})
    assert c.get(f"/api/events/{eid}/attendees", headers=tma(20)).json()[0]["receipt"]["reviewed"] is True

    con.execute("UPDATE events SET starts_at = ?, ends_at = NULL WHERE id = ?", (int(time.time()) - logic.NO_END - 3600, eid))  # a paid ticket ahead makes it wait (H2)
    for uid, name in ((11, "bob"), (10, "ali")):  # the same image: it goes when the last receipt using it does
        assert list((home / "receipts").rglob("*.webp"))
        assert delete_now(c, cfg, tma(uid)) is None
    assert not list((home / "receipts").rglob("*.*"))


def test_receipt_reading(env, monkeypatch):
    """Kaspi's PDF is taken like a screenshot (in the app and by the bot); what OCR reads off a receipt
    becomes the organizer's flags, never a rejection: a smaller sum, another recipient (Tesseract reads a Latin name
    with Russian shapes), a receipt older than the event, the same receipt number again, nothing readable."""
    import io
    import pypdfium2 as pdfium
    look = lambda name: name.translate(receipt._LOOK)  # noqa: E731  (a Latin name as Tesseract's Russian model reads it)
    arman, aigerim = "\u0410\u0440\u043c\u0430\u043d \u0410.", "\u0410\u0439\u0433\u0435\u0440\u0456\u043c \u0421."  # in Cyrillic
    ru = f"(a)\nTransfer completed\n2 000T\n{look('Arman A.')}\nType Transfer...\nNo 12345678901234\n5678\nDate and time 05.10.2026 14:56\n" \
         "in Astana\nFee 0T\nSender Ivanov I.I.\nFrom Kaspi Gold"   # the fields by shape: labels may be Russian or Kazakh
    assert receipt.parse(ru) == {"amount": 2000, "recipient": look("Arman A."), "no": "123456789012345678",
                                 "paid_at": 1791194160, "sender": "Ivanov I.I."}       # 2026-10-05 14:56 in Astana
    kk = f"Transfer done\n1 500 \u20b8\n{aigerim}\nReceipt No 987654321098765432\nDate 01.10.2026 9:05\nSender Serikova A.\nFrom Kaspi Gold"
    assert receipt.parse(kk) == {"amount": 1500, "recipient": aigerim, "no": "987654321098765432", "paid_at": 1790827500, "sender": "Serikova A."}
    assert receipt.parse("a photo of a cat") == {}
    for printed, typed, same in ((look("Arman A."), "Arman A.", True), (look("Arman A."), arman, True), (arman, "Arman A.", True),
                                 (aigerim, "Aigerim S.", True), (look("Arman A."), "Arman B.", False), (look("Aisha N."), "Arman A.", False)):
        assert receipt.same_person(printed, typed) is same, (printed, typed)
    sukhrab = "\u0421\u0443\u0445\u0440\u0430\u0431"  # typed without the initial (the owner's own event): the first names
    for printed, typed, same in ((sukhrab + " \u041d.", sukhrab, True), (sukhrab + " \u041d.", "Sukhrab", True), (look("Arman A."), "Arman", True),
                                 (look("Aisha N."), "Arman", False)):
        assert receipt.same_person(printed, typed) is same, (printed, typed)

    c, cfg = env
    for uid, name in ((20, "pres"), (10, "ali"), (11, "bob"), (12, "cat")):
        login(c, uid, name)
    con = db.connect(cfg.db_path)
    it_club(con, uid_of(con, 20), official=1)
    ev = c.post("/api/orgs/1/events", headers=tma(20), json={"title": "Gala", "place": "Hall", "startsAt": int(time.time()) + 3600, "emoji": "laptop_3d",
                                                             "color": "#3B6BFF", "seats": 5, "price": 2000, "payToName": "Arman A.", "payPhone": "87071234567"}).json()
    eid = ev["id"]
    c.post(f"/api/events/{eid}/publish", headers=tma(20))
    made = con.execute("SELECT created_at FROM events WHERE id = ?", (eid,)).fetchone()[0]

    def pdf(w: int) -> bytes:  # a real PDF (a blank page): what Kaspi's "Share" hands over
        d, out = pdfium.PdfDocument.new(), io.BytesIO()
        d.new_page(w, 700)
        d.save(out)
        return out.getvalue()

    seen = []
    def fake(fields):
        def read(im):
            seen.append(im.size)
            return fields
        monkeypatch.setattr(receipt, "read", read)

    fake({"bank": "kaspi", "amount": 1500, "no": "123456789012345678", "recipient": look("Aisha N."), "paid_at": made - 86400, "sender": "Ivanov I.I."})
    c.post(f"/api/events/{eid}/registration", headers=tma(10), json={})
    pay = lambda uid: (lambda d: (d["payToName"], d["payPhone"]))(c.get(f"/api/events/{eid}", headers=tma(uid)).json())  # noqa: E731
    assert pay(11) == (None, None)                                         # no seat: the treasurer's Kaspi phone stays hidden
    assert pay(10) == pay(20) == ("Arman A.", "+77071234567")              # the one paying and the club see it
    mine = c.post(f"/api/events/{eid}/receipt", headers=tma(10), content=pdf(500)).json()["my"]
    assert mine["status"] == "going" and mine["receiptFlags"] == ["amount_short", "recipient_mismatch", "too_early"]  # the student sees it too
    assert pay(10) == ("Arman A.", "+77071234567") and pay(11) == (None, None)   # still his after the seat is taken
    assert seen[-1][:2] == (500 * 4, 700 * 4)  # the page, read at 288 dpi (pdfpages' 4x cap)
    got = {a["fullName"]: a["receipt"] for a in c.get(f"/api/events/{eid}/attendees", headers=tma(20)).json()}["Testov Ali"]
    assert got["flags"] == ["amount_short", "recipient_mismatch", "too_early"]
    assert (got["amount"], got["sender"], got["no"], got["paidAt"]) == (1500, "Ivanov I.I.", "123456789012345678", made - 86400)
    assert {x["id"]: x["toCheck"] for x in c.get("/api/orgs/1/events", headers=tma(20)).json()}[eid] == 1  # Studio's "receipts to check"

    # the bot: a PDF sent to it goes to bob's only seat on hold; the number came before, the rest is fine
    class Http:
        def __init__(self):
            self.posts = []
        async def get(self, url, params=None, **kw):
            r = type("R", (), {})()
            r.json = lambda: {"ok": True, "result": {"file_path": "documents/r.pdf"}}
            r.content = pdf(501)
            return r
        async def post(self, url, json=None, **kw):
            self.posts.append((url.rsplit("/", 1)[1], json))
            return httpx.Response(200, json={"ok": True})
    http = Http()
    doc = lambda uid, mid: {"message_id": mid, "chat": {"id": uid, "type": "private"}, "from": {"id": uid}, "date": int(time.time()),  # noqa: E731
                            "document": {"file_id": f"f{mid}", "mime_type": "application/pdf", "file_size": 900}}
    fake({"bank": "kaspi", "amount": 2000, "no": "123456789012345678", "recipient": look("Arman A."), "paid_at": made + 60})
    assert texts.bot_message("ru", "receipt_none")[0] in asyncio.run(bot_dm._receipt(cfg, http, con, doc(11, 1)))["text"]  # no seat held yet
    c.post(f"/api/events/{eid}/registration", headers=tma(11), json={})
    answer = asyncio.run(bot_dm._receipt(cfg, http, con, doc(11, 2)))
    assert "Gala" in answer["text"] and answer["reply_markup"]["inline_keyboard"][0][0]["url"].endswith(f"startapp=tk_{eid}")
    assert texts.receipt_why("ru", ["duplicate"]) in answer["text"]  # looks wrong: said at once, the ticket stays
    assert c.get(f"/api/events/{eid}", headers=tma(11)).json()["my"]["status"] == "going"
    got = {a["fullName"]: a["receipt"] for a in c.get(f"/api/events/{eid}/attendees", headers=tma(20)).json()}
    assert got["Testov Bob"]["flags"] == ["duplicate"]
    assert con.execute("SELECT via FROM receipts ORDER BY id DESC").fetchone()[0] == "bot"

    # two seats on hold: the bot asks which, and the tap finds the file in the message its buttons answer
    ev2 = c.post("/api/orgs/1/events", headers=tma(20), json={"seats": None, "title": "Quiz", "place": "305", "startsAt": int(time.time()) + 7200, "emoji": "laptop_3d",
                                                              "color": "#3B6BFF", "price": 500, "payToName": "Arman A.", "payPhone": "87071234567"}).json()
    c.post(f"/api/events/{ev2['id']}/publish", headers=tma(20))
    for e in (eid, ev2["id"]):
        c.post(f"/api/events/{e}/registration", headers=tma(12), json={})
    ask = asyncio.run(bot_dm._receipt(cfg, http, con, doc(12, 3)))
    assert ask["reply_parameters"] == {"message_id": 3} and len(ask["reply_markup"]["inline_keyboard"]) == 2
    fake({})                                                                           # read, but nothing there: not a receipt (a selfie)
    tap = {"id": "q", "from": {"id": 12}, "data": f"rc:{ev2['id']}", "message": {"message_id": 4, "chat": {"id": 12}, "reply_to_message": doc(12, 3)}}
    asyncio.run(bot_dm._tapped(cfg, http, con, tap))
    assert texts.bot_message("ru", "receipt_not")[0] in http.posts[1][1]["text"]
    assert c.get(f"/api/events/{ev2['id']}", headers=tma(12)).json()["my"]["status"] == "hold"  # refused, nothing kept
    assert c.post(f"/api/events/{ev2['id']}/receipt", headers=tma(12), content=pdf(505)).json()["message"] == "not_receipt"
    fake({"bank": "kaspi", "amount": 500, "no": "777000111222333444", "recipient": look("Arman A."), "paid_at": made + 60})
    http.posts.clear()
    asyncio.run(bot_dm._tapped(cfg, http, con, tap))
    assert [m for m, _ in http.posts] == ["answerCallbackQuery", "editMessageText"] and "Quiz" in http.posts[1][1]["text"]
    assert c.get(f"/api/events/{ev2['id']}", headers=tma(12)).json()["my"]["status"] == "going"
    assert c.get(f"/api/events/{eid}", headers=tma(12)).json()["my"]["status"] == "hold"  # the other one still waits

    # another file replaces a receipt nobody looked at: twice the price pays for two (no flag), 1.5 times doesn't
    rows_of = lambda: con.execute("SELECT COUNT(*) FROM receipts c JOIN registrations r ON r.id = c.registration_id WHERE r.user_id = (SELECT id FROM users WHERE tg_id = 10)").fetchone()[0]  # noqa: E731
    fake({"bank": "kaspi", "amount": 4000, "no": "555000111222333444", "recipient": look("Arman A."), "paid_at": made + 60})
    assert c.post(f"/api/events/{eid}/receipt", headers=tma(10), content=pdf(502)).json()["my"]["receiptFlags"] == [] and rows_of() == 1
    fake({"bank": "kaspi", "amount": 3000, "no": "555000111222333445", "recipient": look("Arman A."), "paid_at": made + 60})
    assert c.post(f"/api/events/{eid}/receipt", headers=tma(10), content=pdf(503)).json()["my"]["receiptFlags"] == ["amount_over"]
    got = {a["fullName"]: a["receipt"] for a in c.get(f"/api/events/{eid}/attendees", headers=tma(20)).json()}["Testov Ali"]
    assert got["flags"] == ["amount_over", "resent"] and got["amount"] == 3000 and rows_of() == 1
    assert c.post(f"/api/receipts/{got['id']}/review", headers=tma(20), json={"reject": False}).status_code < 300
    assert c.get(f"/api/events/{eid}", headers=tma(10)).json()["my"]["receiptFlags"] == []           # looked at: settled
    assert c.post(f"/api/events/{eid}/receipt", headers=tma(10), content=pdf(504)).status_code >= 400  # and no longer replaceable


def test_original_phone_receipt_body_limit(env, monkeypatch):
    import io
    from PIL import Image
    from kbtu import media

    c, cfg = env
    _, eid = _paid(c, cfg)
    monkeypatch.setattr(receipt, "read", lambda _: {"amount": 2000})
    assert c.post(f"/api/events/{eid}/registration", headers=tma(10), json={}).json()["my"]["status"] == "hold"
    url = f"/api/events/{eid}/receipt"

    # The file body can arrive with or without Content-Length. Either oversize failure leaves the hold usable.
    for body in (b"\0" * (receipt.MAX_UPLOAD_BYTES + 1), iter((b"\0" * receipt.MAX_UPLOAD_BYTES, b"\0"))):
        rejected = c.post(url, headers=tma(10), content=body)
        assert rejected.status_code == 400 and rejected.json()["message"] == "too_big"
    assert _status(c, eid, 10) == "hold"

    jpg = io.BytesIO()
    Image.effect_noise((6000, 4000), 80).save(jpg, "JPEG", quality=92)
    assert media.MAX_BYTES < jpg.tell() <= receipt.MAX_UPLOAD_BYTES
    r = c.post(url, headers={**tma(10), "Content-Type": "application/octet-stream"}, content=jpg.getvalue())
    assert r.status_code == 200 and r.json()["my"]["status"] == "going"


def test_original_heic_receipt_keeps_ocr_and_file_private(env, monkeypatch):
    import hashlib
    import io

    from PIL import Image
    from pillow_heif import from_pillow

    c, cfg = env
    con, eid = _paid(c, cfg)
    assert c.post(f"/api/events/{eid}/registration", headers=tma(10), json={}).json()["my"]["status"] == "hold"
    url = f"/api/events/{eid}/receipt"
    headers = {**tma(10), "Content-Type": "application/octet-stream"}
    broken = c.post(url, headers=headers, content=b"\0\0\0\x18ftypheic\0\0\0\0heicmif1")
    assert broken.status_code == 400 and broken.json()["message"] == "not_an_image"

    def read(im):
        assert im.size == (2000, 3000) and im.mode == "RGB"
        return {"amount": 2000}

    monkeypatch.setattr(receipt, "read", read)
    out = io.BytesIO()
    from_pillow(Image.new("RGB", (4000, 6000), "white")).save(out, tile_size=512)
    data = out.getvalue()
    r = c.post(url, headers=headers, content=data)
    assert r.status_code == 200 and r.json()["my"]["status"] == "going"
    stored = con.execute("SELECT c.id, f.sha256 FROM receipts c JOIN files f ON f.id = c.file_id").fetchone()
    assert stored["sha256"] == hashlib.sha256(data).hexdigest()
    private = f"/api/receipts/{stored['id']}/image"
    assert c.get(private, headers=tma(11)).status_code == 404
    img = c.get(private, headers=tma(10))
    assert img.headers["content-type"] == "image/webp" and img.headers["cache-control"] == "private, no-store"


def test_deadline_and_free_first(env):
    """A registration deadline closes "Going" (NULL: open until the start); a paid event's first N 1st-year students
    come free: going at once, no hold, no receipt; the waitlist hands a freed free seat to the next 1st-year; the
    number can change after receipts are in, the payment details can't."""
    import io
    from PIL import Image
    c, cfg = env
    for uid, name in ((20, "pres"), (21, "head"), (10, "ann"), (11, "bob"), (12, "cat"), (13, "dan"), (14, "eve")):
        login(c, uid, name)
    con = db.connect(cfg.db_path)
    it_club(con, uid_of(con, 20), official=1)
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) SELECT 1, id, 'head', 0 FROM users WHERE tg_id = 21")
    con.execute("UPDATE students SET course = 1, student_id = printf('%02dB%07d', ?, user_id) WHERE user_id IN (SELECT id FROM users WHERE tg_id IN (10, 11, 13))",
                (INTAKE % 100,))  # ann, bob, dan: this year's intake (the ID says the year, audit M3)
    con.execute("UPDATE students SET ms_oid = 'oid' || user_id, ms_profile = json_object('employeeId', student_id)")
    con.execute("UPDATE students SET course = 2 WHERE user_id = (SELECT id FROM users WHERE tg_id = 12)")
    start = int(time.time()) + 7200
    body = {"title": "Gala", "place": "Hall", "startsAt": start, "emoji": "laptop_3d", "color": "#3B6BFF", "seats": 3,
            "price": 2000, "payToName": "Alikhan S.", "payPhone": "87071234567", "freeFirst": 1, "regUntil": start - 600}
    for bad in ({"regUntil": start + 1}, {"regUntil": "soon"}, {"freeFirst": "5"}, {"freeFirst": True}, {"freeFirst": 5001}):
        assert c.post("/api/orgs/1/events", headers=tma(20), json={**body, **bad}).status_code == 400
    assert c.post("/api/orgs/1/events", headers=tma(21), json=body).json()["message"] == "price"           # Vice+ only
    free = c.post("/api/orgs/1/events", headers=tma(21), json={**body, "price": None, "freeFirst": 5}).json()
    assert free["freeFirst"] is None and free["regUntil"] == start - 600                                   # no price, no quota
    ev = c.post("/api/orgs/1/events", headers=tma(20), json=body).json()
    eid = ev["id"]
    assert (ev["freeFirst"], ev["freeLeft"], ev["regUntil"]) == (1, 1, start - 600)
    c.post(f"/api/events/{eid}/publish", headers=tma(20))

    ann = c.post(f"/api/events/{eid}/registration", headers=tma(10), json={}).json()                      # 1st year: free
    assert (ann["my"]["status"], ann["my"]["free"], bool(ann["my"]["ticketCode"]), ann["freeLeft"]) == ("going", True, True, 0)
    bob = c.post(f"/api/events/{eid}/registration", headers=tma(11), json={}).json()                      # 1st year, none left
    assert (bob["my"]["status"], bob["my"]["free"]) == ("hold", False)
    assert c.post(f"/api/events/{eid}/registration", headers=tma(12), json={}).json()["my"]["status"] == "hold"  # 2nd year pays
    assert c.post(f"/api/events/{eid}/registration", headers=tma(13), json={}).json()["my"]["status"] == "waitlist"
    att = {a["fullName"]: a for a in c.get(f"/api/events/{eid}/attendees", headers=tma(20)).json()}
    assert att["Testov Ann"]["free"] and not att["Testov Bob"]["free"]

    assert c.delete(f"/api/events/{eid}/registration", headers=tma(10)).status_code == 200                 # ann gives it back
    dan = c.get(f"/api/events/{eid}", headers=tma(13)).json()
    assert (dan["my"]["status"], dan["my"]["free"], dan["freeLeft"]) == ("going", True, 0)                 # the next 1st-year
    assert any(k == "seat_free" and r.startswith(f"event:{eid}:") for k, r in con.execute("SELECT kind, ref FROM bot_outbox"))  # one per promotion

    shot = io.BytesIO()
    Image.new("RGB", (600, 1200), (240, 240, 240)).save(shot, "PNG")
    assert c.post(f"/api/events/{eid}/receipt", headers=tma(11), content=shot.getvalue()).json()["my"]["status"] == "going"
    assert c.patch(f"/api/events/{eid}", headers=tma(20), json={**body, "freeFirst": 2}).json()["freeLeft"] == 1  # still changes
    assert c.patch(f"/api/events/{eid}", headers=tma(20), json={**body, "freeFirst": 2, "price": 2500}).json()["message"] == "paid"
    assert c.patch(f"/api/events/{eid}", headers=tma(21), json={**body, "freeFirst": 2, "title": "Gala night"}).status_code == 200

    login(c, 15, "fay")                                                                                    # a 1st-year master pays
    con.execute("UPDATE students SET course = 1, student_id = printf('%02dM%07d', ?, user_id) WHERE user_id = (SELECT id FROM users WHERE tg_id = 15)",
                (INTAKE % 100,))
    con.execute("UPDATE events SET seats = 10 WHERE id = ?", (eid,))
    fay = c.post(f"/api/events/{eid}/registration", headers=tma(15), json={}).json()
    assert (fay["my"]["status"], fay["my"]["free"], fay["freeLeft"]) == ("hold", False, 1)

    con.execute("UPDATE events SET reg_until = ? WHERE id = ?", (int(time.time()) - 1, eid))
    late = c.post(f"/api/events/{eid}/registration", headers=tma(14), json={}).json()
    assert (late["error"], late["message"]) == ("closed", "deadline")


def test_free_first_needs_a_new_ms_account(env, con):
    """A typed number alone never earns a free seat. A configured intake date can corroborate the course."""
    c, cfg = env
    for uid, name in ((20, "pres"), (10, "old"), (11, "new"), (12, "unk"), (13, "nodate")):
        login(c, uid, name)
    it_club(con, uid_of(con, 20), official=1)
    con.execute("UPDATE students SET course = 1, student_id = printf('%02dB%07d', ?, user_id) WHERE user_id IN (SELECT id FROM users WHERE tg_id IN (10, 11, 12, 13))",
                (INTAKE % 100,))
    for tg, prof in ((10, {"id": "x", "createdDateTime": f"{INTAKE}-05-31T23:59:59Z"}),   # a day before the intake's summer
                     (11, {"id": "x", "createdDateTime": f"{INTAKE}-06-01T00:00:00Z"}),   # the cutoff itself
                     (12, None), (13, {"id": "x"})):                                       # never signed in / no date
        con.execute("UPDATE students SET manual = 0, ms_oid = ?, ms_profile = ? WHERE user_id = (SELECT id FROM users WHERE tg_id = ?)",
                    (f"oid{tg}", prof and json.dumps(prof), tg))
    me = lambda: [c.get("/api/me", headers=tma(t)).json()["student"]["freeFirst"] for t in (10, 11, 12, 13)]  # noqa: E731
    assert me() == [False] * 4  # no configured intake date or corroborated directory ID
    with pytest.raises(SystemExit):
        config._month_day("6-1")
    c = TestClient(server.create(dataclasses.replace(cfg, admins=frozenset({20}), ms_age_cutoff=config._month_day("06-01"))))
    st = c.get("/api/admin/stats", headers=tma(20)).json()
    assert (st["msCutoff"], st["msMonths"][f"{INTAKE}-05"], st["msMonths"][f"{INTAKE}-06"], st["msMonths"][""] >= 2) == ("06-01", 1, 1, True)
    assert me() == [False, True, False, False]
    start = int(time.time()) + 7200
    eid = c.post("/api/orgs/1/events", headers=tma(20), json={"title": "Gala", "place": "Hall", "startsAt": start, "emoji": "laptop_3d",
                 "color": "#3B6BFF", "seats": 10, "price": 2000, "payToName": "Alikhan S.", "payPhone": "87071234567", "freeFirst": 5}).json()["id"]
    c.post(f"/api/events/{eid}/publish", headers=tma(20))
    got = [c.post(f"/api/events/{eid}/registration", headers=tma(t), json={}).json()["my"] for t in (10, 11, 12, 13)]
    assert [(m["status"], m["free"]) for m in got] == [("hold", False), ("going", True), ("hold", False), ("hold", False)]
    logic.core.MS_AGE_CUTOFF = None  # a module global (app.py sets it): not into the next test


def test_free_first_in_august(env, con, monkeypatch):
    """Late August 2027: the coming intake (27B, IDs handed out in August) are first-years already, as course_of says;
    so is the year just ending (26B); an older ID never is, course 1 or not."""
    c, _ = env
    for uid, name in ((10, "new"), (11, "cur"), (12, "old")):
        login(c, uid, name)
    for tg, sid in ((10, "27B0000010"), (11, "26B0000011"), (12, "25B0000012")):
        con.execute("""UPDATE students SET course = 1, student_id = ?, manual = 0, ms_oid = ?, ms_profile = json_object('employeeId', ?)
                       WHERE user_id = (SELECT id FROM users WHERE tg_id = ?)""", (sid, f"oid{tg}", sid, tg))
    set_clock(monkeypatch, lambda: 1818990000)  # 2027-08-23 (Almaty)
    assert logic.core.academic_year() == 2026 and logic.core.course_of("27B0000010") == 1
    assert [logic.core.first_year_free(con, uid_of(con, t)) for t in (10, 11, 12)] == [True, True, False]
    set_clock(monkeypatch, lambda: 1820000000)  # 2027-09-04: the year turned, 26B are second-years now
    assert [logic.core.first_year_free(con, uid_of(con, t)) for t in (10, 11, 12)] == [True, False, False]


def test_cancelled_event_promotes_waitlist_into_hold(env):
    """A cancelled event: someone leaving must not hand the waitlist a "pay within 30 min" seat (promote() ignores status)."""
    c, cfg = env
    con, eid = _paid(c, cfg)
    assert c.post(f"/api/events/{eid}/registration", headers=tma(10), json={}).json()["my"]["status"] == "hold"
    assert c.post(f"/api/events/{eid}/registration", headers=tma(11), json={}).json()["my"]["status"] == "waitlist"
    assert c.post(f"/api/events/{eid}/cancel", headers=tma(20)).json()["status"] == "cancelled"
    c.delete(f"/api/events/{eid}/registration", headers=tma(10))
    assert _status(c, eid, 11) == "waitlist"
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind IN ('seat_hold', 'seat_free')").fetchone()


def test_cancelled_event_takes_no_receipt(env):
    """A hold on an event cancelled since: the receipt must not turn it into a ticket (_receipt_slot ignores status)."""
    c, cfg = env
    con, eid = _paid(c, cfg)
    c.post(f"/api/events/{eid}/registration", headers=tma(10), json={})
    c.post(f"/api/events/{eid}/cancel", headers=tma(20))
    r = c.post(f"/api/events/{eid}/receipt", headers=tma(10), content=_shot()).json()
    assert r.get("error") == "closed", r.get("my")


def test_hold_after_event_is_over(env, monkeypatch):
    """An expired hold swept after the event ended: the waitlist must not get a seat to pay for, nor a ticket for it."""
    c, cfg = env
    t0 = int(time.time())
    clock = [t0]
    set_clock(monkeypatch, lambda: clock[0])
    con, eid = _paid(c, cfg, start_in=600, length=3600)
    c.post(f"/api/events/{eid}/registration", headers=tma(10), json={})   # hold until t0 + 30 min
    c.post(f"/api/events/{eid}/registration", headers=tma(11), json={})   # waitlist
    clock[0] = t0 + 600 + 3600 + 60                                         # the event is over; nobody looked meanwhile
    assert _status(c, eid, 11) != "hold"
    assert c.post(f"/api/events/{eid}/receipt", headers=tma(11), content=_shot()).json().get("error") == "closed"


def test_hold_expired_while_receipt_was_read(env, monkeypatch):
    """The hold runs out while the receipt is read (OCR waits its turn): add_receipt must refuse it (the app says so and
    drops the file), not give a ticket to the expired hold while the waitlisted person keeps waiting."""
    c, cfg = env
    t0 = int(time.time())
    clock = [t0]
    set_clock(monkeypatch, lambda: clock[0])
    con, eid = _paid(c, cfg)
    c.post(f"/api/events/{eid}/registration", headers=tma(10), json={})
    c.post(f"/api/events/{eid}/registration", headers=tma(11), json={})
    take = receipt.take

    def slow(data, root):
        clock[0] = t0 + logic.core.HOLD + 60
        return take(data, root)
    monkeypatch.setattr(receipt, "take", slow)
    r = c.post(f"/api/events/{eid}/receipt", headers=tma(10), content=_shot()).json()
    assert r.get("error") == "closed", r.get("my")


def test_receipt_without_number_is_flagged(env, monkeypatch):
    """OCR read a sum but no receipt number (a cropped or re-saved screenshot): the duplicate check can't run, so the
    organizer must see it ('unreadable' exists in the schema, the bot's texts and the app's strings, but is never set).
    As it is, one receipt shown twice, re-saved, passes clean for a second ticket."""
    c, cfg = env
    con, eid = _paid(c, cfg, seats=5)
    monkeypatch.setattr(receipt, "read", lambda im: {"amount": 2000})
    for uid, shade in ((10, 240), (11, 241)):  # the same receipt, re-saved: other bytes
        c.post(f"/api/events/{eid}/registration", headers=tma(uid), json={})
        mine = c.post(f"/api/events/{eid}/receipt", headers=tma(uid), content=_shot(shade)).json()["my"]
        assert mine["status"] == "going"
    assert mine["receiptFlags"] != [], "a second ticket from the same receipt, with nothing for the organizer to see"


@pytest.mark.parametrize("callback", [False, True])
def test_bot_receipt_waits_out_a_locked_database(env, monkeypatch, callback):
    """A receipt sent to the bot while a burst of sign-ups holds the write lock: was, "database is locked" fell to the
    catch-all, the update was consumed with no answer and the hold ran out (paid, no seat). Now the same update comes
    again next round, and the receipt is taken then."""
    import asyncio
    import json
    import httpx

    from kbtu import bot, bot_ears
    c, cfg = env
    con, eid = _paid(c, cfg)
    c.post(f"/api/events/{eid}/registration", headers=tma(10), json={})
    monkeypatch.setattr(receipt, "read", lambda im: {"amount": 2000})
    nap = asyncio.sleep
    monkeypatch.setattr(bot.asyncio, "sleep", lambda s: nap(0))
    batch = [{"update_id": 5, "message": {"message_id": 1, "chat": {"id": 10, "type": "private"}, "from": {"id": 10}, "date": int(time.time()),
                                          "document": {"file_id": "R", "mime_type": "image/png", "file_size": 900}}}]
    if callback:
        original = batch[0].pop("message")
        batch[0]["callback_query"] = {"id": "q", "from": original["from"], "data": f"rc:{eid}",
            "message": {"message_id": 2, "chat": original["chat"], "reply_to_message": original}}
    sent = []

    def telegram(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/getUpdates"):
            return httpx.Response(200, json={"ok": True, "result": [u for u in batch if u["update_id"] >= int(request.url.params["offset"])]})
        if request.url.path.endswith("/getFile"):
            return httpx.Response(200, json={"ok": True, "result": {"file_path": "R"}})
        if "/file/" in request.url.path:
            return httpx.Response(200, content=_shot())
        if not request.url.path.endswith("/answerCallbackQuery"):
            sent.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "result": {}})

    async def hear(offset):
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            return await bot_ears.hear(cfg, http, offset)
    add = logic.add_receipt

    def locked(*a, **k):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(logic, "add_receipt", locked)
    assert asyncio.run(hear(5)) == 5 and sent == []                  # not consumed: asked again next round
    assert _status(c, eid, 10) == "hold"
    monkeypatch.setattr(logic, "add_receipt", add)
    assert asyncio.run(hear(5)) == 6                                  # the lock is gone: taken, answered once
    assert _status(c, eid, 10) == "going" and [m["chat_id"] for m in sent] == [10]
    assert con.execute("SELECT count(*) FROM receipts").fetchone()[0] == 1


@pytest.mark.parametrize("make_free", [False, True])
def test_expired_paid_hold_gives_the_waitlist_its_seat(env, monkeypatch, make_free):
    c, cfg = env
    t = logic.now()
    set_clock(monkeypatch, lambda: t)
    con, eid = _paid(c, cfg)
    for tg, status in ((10, "hold"), (11, "waitlist")):
        assert c.post(f"/api/events/{eid}/registration", headers=tma(tg), json={}).json()["my"]["status"] == status
    e = con.execute("SELECT * FROM events WHERE id = ?", (eid,)).fetchone()
    set_clock(monkeypatch, lambda: t + logic.core.HOLD + 1)
    if make_free:
        r = c.patch(f"/api/events/{eid}", headers=tma(20), json={"title": e["title"], "place": e["place"],
            "startsAt": e["starts_at"], "emoji": e["emoji"], "color": e["color"], "seats": e["seats"], "price": None})
        assert r.status_code == 200 and r.json()["price"] is None
    else:
        monkeypatch.setattr(logic, "stats_day", lambda con: None)
        monkeypatch.setattr(chores, "backup_day", lambda cfg, con: None)
        chores._chores(cfg, con)
    assert [tuple(r) for r in con.execute("""SELECT u.tg_id, r.status, r.cancel_reason FROM registrations r
        JOIN users u ON u.id = r.user_id WHERE r.event_id = ? ORDER BY u.tg_id""", (eid,))] == [
        (10, "cancelled", "hold_expired"), (11, "going" if make_free else "hold", None)]
    assert [r[0] for r in con.execute("SELECT kind FROM bot_outbox WHERE kind IN ('seat_hold', 'seat_free')")] == [
        "seat_free" if make_free else "seat_hold"]
    con.close()


def test_identical_receipt_reuses_existing_record(env):
    c, cfg = env
    con, eid = _paid(c, cfg)
    c.post(f"/api/events/{eid}/registration", headers=tma(10), json={})
    first = c.post(f"/api/events/{eid}/receipt", headers=tma(10), content=_shot()).json()
    stored = tuple(con.execute("SELECT id, file_id, flags FROM receipts").fetchone())
    again = c.post(f"/api/events/{eid}/receipt", headers=tma(10), content=_shot()).json()
    assert again["my"] == first["my"]
    assert tuple(con.execute("SELECT id, file_id, flags FROM receipts").fetchone()) == stored
    assert not con.execute("SELECT 1 FROM receipt_replaced").fetchone()
    assert len(list((Path(cfg.db_path).parent / "receipts").rglob("*.webp"))) == 2
    con.close()


def test_database_failure_drops_uncommitted_receipt(env, monkeypatch):
    c, cfg = env
    con, eid = _paid(c, cfg)
    c.post(f"/api/events/{eid}/registration", headers=tma(10), json={})

    def fail(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(logic, "add_receipt", fail)
    failed = TestClient(c.app, raise_server_exceptions=False).post(f"/api/events/{eid}/receipt", headers=tma(10), content=_shot())
    assert failed.status_code == 500
    assert not con.execute("SELECT 1 FROM files WHERE kind = 'receipt'").fetchone()
    assert not [p for p in (Path(cfg.db_path).parent / "receipts").rglob("*") if p.is_file()]
    assert _status(c, eid, 10) == "hold"
    con.close()


def test_age_sweep_keeps_referenced_receipt_files(env):
    c, cfg = env
    con, eid = _paid(c, cfg)
    c.post(f"/api/events/{eid}/registration", headers=tma(10), json={})
    assert c.post(f"/api/events/{eid}/receipt", headers=tma(10), content=_shot()).status_code == 200
    root = Path(cfg.db_path).parent / "receipts"
    kept = {p for p in root.rglob("*") if p.is_file()}
    old = receipt.take(_shot(239), root)[0]["path"]
    new = receipt.take(_shot(238), root)[0]["path"]
    old_files = set(root.glob(f"{old}.*"))
    new_files = set(root.glob(f"{new}.*"))
    for f in kept | old_files:
        os.utime(f, (1, 1))
    logic.receipts.sweep_orphans(con)
    assert {p for p in root.rglob("*") if p.is_file()} == kept | new_files
    con.close()


def test_replaced_receipt(env, con):
    """2, 3: a replaced receipt's picture leaves the disk, but its fingerprint stays: someone else uploading it later is
    flagged as a duplicate. Three replacements, then the organizer looks at the last one."""
    c, cfg = env
    for uid, name in ((20, "pres"), (10, "ali"), (11, "bob")):
        login(c, uid, name)
    it_club(con, uid_of(con, 20), official=1)
    eid = c.post("/api/orgs/1/events", headers=tma(20), json={"title": "Gala", "place": "Hall", "startsAt": int(time.time()) + 3600, "emoji": "laptop_3d",
                                                              "color": "#3B6BFF", "seats": 5, "price": 2000, "payToName": "Arman A",
                                                              "payPhone": "87071234567"}).json()["id"]
    c.post(f"/api/events/{eid}/publish", headers=tma(20))
    root = Path(cfg.db_path).parent / "receipts"
    path = lambda: con.execute("SELECT f.path FROM receipts r JOIN files f ON f.id = r.file_id ORDER BY r.id DESC").fetchone()[0]  # noqa: E731
    c.post(f"/api/events/{eid}/registration", headers=tma(10), json={})
    first = _shot(color=(250, 0, 0))
    assert c.post(f"/api/events/{eid}/receipt", headers=tma(10), content=first).json()["my"]["status"] == "going"
    was = path()
    assert (root / f"{was}.webp").exists()
    assert c.post(f"/api/events/{eid}/receipt", headers=tma(10), content=_shot(color=(0, 0, 250))).json()["my"]["receiptFlags"] == ["ocr_unavailable"]
    assert not (root / f"{was}.webp").exists() and (root / f"{path()}.webp").exists()          # the replaced one left the disk
    c.post(f"/api/events/{eid}/registration", headers=tma(11), json={})
    assert c.post(f"/api/events/{eid}/receipt", headers=tma(11), content=first).json()["my"]["receiptFlags"] == ["duplicate", "ocr_unavailable"]
    for color in ((0, 250, 0), (250, 250, 0)):
        assert c.post(f"/api/events/{eid}/receipt", headers=tma(10), content=_shot(color=color)).status_code == 200
    r = c.post(f"/api/events/{eid}/receipt", headers=tma(10), content=_shot(color=(0, 250, 250)))
    assert r.status_code == 429 and len(list(root.rglob("*.webp"))) == 2 * 2                     # refused; on disk: Bob's and Ali's last


@pytest.mark.parametrize("paid", [False, True])
def test_paid_audience_cannot_narrow(env, paid):
    c, cfg = env
    con, eid = _paid(c, cfg)
    held = c.post(f"/api/events/{eid}/registration", headers=tma(10), json={}).json()
    if paid:
        assert c.post(f"/api/events/{eid}/receipt", headers=tma(10), content=_shot()).status_code == 200
    body = c.get(f"/api/events/{eid}", headers=tma(20)).json()
    response = c.patch(f"/api/events/{eid}", headers=tma(20), json={**body, "visibility": "members"})
    assert response.status_code == 409
    assert response.json()["message"] == "paid_audience"
    fresh = c.get(f"/api/events/{eid}", headers=tma(10)).json()
    assert fresh["visibility"] == "public"
    assert fresh["my"]["status"] == ("going" if paid else held["my"]["status"])
    assert c.patch(f"/api/events/{eid}", headers=tma(20), json={**body, "title": "New title"}).status_code == 200


def test_price_waits_for_a_live_hold(env, monkeypatch):
    c, cfg = env
    clock = [logic.core.now()]
    set_clock(monkeypatch, lambda: clock[0])
    con, eid = _paid(c, cfg, start_in=86400)
    held = c.post(f"/api/events/{eid}/registration", headers=tma(10), json={}).json()
    body, change = c.get(f"/api/events/{eid}", headers=tma(20)).json(), {"price": 3000}
    assert c.patch(f"/api/events/{eid}", headers=tma(20), json={**body, **change}).status_code == 409
    assert c.patch(f"/api/events/{eid}", headers=tma(20), json={**body, "title": "Updated"}).status_code == 200
    assert con.execute("SELECT price FROM events WHERE id = ?", (eid,)).fetchone()[0] == 2000
    clock[0] = held["my"]["holdUntil"] + 1
    assert c.patch(f"/api/events/{eid}", headers=tma(20), json={**body, **change}).status_code == 200


@pytest.mark.parametrize("change", [{"price": None}, {"payToName": "Other A."}, {"payPhone": "87071234568"}])
def test_a_live_hold_leaves_the_payee_and_free_entry_open(env, change):
    c, cfg = env
    con, eid = _paid(c, cfg, start_in=86400)
    c.post(f"/api/events/{eid}/registration", headers=tma(10), json={})
    body = c.get(f"/api/events/{eid}", headers=tma(20)).json()
    assert c.patch(f"/api/events/{eid}", headers=tma(20), json={**body, **change}).status_code == 200
    assert _status(c, eid, 10) == ("going" if "price" in change else "hold")


def test_accepting_rejected_receipt_is_a_conflict(env):
    c, cfg = env
    con, eid = _paid(c, cfg)
    c.post(f"/api/events/{eid}/registration", headers=tma(10), json={})
    assert c.post(f"/api/events/{eid}/receipt", headers=tma(10), content=_shot()).status_code == 200
    rid = con.execute("SELECT id FROM receipts").fetchone()[0]
    v = logic.Viewer(uid_of(con, 20), "user", True)
    logic.receipts.review_receipt(con, v, rid, True, "short")
    logic.receipts.review_receipt(con, v, rid, True, "short")  # retrying a rejection stays idempotent
    with pytest.raises(logic.ApiError) as error:
        logic.receipts.review_receipt(con, v, rid, False)
    assert error.value.code == "conflict"
    assert con.execute("SELECT status FROM receipts WHERE id = ?", (rid,)).fetchone()[0] == "rejected"
    assert _status(c, eid, 10) == "cancelled"


@pytest.mark.parametrize("quota", [1, 2, 3])
@pytest.mark.parametrize("capped", [False, True])
def test_promotion_counts_free_allowance_once_without_changing_seat_rules(env, con, monkeypatch, quota, capped):
    from kbtu.logic import seats
    from helpers import ev_row, _reg

    c, _ = env
    now = int(time.time())
    set_clock(monkeypatch, lambda: now)
    pres = login(c, 20, "pres")
    uid = {tg: login(c, tg, f"guest{tg}")["id"] for tg in range(10, 16)}
    it_club(con, pres["id"], official=1)
    ev_row(con, start=now + 86400, by=pres["id"], seats=4, price=2000, free_first=quota, pay_to_name="Test T.", pay_phone="+77000000000")
    for tg, who in uid.items():
        _reg(con, 1, who, f"T{tg}")
        con.execute("UPDATE students SET manual = 0, course = 1, student_id = ?, ms_oid = ? WHERE user_id = ?",
                    (f"{INTAKE % 100:02d}B{who:07d}", f"oid{who}", who))
        con.execute("UPDATE students SET ms_profile = json_object('employeeId', student_id) WHERE user_id = ?", (who,))
        if tg != 10:
            con.execute("UPDATE registrations SET status = 'waitlist', waitlisted_at = ? WHERE user_id = ?", (tg, who))
    con.execute("UPDATE registrations SET free = 1 WHERE user_id = ?", (uid[10],))
    con.execute("UPDATE students SET course = 2 WHERE user_id = ?", (uid[11],))
    con.execute("UPDATE students SET ms_oid = NULL WHERE user_id = ?", (uid[13],))
    monkeypatch.setattr(seats, "_unchecked", lambda *_: seats.UNCHECKED_CAP if capped else 0)
    event = con.execute("SELECT * FROM events WHERE id = 1").fetchone()
    sql = []
    con.set_trace_callback(sql.append)
    try:
        with db.tx(con):
            seats.promote(con, event)
    finally:
        con.set_trace_callback(None)
    assert len([s for s in sql if s.startswith("SELECT COUNT(*) FROM registrations") and "free = 1" in s]) == 1
    expected = {10: ("going", 1), **{tg: ("waitlist", 0) for tg in range(11, 16)}}
    if capped:
        for tg in (12, 14)[:quota - 1]:
            expected[tg] = ("going", 1)
    else:
        expected.update({11: ("hold", 0), 12: ("going", 1) if quota > 1 else ("hold", 0), 13: ("hold", 0)})
    got = {r["tg_id"]: (r["status"], r["free"]) for r in con.execute("SELECT u.tg_id, r.status, r.free FROM registrations r JOIN users u ON u.id = r.user_id WHERE r.event_id = 1")}
    assert got == expected
    holds = list(con.execute("SELECT hold_until FROM registrations WHERE status = 'hold'"))
    assert all(r[0] == now + seats.HOLD for r in holds)
    told = {r["tg_id"]: r["kind"] for r in con.execute("SELECT u.tg_id, b.kind FROM bot_outbox b JOIN users u ON u.id = b.user_id WHERE b.kind IN ('seat_hold','seat_free')")}
    assert told == {tg: "seat_hold" if status == "hold" else "seat_free" for tg, (status, _) in expected.items() if tg != 10 and status != "waitlist"}
