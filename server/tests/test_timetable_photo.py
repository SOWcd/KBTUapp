"""The timetable from pictures (logic/timetable_photo.py, bot_timetable.py): the student's own yes, the limits, what a
picture may and may not do to a saved week, nothing of it on disk or in the logs."""
from __future__ import annotations

import asyncio
import base64
import dataclasses
import io
import json
import logging
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from kbtu import app as server
from kbtu import bot_dm, bot_timetable, db, logic, media, portal, tgc, texts
from kbtu.logic import timetable_photo as tt
from test_core import env, login, set_clock, tma  # noqa: F401  (env: the fixture)

URL, DRAFT, WEEK = "/api/me/schedule/picture", "/api/me/schedule/draft", "/api/me/schedule"
YES = "?consent=" + tt.PHOTO_YES


def cls(day=2, begins="10:00", ends="11:00", subject="Imaginary Algebra", **kw) -> dict:
    return {"day": day, "begins": begins, "ends": ends, "subject": subject, "cut": False, "kind": None, "room": "305", "teacher": None, "unsure": [], **kw}


def week(*classes, **kw) -> dict:
    return {"timetable": True, "lang": "en", "name": None, "days": [{"day": d, "date": None} for d in sorted({c["day"] for c in classes if c["day"]})],
            "classes": list(classes), **kw}


def picture(color=(200, 10, 10), exif=False) -> bytes:
    out, tags = io.BytesIO(), Image.Exif()
    if exif:
        tags[0x010E] = "SECRET PLACE"
    Image.new("RGB", (300, 600), color).save(out, "JPEG", exif=tags)
    return out.getvalue()


@pytest.fixture
def photo(env, con, monkeypatch):
    """make(*answers, **cfg) -> (client, the requests the model got); a signed-in student, tg id 1. Each request takes the next
    answer (the last again): a dict (the model's JSON), a string, or an exception."""
    c, cfg = env
    monkeypatch.setattr(logic.account.schedules, "_day", lambda ts: "2026-11-10")  # the middle of a term, whenever the test runs
    me = login(c, 1, "ann")
    con.execute("UPDATE students SET consent_version = ?", (logic.CONSENT,))
    con.execute("DELETE FROM schedule_classes")
    con.commit()

    def make(*answers, **kw):
        make.cfg = dataclasses.replace(cfg, **{"timetable_photo": True, "timetable_photo_model": "test-reader", "munito_keys": ("k",), **kw})
        x, got, left = TestClient(server.create(make.cfg)), [], list(answers) or [week(cls())]

        def handler(r):
            got.append(r)
            a = left.pop(0) if len(left) > 1 else left[0]
            if isinstance(a, Exception):
                raise a
            return httpx.Response(200, json={"choices": [{"message": {"content": a if isinstance(a, str) else json.dumps(a)}, "finish_reason": "stop"}]})
        make.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        x.app.state.http = make.http
        return x, got
    make.uid, make.con = me["id"], con
    return make


def send(x, data=None, q=YES):
    return x.post(URL + q, headers=tma(1), content=data or picture())


def draft(x) -> dict:
    return x.get(DRAFT, headers=tma(1)).json()


def saved(con) -> list[tuple]:
    return [tuple(r) for r in con.execute("SELECT weekday, begins, ends, subject, room FROM schedule_classes ORDER BY weekday, begins")]


def test_off_there_is_nothing(photo):
    for kw in ({"timetable_photo_model": ""}, {"timetable_photo": False}, {"munito_keys": ()}, {"enable_timetable": False}):
        x, got = photo(**kw)
        assert send(x).status_code == 404 and x.get(DRAFT, headers=tma(1)).status_code == 404 and not got
        assert x.put(WEEK, headers=tma(1), json={}).status_code in (404, 405)
        assert "timetablePhoto" not in x.get("/api/me", headers=tma(1)).json()


def test_no_yes_nothing_is_read_and_the_yes_is_taken_back(photo):
    x, got = photo()
    assert x.get("/api/me", headers=tma(1)).json()["timetablePhoto"] is False
    for q in ("", "?consent=nope"):
        r = send(x, q=q)
        assert r.status_code == 403 and r.json()["message"] == "photo_consent" and not got
    assert photo.con.execute("SELECT COUNT(*) FROM timetable_reads").fetchone()[0] == 0
    r = send(x)
    assert r.json() == {"result": "ok"} and "no-store" in r.headers["cache-control"]
    assert x.get("/api/me", headers=tma(1)).json()["timetablePhoto"] is True and send(x, q="").status_code == 200
    assert x.delete("/api/me/timetable-photo", headers=tma(1)).json() == {"yes": False}
    assert send(x, q="").status_code == 403 and len(got) == 2 and draft(x)["classes"] == []  # what was read went with the yes
    # an earlier policy: the app's own gate first, and no yes is written
    photo.con.execute("UPDATE students SET consent_version = '1'")
    photo.con.execute("UPDATE users SET policy_version = NULL")
    photo.con.commit()
    assert send(x).json()["message"] == "consent" and photo.con.execute("SELECT COUNT(*) FROM timetable_yes").fetchone()[0] == 0


def test_only_the_eu_host_gets_the_picture_and_nothing_stays(photo, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    opened, real = [], Path.write_bytes
    monkeypatch.setattr(Path, "write_bytes", lambda self, b: opened.append(self) or real(self, b))
    x, got = photo(week(cls(subject="Unspoken Subject", teacher="Hidden T."), name="Testov A."))
    root = Path(photo.cfg.db_path).parent
    before = {p for p in root.rglob("*") if p.is_file()}
    assert send(x, picture(exif=True)).json() == {"result": "ok"}
    body = json.loads(got[0].content)
    assert got[0].url.host == "api.eu.munito.ai" and len(got) == 1 and body["model"] == photo.cfg.timetable_photo_model
    sent = base64.b64decode(body["messages"][1]["content"][1]["image_url"]["url"].split(",", 1)[1])
    assert Image.open(io.BytesIO(sent)).size == (300, 600) and b"SECRET PLACE" not in sent
    assert {p.name for p in root.rglob("*") if p.is_file()} - {p.name for p in before} <= {"t.db-wal", "t.db-shm"} and not opened
    assert not any(w in caplog.text for w in ("Unspoken", "Hidden", "Testov"))
    kept = photo.con.execute("SELECT draft FROM timetable_reads").fetchone()[0]
    assert "Unspoken Subject" in kept and "Testov" not in kept  # the name is compared and dropped


def test_a_big_picture_is_sent_smaller_and_no_picture_is_refused(photo):
    x, got = photo()
    out = io.BytesIO()
    Image.new("RGB", (1500, 3000)).save(out, "PNG")
    assert send(x, out.getvalue()).status_code == 200
    sent = base64.b64decode(json.loads(got[0].content)["messages"][1]["content"][1]["image_url"]["url"].split(",", 1)[1])
    assert Image.open(io.BytesIO(sent)).size == (1000, 2000)
    r = send(x, b"%PDF-1.4 not a picture")
    assert r.status_code == 400 and len(got) == 1
    assert x.post(URL + YES, headers=tma(1), content=b"0" * (media.MAX_BYTES + 1)).status_code == 400
    assert photo.con.execute("SELECT COUNT(*) FROM timetable_reads").fetchone()[0] == 3  # malformed and oversized uploads also spend their reservation


def test_the_days_limits(photo, monkeypatch):
    x, got = photo()
    monkeypatch.setattr(tt, "A_DAY", 2)
    assert [send(x).status_code for _ in range(3)] == [200, 200, 429] and len(got) == 2
    assert x.delete(DRAFT, headers=tma(1)).status_code == 204 and send(x).status_code == 429  # starting over gives none back
    at = photo.con.execute("SELECT MAX(at) FROM timetable_reads").fetchone()[0] + 86400
    set_clock(monkeypatch, lambda: at)
    assert send(x).status_code == 200
    monkeypatch.setattr(tt, "ALL_A_DAY", 1)
    assert send(x).status_code == 429


def test_the_model_down_slow_or_talking(photo, monkeypatch):
    async def nap(*_):
        pass
    monkeypatch.setattr(tt.llm.asyncio, "sleep", nap)
    for bad in (httpx.ConnectError("down"), "I see a nice picture", '{"timetable": "yes"}', '{"timetable": true, "classes": 5}'):
        x, _ = photo(bad)
        assert send(x).status_code == 503 and draft(x)["pictures"] == 0
    monkeypatch.undo()


def test_thirty_seconds_at_most(photo, monkeypatch):
    async def slow(*a, **kw):
        await asyncio.sleep(5)
    monkeypatch.setattr(tt, "WAIT", 0.05)
    monkeypatch.setattr(tt.llm, "chat", slow)
    x, _ = photo()
    assert send(x).status_code == 503


def test_two_at_once(photo, monkeypatch):
    now, most = [0], [0]

    async def chat(*a, **kw):
        now[0] += 1
        most[0] = max(most[0], now[0])
        await asyncio.sleep(0.05)
        now[0] -= 1
        return json.dumps(week(cls())), "x"
    photo()
    monkeypatch.setattr(tt.llm, "chat", chat)
    monkeypatch.setattr(tt, "_two", asyncio.Semaphore(2))
    tt.agree(photo.con, photo.uid, tt.PHOTO_YES)

    async def go():
        cons = [db.connect(photo.cfg.db_path) for _ in range(5)]
        try:
            return await asyncio.gather(*(tt.read(photo.cfg, None, c, photo.uid, picture()) for c in cons))
        finally:
            for c in cons:
                c.close()
    assert asyncio.run(go()) == ["ok"] * 5 and most[0] == 2


def test_not_a_timetable_or_somebody_elses(photo):
    x, _ = photo({"timetable": False, "classes": []}, {"timetable": True, "classes": []}, week(cls(), name="Stranger B."), week(cls(), name="Testov A."))
    assert [send(x).json()["result"] for _ in range(4)] == ["not", "not", "other", "ok"]
    assert draft(x)["pictures"] == 1 and saved(photo.con) == []  # and nothing is saved without the check


def test_two_pictures_of_one_week(photo):
    """Days merge, what both show is one class (a name cut in one takes the other's), a conflict shows both, marked."""
    x, _ = photo(week(cls(2, subject="Imaginary Alg...", room="305 A"), cls(3, "12:00", "13:00", "History")),
                 week(cls(2, room="305a", teacher="One T."), cls(3, "12:00", "13:00", "Physics"), cls(4, None, None, "Chess", unsure=["time"])),
                 week(cls(4, "15:00", "16:00", "Chess")))
    for _ in range(3):
        send(x)
    d = draft(x)
    assert d["days"] == [2, 3, 4] and d["pictures"] == 3
    assert [(c["weekday"], c["begins"], c["subject"], c["teacher"], "time" in c["check"]) for c in d["classes"]] == [
        (2, "10:00", "Imaginary Algebra", "One T.", False), (3, "12:00", "History", None, True), (3, "12:00", "Physics", None, True),
        (4, None, "Chess", None, True), (4, "15:00", "Chess", None, False)]  # no time both show: two, the student says


def test_two_pictures_with_unknown_weekdays_keep_both_classes(photo):
    x, _ = photo(week(cls(None)))
    assert send(x).json() == {"result": "ok"}
    assert send(x, picture(color=(10, 200, 10))).json() == {"result": "ok"}
    d = draft(x)
    assert d["pictures"] == 2
    assert [(c["weekday"], "day" in c["check"]) for c in d["classes"]] == [(None, True), (None, True)]


def test_a_join_keeps_its_doubts(photo):
    """A doubt goes only where the other picture shows the same thing clearly; one picture's two classes stay two; a day
    said to be in view with nothing on it, or only partly in view, is not replaced."""
    x, _ = photo(week(cls(2, unsure=["room", "subject"], teacher="One T."), cls(2, "14:00", None, "Chess", room=None), cls(3), days=[{"day": 2}, {"day": 5}]),
                 week(cls(2, room=None, teacher="Two T."), cls(2, "14:00", "15:00", "Chess", room=None), cls(2, None, "15:00", "Chess", room=None)))
    send(x), send(x)
    d = draft(x)
    assert d["days"] == [2] and d["upto"] == 2
    assert [(c["weekday"], c["begins"], c["ends"], c["check"]) for c in d["classes"]] == [
        (2, None, "15:00", ["time"]), (2, "10:00", "11:00", ["room", "teacher"]), (2, "14:00", "15:00", []), (3, "10:00", "11:00", [])]


def test_a_later_picture_waits_on(photo):
    x, _ = photo(week(cls(2)), week(cls(3)))
    send(x)
    d = draft(x)
    send(x)  # the bot's album lands while the check screen is open
    combined = draft(x)
    assert x.put(WEEK, headers=tma(1), json=d).status_code == 200
    assert x.put(WEEK, headers=tma(1), json=combined).status_code == 409  # the old combined view cannot undo this Save
    later = draft(x)
    assert [c["weekday"] for c in later["classes"]] == [3]
    assert x.put(WEEK, headers=tma(1), json=later).status_code == 200
    assert [c[0] for c in saved(photo.con)] == [2, 3]


def test_a_cut_screenshot_leaves_the_time_empty(photo):
    x, _ = photo(week(cls(begins=None), cls(3, "14:00", "13:00"), cls(None, "09:00", "10:00", "Dayless"), cls(7, subject="Online double"), cls(4, "8:00", "10:00", kind="made up")))
    send(x)
    got = {c["subject"] + str(c["weekday"]): (c["begins"], c["ends"], c["kind"], c["check"]) for c in draft(x)["classes"]}
    assert got == {"DaylessNone": ("09:00", "10:00", "practice", ["day"]), "Imaginary Algebra2": (None, "11:00", None, ["time"]),
                   "Imaginary Algebra3": (None, None, None, ["time"]), "Imaginary Algebra4": ("08:00", "10:00", "lecture", [])}
    for c in draft(x)["classes"]:  # and such a class can't be saved
        r = x.put(WEEK, headers=tma(1), json={**draft(x), "days": [2], "classes": [c]})
        assert r.status_code == (200 if c["weekday"] == 4 else 400)


@pytest.mark.parametrize("days, checks", [
    ((None, None), [["day"], ["day"]]),
    ((None, 2), [["day"], []]),
    ((2, 2), [["time"], ["time"]]),
    ((2, 3), [[], []]),
])
def test_overlapping_classes_need_a_known_shared_day(photo, days, checks):
    x, _ = photo(week(cls(days[0]), cls(days[1], "10:30", "11:30", "History")))
    assert send(x).status_code == 200
    assert [c["check"] for c in draft(x)["classes"]] == checks


def test_marks_from_the_catalogue_and_the_map(photo, tmp_path):
    names = lambda n: {"ru": n + " ru", "kk": n + " kk", "en": n}  # noqa: E731
    subj, rooms = tmp_path / "s.json", tmp_path / "r.json"
    subj.write_text(json.dumps({"subjects": [{"id": str(i), "names": names(n), "alt": [], "codes": []} for i, n in
                                             enumerate(("Calculus I", "Calculus II", "Physical Culture of Campus"))]}))
    rooms.write_text(json.dumps({"updated": "2026-11-01T00:00:00", "rooms": {"305": {"2": [10]}}}))
    x, _ = photo(week(cls(2, subject="Calculus I"), cls(3, "12:00", "13:00", "Calcul…"), cls(4, subject="Physical Cul...", room="9999"), cls(5, subject="Unheard Of", room="Online")),
                 subjects_file=str(subj), rooms_file=str(rooms))
    send(x)
    assert [(c["subject"], c["check"]) for c in draft(x)["classes"]] == [
        ("Calculus I", []), ("Calcul", ["subject", "room"]), ("Physical Culture of Campus", ["room"]), ("Unheard Of", ["subject"])]


def test_save_keeps_the_other_days(photo):
    x, _ = photo(week(cls(2), cls(3, subject="Chess")))
    logic.save_schedule(photo.con, photo.uid, [portal.Lesson(1, "09:00", "10:00", "Monday Class", "practice", "1", None),
                                               portal.Lesson(2, "15:00", "16:00", "Dropped", "practice", "1", None)], "en")
    send(x)
    d = draft(x)
    assert d["saved"] == d["now"] == d["term"] and saved(photo.con)[0][3] == "Monday Class" and len(saved(photo.con)) == 2  # read, not saved: nothing changed yet
    moved = {**d["classes"][1], "weekday": 1, "begins": "12:00", "ends": "13:00"}
    r = x.put(WEEK, headers=tma(1), json={**d, "classes": [d["classes"][0], moved], "term": d["term"]})
    assert r.status_code == 200 and [c["ends"] for c in r.json()] == ["09:50", "12:50", "10:50"]  # shown as every saved week
    assert saved(photo.con) == [(1, "09:00", "10:00", "Monday Class", "1"), (1, "12:00", "13:00", "Chess", "305"), (2, "10:00", "11:00", "Imaginary Algebra", "305")]
    assert draft(x)["pictures"] == 0
    # the same again: nothing doubles
    x.put(WEEK, headers=tma(1), json={**d, "classes": [d["classes"][0], moved]})
    assert len(saved(photo.con)) == 3


def test_save_refuses_what_cannot_be(photo):
    x, _ = photo()
    ok = {"weekday": 2, "begins": "10:00", "ends": "11:00", "subject": "A", "kind": None, "room": None, "teacher": None}
    put = lambda body: x.put(WEEK, headers=tma(1), json=body).status_code  # noqa: E731
    for bad in ({"weekday": 7}, {"weekday": 0}, {"weekday": True}, {"weekday": "2"}, {"begins": "11:00"}, {"begins": "12:00"}, {"ends": "24:10"}, {"begins": None},
                {"subject": "  "}, {"subject": 5}, {"kind": "party"}):
        assert put({"upto": 9, "days": [2], "classes": [{**ok, **bad}]}) == 400
    for body in ([], {"days": [2], "classes": []}, {"days": [7], "classes": [ok]}, {"days": 2, "classes": [ok]}, {"days": [2], "classes": [5]},
                 {"days": [2], "classes": [ok] * (tt.MOST + 1)}, {"days": [2], "classes": [ok], "upto": None}, {"days": [2], "classes": [ok], "upto": -1}):
        assert put({"upto": 9, **body} if body else body) == 400
    assert saved(photo.con) == []
    assert put({"upto": 0, "reads": [], "revision": 0, "days": [2], "classes": [ok]}) == 403
    assert send(x).status_code == 200
    assert put({**draft(x), "days": [2], "classes": [ok]}) == 200
    assert x.put(WEEK, headers=tma(2, "Guest"), json={"upto": 9, "days": [2], "classes": [ok]}).status_code in (401, 403)


def test_two_people_never_meet(photo, env):
    x, _ = photo()
    login(x, 2, "bek")
    send(x)
    assert x.get(DRAFT, headers=tma(2)).json()["classes"] == [] and len(draft(x)["classes"]) == 1


def test_a_day_then_gone_and_deleting_takes_all(photo, monkeypatch):
    x, _ = photo()
    send(x)
    assert {("timetable_yes", "user_id"), ("timetable_reads", "user_id")} <= logic.account._DEL_GONE
    assert x.delete(WEEK, headers=tma(1)).status_code == 204 and draft(x)["classes"] == []  # my week deleted: the unsaved one too
    send(x)
    at = photo.con.execute("SELECT MAX(at) FROM timetable_reads").fetchone()[0]
    set_clock(monkeypatch, lambda: at + tt.KEEP)
    assert draft(x)["classes"] == []  # hidden at once, deleted that night
    tt.forget(photo.con)
    assert photo.con.execute("SELECT COUNT(*) FROM timetable_reads").fetchone()[0] == 0


def test_deleted_or_withdrawn_while_it_was_read(photo, monkeypatch):
    x, _ = photo()
    for gone in ("DELETE FROM timetable_yes", "DELETE FROM students"):
        async def chat(*a, gone=gone, **kw):
            with db.connect(photo.cfg.db_path) as other:
                other.execute(gone)
            return json.dumps(week(cls())), "x"
        monkeypatch.setattr(tt.llm, "chat", chat)
        assert send(x).status_code == 403
        assert photo.con.execute("SELECT COUNT(*) FROM timetable_reads WHERE draft IS NOT NULL").fetchone()[0] == 0


def test_withdrawn_while_it_waited_is_never_sent(photo, monkeypatch):
    x, got = photo()
    real = tt._picture
    for gone in ("DELETE FROM timetable_yes", "UPDATE students SET manual = 1"):
        def slow(data, gone=gone):
            with db.connect(photo.cfg.db_path) as other:
                other.execute(gone)
            return real(data)
        monkeypatch.setattr(tt, "_picture", slow)
        assert send(x).status_code == 403
    assert not got and photo.con.execute("SELECT COUNT(*) FROM timetable_reads WHERE draft IS NOT NULL").fetchone()[0] == 0


# ------------------------------------------------------------ the bot

def bot(photo, monkeypatch, *answers, **kw):
    """(send a message, tap the last question, what the bot said)."""
    _, got = photo(*answers, **kw)
    said, model = [], photo.http

    async def handler(r):
        if r.url.host != "api.telegram.org":
            return await model.send(httpx.Request("POST", r.url, content=r.content))
        if r.url.path.endswith("/getFile"):
            return httpx.Response(200, json={"ok": True, "result": {"file_path": r.url.params["file_id"]}})
        if "/file/" in r.url.path:
            return httpx.Response(200, content=picture())
        said.append((r.url.path.rsplit("/", 1)[1], json.loads(r.content)))
        return httpx.Response(200, json={"ok": True, "result": {}})
    cfg = photo.cfg

    def message(mid, **m):
        async def go():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
                return await bot_dm._receipt(cfg, http, photo.con, {"message_id": mid, "chat": {"id": 1, "type": "private"}, "from": {"id": 1}, "date": logic.now(), **m})
        return asyncio.run(go())

    def tap(mid, sender=1, data="tp:" + tt.PHOTO_YES, **m):
        async def go():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
                await bot_dm._tapped(cfg, http, photo.con, {"id": "q", "from": {"id": sender}, "data": data, "message": {
                    "message_id": 900, "chat": {"id": 1, "type": "private"}, "reply_to_message": {"message_id": mid, "chat": {"id": 1, "type": "private"}, "from": {"id": 1}, **m}}})
                await tgc.settle()
        asyncio.run(go())
    return message, tap, said, got


PHOTO = {"photo": [{"file_id": "small"}, {"file_id": "big"}]}


def test_bot_asks_then_reads_at_the_tap(photo, monkeypatch):
    message, tap, said, got = bot(photo, monkeypatch)
    q = message(5, **PHOTO)
    assert q["text"] == texts.bot_message("ru", "sched_pic_ask")[0] and q["reply_parameters"] == {"message_id": 5} and not got
    assert not photo.con.execute("SELECT 1 FROM timetable_yes").fetchone()
    tap(5, sender=2, **PHOTO)
    assert not got and not said  # somebody else's tap
    tap(5, **PHOTO)
    assert photo.con.execute("SELECT version FROM timetable_yes").fetchone()[0] == tt.PHOTO_YES and len(got) == 1
    how, body = said[-1]
    assert how == "editMessageText" and body["message_id"] == 900 and body["text"] == texts.bot_message("ru", "sched_pic_ok", n=1)[0]
    assert body["reply_markup"]["inline_keyboard"][0][0]["url"].endswith("startapp=schedcheck") and saved(photo.con) == []


def test_a_yes_to_older_words_asks_again(photo, monkeypatch):
    _, tap, said, got = bot(photo, monkeypatch)
    tap(5, data="tp:tt-p0", **PHOTO)
    assert not got and not photo.con.execute("SELECT 1 FROM timetable_yes").fetchone()
    assert said[-1][0] == "editMessageText" and said[-1][1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "tp:" + tt.PHOTO_YES


def test_bot_consent_covers_only_the_replied_picture(photo, monkeypatch):
    message, tap, said, got = bot(photo, monkeypatch, week(cls(2)), {"timetable": False})
    first = message(5, media_group_id="g", **PHOTO)
    message(6, media_group_id="g", photo=[{"file_id": "private-other-picture"}])
    tap(5, media_group_id="g", **PHOTO)
    assert first["reply_parameters"] == {"message_id": 5}
    assert len(got) == 1 and said[-1][1]["text"] == texts.bot_message("ru", "sched_pic_ok", n=1)[0]


def test_bot_says_what_went_wrong(photo, monkeypatch):
    for answer, kind in (({"timetable": False}, "sched_pic_not"), (week(cls(), name="Stranger B."), "sched_other")):
        _, tap, said, _ = bot(photo, monkeypatch, answer)
        tap(5, **PHOTO)
        assert said[-1][1]["text"] == texts.bot_message("ru", kind)[0] and said[-1][1]["reply_markup"] == {"inline_keyboard": []}
    monkeypatch.setattr(tt, "A_DAY", 0)
    _, tap, said, _ = bot(photo, monkeypatch)
    tap(5, **PHOTO)
    assert said[-1][1]["text"] == texts.bot_message("ru", "sched_pic_limit")[0]
    photo.con.execute("UPDATE students SET consent_version = '1'")
    photo.con.execute("UPDATE users SET policy_version = NULL")
    photo.con.commit()
    tap(5, **PHOTO)
    assert said[-1][1]["text"] == texts.bot_message("ru", "sched_signin")[0]


def test_bot_off_or_a_pdf_answers_as_before(photo, monkeypatch):
    pdf = {"document": {"file_id": "F", "mime_type": "application/pdf"}}
    message, tap, said, got = bot(photo, monkeypatch, timetable_photo=False)
    assert message(5, **PHOTO)["text"] == texts.bot_message("ru", "receipt_none")[0]
    tap(5, **PHOTO)
    assert not got and [how for how, _ in said] == ["answerCallbackQuery"]
    message, *_ = bot(photo, monkeypatch)
    text = message(6, **pdf)["text"]
    assert text and text == texts.bot_message("ru", "receipt_none")[0].split("\n\n")[0]  # no "a screenshot won't do" while one does


@pytest.mark.parametrize("keys", [("one",), ("one", "two")])
def test_a_failed_request_never_retries_after_withdrawal(photo, keys):
    x, _ = photo(munito_keys=keys)
    calls = []

    def handler(request):
        calls.append(request)
        with db.connect(photo.cfg.db_path) as con:
            tt.withdraw(con, logic.Viewer(photo.uid, "user", True))
        return httpx.Response(503, json={"error": "unavailable"})

    x.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    assert send(x).status_code == 503
    assert len(calls) == 1
    assert not tt.yes(photo.con, photo.uid) and draft(x)["classes"] == []
    assert photo.con.execute("SELECT COUNT(*) FROM timetable_reads").fetchone()[0] == 1


@pytest.mark.parametrize("phase", ["decode", "provider"])
@pytest.mark.parametrize("action", ["draft", "week", "withdraw_and_agree"])
def test_deletion_cancels_a_read_at_every_stage(photo, monkeypatch, phase, action):
    x, requests = photo()
    real = tt._picture

    def remove():
        with db.connect(photo.cfg.db_path) as con:
            v = logic.Viewer(photo.uid, "user", True)
            if action == "draft":
                tt.drop_draft(con, v)
            elif action == "week":
                logic.drop_my_schedule(con, v)
            else:
                tt.withdraw(con, v)
                tt.agree(con, photo.uid, tt.PHOTO_YES)

    def decode(data):
        remove()
        return real(data)

    async def chat(*args, **kwargs):
        remove()
        return json.dumps(week(cls())), "test"

    monkeypatch.setattr(tt, "_picture", decode) if phase == "decode" else monkeypatch.setattr(tt.llm, "chat", chat)
    assert send(x).status_code == 403
    assert not requests and draft(x)["pictures"] == 0
    assert photo.con.execute("SELECT pending FROM timetable_reads").fetchone()[0] == 0


def test_daily_quota_is_checked_before_decoding(photo, monkeypatch):
    x, got = photo()
    monkeypatch.setattr(tt, "A_DAY", 1)
    assert send(x).status_code == 200
    monkeypatch.setattr(tt, "_picture", lambda data: pytest.fail("exhausted quota decoded a picture"))
    assert send(x).status_code == 429 and len(got) == 1


def test_bad_picture_attempts_are_shared_with_the_bot(photo, monkeypatch):
    x, got = photo()
    monkeypatch.setattr(tt, "ATTEMPTS", 2)
    assert send(x, b"not an image").status_code == 400
    assert send(x, b"still not an image").status_code == 400
    assert x.delete(DRAFT, headers=tma(1)).status_code == 204
    monkeypatch.setattr(bot_timetable, "_fetch", lambda *a: pytest.fail("limited bot request downloaded a picture"))
    said = []

    async def answer(cfg, http, body):
        said.append(body)

    monkeypatch.setattr(bot_timetable, "_answer", answer)
    asyncio.run(bot_timetable._read(photo.cfg, None, 1, 900, photo.uid, "en", PHOTO["photo"][-1:]))
    assert not got and said[-1]["text"] == texts.bot_message("en", "sched_pic_limit")[0]
    assert photo.con.execute("SELECT COUNT(*) FROM timetable_reads").fetchone()[0] == 2


def test_concurrent_reservations_share_the_limit(photo, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    photo()
    tt.agree(photo.con, photo.uid, tt.PHOTO_YES)
    monkeypatch.setattr(tt, "A_DAY", 2)

    def reserve(_):
        with db.connect(photo.cfg.db_path) as con:
            try:
                tt._claim(con, photo.uid, None)
                return "ok"
            except logic.ApiError as exc:
                return exc.code

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sorted(pool.map(reserve, range(4))) == ["ok", "ok", "rate_limited", "rate_limited"]
    assert photo.con.execute("SELECT COUNT(*) FROM timetable_reads").fetchone()[0] == 2


def test_a_saved_week_cannot_grow_past_sixty_classes(photo):
    x, _ = photo()
    classes = [{"weekday": 1, "begins": "10:00", "ends": "11:00", "subject": f"Synthetic class {n}",
                "kind": None, "room": None, "teacher": None} for n in range(tt.MOST)]
    assert send(x).status_code == 200
    body = {**draft(x), "days": [], "classes": classes}
    assert x.put(WEEK, headers=tma(1), json=body).status_code == 200
    before = saved(photo.con)
    assert send(x).status_code == 200
    body = {**draft(x), "days": [], "classes": classes}
    assert x.put(WEEK, headers=tma(1), json={**body, "classes": [{**classes[0], "subject": "One too many"}]}).status_code == 400
    assert saved(photo.con) == before and len(before) == tt.MOST
    assert x.put(WEEK, headers=tma(1), json=body).status_code == 200  # duplicates add nothing
    assert send(x).status_code == 200
    body = {**draft(x), "days": [], "classes": classes}
    assert x.put(WEEK, headers=tma(1), json={**body, "days": [1], "classes": classes[:1]}).status_code == 200
    assert len(saved(photo.con)) == 1  # a replacement is measured after removing its old days


def test_retention_is_visibility_then_cleanup_and_backup_expiry(photo, tmp_path, monkeypatch):
    x, _ = photo()
    assert send(x).status_code == 200
    at = photo.con.execute("SELECT at FROM timetable_reads").fetchone()[0]
    backup = tmp_path / "nightly.db"
    db.copy(photo.con, str(backup))
    set_clock(monkeypatch, lambda: at + tt.KEEP)
    assert draft(x)["classes"] == []
    assert photo.con.execute("SELECT draft FROM timetable_reads").fetchone()[0] is not None
    tt.forget(photo.con)
    assert photo.con.execute("SELECT COUNT(*) FROM timetable_reads").fetchone()[0] == 0
    with db.connect(str(backup)) as con:
        assert con.execute("SELECT draft FROM timetable_reads").fetchone()[0] is not None
        assert tt.draft(con, photo.cfg, logic.Viewer(photo.uid, "user", True))["classes"] == []


@pytest.mark.parametrize("mode,transparent", [("RGB", (21, 45, 99)), ("L", 45)])
def test_transparent_colour_keys_and_metadata_never_reach_the_provider(mode, transparent):
    from PIL.PngImagePlugin import PngInfo

    im = Image.new(mode, (20, 20), transparent)
    metadata = PngInfo()
    metadata.add_text("Comment", "PRIVATE COMMENT")
    metadata.add_text("XML:com.adobe.xmp", "PRIVATE XMP")
    source = io.BytesIO()
    im.save(source, "PNG", transparency=transparent, pnginfo=metadata)
    sent = base64.b64decode(tt._picture(source.getvalue()).split(",", 1)[1])
    decoded = Image.open(io.BytesIO(sent))
    assert decoded.getpixel((10, 10)) == (255, 255, 255)
    assert b"PRIVATE" not in sent and not decoded.getexif()


@pytest.mark.parametrize("reported", [None, 1])
def test_telegram_download_stops_at_actual_bytes(photo, monkeypatch, reported):
    photo()
    monkeypatch.setattr(media, "MAX_BYTES", 65536)
    state = {"chunks": 0, "closed": False}

    class Body(httpx.AsyncByteStream):
        async def __aiter__(self):
            for _ in range(10):
                state["chunks"] += 1
                yield b"x" * 65536

        async def aclose(self):
            state["closed"] = True

    def handler(request):
        if request.url.path.endswith("/getFile"):
            return httpx.Response(200, json={"result": {"file_path": "synthetic.png"}})
        return httpx.Response(200, stream=Body())

    async def fetch():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await bot_timetable._fetch(photo.cfg, http, {"file_id": "synthetic", "file_size": reported})

    with pytest.raises(logic.ApiError) as exc:
        asyncio.run(fetch())
    assert (exc.value.code, exc.value.message) == ("bad_input", "too_big")
    assert state == {"chunks": 2, "closed": True}


def test_expired_read_ids_cannot_be_reused(photo, monkeypatch):
    photo()
    tt.agree(photo.con, photo.uid, tt.PHOTO_YES)
    old = tt._claim(photo.con, photo.uid, None)
    at = logic.now()
    set_clock(monkeypatch, lambda: at + tt.KEEP)
    tt.forget(photo.con)
    new = tt._claim(photo.con, photo.uid, None)
    assert new > old
    with pytest.raises(logic.ApiError):
        tt._ready(photo.cfg.db_path, photo.uid, old, None)
    with pytest.raises(logic.ApiError):
        tt._keep(photo.con, photo.uid, old, tt.parse(json.dumps(week(cls()))), None)
    assert tuple(photo.con.execute("SELECT pending, draft FROM timetable_reads WHERE id = ?", (new,)).fetchone()) == (1, None)


def test_concurrent_bot_taps_start_one_read(photo, monkeypatch):
    from unittest.mock import AsyncMock, Mock

    photo()
    agree = Mock(wraps=tt.agree)
    spawned = []

    def spawn(task, name):
        spawned.append(name)
        task.close()

    monkeypatch.setattr(tt, "agree", agree)
    monkeypatch.setattr(bot_timetable, "_tg", AsyncMock())
    monkeypatch.setattr(tgc, "spawn", spawn)
    cq = {"id": "tap", "from": {"id": 1}, "data": "tp:" + tt.PHOTO_YES, "message": {
        "message_id": 901, "chat": {"id": 1, "type": "private"}, "reply_to_message": {**PHOTO}}}

    async def taps():
        await asyncio.gather(*(bot_timetable.tap(photo.cfg, None, photo.con, cq) for _ in range(2)))

    try:
        asyncio.run(taps())
        assert agree.call_count == 1 and len(spawned) == 1
    finally:
        bot_timetable._reading.discard((1, 901))


def test_timed_out_pre_send_check_owns_its_connection(photo, monkeypatch):
    from contextlib import contextmanager
    from threading import Event

    _, got = photo()
    request = db.connect(photo.cfg.db_path)
    tt.agree(request, photo.uid, tt.PHOTO_YES)
    rid = tt._claim(request, photo.uid, None)
    started, release, finished = Event(), Event(), Event()
    errors, real_tx = [], tt.tx

    @contextmanager
    def delayed(con):
        try:
            with real_tx(con):
                started.set()
                if not release.wait(5):
                    raise RuntimeError("test did not release the pre-send check")
                yield
        except Exception as exc:
            errors.append(exc)
            raise
        finally:
            finished.set()

    monkeypatch.setattr(tt, "tx", delayed)

    async def run():
        task = asyncio.create_task(tt.read(photo.cfg, photo.http, request, photo.uid, picture(), rid=rid))
        try:
            assert await asyncio.to_thread(started.wait, 5)
            with pytest.raises(TimeoutError):
                async with asyncio.timeout(0.01):
                    await task
            request.close()  # the caller can clean up while the pre-send thread is still blocked
        finally:
            release.set()
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            assert await asyncio.to_thread(finished.wait, 5)

    try:
        asyncio.run(run())
        assert not errors and not got
    finally:
        request.close()


@pytest.mark.parametrize("action", ["withdraw", "withdraw_and_agree", "drop", "week", "expire", "save", "policy", "student"])
def test_old_save_cannot_restore_a_cancelled_draft(photo, monkeypatch, action):
    x, _ = photo()
    assert send(x).status_code == 200
    body = draft(x)
    v = logic.Viewer(photo.uid, "user", True)
    if action.startswith("withdraw"):
        tt.withdraw(photo.con, v)
        if action == "withdraw_and_agree":
            tt.agree(photo.con, photo.uid, tt.PHOTO_YES)
    elif action == "drop":
        tt.drop_draft(photo.con, v)
    elif action == "week":
        logic.drop_my_schedule(photo.con, v)
    elif action == "expire":
        at = logic.now()
        set_clock(monkeypatch, lambda: at + tt.KEEP)
    elif action == "save":
        assert x.put(WEEK, headers=tma(1), json=body).status_code == 200
    elif action == "policy":
        photo.con.execute("UPDATE students SET consent_version = 'old'")
        photo.con.execute("UPDATE users SET policy_version = NULL")
        photo.con.commit()
    else:
        photo.con.execute("DELETE FROM students")
        photo.con.commit()
    before = saved(photo.con)
    with pytest.raises(logic.ApiError):
        tt.save(photo.con, v, body)
    assert saved(photo.con) == before


@pytest.mark.parametrize("during_read", [False, True])
def test_newer_portal_week_rejects_old_photo_even_in_the_same_second(photo, monkeypatch, during_read):
    x, _ = photo()
    at = logic.now()
    set_clock(monkeypatch, lambda: at)

    def newer():
        with db.connect(photo.cfg.db_path) as con:
            logic.save_schedule(con, photo.uid, [portal.Lesson(2, "12:00", "13:00", "Newer course", None, None, None)])

    if during_read:
        real = tt._picture
        def decode(data):
            newer()
            return real(data)
        monkeypatch.setattr(tt, "_picture", decode)
    assert send(x).status_code == 200
    body = draft(x)
    if during_read:
        assert body["pictures"] == 0  # obsolete revisions no longer enter a fresh review
        assert saved(photo.con)[0][3] == "Newer course"
        assert photo.con.execute("SELECT COUNT(*) FROM timetable_reads").fetchone()[0] == 1
        return
    if not during_read:
        newer()
    before = saved(photo.con)
    r = x.put(WEEK, headers=tma(1), json=body)
    assert r.status_code == 409 and r.json()["message"] == "draft_changed"
    assert saved(photo.con) == before and before[0][3] == "Newer course"


def test_two_saves_consume_a_draft_once(photo):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    x, _ = photo()
    assert send(x).status_code == 200
    body, barrier = draft(x), Barrier(2)

    def save_once(_):
        with db.connect(photo.cfg.db_path) as con:
            barrier.wait(timeout=5)
            try:
                tt.save(con, logic.Viewer(photo.uid, "user", True), body)
                return "saved"
            except logic.ApiError as exc:
                return exc.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(save_once, range(2))) == ["conflict", "saved"]
    assert len(saved(photo.con)) == 1 and draft(x)["pictures"] == 0


def test_failed_draft_consumption_rolls_back_the_week(photo, monkeypatch):
    x, _ = photo()
    assert send(x).status_code == 200
    body, before = draft(x), saved(photo.con)

    def fail(*args):
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(tt, "drop_draft", fail)
    with pytest.raises(RuntimeError, match="synthetic failure"):
        tt.save(photo.con, logic.Viewer(photo.uid, "user", True), body)
    assert saved(photo.con) == before and draft(x)["pictures"] == 1


@pytest.mark.parametrize("stale", [False, True])
def test_spring_apply_and_photo_drafts_share_the_week_revision(photo, tmp_path, monkeypatch, stale):
    import datetime as dt
    from test_spring import TERM, add, option, save as plan

    at = int(dt.datetime(2027, 3, 1, tzinfo=dt.timezone.utc).timestamp())
    set_clock(monkeypatch, lambda: at)
    monkeypatch.setattr(logic.account.schedules, "_day", lambda ts: "2027-03-01")
    catalogue = tmp_path / "subjects.json"
    catalogue.write_text(json.dumps({"subjects": [{"id": "MATH101", "codes": ["MATH101"], "names": {"en": "Imaginary Algebra"}, "alt": []}]}))
    x, _ = photo(enable_spring_builder=True, subjects_file=str(catalogue))
    payload = option()
    payload["meetings"].append({**payload["meetings"][0], "weekday": 2})
    response = add(x, payload, user=1)
    assert response.status_code == 200
    state = plan(x, [response.json()["option"]["id"]], user=1).json()
    if stale:
        assert send(x).status_code == 200
        body = draft(x)
    assert x.post("/api/spring/apply", params={"term": TERM}, headers=tma(1),
                  json={"review": state["review"], "replace": state["replace"]}).status_code == 200
    before = [tuple(r) for r in photo.con.execute("SELECT * FROM schedule_classes ORDER BY weekday")]
    if not stale:
        assert send(x).status_code == 200
        body = draft(x)
        assert body["other"] is not None  # explicitly choosing the current term must allow a fresh photo
    r = x.put(WEEK, headers=tma(1), json=body)
    if stale:
        assert r.status_code == 409
        assert [tuple(r) for r in photo.con.execute("SELECT * FROM schedule_classes ORDER BY weekday")] == before
    else:
        assert r.status_code == 200
        assert tuple(photo.con.execute("SELECT * FROM schedule_classes WHERE weekday = 1").fetchone()) == before[0]
        assert [c["ends"] for c in r.json()] == ["10:00", "10:50"]
        assert photo.con.execute("SELECT exact_end FROM schedule_classes WHERE weekday = 2").fetchone()[0] == 0


def test_account_erasure_removes_consent_and_reads_and_cannot_restore_them(photo):
    from helpers import delete_now

    x, _ = photo()
    assert send(x).status_code == 200
    body = draft(x)
    delete_now(x, photo.cfg, tma(1))
    for table in ("timetable_yes", "timetable_reads"):
        assert photo.con.execute(f"SELECT COUNT(*) FROM {table} WHERE user_id = ?", (photo.uid,)).fetchone()[0] == 0
    with pytest.raises(logic.ApiError):
        tt.save(photo.con, logic.Viewer(photo.uid, "user", True), body)
    assert saved(photo.con) == []


def test_one_reservation_can_send_only_once_even_after_failure(photo):
    photo()
    tt.agree(photo.con, photo.uid, tt.PHOTO_YES)
    rid = tt._claim(photo.con, photo.uid, None)
    tt._ready(photo.cfg.db_path, photo.uid, rid, None)
    with pytest.raises(logic.ApiError):
        tt._ready(photo.cfg.db_path, photo.uid, rid, None)
    assert photo.con.execute("SELECT sent FROM timetable_reads WHERE id = ?", (rid,)).fetchone()[0] == 1


def test_oversized_recognition_is_rejected_without_truncating_the_week(photo):
    x, got = photo(week(*(cls(subject=f"Synthetic course {i}") for i in range(tt.MOST + 1))))
    logic.save_schedule(photo.con, photo.uid, [portal.Lesson(2, "09:00", "10:00", "Existing course", None, None, None)])
    before = saved(photo.con)
    assert send(x).status_code == 503 and len(got) == 1
    assert draft(x)["pictures"] == 0 and saved(photo.con) == before


def test_policy_withdrawal_during_read_discards_the_answer(photo, monkeypatch):
    x, _ = photo()

    async def chat(*args, **kwargs):
        with db.connect(photo.cfg.db_path) as con:
            con.execute("UPDATE students SET consent_version = 'old'")
            con.execute("UPDATE users SET policy_version = NULL")
        return json.dumps(week(cls())), "test"

    monkeypatch.setattr(tt.llm, "chat", chat)
    assert send(x).status_code == 403
    assert photo.con.execute("SELECT COUNT(*) FROM timetable_reads WHERE draft IS NOT NULL").fetchone()[0] == 0


def test_save_requires_the_exact_live_picture_id_and_its_owner(photo):
    x, _ = photo()
    assert send(x).status_code == 200
    body = draft(x)
    for upto in (0, body["upto"] + 1):
        assert x.put(WEEK, headers=tma(1), json={**body, "upto": upto}).status_code == 409
    other = login(x, 2, "bek")
    photo.con.execute("UPDATE students SET consent_version = ? WHERE user_id = ?", (logic.CONSENT, other["id"]))
    photo.con.execute("DELETE FROM schedule_classes")  # signing in brings a week of its own
    photo.con.commit()
    tt.agree(photo.con, other["id"], tt.PHOTO_YES)
    assert x.put(WEEK, headers=tma(2), json=body).status_code == 409
    assert saved(photo.con) == [] and draft(x)["pictures"] == 1


def test_provider_error_never_logs_the_picture_or_answer(photo, caplog):
    x, _ = photo()
    caplog.set_level(logging.DEBUG)

    def handler(request):
        url = json.loads(request.content)["messages"][1]["content"][1]["image_url"]["url"]
        return httpx.Response(400, json={"error": "PRIVATE RESPONSE " + url})

    x.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    assert send(x).status_code == 503
    assert "PRIVATE RESPONSE" not in caplog.text and "data:image" not in caplog.text
    assert draft(x)["pictures"] == 0


@pytest.mark.parametrize("cleanup", [False, True])
def test_expiry_of_one_picture_invalidates_the_whole_reviewed_snapshot(photo, monkeypatch, cleanup):
    x, _ = photo(week(cls(2)), week(cls(3)))
    at = logic.now()
    set_clock(monkeypatch, lambda: at)
    assert send(x).status_code == 200
    set_clock(monkeypatch, lambda: at + 60)
    assert send(x).status_code == 200
    body = draft(x)
    assert body["pictures"] == 2
    set_clock(monkeypatch, lambda: at + tt.KEEP)
    if cleanup:
        tt.forget(photo.con)
    assert draft(x)["pictures"] == 1
    assert x.put(WEEK, headers=tma(1), json=body).status_code == 409
    assert saved(photo.con) == []
    assert x.put(WEEK, headers=tma(1), json=draft(x)).status_code == 200
    assert [c[0] for c in saved(photo.con)] == [3]


@pytest.mark.parametrize("agree_again", [False, True])
def test_bot_acknowledgement_cannot_revive_withdrawn_consent(photo, monkeypatch, agree_again):
    _, tap, _, got = bot(photo, monkeypatch)
    real = bot_timetable._tg
    v = logic.Viewer(photo.uid, "user", True)

    async def acknowledge(cfg, http, method, body):
        if method == "answerCallbackQuery":
            tt.withdraw(photo.con, v)
            if agree_again:
                tt.agree(photo.con, photo.uid, tt.PHOTO_YES)
        return await real(cfg, http, method, body)

    monkeypatch.setattr(bot_timetable, "_tg", acknowledge)
    tap(5, **PHOTO)
    assert tt.yes(photo.con, photo.uid) is agree_again
    assert not got
    assert tuple(photo.con.execute("SELECT pending, sent, draft FROM timetable_reads").fetchone()) == (0, 0, None)


def test_restored_copy_requires_new_photo_consent_and_drops_every_draft(photo, tmp_path):
    x, _ = photo()
    assert send(x).status_code == 200
    pending = tt._claim(photo.con, photo.uid, 1)
    backup = str(tmp_path / "before-withdrawal.db")
    db.copy(photo.con, backup)
    tt.withdraw(photo.con, logic.Viewer(photo.uid, "user", True))
    restored_cfg = dataclasses.replace(photo.cfg, db_path=backup)
    restored = TestClient(server.create(restored_cfg))
    with db.connect(backup) as con:
        assert not tt.yes(con, photo.uid)
        assert not con.execute("SELECT 1 FROM timetable_reads WHERE draft IS NOT NULL OR pending = 1").fetchone()
        assert con.execute("SELECT COUNT(*) FROM timetable_reads").fetchone()[0] == 2  # quotas survive
        tt.agree(con, photo.uid, tt.PHOTO_YES)
        with pytest.raises(logic.ApiError):
            tt._ready(backup, photo.uid, pending, 1)
        tt.withdraw(con, logic.Viewer(photo.uid, "user", True))
    assert send(restored, q="").status_code == 403


def spring_photo(photo, tmp_path, monkeypatch, *answers, day="2027-03-01"):
    """A real two-day builder plan; the caller decides when to apply it."""
    import datetime as dt
    from test_spring import TERM, add, option, save as plan

    at = int(dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc).timestamp())
    set_clock(monkeypatch, lambda: at)
    monkeypatch.setattr(logic.account.schedules, "_day", lambda ts: day)
    catalogue = tmp_path / "subjects.json"
    catalogue.write_text(json.dumps({"subjects": [{"id": "MATH101", "codes": ["MATH101"], "names": {"en": "Imaginary Algebra"}, "alt": []}]}))
    x, _ = photo(*answers, enable_spring_builder=True, subjects_file=str(catalogue))
    payload = option()
    payload["meetings"].append({**payload["meetings"][0], "weekday": 2})
    response = add(x, payload, user=1)
    assert response.status_code == 200
    state = plan(x, [response.json()["option"]["id"]], user=1).json()

    def apply():
        assert x.post("/api/spring/apply", params={"term": TERM}, headers=tma(1),
                      json={"review": state["review"], "replace": state["replace"]}).status_code == 200
    return x, apply


@pytest.mark.parametrize("edit", ["time", "remove"])
def test_photo_edits_cannot_silently_change_the_chosen_spring_term(photo, tmp_path, monkeypatch, edit):
    answer = week(cls(1, "09:00", "10:00", kind="lecture"), cls(2, "09:00", "10:00", kind="lecture"),
                  days=[{"day": 1, "date": "07/06"}, {"day": 2, "date": "08/06"}])
    x, apply = spring_photo(photo, tmp_path, monkeypatch, answer, day="2027-05-20")
    apply()
    assert send(x).status_code == 200
    body = draft(x)
    assert (body["term"], body["other"]) == ("2027-spring", "2027-summer")
    before = [tuple(r) for r in photo.con.execute("SELECT * FROM schedule_classes ORDER BY id")]
    if edit == "time":
        body["classes"][0]["begins"] = "09:05"
    else:
        body["classes"].pop(0)
    response = x.put(WEEK, headers=tma(1), json=body)
    assert response.status_code == 409 and response.json()["message"] == "old_term"
    assert [tuple(r) for r in photo.con.execute("SELECT * FROM schedule_classes ORDER BY id")] == before
    assert draft(x)["pictures"] == 1


@pytest.mark.parametrize("subject", [None, "", "   ", "missing"])
def test_unreadable_class_rejects_the_entire_recognition(photo, subject):
    unreadable = cls(1, "11:00", "12:00", subject=subject)
    if subject == "missing":
        unreadable.pop("subject")
    x, got = photo(week(cls(1, "09:00", "10:00"), unreadable))
    logic.save_schedule(photo.con, photo.uid, [portal.Lesson(1, "11:00", "12:00", "Existing class", None, None, None)])
    before = saved(photo.con)
    assert send(x).status_code == 503 and len(got) == 1
    assert draft(x)["pictures"] == 0 and saved(photo.con) == before


def test_fresh_photo_after_builder_apply_excludes_obsolete_drafts(photo, tmp_path, monkeypatch):
    x, apply = spring_photo(photo, tmp_path, monkeypatch, week(cls()), week(cls(3)))
    assert send(x).status_code == 200
    old = draft(x)
    apply()
    assert send(x).status_code == 200
    fresh = draft(x)
    assert fresh["pictures"] == 1 and fresh["reads"] != old["reads"]
    assert [c["weekday"] for c in fresh["classes"]] == [3]
    assert x.put(WEEK, headers=tma(1), json=old).status_code == 409
    assert x.put(WEEK, headers=tma(1), json=fresh).status_code == 200
    assert photo.con.execute("SELECT COUNT(*) FROM timetable_reads").fetchone()[0] == 2


def test_saving_later_picture_preserves_and_rebases_earlier_pending_read(photo):
    x, _ = photo(week(cls(3)))
    tt.agree(photo.con, photo.uid, tt.PHOTO_YES)
    pending = tt._claim(photo.con, photo.uid, 1)
    assert send(x).status_code == 200
    body = draft(x)
    assert body["reads"] == [pending + 1]
    assert x.put(WEEK, headers=tma(1), json=body).status_code == 200
    revision = photo.con.execute("SELECT schedule_revision FROM users WHERE id = ?", (photo.uid,)).fetchone()[0]
    assert tuple(photo.con.execute("SELECT pending, schedule_revision FROM timetable_reads WHERE id = ?", (pending,)).fetchone()) == (1, revision)
    tt._ready(photo.cfg.db_path, photo.uid, pending, 1)
    assert tt._keep(photo.con, photo.uid, pending, tt.parse(json.dumps(week(cls(2)))), 1) == "ok"
    remaining = draft(x)
    assert remaining["reads"] == [pending]
    assert x.put(WEEK, headers=tma(1), json=remaining).status_code == 200
    assert [c[0] for c in saved(photo.con)] == [2, 3]


@pytest.mark.parametrize("field,value", [("room", "306"), ("teacher", "Synthetic Tutor"), ("kind", "lab")])
def test_partial_photo_detail_correction_requires_explicit_day_replacement(photo, tmp_path, monkeypatch, field, value):
    lesson = cls(1, "09:00", "10:00", kind="lecture")
    x, apply = spring_photo(photo, tmp_path, monkeypatch, week(lesson, days=[]), week(lesson))
    apply()
    assert send(x).status_code == 200
    body = draft(x)
    before = [tuple(r) for r in photo.con.execute("SELECT * FROM schedule_classes ORDER BY id")]
    body["classes"][0][field] = value
    response = x.put(WEEK, headers=tma(1), json=body)
    assert response.status_code == 409 and response.json()["message"] == "class_conflict"
    assert [tuple(r) for r in photo.con.execute("SELECT * FROM schedule_classes ORDER BY id")] == before
    assert draft(x)["pictures"] == 1
    # The existing review replaces fully visible days: start again with the whole day in view.
    assert x.delete(DRAFT, headers=tma(1)).status_code == 204
    assert send(x).status_code == 200
    body = draft(x)
    assert body["days"] == [1]
    body["classes"][0][field] = value
    response = x.put(WEEK, headers=tma(1), json=body)
    assert response.status_code == 200
    assert next(c for c in response.json() if c["weekday"] == 1)[field] == value
    assert photo.con.execute("SELECT exact_end FROM schedule_classes WHERE weekday = 2").fetchone()[0] == 1


@pytest.mark.parametrize("command", [["staff-ok", "revoke", "1"], ["dmp", "del", "1"]])
def test_staff_admission_revocation_erases_photo_consent_and_drafts(photo, command):
    from kbtu import admin_accounts

    x, _ = photo()
    photo.con.execute("UPDATE students SET student_id = ? WHERE user_id = ?", (f"staff{photo.uid}", photo.uid))
    if command[0] == "staff-ok":
        photo.con.execute("INSERT INTO staff_ok (user_id, granted_at) VALUES (?, ?)", (photo.uid, logic.now()))
    else:
        photo.con.execute("INSERT INTO dmp_list (tg_id, added_at) VALUES (1, ?)", (logic.now(),))
    assert send(x).status_code == 200
    tt._claim(photo.con, photo.uid, 1)
    student = dict(photo.con.execute("SELECT * FROM students WHERE user_id = ?", (photo.uid,)).fetchone())
    admin_accounts.run(photo.con, command, None, True, None)
    assert not photo.con.execute("SELECT 1 FROM students WHERE user_id = ?", (photo.uid,)).fetchone()
    for table in ("timetable_reads", "timetable_yes"):
        assert not photo.con.execute(f"SELECT 1 FROM {table} WHERE user_id = ?", (photo.uid,)).fetchone()
    assert photo.con.execute("SELECT COUNT(*) FROM timetable_read_budget").fetchone()[0] == 2
    photo.con.execute(f"INSERT INTO students ({','.join(student)}) VALUES ({','.join('?' for _ in student)})", tuple(student.values()))
    assert send(x, q="").status_code == 403 and draft(x)["pictures"] == 0


@pytest.mark.parametrize("begins", ["09:50", "09:55"])
def test_photo_rejects_nonpositive_effective_class_duration(photo, begins):
    x, _ = photo()
    assert send(x).status_code == 200
    body = draft(x)
    body["classes"][0].update(begins=begins, ends="10:00")
    assert x.put(WEEK, headers=tma(1), json=body).status_code == 400
    assert saved(photo.con) == [] and draft(x)["pictures"] == 1


@pytest.mark.parametrize("cleanup", ["startup", "daytime"])
def test_photo_retention_catches_up_outside_statistics_window(photo, monkeypatch, cleanup):
    x, _ = photo()
    assert send(x).status_code == 200
    at = logic.now()
    # Three days later at local noon, without an unfinished statistics sweep to resume.
    noon = ((at + logic.core.TZ) // 86400 + 3) * 86400 + 12 * 3600 - logic.core.TZ
    set_clock(monkeypatch, lambda: noon)
    photo.con.execute("DELETE FROM meta WHERE key IN ('stats_day', 'stats_sweeps')")
    if cleanup == "startup":
        server.create(dataclasses.replace(photo.cfg, timetable_photo=False))
    else:
        logic.stats_day(photo.con)
    assert photo.con.execute("SELECT COUNT(*) FROM timetable_reads").fetchone()[0] == 0
    assert not photo.con.execute("SELECT 1 FROM meta WHERE key IN ('stats_day', 'stats_sweeps')").fetchone()


@pytest.mark.parametrize("removal", ["erase", "unlink"])
def test_removed_accounts_still_spend_the_global_photo_budget(photo, monkeypatch, removal):
    from helpers import delete_now
    from kbtu import admin_accounts

    x, got = photo()
    at = logic.now()
    set_clock(monkeypatch, lambda: at)
    monkeypatch.setattr(tt, "ALL_A_DAY", 1)
    assert send(x).status_code == 200
    if removal == "erase":
        delete_now(x, photo.cfg, tma(1))
    else:
        admin_accounts.run(photo.con, ["unlink", "1"], None, True, None)
    assert not photo.con.execute("SELECT 1 FROM timetable_reads WHERE user_id = ?", (photo.uid,)).fetchone()
    other = login(x, 2, "bek")
    photo.con.execute("UPDATE students SET consent_version = ? WHERE user_id = ?", (logic.CONSENT, other["id"]))
    blocked = x.post(URL + YES, headers=tma(2), content=picture())
    assert blocked.status_code == 429 and len(got) == 1
    assert [r[1] for r in photo.con.execute("PRAGMA table_info(timetable_read_budget)")] == ["at"]
    set_clock(monkeypatch, lambda: at + 86400)
    tt.forget(photo.con)
    assert not photo.con.execute("SELECT 1 FROM timetable_read_budget").fetchone()
    assert x.post(URL + YES, headers=tma(2), content=picture()).status_code == 200
