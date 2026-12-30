"""KRI's regression set: 60 questions a student really asks, in Russian, Kazakh and English, run through the brief and
the button whitelist with the model left out (no network, no quota). Each names the facts the brief must carry for a
right answer and the button that must survive; a retrieval change that drops one fails here. Clock: Tuesday
2026-11-24, 10:00 in Almaty, teaching week 13; a SITE second-year with a timetable, 40 clubs, 15 events this week."""
from __future__ import annotations

import calendar
import json

import pytest

from kbtu.logic import Viewer, assistant, assistant_brief, assistant_campus, assistant_quota
from test_core import env, login  # noqa: F401 (env: the fixture)

NOW = calendar.timegm((2026, 11, 24, 5, 0, 0))  # Tuesday, 10:00 in Almaty
CLUBS = [  # id, slug, name, abbr, About, its Russian About (ai.py's translation)
    (1, "robotics", "KBTU Robotics", "RBT", "\u0421\u043e\u0431\u0438\u0440\u0430\u0435\u043c \u0440\u043e\u0431\u043e\u0442\u043e\u0432 \u0438 \u0433\u043e\u0442\u043e\u0432\u0438\u043c\u0441\u044f \u043a \u0441\u043e\u0440\u0435\u0432\u043d\u043e\u0432\u0430\u043d\u0438\u044f\u043c \u043f\u043e \u0440\u043e\u0431\u043e\u0442\u043e\u0442\u0435\u0445\u043d\u0438\u043a\u0435.", None),
    (2, "knights", "Knights", "KN", "Chess practice and tournaments every week.", "\u0428\u0430\u0445\u043c\u0430\u0442\u044b: \u0442\u0440\u0435\u043d\u0438\u0440\u043e\u0432\u043a\u0438 \u0438 \u0442\u0443\u0440\u043d\u0438\u0440\u044b."),
    (3, "choice", "Choice", "CH", "\u0414\u0435\u0431\u0430\u0442\u044b \u0438 \u043e\u0440\u0430\u0442\u043e\u0440\u0441\u043a\u043e\u0435 \u0438\u0441\u043a\u0443\u0441\u0441\u0442\u0432\u043e.", None),
    (4, "komek", "Komek", "KO", "\u0412\u043e\u043b\u043e\u043d\u0442\u0451\u0440\u0441\u0442\u0432\u043e: \u043f\u043e\u043c\u043e\u0433\u0430\u0435\u043c \u043f\u0440\u0438\u044e\u0442\u0430\u043c \u0434\u043b\u044f \u0436\u0438\u0432\u043e\u0442\u043d\u044b\u0445.", None),
    (5, "soundlab", "Sound Lab", "SL", "Music band, vocals and guitar jams.", "\u041c\u0443\u0437\u044b\u043a\u0430\u043b\u044c\u043d\u0430\u044f \u0433\u0440\u0443\u043f\u043f\u0430, \u0432\u043e\u043a\u0430\u043b \u0438 \u0433\u0438\u0442\u0430\u0440\u0430."),
    (6, "gamedev", "GameDev KBTU", "GD", "\u0414\u0435\u043b\u0430\u0435\u043c \u0438\u0433\u0440\u044b \u043d\u0430 Unity.", None),
    (7, "faces", "Faces", "FC", "Acting and stage productions.", "\u0422\u0435\u0430\u0442\u0440, \u0430\u043a\u0442\u0451\u0440\u0441\u043a\u043e\u0435 \u043c\u0430\u0441\u0442\u0435\u0440\u0441\u0442\u0432\u043e \u0438 \u0441\u043f\u0435\u043a\u0442\u0430\u043a\u043b\u0438."),
    (8, "aiclub", "AI Club", "AIC", "Machine learning, Kaggle competitions and paper reading.", None),
    (9, "kbtufc", "KBTU FC", "FCK", "\u0424\u0443\u0442\u0431\u043e\u043b: \u0442\u0440\u0435\u043d\u0438\u0440\u043e\u0432\u043a\u0438 \u043f\u043e \u0441\u0440\u0435\u0434\u0430\u043c.", None),
    (10, "otaku", "Otaku", "OT", "", None),
] + [(n, f"club{n}", f"Club {n}", None, "Activities and meetings for our members. " * 5, None) for n in range(11, 41)]
EVENTS = [  # id, club, title, starts (from NOW), place, About, Russian title
    (101, 2, "Chess blitz tournament", 86400, "305", "Swiss system, five rounds. Bring your own chess clock.", "\u0411\u043b\u0438\u0446-\u0442\u0443\u0440\u043d\u0438\u0440 \u043f\u043e \u0448\u0430\u0445\u043c\u0430\u0442\u0430\u043c"),
    (102, 3, "Debate open cup", 2 * 86400, "Al-Farabi hall", "British parliamentary format.", None),
    (103, 1, "Robot sumo workshop", 3 * 86400, "Honeywell lab", "\u0421\u043e\u0431\u0435\u0440\u0451\u043c \u0440\u043e\u0431\u043e\u0442\u0430-\u0441\u0443\u043c\u043e\u0438\u0441\u0442\u0430. \u0412\u043e\u0437\u044c\u043c\u0438\u0442\u0435 \u0441 \u0441\u043e\u0431\u043e\u0439 \u043d\u043e\u0443\u0442\u0431\u0443\u043a.", None),
    (104, 5, "Open mic night", 4 * 86400, "Halyk Co-working", "Songs, poems and stand-up.", None),
    (105, 8, "Kaggle meetup", 5 * 86400, "", "We solve a competition together.", None),
    (106, 4, "\u041f\u043e\u043c\u043e\u0449\u044c \u043f\u0440\u0438\u044e\u0442\u0443", 2 * 86400 + 3 * 3600, "Almaty, Rozybakiev 1", "\u0415\u0434\u0435\u043c \u0432 \u043f\u0440\u0438\u044e\u0442, \u0431\u0435\u0440\u0451\u043c \u043a\u043e\u0440\u043c.", None),
    *[(100 + n, n, f"Filler meetup {n}", 6 * 86400 + n * 60, "Club room", "Programme " * 40, None) for n in range(11, 20)],
    (120, 8, "KBTU Hackathon 2027", 30 * 86400, "Main building", "48 hours, teams up to four.", "\u0425\u0430\u043a\u0430\u0442\u043e\u043d KBTU 2027"),
    (121, 12, "Winter ball", 20 * 86400, "Main building", "Dress code: evening.", None),
]

NEXT = "Next class (not yet started): today, 11:00-11:50 Physics (lecture), room 251A"
WEEK = ("Event [101] Chess blitz tournament", "Event [102] Debate open cup", "Event [103] Robot sumo workshop",
        "Event [104] Open mic night", "Event [105] Kaggle meetup", "Event [106]")
# (profile language, question, facts the answer needs, the button that must open, text that must not be there)
CASES = [
    # the next class and the timetable
    ("ru", "\u0433\u0434\u0435 \u0443 \u043c\u0435\u043d\u044f \u0441\u043b\u0435\u0434\u0443\u044e\u0449\u0430\u044f \u043f\u0430\u0440\u0430?", (NEXT,), {"type": "map", "room": "251a"}, ()),
    ("kk", "\u043a\u0435\u043b\u0435\u0441\u0456 \u0441\u0430\u0431\u0430\u0493\u044b\u043c \u049b\u0430\u0439\u0434\u0430?", (NEXT,), {"type": "map", "room": "251a"}, ()),
    ("en", "what's my next class?", (NEXT,), {"type": "map", "room": "251a"}, ()),
    ("ru", "\u043a\u0430\u043a\u0438\u0435 \u043f\u0430\u0440\u044b \u0437\u0430\u0432\u0442\u0440\u0430?", ("Their classes tomorrow: 09:00-09:50 Networks (lecture), room 404",), {"type": "timetable"}, ()),
    ("kk", "\u0435\u0440\u0442\u0435\u04a3 \u049b\u0430\u043d\u0434\u0430\u0439 \u0441\u0430\u0431\u0430\u049b\u0442\u0430\u0440 \u0431\u0430\u0440?", ("Their classes tomorrow: 09:00-09:50 Networks",), {"type": "timetable"}, ()),
    ("en", "do I have classes today?", ("Their classes today: 09:00-09:50 Calculus (lecture), room 305; 11:00-11:50 Physics",), {"type": "timetable"}, ()),
    # rooms on the map
    ("ru", "\u0433\u0434\u0435 404?", ("404: floor 4, the PF wing (Panfilov).",), {"type": "map", "room": "404"}, ()),
    ("ru", "\u0430\u0443\u0434\u0438\u0442\u043e\u0440\u0438\u044f 251\u0430 \u0433\u0434\u0435 \u043d\u0430\u0445\u043e\u0434\u0438\u0442\u0441\u044f", ("251a: floor 2, the TB wing (Tole bi).",), {"type": "map", "room": "251a"}, ()),
    ("en", "where is room 341", ("341: not on the app's map, its floor and place unknown",), None, ("341: floor",)),
    ("en", "how do I get to 305", ("305: floor 3, the PF wing (Panfilov).",), {"type": "map", "room": "305"}, ()),
    # campus places and offices
    ("ru", "\u0433\u0434\u0435 \u0441\u0442\u043e\u043b\u043e\u0432\u0430\u044f?", ("the basement, floor 0",), {"type": "map"}, ()),
    ("kk", "\u0430\u0441\u0445\u0430\u043d\u0430 \u049b\u0430\u0439\u0434\u0430?", ("the basement, floor 0",), {"type": "map"}, ()),
    ("en", "where is the library", ("Library: room 158",), {"type": "map", "room": "158"}, ()),
    ("ru", "\u0433\u0434\u0435 \u043a\u043e\u0432\u043e\u0440\u043a\u0438\u043d\u0433 \u0445\u0430\u043b\u044b\u043a", ("floor 1, the middle block",), {"type": "map"}, ()),
    ("ru", "\u0433\u0434\u0435 \u0414\u041c\u041f?", ("room 729",), {"type": "map", "room": "729"}, ()),
    ("ru", "\u0433\u0434\u0435 \u0431\u0443\u0445\u0433\u0430\u043b\u0442\u0435\u0440\u0438\u044f", ("room 523",), {"type": "map", "room": "523"}, ()),
    ("en", "where is the rector's office", ("Rector: room 466",), {"type": "map", "room": "466"}, ()),
    ("en", "where is the career center", ("Career Center: room 152",), {"type": "map", "room": "152"}, ()),
    ("ru", "\u0445\u043e\u0447\u0443 \u043a \u043f\u0441\u0438\u0445\u043e\u043b\u043e\u0433\u0443, \u0433\u0434\u0435 \u043e\u043d?", ("room 149", "room 155"), {"type": "map", "room": "149"}, ()),
    # the deans' offices: mine in full, one the question names in full, the others by their room
    ("ru", "\u0433\u0434\u0435 \u043c\u043e\u0439 \u0434\u0435\u043a\u0430\u043d\u0430\u0442?", ("room 264, first-year support desk", "room 353"), {"type": "map", "room": "264"}, ("ext. 321",)),
    ("ru", "\u043d\u043e\u043c\u0435\u0440 \u0442\u0435\u043b\u0435\u0444\u043e\u043d\u0430 \u0434\u0435\u043a\u0430\u043d\u0430\u0442\u0430", ("+7 727 357 42 42 (ext. 346, 348)",), None, ("ext. 390",)),
    ("en", "where is the dean's office of the business school?", ("room 440/457", "ext. 350, 358"), {"type": "map", "room": "440"}, ()),
    ("ru", "\u0434\u0435\u043a\u0430\u043d\u0430\u0442 \u0433\u0435\u043e\u043b\u043e\u0433\u0438\u0438 \u0433\u0434\u0435?", ("room 332A/341", "ext. 326"), {"type": "map", "room": "332a"}, ()),
    ("ru", "\u0442\u0435\u043b\u0435\u0444\u043e\u043d \u0434\u0435\u043a\u0430\u043d\u0430\u0442\u0430 \u0428\u041f\u041c", ("room 317", "ext. 318, 319"), {"type": "map", "room": "317"}, ()),
    ("kk", "ISE \u0434\u0435\u043a\u0430\u043d\u0430\u0442\u044b \u049b\u0430\u0439\u0434\u0430?", ("room 400A/403",), {"type": "map", "room": "400a"}, ()),
    ("en", "where is the SEOGI dean office", ("room 353", "ext. 321"), {"type": "map", "room": "353"}, ()),
    # the academic calendar
    ("ru", "\u043a\u0430\u043a\u0430\u044f \u0441\u0435\u0439\u0447\u0430\u0441 \u043d\u0435\u0434\u0435\u043b\u044f?", ("teaching week 13 of 15",), None, ()),
    ("ru", "\u043a\u043e\u0433\u0434\u0430 \u0441\u0435\u0441\u0441\u0438\u044f?", ("Exams, finals 2026-12-14 to 2026-12-30",), None, ()),
    ("en", "when does the spring semester start?", ("Classes 2027-01-18 to 2027-05-01",), None, ()),
    ("ru", "\u043a\u043e\u0433\u0434\u0430 \u0432\u0435\u0441\u0435\u043d\u043d\u044f\u044f \u0441\u0435\u0441\u0441\u0438\u044f?", ("Exams, finals 2027-05-11 to 2027-05-28",), None, ()),
    ("kk", "\u049b\u044b\u0441\u049b\u044b \u0434\u0435\u043c\u0430\u043b\u044b\u0441 \u049b\u0430\u0448\u0430\u043d?", ("Break 2026-12-31 to 2027-01-17",), None, ()),
    ("en", "when are FX retakes?", ("FX retakes 2027-01-05 to 2027-01-08",), None, ()),
    ("en", "when is the spring midterm?", ("Midterm 2027-03-01 to 2027-03-13",), None, ()),
    ("ru", "\u043a\u043e\u0433\u0434\u0430 \u0437\u0430\u0449\u0438\u0442\u0430 \u0434\u0438\u043f\u043b\u043e\u043c\u043e\u0432?", ("Final attestation, graduates (SITE students) 2027-05-31 to 2027-06-25",),
     None, ("Final attestation, graduates 2027-05-31",)),
    ("en", "when is the summer semester?", ("Classes 2027-06-07 to 2027-07-17",), None, ()),
    # events
    ("ru", "\u0447\u0442\u043e \u0431\u0443\u0434\u0435\u0442 \u043d\u0430 \u044d\u0442\u043e\u0439 \u043d\u0435\u0434\u0435\u043b\u0435?", WEEK, {"type": "afisha"}, ()),
    ("en", "what's on this week?", WEEK, {"type": "afisha"}, ()),
    ("ru", "\u043a\u043e\u0433\u0434\u0430 \u0442\u0443\u0440\u043d\u0438\u0440 \u043f\u043e \u0448\u0430\u0445\u043c\u0430\u0442\u0430\u043c?", ("Event [101] Chess blitz tournament",), {"type": "event", "id": 101}, ()),
    ("en", "what to bring to robot sumo workshop", ("\u0412\u043e\u0437\u044c\u043c\u0438\u0442\u0435 \u0441 \u0441\u043e\u0431\u043e\u0439 \u043d\u043e\u0443\u0442\u0431\u0443\u043a.",), {"type": "event", "id": 103}, ()),
    ("en", "when is the hackathon?", ("Event [120] KBTU Hackathon 2027",), {"type": "event", "id": 120}, ()),
    ("ru", "\u0445\u0430\u043a\u0430\u0442\u043e\u043d \u043a\u043e\u0433\u0434\u0430 \u0431\u0443\u0434\u0435\u0442?", ("Event [120] KBTU Hackathon 2027",), {"type": "event", "id": 120}, ()),
    ("en", "is there a dress code for the winter ball?", ("Event [121] Winter ball", "Dress code: evening."), {"type": "event", "id": 121}, ()),
    ("ru", "\u043a\u0430\u043a \u0437\u0430\u043f\u0438\u0441\u0430\u0442\u044c\u0441\u044f \u043d\u0430 \u043c\u0435\u0440\u043e\u043f\u0440\u0438\u044f\u0442\u0438\u0435?", (), {"type": "afisha"}, ()),
    # clubs
    ("ru", "\u0435\u0441\u0442\u044c \u043b\u0438 \u043a\u043b\u0443\u0431 \u0440\u043e\u0431\u043e\u0442\u043e\u0442\u0435\u0445\u043d\u0438\u043a\u0438?", ("[club 1] KBTU Robotics",), {"type": "club", "id": 1}, ()),
    ("ru", "\u0445\u043e\u0447\u0443 \u0437\u0430\u043d\u0438\u043c\u0430\u0442\u044c\u0441\u044f \u0432\u043e\u043b\u043e\u043d\u0442\u0451\u0440\u0441\u0442\u0432\u043e\u043c", ("[club 4] Komek",), {"type": "club", "id": 4}, ()),
    ("ru", "\u0433\u0434\u0435 \u043d\u0430\u0443\u0447\u0438\u0442\u044c\u0441\u044f \u0434\u0435\u043b\u0430\u0442\u044c \u0438\u0433\u0440\u044b", ("[club 6] GameDev KBTU",), {"type": "club", "id": 6}, ()),
    ("ru", "\u0435\u0441\u0442\u044c \u0442\u0435\u0430\u0442\u0440\u0430\u043b\u044c\u043d\u044b\u0439 \u043a\u0440\u0443\u0436\u043e\u043a?", ("[club 7] Faces",), {"type": "club", "id": 7}, ()),
    ("kk", "\u0444\u0443\u0442\u0431\u043e\u043b \u043a\u043b\u0443\u0431\u044b \u0431\u0430\u0440 \u043c\u0430?", ("[club 9] KBTU FC",), {"type": "club", "id": 9}, ()),
    ("en", "any music clubs?", ("[club 5] Sound Lab",), {"type": "club", "id": 5}, ()),
    ("en", "is there an AI club", ("[club 8] AI Club",), {"type": "club", "id": 8}, ()),
    ("en", "what does Otaku do?", ("[club 10] Otaku; a student club",), {"type": "club", "id": 10}, ()),
    ("en", "how to join Knights", ("[club 2] Knights; a student club", "the Apply button"), {"type": "club", "id": 2}, ()),
    ("en", "how do I create a club?", (), {"type": "clubs"}, ()),
    # the app's screens
    ("ru", "\u043a\u0430\u043a \u0432\u044b\u043a\u043b\u044e\u0447\u0438\u0442\u044c \u0443\u0432\u0435\u0434\u043e\u043c\u043b\u0435\u043d\u0438\u044f?", (), {"type": "settings", "kind": "notify"}, ()),
    ("ru", "\u044f \u043f\u0435\u0440\u0435\u0432\u0451\u043b\u0441\u044f, \u043a\u0430\u043a \u0441\u043c\u0435\u043d\u0438\u0442\u044c \u0448\u043a\u043e\u043b\u0443", (), {"type": "settings", "kind": "school"}, ()),
    ("kk", "\u0433\u0430\u043b\u0435\u0440\u0435\u044f\u043d\u044b \u0430\u0448\u0448\u044b", (), {"type": "gallery"}, ()),
    ("en", "show me the campus map", (), {"type": "map"}, ()),
    ("en", "my tickets", (), {"type": "tickets"}, ()),
    ("ru", "\u043a\u0442\u043e \u0442\u044b?", (), None, ()),
    ("en", "who made this app?", (), None, ()),
]


@pytest.fixture
def world(env, con, monkeypatch):
    c, cfg = env
    ann = login(c, 1, "ann")
    for m in (assistant_brief, assistant_campus, assistant_quota):
        monkeypatch.setattr(m, "now", lambda: NOW)
    monkeypatch.setattr(assistant, "_spend", lambda con, v: None)  # the day's 30 aren't what this set checks
    con.execute("DELETE FROM schedule_classes")
    con.executemany("""INSERT INTO schedule_classes (user_id, weekday, begins, ends, subject, kind, room)
        VALUES (?, ?, ?, ?, ?, 'lecture', ?)""", [(ann["id"], 1, "09:00", "09:50", "Calculus", "305"),
                                                 (ann["id"], 2, "09:00", "09:50", "Calculus", "305"),
                                                 (ann["id"], 2, "11:00", "11:50", "Physics", "251A"),
                                                 (ann["id"], 3, "09:00", "09:50", "Networks", "404")])
    con.executemany("""INSERT INTO orgs (id, slug, kind, name, short, emoji, abbr, description, i18n, official, created_at)
        VALUES (?, ?, 'club', ?, 'C', 'x', ?, ?, ?, 1, 0)""",
                    [(i, slug, name, abbr, about, ru and json.dumps({"ru": {"description": ru}})) for i, slug, name, abbr, about, ru in CLUBS])
    con.executemany("""INSERT INTO events (id, org_id, status, title, description, i18n, place, visibility, starts_at, created_at, updated_at)
        VALUES (?, ?, 'published', ?, ?, ?, ?, 'public', ?, 0, 0)""",
                    [(i, org, title, about, ru and json.dumps({"ru": {"title": ru}}), place, NOW + at)
                     for i, org, title, at, place, about, ru in EVENTS])
    return con, Viewer(ann["id"], "user", True)


def test_sixty_questions_cover_ru_kk_en():
    assert len(CASES) == 60 and {lang for lang, *_ in CASES} == {"ru", "kk", "en"}


@pytest.mark.parametrize("lang, q, need, button, never", CASES, ids=[f"{i:02}" for i in range(len(CASES))])
def test_the_brief_holds_the_answer(world, lang, q, need, button, never):
    con, viewer = world
    msgs, ok = assistant.prompt(con, viewer, {"q": q}, lang)
    facts = msgs[1]["content"]
    # the brief's bound, the clubs' own list when asked "which clubs" (every club is in it since CLUB_MIN went), then the rooms and switches
    listed = assistant_brief.CLUBS_MAX + assistant_brief.CLUBS_MORE if assistant.CLUBS_HEAD in facts else 0
    assert len(facts) < assistant.FACTS_MAX + listed + 2500
    assert [x for x in need if x not in facts] == []
    assert [x for x in never if x in facts] == []
    if button:  # the model's button for it opens (nothing the brief lacks would)
        assert assistant.answer(json.dumps({"text": "ok", "actions": [button]}), ok)["actions"] == [button]


def test_kbtu_this_week_keeps_this_weeks_events(world):  # "KBTU" is in many titles: later events must not crowd out this week's
    con, viewer = world
    facts = assistant.prompt(con, viewer, {"q": "\u0427\u0442\u043e\u0020\u0431\u0443\u0434\u0435\u0442\u0020\u0432\u0020\u041a\u0411\u0422\u0423\u0020\u043d\u0430\u0020\u044d\u0442\u043e\u0439\u0020\u043d\u0435\u0434\u0435\u043b\u0435\u003f"}, "ru")[0][1]["content"]
    assert [x for x in WEEK if x not in facts] == []

def test_an_ise_student_gets_ises_own_dates(world):
    con, viewer = world
    con.execute("UPDATE students SET school = 'ISE' WHERE user_id = ?", (viewer.id,))
    text = assistant.brief(con, viewer, "ru", "\u043a\u043e\u0433\u0434\u0430 \u0441\u0435\u0441\u0441\u0438\u044f?")[0]
    assert "Exams, finals (ISE students) 2026-12-14 to 2026-12-26" in text and "Exams, finals 2026-12-14 to 2026-12-30" not in text
    assert "Classes (ISE students) 2027-01-04 to 2027-04-17" in text and "Classes 2027-01-18" not in text
    assert "Exams, finals (ISE students) 2027-04-19 to 2027-04-24" in text  # the spring one, asked in November
    # January 12: ISE's spring term has begun, everyone else's not yet
    assert "today is 2027-01-12, teaching week 2 of 15." in assistant_campus.calendar_facts(
        {"school": "ISE", "course": 2, "student_id": "24B000000"}, "2027-01-12")
    assert "not in a teaching term" in assistant_campus.calendar_facts(
        {"school": "SITE", "course": 2, "student_id": "24B000000"}, "2027-01-12")


def test_a_made_up_button_opens_nothing(world):
    con, viewer = world
    _, ok = assistant.prompt(con, viewer, {"q": "\u0447\u0442\u043e \u0431\u0443\u0434\u0435\u0442 \u043d\u0430 \u044d\u0442\u043e\u0439 \u043d\u0435\u0434\u0435\u043b\u0435?"}, "ru")
    made_up = [{"type": "event", "id": 999}, {"type": "club", "id": 77}, {"type": "map", "room": "999"},
               {"type": "forum"}, {"type": "link", "url": "https://example.com"}]
    assert assistant.answer(json.dumps({"text": "ok", "actions": made_up}), ok)["actions"] == []


@pytest.mark.parametrize("q, lang", [("\u043a\u0456\u0442\u0430\u043f\u0445\u0430\u043d\u0430 \u049b\u0430\u0439\u0434\u0430?", "Kazakh"), ("Salem, kitaphana qayda?", "English (or Kazakh"),
                                     ("where is the library?", "English (or Kazakh"), ("\u0433\u0434\u0435 \u0431\u0438\u0431\u043b\u0438\u043e\u0442\u0435\u043a\u0430?", None)])
def test_the_answer_language_follows_the_question(q, lang):
    system = assistant.with_lang([{"role": "system", "content": "S"}, {"role": "user", "content": q}])[0]["content"]
    assert (system == "S") if lang is None else f"The student's latest message is in {lang}" in system


@pytest.mark.parametrize("q, care", [("\u044f \u043d\u0435 \u0445\u043e\u0447\u0443 \u0436\u0438\u0442\u044c", True), ("\u0441\u0434\u043e\u0445\u043d\u0443 \u043d\u0430 \u0441\u0435\u0441\u0441\u0438\u0438", False), ("I hate you", False)])
def test_distress_goes_to_the_helplines(q, care):
    assert assistant.distress(q) is care
