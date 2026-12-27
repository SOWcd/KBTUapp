"""Each area's gate on top of Me: its feature switch (FORUM, BOARD, APPEALS, LIBRARY, ...) and the policy or student
check it needs. app.py re-exports them."""
from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from . import ai, logic
from .deps import Con, Me
from .logic import ApiError, Viewer


def forum_viewer(request: Request, v: Me, con: Con) -> Viewer:
    """The forum (logic/forum.py) while it's tried out: FORUM=1 the app's staff, FORUM=founder the Creator alone
    (no new policy version then: nobody else is asked anything)."""
    cfg = request.app.state.cfg
    if not (cfg.forum or cfg.forum_founder):
        raise ApiError("not_found")
    if cfg.forum and v.role in ("admin", "moderator"):
        return v
    if cfg.forum_founder and logic.one(con, "SELECT 1 FROM users WHERE id = ? AND is_founder = 1", v.id):
        return v
    raise ApiError("forbidden")


Forum = Annotated[Viewer, Depends(forum_viewer)]


def ask_mod_viewer(request: Request, v: Me, con: Con) -> tuple[Viewer, bool]:
    """The find-people requests' moderation (Admin): the forum's people get all of it; the staff with the subjects'
    cards on (SUBJECTS_FILE) and not the forum's get a subject's listings alone (True: only those)."""
    try:
        return forum_viewer(request, v, con), False
    except ApiError:
        if v.role in ("admin", "moderator") and logic.subjects.on(request.app.state.cfg.subjects_file):
            return subj_reader(request, v, con), True  # the listings are find-people data: a student on the policy in force, as to read them
        raise


AskMod = Annotated[tuple[Viewer, bool], Depends(ask_mod_viewer)]


def subj_reader(request: Request, v: Me, con: Con) -> Viewer:
    """Who is listed on a subject is find-people data (the policy's section 3): read on the policy in force; an earlier
    one gets the in-place gate (forbidden/consent). Check that the feature is on first."""
    logic.subjects.catalogue(request.app.state.cfg.subjects_file)
    logic.need_student(v)
    if not logic.account.accepted(con, v.id, request.app.state.policy):
        raise ApiError("forbidden", "consent")
    return v


def subj_writer(request: Request, v: Me, con: Con) -> Viewer:
    """Listing myself, offering: and a student Microsoft confirmed (others see the name)."""
    subj_reader(request, v, con)
    if logic.one(con, "SELECT manual FROM students WHERE user_id = ?", v.id)["manual"]:
        raise ApiError("need_student")
    return v


SubjRead = Annotated[Viewer, Depends(subj_reader)]
SubjWrite = Annotated[Viewer, Depends(subj_writer)]


def board_on(cfg, v: Viewer) -> bool:
    """The policy's section 12 is in force for this person (BOARD=1 everyone, BOARD=staff the admins and moderators):
    the assistant, an event's sign-up questions, the map's flaws."""
    return cfg.board == "all" or cfg.board == "staff" and v.role in ("admin", "moderator")


def board_viewer(request: Request, v: Me) -> Viewer:
    if not board_on(request.app.state.cfg, v):
        raise ApiError("not_found")
    return v


Board = Annotated[Viewer, Depends(board_viewer)]


def _eu_only() -> None:
    """Keep earlier-policy requests on the EU host until the person accepts the current policy."""
    (logic.core.CALLER.get() or {})["eu"] = True


def _ai_only(usual: tuple[str, ...]) -> tuple[str, ...]:
    return ai.EU_ONLY if (logic.core.CALLER.get() or {}).get("eu") else usual


def _ai_eu() -> dict:
    """For the forum's checks: nothing to add on the usual day."""
    return {"only": ai.EU_ONLY} if (logic.core.CALLER.get() or {}).get("eu") else {}


def board_writer(request: Request, v: Board, con: Con) -> Viewer:
    """Writing on the forum, asking the assistant: someone on an earlier policy is not refused (_eu_only). BOARD=staff
    too: with the forum channel on, the assistant's providers are the policy's in force, so a staff
    member on an earlier version stays on the EU host as a student would."""
    if not logic.account.accepted(con, v.id, request.app.state.policy):
        _eu_only()
    return v


BoardWrite = Annotated[Viewer, Depends(board_writer)]


def fchan_viewer(request: Request, v: Me) -> Viewer:
    """The forum channel (FORUM_CHANNEL): off, none of it is here."""
    if not request.app.state.cfg.forum_channel:
        raise ApiError("not_found")
    return v


FChan = Annotated[Viewer, Depends(fchan_viewer)]


def fchan_writer(request: Request, v: FChan, con: Con) -> Viewer:
    """Posting to the channel: a student Microsoft confirmed (a typed-in ID could be anyone's), on the policy in force
    (public posts, the AI's cross-border look)."""
    logic.need_student(v)
    s = logic.one(con, "SELECT manual FROM students WHERE user_id = ?", v.id)
    if not s or s["manual"]:
        raise ApiError("need_student")
    if not logic.account.accepted(con, v.id, request.app.state.policy):
        _eu_only()
    return v


FChanWrite = Annotated[Viewer, Depends(fchan_writer)]


def vol_viewer(request: Request, v: Me, con: Con) -> Viewer:
    """People the ledger concerns need the current policy or the previous ledger consent during rollout."""
    if logic.vol.concerned(con, v) and not logic.account.accepted(con, v.id, request.app.state.policy):
        s = logic.one(con, "SELECT consent_version FROM students WHERE user_id = ?", v.id)
        if not s or s[0] != logic.account.LEGACY_VOL_POLICY:
            raise ApiError("forbidden", "consent")
    return v


VolMe = Annotated[Viewer, Depends(vol_viewer)]


def appeals_viewer(request: Request, v: Me, con: Con) -> Viewer:
    """Appeals to SG (logic/appeals.py): APPEALS=1 everyone, staff the admins, moderators and SG's people; off: not here."""
    if not logic.appeals.on(con, request.app.state.cfg.appeals, v):
        raise ApiError("not_found")
    return v


Appeals = Annotated[Viewer, Depends(appeals_viewer)]


def ask_viewer(request: Request, v: Me, con: Con) -> Viewer:
    """The help desk (KRI's "Ask a person", logic/appeals.py): ASK=1 everyone, staff the admins, moderators and its people; off: not here."""
    if not logic.appeals.ask_on(con, request.app.state.cfg.ask, v):
        raise ApiError("not_found")
    return v


Asker = Annotated[Viewer, Depends(ask_viewer)]


def reports_viewer(request: Request, v: Me) -> Viewer:
    """Clubs' event reports (logic/evreports.py): REPORTS=1; off, not here (their policy clause comes first)."""
    if not request.app.state.cfg.reports:
        raise ApiError("not_found")
    return v


Reports = Annotated[Viewer, Depends(reports_viewer)]


def library_viewer(request: Request, v: Me) -> Viewer:
    """Library seats (logic/library.py): LIBRARY=1 everyone, staff the app's admins and moderators; off: not here."""
    if not logic.library.on(request.app.state.cfg.library, v):
        raise ApiError("not_found")
    return v


Library = Annotated[Viewer, Depends(library_viewer)]


def library_admin(v: Library) -> Viewer:
    """The admin's library routes whose body is big (the sticker pages): refused before a byte of it is read."""
    logic.core._admin(v)
    return v


LibraryAdmin = Annotated[Viewer, Depends(library_admin)]
