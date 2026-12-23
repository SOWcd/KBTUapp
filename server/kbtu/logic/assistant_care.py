"""A student in distress (logic/assistant.py): the keyword backstop, the language of the fixed texts, and the help card
with its one global count a week."""
from __future__ import annotations

import re

from .core import now
from .assistant_campus import LANGS
from .assistant_quota import _burst

# ------------------------------------------------------------ distress and feedback
# A student in distress gets the helplines (texts.HELP_CARD, a fixed template) under the answer: the model's own "care"
# flag reads the conversation; the narrow keywords below stand in when there's no model answer (down, or the day's 30
# used) and catch what the model missed. Nothing of it is kept but one global count a week, never tied to anyone (no
# alert, no mark, no block). Feedback: the model's topic of a question it couldn't answer, 👍/👎 with the answer's
# topic, and with a 👎 that one question and answer (its timetable taken out). None tied to a
# person; 30 days; the admin reads it (Admin → AI).

_END = r"(?=\s*(?:[.!?,;)]|$))"   # at the end of a clause: "I don't want to live." but not "... to live in the dorm"
_CARE_WORDS = re.compile("|".join((
    "\u043f\u043e\u043a\u043e\u043d\u0447(\u0438\u0442\u044c|\u0443) \u0441 \u0441\u043e\u0431\u043e\u0439",  # ru: end it (myself)
    "\u043d\u0435 \u0445\u043e\u0447(\u0443|\u0435\u0442\u0441\u044f) (\u0431\u043e\u043b\u044c\u0448\u0435 )?\u0436\u0438\u0442\u044c" + _END,  # don't want to live (any more)
    "\u0436\u0438\u0442\u044c \u043d\u0435 \u0445\u043e\u0447\u0443( \u0443\u0436\u0435| \u0431\u043e\u043b\u044c\u0448\u0435)?" + _END,  # (same, word order)
    "(?<![\u0430-\u044f])\u0443\u0431(\u0438\u0442\u044c|\u044c\u044e) \u0441\u0435\u0431\u044f",  # kill myself (not "\u043f\u043e\u0433\u0443\u0431\u0438\u0442\u044c \u0441\u0435\u0431\u044f", ruin oneself)
    "\u0441\u0443\u0438\u0446\u0438\u0434", "\u0441\u0430\u043c\u043e\u0443\u0431\u0438\u0439",  # suicide (ru, kk)
    "\u043f\u043e\u0432\u0435\u0441\u0438\u0442\u044c\u0441\u044f", "\u043f\u043e\u0432\u0435\u0448\u0443\u0441\u044c",  # hang myself
    "\u0432\u0441\u043a\u0440(\u044b\u0442\u044c|\u043e\u044e) \u0432\u0435\u043d\u044b",  # cut my veins
    "\u0445\u043e\u0447\u0443 \u0443\u043c\u0435\u0440\u0435\u0442\u044c", "(\u043d\u0435\u0442|\u043d\u0435 \u0432\u0438\u0436\u0443) \u0441\u043c\u044b\u0441\u043b\u0430 \u0436\u0438\u0442\u044c", "\u0443\u0441\u0442\u0430\u043b(\u0430)? \u0436\u0438\u0442\u044c", "\u043b\u0443\u0447\u0448\u0435 \u0431\u044b \u044f \u0443\u043c\u0435\u0440(\u043b\u0430)?",  # want to die; no point living; tired of living
    "\u04e9\u0437\u0456\u043c\u0434\u0456([- ]\u04e9\u0437\u0456\u043c)? \u04e9\u043b\u0442\u0456\u0440",  # kk: kill myself
    "(^|[.!?,] *)(\u043c\u0435\u043d |\u0435\u043d\u0434\u0456 )?\u04e9\u043c\u0456\u0440 \u0441\u04af\u0440\u0433\u0456\u043c \u043a\u0435\u043b\u043c\u0435\u0439\u0434\u0456" + _END,  # don't want to live (not "in Almaty")
    "\u04e9\u043b\u0433\u0456\u043c \u043a\u0435\u043b\u0435\u0434\u0456",  # want to die
    "\u0430\u0441\u044b\u043b\u044b\u043f \u04e9\u043b",  # hang myself
    "\u04e9\u0437\u0456\u043c\u0435 \u049b\u043e\u043b \u0436\u04b1\u043c\u0441\u0430",  # lay hands on myself
    r"\bkill(ing)? myself\b", r"\bsuicid(e|al)\b(?! squad| burn)", r"\bend(ing)? my life\b", r"\bwant(ed)? to die\b",
    r"\bdon'?t want to (live|be alive)( anymore| any more)?" + _END, r"\b(hurting|harming) myself\b",
    r"\b(want to|wanna|going to|gonna|will|'ll) (hurt|harm|cut) myself\b", r"\bself[- ]?harm",
)))
# Name the answer language when the script identifies it so Russian facts and excerpts do not set the language.
# Leave ambiguous Cyrillic questions to the model because Kazakh can be typed without its distinct letters.
_KK = set("\u04d9\u0493\u049b\u04a3\u04e9\u04b1\u04af\u04bb\u0456")

def distress(q: object) -> bool:
    """The keyword backstop: only phrases that mean it (never "I'll die at the exams" or "I don't want to live in the
    dorm"); used with no model answer, and to keep a missed one's topic out of the table."""
    return isinstance(q, str) and bool(_CARE_WORDS.search(" ".join(q.lower().replace("\u0451", "\u0435").replace("\u2019", "'").split())))


def reply_language(q: object, default: str, model: object = None) -> str:
    """Fixed safety text follows the message, too; the model resolves mixed text and Latin Kazakh when available."""
    if isinstance(model, str) and model in LANGS:
        return model
    q = q.lower() if isinstance(q, str) else ""
    if _KK & set(q):
        return "kk"
    if any("\u0400" <= c <= "\u04ff" for c in q):
        return "ru"
    if sum(c.isascii() and c.isalpha() for c in q) >= 2:
        return "en"
    return default if default in LANGS else "ru"


def care(con, lang: str) -> dict:
    """The help card, and the week's one global count (nothing else of it is kept); the count takes at most 30 an hour
    per worker, so a loop can't make it meaningless (a global cap: nothing per person, not even in memory)."""
    from .. import texts
    if _burst(("care",), 30, 3600):
        con.execute("INSERT INTO assist_care (week, n) VALUES (?, 1) ON CONFLICT (week) DO UPDATE SET n = n + 1", (now() // (7 * 86400),))
    return {"care": True, "help": texts.HELP_CARD.get(lang, texts.HELP_CARD["ru"])}
