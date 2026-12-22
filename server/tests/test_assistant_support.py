"""KRI's support contract: private, once per open conversation, and crisis always has verified help.
Model calls are stubbed: these check prompt policy and delivery, not a live model's classification accuracy.
"""
import json

from kbtu import llm, texts
from kbtu.logic import Viewer, assistant, assistant_quota
from kbtu.texts.share import PSYCH_BOOK, PSYCH_OFFER, SUPPORT_ACK
from test_core import _board_on, env, login, tma  # noqa: F401


def test_app_rudeness_has_no_psychologist_offer(env, con):
    c, _ = env
    ann = login(c, 1, "ann")
    viewer = Viewer(ann["id"], "user", True)
    for q in ("I hate you", "I want you to go away", "you're a jerk", "I hate this app", "I'm dead lol"):
        msgs, ok = assistant.prompt(con, viewer, {"q": q}, "en")
        policy = msgs[0]["content"]
        assert "Do not infer distress from plain jokes" in policy
        assert "without\nsuggesting a psychologist" in policy
        assert not assistant.distress(q)
        out = assistant.reply(con, json.dumps({"text": "I'll give you space.", "actions": [],
                              "care": False, "support": False}), ok, "en", q)
        assert out == {"text": "I'll give you space.", "actions": []}
    con.close()


def test_distress_offer_once_and_only_a_real_booking_profile(env, con):
    c, _ = env
    ann = login(c, 1, "ann")
    viewer = Viewer(ann["id"], "user", True)
    con.execute("""INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at)
        VALUES (900, 'psy', 'club', 'Psychological service', 'P', 'x', 1, 0)""")
    reply = json.dumps({"text": "I hear you.", "actions": [{"type": "ask"}], "support": True,
                        "care": False, "known": False, "topic": "private distress"})
    for lang in ("en", "ru", "kk"):
        reply = json.dumps({**json.loads(reply), "language": lang})
        msgs, ok = assistant.prompt(con, viewer, {"q": "I feel lonely"}, lang, psych=True)
        assert "loneliness" in msgs[0]["content"] and "exam stress" in msgs[0]["content"]
        assert '"I hate everything", "I want to disappear"' in msgs[0]["content"]
        assert "[club 900]" in msgs[1]["content"] and "Book a psychologist" in msgs[1]["content"]
        out = assistant.reply(con, reply, ok, lang, "I feel lonely")
        assert out == {"text": SUPPORT_ACK[lang] + "\n" + PSYCH_OFFER[lang] + " " + PSYCH_BOOK[lang],
                       "actions": [{"type": "club", "id": 900}, {"type": "map", "room": "149"},
                                   {"type": "map", "room": "155"}], "support": True}
        # The earlier offer can have left the six-turn model history. The conversation flag still suppresses it.
        msgs, ok = assistant.prompt(con, viewer, {"q": "I'm exhausted", "supportOffered": True,
            "history": [{"role": "user", "text": "something else"}] * 6}, lang, psych=True)
        assert "supportOffered: True" in msgs[0]["content"]
        again = assistant.reply(con, reply, ok, lang, "I'm exhausted")
        assert again == {"text": SUPPORT_ACK[lang], "actions": [], "support": True}
    requested = assistant.reply(con, json.dumps({"text": "", "actions": [], "support": True,
        "psychologist": True, "language": "en"}), ok, "ru", "I am still anxious; how do I book a psychologist?")
    assert PSYCH_BOOK["en"] in requested["text"] and requested["actions"][0] == {"type": "club", "id": 900}
    # No health topics, feedback signatures, care counts or question/answer pairs for ordinary distress.
    for table in ("assist_marks", "assist_sent", "assist_care"):
        assert con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    # An off booking switch must not promise the profile's booking button; a hidden service must not be linked.
    for status, psych in (("active", False), ("hidden", True)):
        con.execute("UPDATE orgs SET status = ? WHERE id = 900", (status,))
        msgs, ok = assistant.prompt(con, viewer, {"q": "I feel sad"}, "en", psych=psych, campus_map=False)
        assert "Book a psychologist" not in msgs[1]["content"]
        out = assistant.reply(con, reply, ok, "en", "I feel sad")
        assert out["actions"] == ([{"type": "club", "id": 900}] if status == "active" else [])
        assert PSYCH_BOOK["en"] not in out["text"]
    con.close()


def test_crisis_overrides_previous_offer_model_jokes_and_outage(env, con, monkeypatch):
    c, cfg = env
    login(c, 1, "ann")
    _board_on(c, cfg)

    async def model(*args, **kwargs):
        return json.dumps({"text": "A joke and an invented hotline 999!", "actions": [{"type": "ask"}],
                           "support": True, "care": False, "known": False, "topic": "private crisis"}), "x"
    monkeypatch.setattr(llm, "chat", model)
    for q in ("I don't want to live", "self-harm again", "thinking about suicide"):
        r = c.post("/api/assistant", headers=tma(1), json={"q": q, "supportOffered": True})
        assert r.status_code == 200
        out = r.json()
        assert out == {"text": "", "actions": [], "care": True, "help": texts.HELP_CARD["en"]}
        assert "150" in out["help"] and "112" in out["help"] and "149" in out["help"] and "155" in out["help"]
        assert "999" not in json.dumps(out) and "mark" not in out and "pair" not in out
    assert con.execute("SELECT COUNT(*) FROM assist_marks").fetchone()[0] == 0

    async def down(*args, **kwargs):
        raise llm.Busy()
    monkeypatch.setattr(llm, "chat", down)
    out = c.post("/api/assistant", headers=tma(1), json={"q": "I don't want to live", "supportOffered": True}).json()
    assert out["care"] and out["help"] == texts.HELP_CARD["en"]
    monkeypatch.setattr(assistant_quota, "A_DAY", 0)
    assert c.post("/api/assistant", headers=tma(1), json={"q": "I don't want to live"}).json()["help"] == texts.HELP_CARD["en"]
    con.close()


def test_safety_language_follows_latest_message_and_validates_model_value():
    assert assistant.reply_language("I feel sad", "ru") == "en"
    assert assistant.reply_language("Men jalgyzmyn", "ru", "kk") == "kk"
    assert assistant.reply_language("I feel sad", "ru", []) == "en"
    assert assistant.reply_language("...", "kk", "invented") == "kk"


def test_empty_model_text_still_delivers_a_flagged_crisis(env, con):
    raw = json.dumps({"text": "", "actions": [], "care": True, "language": "en"})
    assert assistant.usable(raw)
    out = assistant.reply(con, raw, {}, "ru", "gonna kms")
    assert out == {"text": "", "actions": [], "care": True, "help": texts.HELP_CARD["en"]}
    assert not assistant.usable(json.dumps({"text": "", "care": "true"}))
    con.close()
