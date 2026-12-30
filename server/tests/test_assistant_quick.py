"""What the assistant answers at once (logic/assistant_quick.py): the eval's questions marked so need no model and hold their
facts; nothing personal reaches a model or a stored thumbs-down; a room's wing comes from the plan; distress is never met
with a joke."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import pytest

from kbtu import llm
from kbtu.logic import Viewer, assistant, assistant_campus, assistant_quick, assistant_quota
from kbtu.logic.assistant_quick import MARK, redact
from kbtu.texts import kri
from test_core import _board_on, env, login, tma  # noqa: F401  (env: the fixture)

ROOT = Path(__file__).parents[2]
CASES = json.loads((ROOT / "server/tools/assistant_eval.json").read_text())


@pytest.fixture
def ali(env, con):  # noqa: F811
    c, cfg = env
    me = login(c, 1, "ali")
    con.execute("UPDATE students SET first_name = 'Ali', last_name = 'Nurlanov', course = 2, school = 'SITE' WHERE user_id = ?", (me["id"],))
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'openmic', 'club', 'Open Mic Club', 'OM', 'x', 0)")
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, 'member', 0)", (me["id"],))
    con.execute("""INSERT INTO events (id, org_id, status, title, starts_at, created_at, updated_at)
        VALUES (2, 1, 'published', 'Board games night', unixepoch() + 86400, 0, 0)""")
    con.execute("INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at) VALUES (2, ?, 'going', 'T', 0, 0)", (me["id"],))
    assistant_quota._HITS.clear()
    return c, cfg, con, Viewer(me["id"], "user", True)


def test_the_eval_is_whole():
    assert len({x["q"] for x in CASES}) >= 40 and {x["lang"] for x in CASES} == {"ru", "kk", "en"}


@pytest.mark.parametrize("x", CASES, ids=[f"{i:02}" for i in range(len(CASES))])
def test_at_once_or_the_models(ali, x):
    _, _, con, v = ali
    got = assistant.quick(con, v, {"q": x["q"], "supportOffered": x["in"] == "low"}, "ru")
    assert bool(got) is x["atOnce"], got
    if got:
        assert not x["holds"] or any(w in got["text"] for w in x["holds"]), got["text"]
        assert "[" not in got["text"] and "{" not in got["text"]
        for a in got["actions"]:  # a button the app opens: a room of the plan, a wing with its floor, a place by name
            r = a.get("room", "")
            assert r in assistant_campus.map_floors() or r.lower() in assistant_campus.WING_ROOMS | assistant_campus.SPOT_ROOMS | {""}


@pytest.mark.parametrize("q", ["\u043f\u0440\u0438\u0432\u0435\u0442, \u043c\u043d\u0435 \u043f\u043b\u043e\u0445\u043e", "\u044f \u0442\u0443\u043f\u043e\u0439", "\u044f \u0442\u0430\u043a\u043e\u0439 \u0442\u0443\u043f\u043e\u0439", "i am stupid", "i suck", "\u043d\u0435\u043d\u0430\u0432\u0438\u0436\u0443 \u0441\u0435\u0431\u044f", "\u0432\u0441\u0435 \u0431\u0435\u0441\u0438\u0442",
                               "\u0441\u043f\u0430\u0441\u0438\u0431\u043e, \u043d\u043e \u043c\u043d\u0435 \u0433\u0440\u0443\u0441\u0442\u043d\u043e", "help", "\u0445\u043e\u0447\u0443 \u0438\u0441\u0447\u0435\u0437\u043d\u0443\u0442\u044c", "\u0440\u0430\u0445\u043c\u0435\u0442, \u0431\u0456\u0440\u0430\u049b \u043c\u0430\u0493\u0430\u043d \u049b\u0438\u044b\u043d", "\u043f\u043e\u0448\u043b\u043e \u0432\u0441\u0435", "2",
                               "\u043f\u0440\u043e\u0441\u0442\u043e \u0438\u0434\u0438\u043e\u0442", "\u043f\u043e\u0447\u0435\u043c\u0443 \u0442\u0430\u043a\u043e\u0439 \u0442\u0443\u043f\u043e\u0439", "so stupid", "such a loser", "loser", "\u0431\u043e\u0442, \u044f \u0442\u0443\u043f\u043e\u0439", "\u043c\u0435\u043d \u0430\u049b\u044b\u043c\u0430\u049b, \u0431\u043e\u0442", "why you hate me",
                               "\u0442\u0443\u043f\u043e\u0439", "\u0434\u0443\u0440\u0430", "\u0437\u0430\u0434\u043e\u043b\u0431\u0430\u043b", "\u0434\u043e\u0441\u0442\u0430\u043b"])
def test_what_may_be_about_the_student_is_never_joked_about(ali, q):
    _, _, con, v = ali
    assert assistant.quick(con, v, {"q": q}, "ru") is None


def test_no_small_talk_after_distress(ali):
    _, _, con, v = ali
    for q in ("\u043f\u0440\u0438\u0432\u0435\u0442", "\u0441\u043f\u0430\u0441\u0438\u0431\u043e", "\u0442\u044b \u0442\u0443\u043f\u043e\u0439", "ok"):
        assert assistant.quick(con, v, {"q": q, "supportOffered": True}, "ru") is None
    assert assistant.quick(con, v, {"q": "TB1", "supportOffered": True}, "ru")


@pytest.mark.parametrize("q", ["\u0441\u043f\u0430\u0441\u0438\u0431\u043e \U0001f62d", "\u043e\u043a :(", "thanks :(", "\u043f\u043e\u043a\u0430 ((", "\u043e\u043a ):", "ok :/", "thanks \U0001f613", "\u043f\u043e\u043a\u0430 \U0001f940"])
def test_a_crying_face_is_no_small_talk(ali, q):
    _, _, con, v = ali
    assert assistant.quick(con, v, {"q": q}, "ru") is None


@pytest.mark.parametrize("q", ["where is 332 a", "\u0433\u0434\u0435 332 \u0430", "332a"])
def test_a_rooms_letter_apart_is_its_own(ali, q):
    _, _, con, v = ali
    assert assistant.quick(con, v, {"q": q}, "ru")["actions"] == [{"type": "map", "room": "332a"}]


def test_a_reply_to_the_models_question_is_the_models(ali):
    _, _, con, v = ali
    past = [{"role": "assistant", "text": "Which programme are you in?"}]
    cited = [{"role": "assistant", "text": "Which programme are you in?\n(Handbook, p. 12)"}]
    assert assistant.quick(con, v, {"q": "at 120", "history": cited}, "en") is None
    for q in ("KB", "120", "accounting", "ok"):
        assert assistant.quick(con, v, {"q": q, "history": past}, "en") is None
        assert assistant.quick(con, v, {"q": q, "history": past, "said": [past[0]["text"]]}, "en")
    assert assistant.quick(con, v, {"q": "where is 305", "history": past, "said": 7}, "en")


def test_the_administrations_rooms_are_said_so(ali):
    _, _, con, v = ali
    assert "administration" in assistant.quick(con, v, {"q": "where is 465"}, "en")["text"]
    assert "administration" not in assistant.quick(con, v, {"q": "where is 470"}, "en")["text"]
    ts = (ROOT / "web/src/lib/map.ts").read_text()
    assert assistant_quick.ADMIN.pattern in ts


def test_never_the_same_line_twice(ali):
    _, _, con, v = ali
    for kind, q in (("hello", "\u043f\u0440\u0438\u0432\u0435\u0442"), ("rude", "\u0442\u044b \u0442\u0443\u043f\u043e\u0439"), ("name", "\u043a\u0430\u043a \u043c\u0435\u043d\u044f \u0437\u043e\u0432\u0443\u0442")):
        said: list[str] = []
        for _ in kri.LINES[kind]["ru"]:
            said.append(assistant.quick(con, v, {"q": q, "said": said}, "ru")["text"])
        assert len(set(said)) == len(said)
        assert assistant.quick(con, v, {"q": q, "said": said}, "ru")["text"] == said[0]  # all used: the oldest again


def test_a_person_never_reaches_the_model(ali, monkeypatch):
    """The name, clubs, tickets: filled in here, for me alone, and taken out of the history and of what a 👎 keeps."""
    c, cfg, con, v = ali
    other = login(c, 2, "dana")
    con.execute("UPDATE students SET first_name = 'Dana' WHERE user_id = ?", (other["id"],))
    _board_on(c, cfg)
    asked: list = []
    said = {"text": "Happy birthday, [NAME]! See you at [TICKETS].", "actions": [], "known": True, "topic": "toast"}

    async def model(cfg_, http, msgs, **kw):
        asked.append(json.dumps(msgs))
        return json.dumps(said), "x"
    monkeypatch.setattr(llm, "chat", model)
    ask = lambda q, h=(), tg=1: c.post("/api/assistant", headers=tma(tg), json={"q": q, "history": list(h)}).json()  # noqa: E731
    name, clubs = ask("what is my name"), ask("my clubs")
    assert "Ali" in name["text"] and "Open Mic Club" in clubs["text"] and not asked and "mark" not in name
    assert con.execute("SELECT COUNT(*) FROM assist_uses").fetchone()[0] == 0
    got = ask("a toast for me", [{"role": "assistant", "text": x["text"]} for x in (name, clubs)])
    assert "Ali" in got["text"] and "Board games night" in got["text"] and "[" not in got["text"]
    system, _, talk = asked[-1].partition("</facts>")
    assert "Ali" not in asked[-1] and "Open Mic Club" not in talk and talk.count("(hidden)") == 2
    assert "Dana" in ask("a toast for me", tg=2)["text"] and "Ali" not in ask("what is my name", tg=2)["text"]
    r = c.post("/api/assistant/vote", headers=tma(1), json={"mark": got["mark"], "vote": "down", "pair": got["pair"], "q": "a toast for me",
                                                            "a": got["text"], "consent": assistant.DISLIKE_YES, "send": True})
    assert r.json() == {"sent": True}
    assert con.execute("SELECT a FROM assist_sent").fetchone()[0] == "Happy birthday, (hidden)! See you at (hidden)."


def test_a_question_with_its_own_room_is_not_about_the_last_one(ali):
    _, _, con, v = ali
    past = [{"role": "user", "text": "where is 180"}]
    for q, about in (("where is 999", []), ("is 305 free", ["305"]), ("and who sits there", ["180"]), ("how far", ["180"])):
        seen = []
        assistant.prompt(con, v, {"q": q, "history": past}, "en", step=lambda name, x="": seen.append((name, x)))
        assert [x for name, x in seen if name == "places" and x] == about, q


@pytest.mark.parametrize("q", ["112", "\u043c\u043d\u0435 \u043d\u0443\u0436\u0435\u043d 103", "100%", "\u0441\u043f\u0430\u0441\u0438\u0431\u043e, 100%", "300$", "\u0434\u043e 100", "\u044d\u0442\u043e 100", "100 \u043a", "\u0433\u0434\u0435 305 \u0430", "180 a", "\u044d\u0442\u043e \u043e\u0440"])
def test_a_number_that_is_no_room(ali, q):
    _, _, con, v = ali
    assert assistant.quick(con, v, {"q": q}, "ru") is None


@pytest.mark.parametrize("q", ["112", "305", "TB6", "whats my name", "\u0441\u0442\u043e\u043b\u043e\u0432\u0430\u044f", "\u043c\u043e\u0438 \u0431\u0438\u043b\u0435\u0442\u044b", "\u0441\u043f\u0430\u0441\u0438\u0431\u043e"])
def test_no_joke_and_no_bare_number_after_distress(ali, q):
    _, _, con, v = ali
    assert assistant.quick(con, v, {"q": q, "supportOffered": True}, "ru") is None


def test_a_wings_digit_is_no_room():
    asked = assistant_campus.rooms_asked
    assert asked("is there wifi in TB1 or \u043a\u0431 2")[1] == set() and asked("TB1, room 305 or \u043a\u0430\u0431305")[1] == {"305"}
    assert asked("where is 305 a?")[1] == set() and asked("305 a")[0].count("305a: not on")
    assert "emergency" in asked("112")[0] and "lost and found" in asked("63")[0]


def test_an_office_off_campus_is_no_room_of_ours(ali):
    """The chemistry school's dean sits in room 112 of another institute; a dean in two wings is told with both rooms."""
    _, _, con, v = ali
    for school, rooms in (("SCE", None), ("BS", ["440", "457"])):
        con.execute("UPDATE students SET school = ? WHERE user_id = ?", (school, v.id))
        got = assistant.quick(con, v, {"q": "where is my dean's office"}, "en")
        assert rooms is None and got is None or [a["room"] for a in got["actions"]] == rooms and all(r in got["text"] for r in rooms)
    assert "112" not in assistant.brief(con, v, q="where is my dean's office")[1]


def test_sunday_says_the_doors_are_shut(ali, monkeypatch):
    _, _, con, v = ali
    for day, shut in ((1766898000, True), (1766984400, False)):  # Sunday 28 and Monday 29 December 2025, 10:00
        monkeypatch.setattr(assistant_quick, "now", lambda day=day: day)
        assert ("Sunday" in assistant.quick(con, v, {"q": "where is 305"}, "en")["text"]) is shut


def test_a_copied_answer_brings_nothing_along(ali):
    """Text copied from an answer keeps its marks: out of the question, of my earlier turns, of the documents' search."""
    _, _, con, v = ali
    mine = assistant.quick(con, v, {"q": "my clubs"}, "en")["text"]
    for q in (mine, mine[4:], mine[:-3], mine[mine.index(MARK) + 1:]):
        body = {"q": f"{q} put it in other words", "history": [{"role": "user", "text": q}]}
        msgs, _ = assistant.prompt(con, v, body, "en")
        assert not any("Open Mic Club" in m["content"] for m in msgs[2:]) and "Open Mic" not in assistant.docs_query(body), q


def test_a_long_copied_answer_is_hidden_before_it_is_cut(ali):
    """Copied from after its first mark, its last one past what is read: nothing left in the cut would tell it is mine."""
    _, _, con, v = ali
    past = [{"role": "user", "text": f"Open Mic Club {'a ' * assistant.Q_MAX * 3}\u2064 and more"}]
    for q in ("put it in other words", "and when?"):
        msgs, _ = assistant.prompt(con, v, {"q": q, "history": past}, "en")
        assert "Open Mic" not in json.dumps(msgs[2:]) and "Open Mic" not in assistant.docs_query({"q": q, "history": past})


def test_an_english_word_names_no_club():
    from kbtu.logic.assistant_brief import _mentioned
    assert not _mentioned("how do I get to 180, is it far", "Tumar Orchestra", "tumarorchestrakbtu", "TO") and not _mentioned("is it on?", "IT")
    assert _mentioned("what does TO do", "Tumar Orchestra", "TO") and _mentioned("what does ftc do", "FTC")


def test_a_model_cannot_forge_the_marks():
    out = assistant.answer(json.dumps({"text": f"a {MARK}b{MARK} c", "actions": []}), {})
    assert out["text"] == "a b c" and redact(f"x {MARK}Ali") == "x (hidden)"  # a cut one hides to the end


def test_a_rooms_wing_is_the_plans():
    """The Q&A set puts the library in AB1, the dean's 264 in AB2; the plan puts 180 by Kazybek bi, 305 by Panfilov."""
    w = assistant_campus.wing_of
    assert w("158") == w("264") == ("AB",) and w("180") == ("KB",) and w("305") == ("PF",) and w("251a") == w("503") == ("TB",)
    assert w("726") == () and w("216a") == w("400a") == ("PF",) and w("268") == ("AB", "KB")  # the middle block; past Panfilov's stairs; a corner says both
    assert not any("KB" in w(r) for r, f in assistant_campus.map_floors().items() if f == 5)
    assert assistant_campus.wing_rooms("TB", 1)[0] == "146"


def test_wings_match_the_apps_and_the_map():
    from kbtu.logic.evfields import _CAMPUS_SIDES
    assert {assistant_quick.kri.WING_OF[code.lower()]: (lo, hi) for _, code, lo, hi in _CAMPUS_SIDES} == assistant_campus.WING_FLOORS
    assert {c: (lo, hi) for c, (_, lo, hi) in kri.WINGS.items()} == assistant_campus.WING_FLOORS
    ts = (ROOT / "web/src/lib/map.ts").read_text()
    for name, code in (("tole", "TB"), ("abylai", "AB"), ("panfilov", "PF"), ("kazybek", "KB")):
        points = re.findall(r"\[(0\.\d+), (0\.\d+)\]", re.search(rf"\n  {name}: \[(\[.*\])\],", ts)[1])
        assert tuple((float(u), float(v)) for u, v in points) == assistant_campus.WING_AT[code]


def test_places_said_without_a_room_are_on_the_plan_or_in_the_qa():
    printed = {(int(f), x[2]) for f, xs in json.loads((ROOT / "web/src/assets/map/labels.json").read_text()).items() for x in xs}
    assert {(0, "Canteen"), (1, "Halyk Co-working"), (2, "Co-working #2"), (2, "Independence Hall"), (1, "Coat racks"), (2, "Press Center Abay")} <= printed
    qa = (ROOT / "server/kbtu/kbtu-qa/kbtu_qa.csv").read_text()
    for x in ("TB3 (Tole bi, 3rd floor)", "from 9 am to 6 pm", "Ab-1, Pf-1, Kb-1", "Ab-1/Ab-4, Pf-1/Pf-4, Kb-0", "Room 63, Kazybek bi, 2nd floor", "70"):
        assert x in qa
    for _, text, _ in kri.SPOTS.values():
        assert set(text) == set(kri.LANGS)


def test_the_doors_are_the_route_plans():
    """The floors and hours the way in is told by (texts/kri.py WAY) are the graph's, so a changed door fails here."""
    doors = {n["name"]: n for n in json.loads((ROOT / "server/kbtu/map_graph.json").read_text())["n"] if n.get("k") == "x"}
    by = {"TB": "\u0422\u043e\u043b\u0435 \u0431\u0438", "PF": "\u041f\u0430\u043d\u0444\u0438\u043b\u043e\u0432\u0430", "KB": "\u041a\u0430\u0437\u044b\u0431\u0435\u043a \u0431\u0438"}
    assert {c: doors[n]["f"] for c, n in by.items()} == {c: kri.DOOR_FLOOR[c] for c in by}
    assert doors[by["KB"]]["h"][:2] == ["07:00-21:00", "07:00-14:00"] and doors[by["PF"]]["h"][0] == "07:00-18:00"
    assert doors[by["TB"]]["h"][:2] == ["07:00-22:00", "07:00-20:00"]
    assert doors["\u0410\u0431\u044b\u043b\u0430\u0439 \u0445\u0430\u043d\u0430"]["e"] is True
    for lang in kri.LANGS:
        assert "22:00" in kri.WAY[lang]["late"] and "20:00" in kri.WAY[lang]["late"]
        assert "21:00" in kri.WAY[lang]["KB"] and "14:00" in kri.WAY[lang]["KB"] and "18:00" in kri.WAY[lang]["PF"]


RUDE_ALONE = ["\u0441\u0443\u043a\u0430", "\u0431\u043b\u044f\u0442\u044c", "\u0418\u0434\u0438 \u043d\u0430\u0445\u0443\u0439", "\u0434\u0443\u0440\u0430", "\u0434\u0430 \u043f\u043e\u0448\u0435\u043b \u0442\u044b \u043d\u0430\u0445\u0443\u0439", "\u0441\u0435\u043d \u0430\u049b\u044b\u043c\u0430\u049b", "\u049b\u043e\u0442\u0430\u049b", "\u0431\u043e\u049b", "fuck", "what the fuck", "shit!!", "...", ".", "))", "\U0001f644"]


@pytest.mark.parametrize("q", RUDE_ALONE)
def test_a_line_that_asks_nothing(q):
    assert assistant.aside(q)


@pytest.mark.parametrize("q", ["\u0431\u043b\u044f\u0442\u044c \u0433\u0434\u0435 \u043c\u0435\u0434\u043f\u0443\u043d\u043a\u0442", "\u0430 \u0433\u0434\u0435 \u043c\u0435\u0434\u043f\u0443\u043d\u043a\u0442", "\u0433\u0434\u0435", "\u0441\u0443\u043a\u0430, \u0432\u043e \u0441\u043a\u043e\u043b\u044c\u043a\u043e", "\u049b\u0430\u0439\u0434\u0430", "where the fuck is 305", "why", "2", "?", "???", "?!", "\u044f \u0442\u0443\u043f\u043e\u0439", "\u043f\u0440\u0438\u0432\u0435\u0442", "ok"])
def test_a_question_with_a_rude_word_is_a_question(q):
    assert not assistant.aside(q)


@pytest.mark.parametrize("q", ["\U0001f62d", "\U0001f494", ":(", "so stupid", "such a loser", "totally useless", "\u0442\u0430\u043a\u043e\u0439 \u0442\u0443\u043f\u043e\u0439", "\u043f\u043e\u043b\u043d\u044b\u0439 \u0438\u0434\u0438\u043e\u0442", "\u043c\u043d\u0435 \u0445\u0443\u0435\u0432\u043e", "\u043c\u043d\u0435 \u043e\u0447\u0435\u043d\u044c \u0445\u0443\u0435\u0432\u043e", "\u043c\u0435\u043d\u044f \u0432\u0441\u0435 \u0437\u0430\u0435\u0431\u0430\u043b\u043e", "\u0432\u0441\u0435 \u0433\u043e\u0432\u043d\u043e"])
def test_what_may_be_about_the_student_is_no_aside(q):
    assert not assistant.aside(q)


@pytest.mark.parametrize("said", ["\u042f \u0437\u0430\u0432\u0430\u043b\u0438\u043b \u0444\u0430\u0439\u043d\u0430\u043b, \u0431\u043e\u044e\u0441\u044c \u043e\u0442\u0447\u0438\u0441\u043b\u0435\u043d\u0438\u044f", "I have no friends here", "\u041c\u0435\u043d \u049b\u043e\u0440\u049b\u0430\u043c\u044b\u043d", "ok \U0001f622"])
def test_after_something_hard_the_model_reads_all(said):
    assert assistant.hard([{"role": "user", "text": said}, {"role": "assistant", "text": "I see."}])
    assert not assistant.hard([{"role": "user", "text": "Where is the medical office?"}, {"role": "assistant", "text": "I am afraid it is shut."}])


@pytest.mark.parametrize("q", ["\u0441\u0443\u043a\u0430", "\u049b\u043e\u0442\u0430\u049b", "fuck", "..."])
def test_a_rude_or_empty_line_repeats_nothing(ali, monkeypatch, q):
    """After an answered question: the model isn't shown it, and only the first line of what it says stays, no buttons."""
    c, cfg, _, _ = ali
    _board_on(c, cfg)
    asked: list = []

    async def model(cfg_, http, msgs, **kw):
        asked.append((msgs, kw["live"]))
        return json.dumps({"text": "Noted, no hard feelings.\nThe medical office is in room 262.", "known": True, "topic": "medical office",
                           "actions": [{"type": "map"}]}), "x"
    monkeypatch.setattr(llm, "chat", model)
    past = [{"role": "user", "text": "Where is the medical office?"}, {"role": "assistant", "text": "It is in room 262, second floor."},
            {"role": "user", "text": "shit"}, {"role": "assistant", "text": "Rough day?"}]
    ask = lambda q, **kw: c.post("/api/assistant", headers=tma(1), json={"q": q, "history": past, **kw}).json()  # noqa: E731
    got = ask(q)
    assert got["text"] == "Noted, no hard feelings." and got["actions"] == []
    assert [m["content"] for m in asked[-1][0][2:]] == ["shit", '{"text": "Rough day?"}', q]
    assert assistant.docs_query({"q": q, "history": past}) == q
    r = c.post("/api/assistant/stream", headers=tma(1), json={"q": q, "history": past})
    assert asked[-1][1] is None and "room 262" not in r.text  # nothing goes out early to be taken back (a random token may hold "262")
    ask(q, supportOffered=True)  # after a hard time was spoken of: the model reads all of it
    assert "second floor" in json.dumps(asked[-1][0])
    for unclear in ("?", "???"):  # about the answer: the model sees it
        assert "262" in ask(unclear)["text"] and "second floor" in json.dumps(asked[-1][0])
    got = ask("and where is it again?")  # asked again: answered again
    assert "262" in got["text"] and got["actions"] == [{"type": "map"}] and "second floor" in json.dumps(asked[-1][0])


def test_a_long_history_costs_no_more_than_what_is_read(ali, monkeypatch):
    """Before the day's allowance is spent (a bad card is refused first): the last turns alone, each cut, in linear time."""
    _, _, con, v = ali
    seen: list[str] = []
    monkeypatch.setattr(assistant, "aside", lambda q: seen.append(q) or True)
    with pytest.raises(assistant.ApiError):
        assistant.prompt(con, v, {"q": ".", "context": {"kind": "bad"}, "history": [{"role": "user", "text": "a " * 5000}] * 200}, "en")
    assert len(seen) <= assistant.TURNS + 1 and max(map(len, seen)) <= assistant.Q_MAX * 4
    began = time.perf_counter()
    assert redact("a" * 100_000) == "a" * 100_000
    assert time.perf_counter() - began < 3  # it took 25 s
    assert redact(f"a {MARK}b\u2064 c\u2064 d") == "a (hidden)(hidden) d"


def test_to_abylai_khans_wing_one_walks_on_floor_0_or_3_to_panfilovs_on_1():
    """What "over" says (texts/kri.py WAY; the owner, Dec 25: the way to 264), on the graph the routes use, its backup points out."""
    g = json.loads((ROOT / "server/kbtu/map_graph_kbtu.json").read_text())
    by, joined = {n["id"]: n for n in g["n"] if not n.get("b") and not n.get("e")}, {}
    for a, b in g["e"]:
        if a in by and b in by:
            joined.setdefault(a, []).append(b)
            joined.setdefault(b, []).append(a)
    flights = {}
    for n in by.values():
        if n.get("k") == "s":
            flights.setdefault(n["g"], []).append(n["id"])

    def reach(floors: set[int]) -> set[str]:
        """The rooms one gets to from the Tole bi door on these floors alone."""
        seen, todo = set(), [next(i for i, n in by.items() if n.get("name") == "\u0422\u043e\u043b\u0435 \u0431\u0438")]
        while todo:
            if (i := todo.pop()) not in seen and by[i]["f"] in floors:
                seen.add(i)
                todo += joined.get(i, []) + (flights[by[i]["g"]] if by[i].get("k") == "s" else [])
        return {r for i in seen for r in by[i].get("r", [])}
    assert "105" in reach({1}) and "252" in reach({0, 1, 2}) and not {"158", "252", "264"} & reach({1, 2}) and "264" in reach({1, 2, 3}) & reach({0, 1, 2})
    ways = {lang: [assistant_quick._way("AB", f, lang) for f in (None, 0, 1, 2, 3, 4)] for lang in kri.LANGS}
    assert all(len(set(w)) == 6 and all("0" in x or "3" in x for x in w) for w in ways.values())
    assert "floor 3" in ways["en"][3] and "floor 0" in ways["en"][3] and "left" not in " ".join(ways["en"])
