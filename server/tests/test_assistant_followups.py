"""KRI in a conversation (a student, Dec 30: "every message starts from zero", "it answers differently every time", "bad
with dates"): a follow-up that names nothing of its own is looked up with the turn before it, the same question gets
the same call, and dates come spelled out, a later day's classes put in by our server after the model."""
from __future__ import annotations

import calendar
import json

from kbtu import llm
from kbtu.logic import Viewer, assistant, assistant_brief, assistant_campus, assistant_quick, assistant_quota
from test_core import _board_on, env, login, set_clock, tma  # noqa: F401 (env: the fixture)


def _clock(monkeypatch, t: int) -> None:
    set_clock(monkeypatch, lambda: t)
    for m in (assistant_brief, assistant_campus, assistant_quick, assistant_quota):
        monkeypatch.setattr(m, "now", lambda: t)


def test_a_follow_up_finds_what_the_turn_before_asked_about(env, con, monkeypatch):
    c, cfg = env
    ann = login(c, 1, "ann")
    t = calendar.timegm((2026, 11, 23, 4, 30, 0))  # Monday, 09:30 in Almaty
    _clock(monkeypatch, t)
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, description, official, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'x', '', 1, 0)")
    con.execute("""INSERT INTO events (id, org_id, status, title, description, visibility, starts_at, created_at, updated_at)
        VALUES (7, 1, 'published', 'Hackathon', 'Bring a laptop.', 'public', ?, 0, 0)""", (t + 30 * 86400,))  # a month ahead: found by its name alone
    v = Viewer(ann["id"], "user", True)
    first = [{"role": "user", "text": "when is the hackathon?"}, {"role": "assistant", "text": "On 23 December."}]
    for q in ("and what time does it start?", "is it in the main building or somewhere else?"):  # 5 and 9 words
        alone = assistant.prompt(con, v, {"q": q}, "en")[0][1]["content"]
        assert "Hackathon" not in alone
        msgs, ok = assistant.prompt(con, v, {"q": q, "history": first}, "en")
        assert "Hackathon" in msgs[1]["content"] and 7 in ok["event"], q  # before: only a question under 4 words was
        assert [m["content"] for m in msgs[2:]] == ["when is the hackathon?", '{"text": "On 23 December."}', q]  # the talk too, its answers in the form asked of it
    # Russian and Kazakh: "and where will it be?", "where is it?" point back; "where is the library?" doesn't
    ru = "\u0430 \u0433\u0434\u0435 \u043e\u043d \u0431\u0443\u0434\u0435\u0442 \u0432 \u0438\u0442\u043e\u0433\u0435?"
    kk = "\u043e\u043b \u049b\u0430\u0439 \u0436\u0435\u0440\u0434\u0435 \u04e9\u0442\u0435\u0434\u0456 \u0435\u043a\u0435\u043d?"
    for q in (ru, kk):
        assert assistant.docs_query({"q": q, "history": first}) == f"when is the hackathon? {q}"
    assert assistant.docs_query({"q": "where is the main library of the university?", "history": first}) == "where is the main library of the university?"
    con.close()


def test_the_same_question_is_the_same_call(env, con, monkeypatch):
    """The prompt has no randomness of its own; the model is asked at temperature 0 (it was 0.3)."""
    c, cfg = env
    login(c, 1, "ann")
    _board_on(c, cfg)
    _clock(monkeypatch, calendar.timegm((2026, 11, 23, 4, 30, 0)))  # the brief's "Now" stands still between the two
    calls: list = []

    async def fake(cfg_, http, msgs, **kw):
        calls.append((msgs, kw["temperature"]))
        return json.dumps({"text": "Room 264.", "actions": []}), "x"
    monkeypatch.setattr(llm, "chat", fake)
    for _ in range(2):
        assistant_quota._HITS.clear()
        assert c.post("/api/assistant", headers=tma(1), json={"q": "which documents do I need for a transfer?"}).status_code == 200
    (a, ta), (b, tb) = calls
    assert ta == tb == 0 and a == b
    con.close()


def test_dates_are_spelled_out_across_the_new_year(env, con, monkeypatch):
    c, cfg = env
    ann = login(c, 1, "ann")
    _clock(monkeypatch, calendar.timegm((2026, 12, 31, 9, 0, 0)))  # Thursday 14:00 in Almaty
    text = assistant.brief(con, Viewer(ann["id"], "user", True))[0]
    assert "Now: Thursday, 31 December 2026, 14:00 (Almaty). The coming days: tomorrow Fri 01 Jan 2027; Sat 02 Jan 2027;" in text
    assert "Tue 05 Jan 2027" in text and "Wed 13 Jan 2027." in text
    con.close()


def test_a_later_days_classes_come_from_our_server(env, con, monkeypatch):
    c, cfg = env
    ann = login(c, 1, "ann")
    _clock(monkeypatch, calendar.timegm((2026, 11, 23, 4, 30, 0)))  # Monday, 09:30 in Almaty, in the autumn term
    con.execute("DELETE FROM schedule_classes")
    con.executemany("""INSERT INTO schedule_classes (user_id, weekday, begins, ends, subject, kind, room, teacher)
        VALUES (?, ?, ?, ?, ?, 'lecture', ?, 'T')""", [(ann["id"], 1, "09:00", "10:00", "Calculus", "305"),
                                                       (ann["id"], 5, "12:00", "13:00", "Friday Physics", "251A")])
    v = Viewer(ann["id"], "user", True)
    facts = assistant.prompt(con, v, {"q": "what classes do I have on Friday?"}, "en")[0][1]["content"]
    assert "Friday Physics" not in facts and "[CLASSES YYYY-MM-DD]" in facts and "Fri 27 Nov 2026" in facts  # the policy: two days only
    fill = assistant.filler(con, v, "en")
    out = fill("Your Friday:\n[CLASSES 2026-11-27]")
    assert "Fri, 27 Nov:" in out and "12:00-12:50 Friday Physics, room 251A" in out
    assert "Friday Physics" not in assistant.redact(out)  # out of the history the model reads next
    assert "no classes" in fill("[CLASSES 2026-11-25]")  # a Wednesday with none
    assert "no classes" in fill("[CLASSES 2026-12-19]")  # the exams
    assert "that term's timetable isn't in the app yet" in fill("[CLASSES 2027-01-29]")  # spring, its week not saved
    con.close()
