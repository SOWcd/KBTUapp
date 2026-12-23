"""The assistant's own yeses (logic/assistant.py): Google answering first, voice input, and a thumbs down's question
and answer kept; each asked inside the assistant, each a version of its card's text."""
from __future__ import annotations

from collections.abc import Callable
from contextlib import closing

from ..db import tx
from .core import ApiError, Viewer, _qs, need_student, now, one

# ------------------------------------------------------------ Google's own yes (kri_consents)
# Ask for separate consent so general policy acceptance alone never sends a question to Google.
# Check consent again before sending to Google so withdrawal applies to a question already being handled.
# Tie consent to the student row and the wording on the card so a general policy update needs no new answer.
GOOGLE_YES = "kri-g1"  # the card's text (web: kri.g*); a reworded card is a new version, and old yeses ask again


def google_yes(con, uid: int) -> bool:
    return one(con, "SELECT 1 FROM kri_consents WHERE user_id = ? AND version = ?", uid, GOOGLE_YES) is not None


def google_agree(con, v: Viewer, body: dict, policies: tuple[str, ...], open_: Callable[[], bool]) -> dict:
    """Mine given: the app sends the version it showed. open_ (routes/shared.py's kri_google) and the write in one transaction,
    the write itself only while my student row is there on the policy in force (policies) or a staff row: a request
    that waited past my account's deletion inserts nothing."""
    need_student(v)
    if not isinstance(body, dict) or body.get("consent") != GOOGLE_YES:
        raise ApiError("bad_input")
    with tx(con):
        if not open_() or not con.execute(f"""INSERT OR REPLACE INTO kri_consents (user_id, version, at) SELECT ?, ?, ?
                WHERE EXISTS (SELECT 1 FROM students WHERE user_id = ? AND consent_version IN ({_qs((*policies, 'staff', 'admin'))}))""",
                (v.id, GOOGLE_YES, now(), v.id, *policies, "staff", "admin")).rowcount:
            raise ApiError("not_found")
    return {"yes": True}


def google_yes_now(path: str, uid: int) -> bool:
    """google_yes on its own short connection, for llm.chat's lead_ok right before each send to Google (a lead given
    up at its wall clock abandons its thread, which must never hold the request's pooled connection)."""
    from .. import db  # here, as llm._count
    with closing(db.connect(path)) as c:
        return c.execute("SELECT 1 FROM kri_consents WHERE user_id = ? AND version = ?", (uid, GOOGLE_YES)).fetchone() is not None


def google_withdraw(con, v: Viewer) -> dict:
    with tx(con):
        con.execute("DELETE FROM kri_consents WHERE user_id = ?", (v.id,))
    return {"yes": False}


# ------------------------------------------------------------ voice input's own yes (kri_voice)
# A recording is a new kind of personal data: its own yes, given on the mic's first tap, before any audio is taken.
VOICE_YES = "kri-v1"  # the card's text (web: kri.v*); a reworded card is a new version, and old yeses ask again
VOICE_BYTES = 600_000  # the app stops a recording at 30 s (well under this in Opus or AAC); bigger is refused unread
VOICE_A_MINUTE = 6


def voice_yes(con, uid: int) -> bool:
    return one(con, "SELECT 1 FROM kri_voice WHERE user_id = ? AND version = ?", uid, VOICE_YES) is not None


def voice_agree(con, v: Viewer, consent: object) -> None:
    """Before a recording is read: the yes sent with the first one is kept with it; with neither, nothing is taken."""
    if consent == VOICE_YES:
        with tx(con):
            con.execute("INSERT OR REPLACE INTO kri_voice (user_id, version, at) VALUES (?, ?, ?)", (v.id, VOICE_YES, now()))
    elif not voice_yes(con, v.id):
        raise ApiError("forbidden", "voice_consent")  # never "consent": the app reads that as the policy's own gate


def voice_withdraw(con, v: Viewer) -> dict:
    with tx(con):
        con.execute("DELETE FROM kri_voice WHERE user_id = ?", (v.id,))
    return {"yes": False}


# ------------------------------------------------------------ a thumbs down's own yes (kri_dislike)
# Keeping a question and its answer needs its own yes, asked on the first 👎; the choice is remembered either way.
DISLIKE_YES = "kri-d1"  # the card's text (web: kri.d*); a reworded card is a new version, and everyone is asked again


def dislike_choice(con, uid: int) -> bool | None:
    """True: send; False: only rate; None: not asked yet."""
    r = one(con, "SELECT send FROM kri_dislike WHERE user_id = ? AND version = ?", uid, DISLIKE_YES)
    return None if r is None else bool(r[0])


def dislike_withdraw(con, v: Viewer) -> dict:
    with tx(con):
        con.execute("DELETE FROM kri_dislike WHERE user_id = ?", (v.id,))
    return {"yes": False}
