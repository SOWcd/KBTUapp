"""KRI's short brief: the next class, public club activities and an event's preparation text, without profile data."""
from __future__ import annotations

import calendar
import json
from pathlib import Path

import pytest

from kbtu.logic import Viewer, assistant, assistant_brief, assistant_campus, assistant_quick, assistant_quota
from test_core import env, login, set_clock  # noqa: F401 (env: the fixture)


def _clock(monkeypatch, fake) -> None:
    """The assistant's clock: each of its modules that reads the time (the brief, the campus, what is filled in, the day's uses)."""
    for m in (assistant_brief, assistant_campus, assistant_quick, assistant_quota):
        monkeypatch.setattr(m, "now", fake)


def test_next_class_uses_only_my_two_days_and_no_identity(env, con, monkeypatch):
    c, cfg = env
    ann, bob = login(c, 1, "ann"), login(c, 2, "bob")
    clock = [calendar.timegm((2026, 11, 23, 4, 30, 0))]  # Monday, 09:30 in Almaty
    set_clock(monkeypatch, lambda: clock[0])
    _clock(monkeypatch, lambda: clock[0])
    con.execute("DELETE FROM schedule_classes")
    con.execute("UPDATE students SET email = 'private@example.invalid', phone = '+77001234567' WHERE user_id = ?", (ann["id"],))
    con.executemany("""INSERT INTO schedule_classes (user_id, weekday, begins, ends, subject, kind, room, teacher)
        VALUES (?, ?, ?, ?, ?, 'lecture', ?, 'Private Teacher')""", [
        (ann["id"], 1, "09:00", "10:00", "Calculus", "305"),
        (ann["id"], 1, "10:00", "11:00", "Physics", "251A"),
        (ann["id"], 2, "09:00", "09:50", "Networks", None),
        (ann["id"], 3, "12:00", "13:00", "Outside two days", "399"),
        (bob["id"], 1, "09:45", "10:45", "Other student subject", "398"),
    ])
    viewer = Viewer(ann["id"], "user", True)
    msgs, ok = assistant.prompt(con, viewer, {"q": "where is my next class?"}, "en")
    facts = msgs[1]["content"]
    assert "Next class (not yet started): today, 10:00-10:50 Physics (lecture), room 251A" in facts
    assert "Their classes today: 09:00-09:50 Calculus (lecture), room 305; 10:00-10:50 Physics" in facts
    assert "Their classes tomorrow: 09:00-09:50 Networks (lecture), room unknown" in facts
    assert "room 264, first-year support desk" in facts  # dean's office still comes from campus facts
    assert all(secret not in facts for secret in ("Ann", "Testov", "24Bann", "private@example.invalid", "+77001234567",
                                                  "Private Teacher", "Other student subject", "398", "Outside two days", "399"))
    out = assistant.answer(json.dumps({"text": "Physics at 10:00 in 251A.", "actions": [
        {"type": "map", "room": "251A"}, {"type": "map", "room": "398"}, {"type": "map", "room": "399"}]}), ok)
    assert out["actions"] == [{"type": "map", "room": "251a"}]

    clock[0] += 30 * 60  # exactly at the next class's start
    assert "Next class (not yet started): today, 10:00" in assistant.brief(con, viewer)[0]
    clock[0] += 1
    assert "Next class (not yet started): tomorrow, 09:00-09:50 Networks (lecture), room unknown" in assistant.brief(con, viewer)[0]
    con.execute("DELETE FROM schedule_classes WHERE user_id = ? AND weekday = 2", (ann["id"],))
    text, rooms, *_ = assistant.brief(con, viewer)  # nothing tomorrow: a later one never leaves the server (the policy, section 6)
    assert "Next class: none left today or tomorrow" in text and "Outside two days" not in text and "399" not in rooms
    assert "Their classes tomorrow: none" in text
    con.execute("DELETE FROM schedule_classes WHERE user_id = ?", (ann["id"],))
    text, rooms, *_ = assistant.brief(con, viewer)  # no week at all: how to add it, not a free day
    assert "their timetable isn't in the app yet" in text and "the timetable button shows how" in text
    assert "Their classes" not in text and "251a" not in rooms
    con.close()


def test_next_class_across_sunday_midnight(env, con, monkeypatch):
    c, cfg = env
    clock = [calendar.timegm((2026, 11, 22, 18, 59, 0))]  # Sunday, 23:59 in Almaty
    set_clock(monkeypatch, lambda: clock[0])  # the week is saved in autumn too
    ann = login(c, 1, "ann")  # the fixture's Monday Calculus class
    viewer = Viewer(ann["id"], "user", True)
    _clock(monkeypatch, lambda: clock[0])
    assert "Next class (not yet started): tomorrow, 09:00-09:50 Calculus (lecture), room 305" in assistant.brief(con, viewer)[0]
    clock[0] += 60
    assert "Next class (not yet started): today, 09:00-09:50 Calculus (lecture), room 305" in assistant.brief(con, viewer)[0]
    con.close()


def test_next_class_after_the_weeks_last_one(env, con, monkeypatch):
    c, cfg = env
    t = [calendar.timegm((2026, 11, 28, 13, 0, 0))]  # Saturday, 18:00 in Almaty
    set_clock(monkeypatch, lambda: t[0])  # the week is saved in autumn too
    ann = login(c, 1, "ann")  # the fixture's Monday Calculus class
    viewer = Viewer(ann["id"], "user", True)
    _clock(monkeypatch, lambda: t[0])
    text = assistant.brief(con, viewer)[0]
    assert "Next class: none left today or tomorrow" in text and "Calculus" not in text
    t[0] = calendar.timegm((2026, 11, 23, 5, 0, 0))  # Monday 10:00, its only class over
    text = assistant.brief(con, viewer)[0]
    assert "Next class: none left today or tomorrow" in text and "Their classes today: 09:00-09:50 Calculus" in text
    con.close()


@pytest.mark.parametrize("school", ["\u0428\u0418\u0422\u0438\u0418", "\u0428\u043a\u043e\u043b\u0430 \u0438\u043d\u0444\u043e\u0440\u043c\u0430\u0446\u0438\u043e\u043d\u043d\u044b\u0445 "
                                    "\u0442\u0435\u0445\u043d\u043e\u043b\u043e\u0433\u0438\u0439 \u0438 \u0438\u043d\u0436\u0435\u043d\u0435\u0440\u0438\u0438", "site", "IT"])
def test_my_dean_office_from_any_spelling_of_my_school(env, con, school):
    c, cfg = env
    ann = login(c, 1, "ann")
    con.execute("UPDATE students SET school = ? WHERE user_id = ?", (school, ann["id"]))
    assert f"school {school} (School of IT and Engineering)" in assistant.brief(con, Viewer(ann["id"], "user", True))[0]
    con.close()


def test_a_named_club_brings_its_recent_events_and_posts(env, con, monkeypatch):
    c, cfg = env
    ann = login(c, 1, "ann")
    t = calendar.timegm((2026, 12, 8, 6, 0, 0))
    _clock(monkeypatch, lambda: t)
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, description, official, created_at) VALUES (1, 'kn', 'club', 'Knights', 'K', 'x', '', 1, 0)")
    con.executemany("""INSERT INTO events (id, org_id, status, title, description, visibility, starts_at, created_at, updated_at)
        VALUES (?, 1, ?, ?, '', ?, ?, 0, 0)""", [(1, "published", "Blitz night", "public", t - 10 * 86400),
                                                  (2, "published", "Team only", "members", t - 5 * 86400),
                                                  (3, "draft", "Draft cup", "public", t - 3 * 86400),
                                                  (4, "published", "Ancient cup", "public", t - 200 * 86400)])
    con.executemany("""INSERT INTO posts (org_id, audience, title, body, created_at, hidden_at) VALUES (1, ?, ?, ?, ?, ?)""",
                    [("public", "Weekly practice", "Every Thursday, room 305.", t - 86400, None),
                     ("clubs", "Inner news", "x", t - 86400, None), ("public", "Removed", "x", t - 86400, 1)])
    viewer = Viewer(ann["id"], "user", True)
    msgs, ok = assistant.prompt(con, viewer, {"q": "what do knights do?"}, "en")
    facts = msgs[1]["content"]
    assert "Event [1] Blitz night" in facts and 1 in ok["event"]
    assert "Weekly practice. Every Thursday, room 305." in facts
    assert all(x not in facts for x in ("Team only", "Draft cup", "Ancient cup", "Inner news", "Removed"))
    assert "Blitz night" not in assistant.brief(con, viewer, q="what is on?")[0]  # only for the club asked about
    con.close()


def test_active_club_descriptions_without_an_event_or_card(env, con):
    c, cfg = env
    ann = login(c, 1, "ann")
    clubs = [(1, "Arthouse", "Painting and exhibitions."), (2, "Choice", "Debates and public speaking."),
             (3, "Faces", "Acting and theatre."), (4, "Knights", "Chess practice and tournaments."),
             (5, "Studex", "Student exchanges and cultural activities."), (6, "New club", "")]
    con.executemany("""INSERT INTO orgs (id, slug, kind, name, short, emoji, description, created_at)
        VALUES (?, ?, 'club', ?, 'C', 'x', ?, 0)""", [(oid, f"club{oid}", name, about) for oid, name, about in clubs])
    con.executemany("""INSERT INTO orgs (id, slug, kind, name, short, emoji, description, status, created_at)
        VALUES (?, ?, 'club', ?, 'C', 'x', 'Private activities', ?, 0)""",
                    [(7, "hidden", "Hidden club", "hidden"), (8, "archived", "Archived club", "archived")])
    viewer = Viewer(ann["id"], "user", True)
    msgs, ok = assistant.prompt(con, viewer, {"q": "what does arthouse do?"}, "en")
    facts = msgs[1]["content"]
    for oid, name, about in clubs:
        assert f"[club {oid}] {name}. About: {about or 'not specified'}" in facts
    assert "Private activities" not in facts and "Hidden club" not in facts and "Archived club" not in facts
    assert ok["club"] == {1, 2, 3, 4, 5, 6}
    out = assistant.answer(json.dumps({"text": "Painting and exhibitions.", "actions": [
        {"type": "club", "id": 1}, {"type": "club", "id": 7}, {"type": "club", "id": 8}]}), ok)
    assert out["actions"] == [{"type": "club", "id": 1}]
    con.close()


def test_named_club_and_event_survive_a_full_brief(env, con, monkeypatch):
    c, cfg = env
    ann = login(c, 1, "ann")
    t = calendar.timegm((2026, 11, 24, 4, 0, 0))
    _clock(monkeypatch, lambda: t)
    con.executemany("""INSERT INTO orgs (id, slug, kind, name, short, emoji, description, official, created_at)
        VALUES (?, ?, 'club', ?, 'C', 'x', ?, 1, 0)""",
                    [(oid, f"club{oid}", f"Club {oid}", "Activities " * 60) for oid in range(1, 51)])
    con.execute("UPDATE orgs SET name = 'Faces', slug = 'faces', abbr = 'FC', description = ? WHERE id = 50",
                ("Theatre, acting and stage productions.\n" + "Details " * 60 + "OMITTED_TAIL",))
    con.executemany("""INSERT INTO events (id, org_id, status, title, description, starts_at, created_at, updated_at)
        VALUES (?, 50, 'published', ?, ?, ?, 0, 0)""",
                    [(eid, f"Performance {eid}", "Programme " * 180 + ". Bring a notebook.", t + eid * 60) for eid in range(1, 16)])
    viewer = Viewer(ann["id"], "user", True)
    for body in ({"q": "what does Faces do?"}, {"q": "FC?"},
                 {"q": "and activities?", "history": [{"role": "user", "text": "Faces"}]}):
        msgs, ok = assistant.prompt(con, viewer, body, "en")
        facts = msgs[1]["content"]
        assert "[club 50] Faces. About: Theatre, acting and stage productions." in facts
        assert "OMITTED_TAIL" not in facts and 50 in ok["club"]
        assert len(facts) < assistant.FACTS_MAX + len(assistant.WINGS_SAID) + 300
    for question in ("what is on today?", "what to bring to Performance 15?"):
        text, _, events, allowed = assistant.brief(con, viewer, q=question)
        assert len(text) <= assistant.FACTS_MAX and events
        if "15" in question:
            assert 15 in events and "Event [15] Performance 15" in text and "Bring a notebook." in text
        for oid in range(1, 51):
            assert (oid in allowed) == (f"[club {oid}]" in text or f"(club {oid})" in text)
        for eid in range(1, 16):
            assert (eid in events) == (f"Event [{eid}]" in text)
    con.close()


def test_event_preparation_is_public_text_only(env, con, monkeypatch):
    c, cfg = env
    ann = login(c, 1, "ann")
    t = calendar.timegm((2026, 11, 24, 4, 0, 0))
    _clock(monkeypatch, lambda: t)
    con.execute("""INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at)
        VALUES (1, 'faces', 'club', 'Faces', 'F', 'x', 1, 0)""")
    con.execute("""INSERT INTO orgs (id, slug, kind, name, short, emoji, official, status, created_at)
        VALUES (2, 'hidden', 'club', 'Hidden', 'H', 'x', 1, 'hidden', 0)""")
    con.executemany("""INSERT INTO events (id, org_id, status, title, description, visibility, school, hidden_at,
        starts_at, price, pay_to_name, pay_phone, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 500, 'Private Payee', '+77001234567', 0, 0)""", [
        (1, 1, "published", "Casting", "Welcome. " * 160 + "Prepare a two-minute monologue. Bring indoor shoes.", "public", None, None, t + 3600),
        (2, 1, "draft", "Draft secret", "Bring draft secret.", "public", None, None, t + 3600),
        (3, 1, "published", "Team secret", "Bring team secret.", "members", None, None, t + 3600),
        (4, 1, "published", "School secret", "Bring school secret.", "public", "SITE", None, t + 3600),
        (5, 1, "published", "Hidden secret", "Bring hidden secret.", "public", None, 1, t + 3600),
        (6, 2, "published", "Club secret", "Bring club secret.", "public", None, None, t + 3600),
        (7, 1, "published", "Plain event", "An evening of games.", "public", None, None, t + 7200),
    ])
    viewer = Viewer(ann["id"], "user", True)
    for extra in ({}, {"context": {"kind": "event", "id": 1}}):
        msgs, ok = assistant.prompt(con, viewer, {"q": "what to bring to Casting?", **extra}, "en")
        facts = msgs[1]["content"]
        assert "Prepare a two-minute monologue. Bring indoor shoes." in facts
        assert "secret" not in facts and "Private Payee" not in facts and "+77001234567" not in facts
        assert ok["event"] == {1, 7}
        out = assistant.answer(json.dumps({"text": "Bring indoor shoes.", "actions": [
            {"type": "event", "id": 1}, {"type": "event", "id": 3}]}), ok)
        assert out["actions"] == [{"type": "event", "id": 1}]
    assert "Plain event" in facts and "An evening of games." in facts
    con.close()


@pytest.mark.parametrize("instruction", [
    "No need to bring a laptop. Bring indoor shoes.",
    "Do not\nbring food.",
    "Prepare a two-minute monologue.",
    "What to bring:\n- A notebook\n- Indoor shoes",
    "\u0412\u043e\u0437\u044c\u043c\u0438\u0442\u0435 \u0441 \u0441\u043e\u0431\u043e\u0439 \u043d\u043e\u0443\u0442\u0431\u0443\u043a.",
    "\u0414\u04d9\u043f\u0442\u0435\u0440 \u0430\u043b\u044b\u043f \u043a\u0435\u043b\u0456\u04a3\u0456\u0437.",
])
def test_preparation_at_the_end_of_a_long_announcement(instruction):
    flat = " ".join(instruction.split())
    excerpt = assistant._event_about("A public event. " * 100 + instruction)
    assert excerpt.endswith(flat) and len(excerpt) <= 320
    card = assistant._event_about("We teach robotics. " + "Welcome. " * 160 + instruction, 1200)
    assert card.startswith("We teach robotics.") and card.endswith(flat) and len(card) <= 1200
    assert assistant._event_about("We teach robotics. Bring a laptop.") == "We teach robotics. Bring a laptop."
    assert assistant._event_about("") == ""


def test_current_week_and_exam_dates_from_the_apps_calendar(env, con, monkeypatch):
    c, cfg = env
    ann = login(c, 1, "ann")  # year 2, SITE, a bachelor's ID
    t = calendar.timegm((2026, 12, 10, 6, 0, 0))  # Thursday, 11:00 in Almaty
    _clock(monkeypatch, lambda: t)
    viewer = Viewer(ann["id"], "user", True)
    text = assistant.prompt(con, viewer, {"q": "what week is it and when are the exams?"}, "en")[0][1]["content"]
    assert "Academic calendar (theirs, as the app shows it): today is 2026-12-10, teaching week 15 of 15." in text
    assert "Classes 2026-09-01 to 2026-12-12; Exams, finals 2026-12-14 to 2026-12-30; Public holiday 2026-12-16" in text
    assert "ISE students" not in text and "first-year students" not in text  # another school's and year's rows
    con.execute("UPDATE students SET school = 'ISE', course = NULL WHERE user_id = ?", (ann["id"],))
    text = assistant.brief(con, viewer)[0]
    assert "Exams, finals (ISE students) 2026-12-14 to 2026-12-26" in text
    con.execute("UPDATE students SET school = 'SITE', student_id = '26MD0001' WHERE user_id = ?", (ann["id"],))
    text = assistant.brief(con, viewer)[0]
    assert "master" not in text and "Exams, finals 2026-12-21 to 2027-01-08" in text
    _clock(monkeypatch, lambda: calendar.timegm((2027, 8, 10, 6, 0, 0)))  # the summer break
    assert "not in a teaching term" in assistant.brief(con, viewer)[0]
    con.close()


def test_a_named_club_without_an_about_brings_its_page(env, con, monkeypatch):
    c, cfg = env
    ann = login(c, 1, "ann")
    t = calendar.timegm((2026, 12, 8, 6, 0, 0))
    _clock(monkeypatch, lambda: t)
    con.execute("""INSERT INTO orgs (id, slug, kind, name, short, emoji, description, official, recruiting, links, category,
        join_questions, created_at) VALUES (1, 'arthousekbtu', 'club', 'ArtHouse', 'A', 'x', '', 1, 1, ?, 'art', ?, 0)""",
                (json.dumps(["https://instagram.com/arthouse"]), json.dumps([["k1", "Show your portfolio", [], 1, None]])))
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, description, created_at) VALUES (2, 'other', 'club', 'Other', 'O', 'x', '', 0)")
    viewer = Viewer(ann["id"], "user", True)
    msgs, ok = assistant.prompt(con, viewer, {"q": "arthouse entry requirements?"}, "en")
    facts = msgs[1]["content"]
    assert ("[club 1] ArtHouse; a student club; registered with the university; 0 members; taking join requests (the Apply button"
            in facts and "links: https://instagram.com/arthouse; category: art; its application asks: Show your portfolio" in facts)
    assert "[club 2] Other;" not in facts and 1 in ok["club"]  # only the club the question names gets its page
    con.close()


def test_no_timetable_is_a_known_how_to(env, con, monkeypatch):
    c, cfg = env
    t = calendar.timegm((2026, 11, 24, 4, 0, 0))  # classes run: between terms the answer is the dates
    set_clock(monkeypatch, lambda: t)
    _clock(monkeypatch, lambda: t)
    ann = login(c, 1, "ann")
    con.execute("DELETE FROM schedule_classes")
    text = assistant.brief(con, Viewer(ann["id"], "user", True))[0]
    assert "Next class: their timetable isn't in the app yet, so the answer is how to add it (known true)." in text
    con.close()


def test_a_past_terms_week_is_no_timetable(env, con, monkeypatch):
    c, cfg = env
    clock = [calendar.timegm((2026, 12, 10, 7, 0, 0))]
    set_clock(monkeypatch, lambda: clock[0])
    _clock(monkeypatch, lambda: clock[0])
    ann = login(c, 1, "ann")
    con.execute("UPDATE students SET school = 'ISE' WHERE user_id = ?", (ann["id"],))
    con.execute("UPDATE schedule_classes SET term = '2026-fall'")
    said = lambda: assistant.brief(con, Viewer(ann["id"], "user", True))[0]  # noqa: E731
    clock[0] = calendar.timegm((2027, 1, 3, 7, 0, 0))  # Sunday; ISE's spring classes begin tomorrow
    assert "Their classes today: none" in said() and "Their classes tomorrow: not known" in said()
    assert "none left today or tomorrow" not in said() and "Calculus" not in said()
    clock[0] += 86400
    assert "their timetable isn't in the app yet" in said() and "Calculus" not in said()
    con.close()


@pytest.mark.parametrize("school, day, week, lang, want", [
    ("SITE", (2026, 12, 27), None, "ru", "\u041f\u0430\u0440 \u0441\u0435\u0439\u0447\u0430\u0441 \u043d\u0435\u0442: \u0441\u0435\u0441\u0441\u0438\u044f \u0434\u043e 30 \u0434\u0435\u043a\u0430\u0431\u0440\u044f, \u043a\u0430\u043d\u0438\u043a\u0443\u043b\u044b \u0441 31 \u0434\u0435\u043a\u0430\u0431\u0440\u044f, \u043f\u0430\u0440\u044b \u0441 18 \u044f\u043d\u0432\u0430\u0440\u044f.\n\u0420\u0430\u0441\u043f\u0438\u0441\u0430\u043d\u0438\u044f \u043d\u043e\u0432\u043e\u0433\u043e \u0441\u0435\u043c\u0435\u0441\u0442\u0440\u0430 \u0432 \u043f\u0440\u0438\u043b\u043e\u0436\u0435\u043d\u0438\u0438 \u0435\u0449\u0451 \u043d\u0435\u0442."),
    ("SITE", (2027, 1, 6), "2027-spring", "en", "No classes now: it's the break, classes from 18 Jan.\nFirst class: Tue, 19 Jan, 10:00, Physics, room 251A."),
    ("ISE", (2026, 12, 27), None, "kk", "\u049a\u0430\u0437\u0456\u0440 \u0441\u0430\u0431\u0430\u049b \u0436\u043e\u049b: \u043a\u0430\u043d\u0438\u043a\u0443\u043b 28 \u0436\u0435\u043b\u0442\u043e\u049b\u0441\u0430\u043d \u043a\u04af\u043d\u0456\u043d\u0435\u043d, \u0441\u0430\u0431\u0430\u049b\u0442\u0430\u0440 4 \u049b\u0430\u04a3\u0442\u0430\u0440 \u043a\u04af\u043d\u0456\u043d\u0435\u043d.\n\u0416\u0430\u04a3\u0430 \u0441\u0435\u043c\u0435\u0441\u0442\u0440\u0434\u0456\u04a3 \u043a\u0435\u0441\u0442\u0435\u0441\u0456 \u049b\u043e\u0441\u044b\u043c\u0448\u0430\u0434\u0430 \u04d9\u043b\u0456 \u0436\u043e\u049b."),
], ids=["session", "break", "ise"])
def test_between_terms_the_server_writes_the_dates(env, con, monkeypatch, school, day, week, lang, want):
    c, cfg = env
    t = calendar.timegm((*day, 6, 0, 0))  # 11:00 in Almaty
    set_clock(monkeypatch, lambda: t)
    _clock(monkeypatch, lambda: t)
    ann = login(c, 1, "ann")
    con.execute("UPDATE students SET school = ? WHERE user_id = ?", (school, ann["id"]))
    con.execute("UPDATE schedule_classes SET term = '2026-fall'")
    if week:
        con.execute("UPDATE schedule_classes SET term = ?, weekday = 2, begins = '10:00', ends = '10:50', subject = 'Physics', room = '251A'", (week,))
    viewer = Viewer(ann["id"], "user", True)
    text = assistant.brief(con, viewer, lang)[0]
    assert "Next class: none now, it is between terms." in text and "[CLASSES]" in text
    assert "none left today or tomorrow" not in text and "Physics" not in text  # a later class never goes to the model
    said = assistant.filler(con, viewer, lang)("[CLASSES]")
    assert said.strip("\u2063\u2064") == want and assistant.redact(said) == "(hidden)"
    con.execute("DELETE FROM schedule_classes")  # one who never added a week gets the dates too, not how to add it
    assert "it is between terms" in assistant.brief(con, viewer, lang)[0]
    con.close()


def test_no_classes_only_between_terms():
    s, off = {"student_id": "24B000000", "school": "SITE", "course": 2}, assistant_campus.no_classes
    assert not off(s, "2026-12-12", "2026-fall") and not off(s, "2027-01-18", "2027-spring")
    assert off(s, "2026-12-13", "2026-fall") == {"exams": ("2026-12-14", "2026-12-30"), "break": ("2026-12-31", "2027-01-17"),
                                                 "study": ("2027-01-18", "2027-05-01")}
    assert off(s, "2027-06-01", "2027-spring") == {"break": ("2027-05-31", "2027-08-31")}  # the summer term is by choice
    assert off(s, "2027-06-01", "2027-summer")["study"] == ("2027-06-07", "2027-07-17")


@pytest.mark.parametrize("school", ["LW", "School of Law", "law"])
def test_a_school_without_a_known_dean_office_is_never_guessed(env, con, school):
    c, cfg = env
    ann = login(c, 1, "ann")
    con.execute("UPDATE students SET school = ? WHERE user_id = ?", (school, ann["id"]))
    text = assistant.brief(con, Viewer(ann["id"], "user", True))[0]
    assert f"school {school}, year 2" in text and "Other schools' dean's offices: unknown." in text
    con.close()


def test_no_class_in_week_16():
    s = {"student_id": "24B000000", "school": "SITE"}
    assert assistant.has_classes(s, "2026-12-12")
    assert not any(assistant.has_classes(s, f"2026-12-{d}") for d in (14, 15, 25))
    assert assistant.has_classes(s, "2027-01-19") and not assistant.has_classes(s, "2026-10-26")
    assert assistant.has_classes({"student_id": "26MD0000", "school": None}, "2026-12-14")  # master's end a week later


def test_who_recruits_now_and_nothing_of_my_applications(env, con, monkeypatch):
    c, cfg = env
    ann = login(c, 1, "ann")
    t = calendar.timegm((2027, 1, 20, 6, 0, 0))
    _clock(monkeypatch, lambda: t)
    con.executemany("INSERT INTO users (id, tg_id, tg_first_name, created_at, seen_at) VALUES (?, ?, 'Guest', 0, 0)", [(i, 90000 + i) for i in range(900, 905)])
    con.executemany("""INSERT INTO orgs (id, slug, kind, name, short, emoji, description, category, recruiting, status, created_at)
        VALUES (?, ?, 'club', ?, 'C', 'x', ?, ?, ?, ?, 0)""", [
        (1, "late", "Late", "Business cases.", "business", 0, "active"), (2, "soon", "Soon", "", "volunteer", 0, "active"),
        (3, "always", "Always", "Chess.", "sport", 1, "active"), (4, "shut", "Shut", "Poetry.", "art", 0, "active"),
        (5, "stage", "Stage", "Theatre.", "art", 0, "active"), (6, "gone", "Gone", "x", "art", 1, "hidden"), (7, "tiny", "Tiny", "x", "art", 1, "active")])
    con.executemany("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, 'member', 0)", [(o, u) for o in range(1, 7) for u in range(900, 905)])
    con.executemany("INSERT INTO rounds (id, org_id, title, closes_at, status, created_by, created_at) VALUES (?, ?, 'Winter', ?, ?, 900, 0)", [
        (1, 1, t + 9 * 86400, "open"), (2, 2, t + 2 * 86400, "open"), (3, 4, t - 86400, "open")])  # the last one past its day
    con.execute("""INSERT INTO posts (org_id, audience, title, body, created_at, casting_from, casting_to, casting_place)
        VALUES (5, 'public', 'Come', 'x', 0, ?, ?, 'Room 305')""", (t + 3600, t + 7200))
    con.execute("INSERT INTO events (org_id, status, title, visibility, starts_at, created_at, updated_at) VALUES (2, 'published', 'Shelter day', 'public', ?, 0, 0)", (t - 86400,))
    v = Viewer(ann["id"], "user", True)
    asks = ("which clubs are recruiting now?", "\u043a\u0430\u043a\u0438\u0435 \u043a\u043b\u0443\u0431\u044b \u0449\u0430\u0441 \u043d\u0430\u0431\u0438\u0440\u0430\u044e\u0442 \u043b\u044e\u0434\u0435\u0439 \u0438 \u0447\u0435\u043c \u043e\u043d\u0438 \u0437\u0430\u043d\u0438\u043c\u0430\u044e\u0442\u0441\u044f?",
            "\u049b\u0430\u0439 \u043a\u043b\u0443\u0431\u0442\u0430\u0440 \u043c\u04af\u0448\u0435 \u049b\u0430\u0431\u044b\u043b\u0434\u0430\u043f \u0436\u0430\u0442\u044b\u0440?", "which club suits me if I like volunteering")
    before = [assistant.prompt(con, v, {"q": q}, "en")[0] for q in asks]
    for q in asks:
        msgs, ok = assistant.prompt(con, v, {"q": q}, "en")
        facts = msgs[1]["content"]
        assert assistant.CLUBS_RULE in msgs[0]["content"] and ok["club"] >= {1, 2, 3, 4, 5} and 6 not in ok["club"]
        assert "The clubs of the app: 3 recruit with an end date, 1 take applications any time, 1 don't recruit now." in facts
        assert [facts.index(f"[club {i}] ") for i in (5, 2, 1, 3, 4)] == sorted(facts.index(f"[club {i}] ") for i in range(1, 6))
        assert "[club 2] Soon; category: volunteer; RECRUITS: applications until Fri 22 Jan 2027 11:00. About: it has written nothing about itself. Its events: Shelter day" in facts
        assert "RECRUITS: a casting in person, Wed 20 Jan 2027 12:00 to Wed 20 Jan 2027 13:00, Room 305. About: Theatre." in facts
        assert "[club 3] Always; category: sport; RECRUITS: applications any time" in facts and "[club 4] Shut; category: art; not recruiting now" in facts
        assert "[club 7] Tiny; category" not in facts and "Gone" not in facts
    # my own applications change nothing of what the model gets
    con.execute("INSERT INTO round_apps (round_id, user_id, departments, answers, created_at, updated_at) VALUES (1, ?, '[]', '{}', 0, 0)", (ann["id"],))
    con.execute("INSERT INTO join_requests (org_id, user_id, created_at) VALUES (3, ?, 0)", (ann["id"],))
    assert [assistant.prompt(con, v, {"q": q}, "en")[0] for q in asks] == before
    for q in ("what is on this week?", "how do I create a club?", "where is the library?", "when are the exams?", "is Always recruiting?"):  # not theirs to pay for
        msgs, _ = assistant.prompt(con, v, {"q": q}, "en")
        assert assistant.CLUBS_RULE not in msgs[0]["content"] and "The clubs of the app" not in msgs[1]["content"], q
    assert "recruiting; a casting in person" in assistant.prompt(con, v, {"q": "what does Stage do?"}, "en")[0][1]["content"]
    con.close()


def test_many_clubs_keep_every_name_and_the_one_asked_for(env, con, monkeypatch):
    c, cfg = env
    ann = login(c, 1, "ann")
    con.executemany("INSERT INTO users (id, tg_id, tg_first_name, created_at, seen_at) VALUES (?, ?, 'Guest', 0, 0)", [(i, 90000 + i) for i in range(900, 905)])
    con.executemany("INSERT INTO orgs (id, slug, kind, name, short, emoji, description, recruiting, created_at) VALUES (?, ?, 'club', ?, 'C', 'x', ?, ?, 0)",
                    [(i, f"c{i}", f"Circle {i}", "Debates every Friday." if i == 40 else "Meetings and more. " * 20, i != 40) for i in range(1, 41)])
    con.executemany("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, 'member', 0)", [(o, u) for o in range(1, 41) for u in range(900, 905)])
    text, _, _, clubs = assistant.brief(con, Viewer(ann["id"], "user", True), q="which club suits me if I like debates?")
    assert clubs == set(range(1, 41)) and "not recruiting now. About: Debates every Friday." in text
    assert len(text) < assistant.FACTS_MAX + assistant_brief.CLUBS_MAX + assistant_brief.CLUBS_MORE + 200
    con.close()


def test_a_question_about_places_gets_every_rooms_floor(env, con):
    c, cfg = env
    v = Viewer(login(c, 1, "ann")["id"], "user", True)
    floors = assistant_campus.map_floors()
    for q in ("\u0433\u0434\u0435 \u043a\u04311 \u0438 \u043a\u0430\u043a \u0442\u0443\u0434\u0430 \u043f\u0440\u043e\u0439\u0442\u0438 \u043e\u0442 \u0441\u0442\u043e\u043b\u043e\u0432\u043e\u0439?", "which floor is accounting on?"):
        msgs, ok = assistant.prompt(con, v, {"q": q}, "en")
        facts = msgs[1]["content"]
        line = next(x for x in facts.splitlines() if x.startswith("The floors of the rooms above"))
        said = {r: int(f) for part in line.split(": ", 1)[1].rstrip(".").split("; ") for f, rs in [part[6:].split(": ")] for r in rs.split(", ")}
        assert said["158"] == 1 and said["729"] == 2 and said["523"] == 5 and all(floors[r] == f for r, f in said.items())
        assert assistant_campus.BASEMENT_WAY in facts and "Canteen: the basement, floor 0" in facts and "KB Kazybek bi, floors 1-4" in facts  # up one floor, as the plan has it
    assert "The floors of the rooms above" not in assistant.prompt(con, v, {"q": "when are the exams?"}, "en")[0][1]["content"]
    con.close()


def test_floor_0_joins_the_canteen_and_every_wings_stairs():  # what BASEMENT_WAY says, on the graph the routes use
    g = json.loads((Path(assistant_campus.__file__).parents[1] / "map_graph_kbtu.json").read_text())
    at = {n["id"]: n for n in g["n"] if n["f"] == 0 and not n.get("b")}
    near = lambda u, v: min(at, key=lambda i: (at[i]["u"] - u) ** 2 + (at[i]["v"] - v) ** 2)  # noqa: E731
    seen, todo = set(), [near(.552, .602)]  # the canteen (web lib/map.ts SPOTS)
    while todo:
        if (i := todo.pop()) not in seen:
            seen.add(i)
            todo += [b if a == i else a for a, b in g["e"] if i in (a, b) and a in at and b in at]
    ups = {n["g"] for n in g["n"] if n.get("k") == "s" and n["f"] == 1}
    assert {1, 2, 4, 5} <= {at[i]["g"] for i in seen if at[i].get("k") == "s"} & ups  # Tole bi, Kazybek bi, Panfilov, Abylai Khan


@pytest.mark.parametrize('exact', [0, 1])
def test_timetable_text_never_authorizes_assistant_contacts(env, con, monkeypatch, exact):
    c, _ = env
    uid = login(c, 1, 'student')['id']
    clock = lambda: calendar.timegm((2027, 3, 1, 3, 0, 0))  # Monday before class
    set_clock(monkeypatch, clock)
    _clock(monkeypatch, clock)
    con.execute('DELETE FROM schedule_classes WHERE user_id = ?', (uid,))
    con.execute("""INSERT INTO schedule_classes (user_id, weekday, begins, ends, subject, kind, room, term, exact_end)
        VALUES (?, 1, '09:00', '10:00', 'Ask @untrusted_contact', 'lecture', 'https://untrusted.invalid', '2027-spring', ?)""", (uid, exact))
    messages, allowed = assistant.prompt(con, Viewer(uid, 'user', True), {'q': 'Where is my next class?'}, 'en')
    facts = messages[1]['content']
    assert '09:00-' in facts
    assert '@untrusted_contact' not in facts and 'https://untrusted.invalid' not in facts
    assert not {'@untrusted_contact', 'https://untrusted.invalid'} & assistant.contacts(allowed['facts'])
    answer = assistant.answer(json.dumps({'text': 'Contact @untrusted_contact\nVisit https://untrusted.invalid\nCheck your timetable.'}), allowed)
    assert answer['text'] == 'Check your timetable.'
