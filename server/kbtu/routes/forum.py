"""The forum: find people, asks, contacts, and the subjects' cards (logic/forum.py, logic/subjects.py)."""
from __future__ import annotations

from fastapi import APIRouter, Body
from fastapi.concurrency import run_in_threadpool

from .. import logic
from ..app import AskMod, Con, Forum, Me, SubjRead, SubjWrite
from ..logic import ApiError
from .shared import Setup


def add(api: APIRouter, s: Setup) -> None:
    cfg, screen = s.cfg, s.screen

    @api.get("/api/forum/me")
    def forum_me(con: Con, v: Forum):
        return logic.my_forum(con, v)

    @api.put("/api/forum/me")
    def forum_set_me(con: Con, v: Forum, body: dict = Body(...)):
        return logic.set_my_forum(con, v, body)

    @api.get("/api/forum/skills")
    def forum_skills(con: Con, v: Forum, q: str = ""):
        return logic.skills(con, v, q[:40])

    @api.post("/api/forum/skills")
    async def forum_new_skill(con: Con, v: Forum, body: dict = Body(...)):
        """A skill by name: the one there is, close ones to pick ({didYouMean}), or a new one if the AI doesn't object
        (no answer: it's made, and stays the maker's own until three people have it or a moderator approves)."""
        found = await run_in_threadpool(logic.forum.reserve_skill, con, v, body.get("name"), body.get("force") is True)
        if "name" not in found:
            return found
        if await screen(con, v.id, found["name"]) is False:
            raise ApiError("bad_input", "ai")
        return {"skill": await run_in_threadpool(logic.add_skill, con, v, found["name"])}

    @api.patch("/api/forum/skills/{sid}")
    def forum_skill_mod(sid: int, con: Con, v: Forum, body: dict = Body(...)):
        return logic.skill_mod(con, v, sid, body)

    @api.get("/api/forum/asks")
    def forum_asks(con: Con, v: Forum, skill: int | None = None):
        return logic.asks(con, v, skill)

    @api.post("/api/forum/asks")
    async def forum_new_ask(con: Con, v: Forum, body: dict = Body(...)):
        a = await run_in_threadpool(logic.create_ask, con, v, body, None, screening=True)
        verdict = await screen(con, v.id, f"{a['title']}\n{a['body']}")  # no answer: held for a moderator
        return await run_in_threadpool(logic.forum.settle_ask, con, v, a["id"], verdict)

    @api.post("/api/forum/asks/{aid}/close")
    def forum_close_ask(aid: int, con: Con, v: Forum, body: dict = Body(default={})):
        return logic.close_ask(con, v, aid, body.get("found"))

    @api.get("/api/forum/mod")
    def forum_mod(con: Con, m: AskMod):
        return logic.mod_queue(con, m[0], cfg.forum or cfg.forum_founder, m[1])

    @api.post("/api/forum/asks/{aid}/hide", status_code=204)
    def forum_hide_ask(aid: int, con: Con, m: AskMod):
        logic.mod_hide_ask(con, m[0], aid, m[1])

    @api.post("/api/forum/asks/{aid}/release")
    def forum_release_ask(aid: int, con: Con, m: AskMod):
        return logic.release_ask(con, m[0], aid, m[1])

    @api.post("/api/forum/holds/{hid}", status_code=204)
    def subject_hold_lift(hid: int, con: Con, m: AskMod):
        """A subject listing's take-down lifted (Admin, confirmed first; Done's Undo makes it again)."""
        logic.subjects.lift(con, m[0], hid)

    @api.get("/api/forum/asks/{aid}/people")
    def forum_ask_people(aid: int, con: Con, v: Forum):
        return logic.ask_people(con, v, aid)

    @api.get("/api/forum/people")
    def forum_people(con: Con, v: Forum, skill: int | None = None, q: str = ""):
        return logic.search_people(con, v, skill, q[:40])

    @api.get("/api/forum/contacts")
    def forum_contacts(con: Con, v: Forum):
        return logic.contacts(con, v)

    @api.post("/api/forum/contacts")
    def forum_contact(con: Con, v: Forum, body: dict = Body(...)):
        return logic.contact(con, v, body.get("to"), body.get("ask"))

    @api.post("/api/forum/contacts/{cid}")
    def forum_decide_contact(cid: int, con: Con, v: Forum, body: dict = Body(...)):
        tok = body.get("token") if isinstance(body.get("token"), str) else None  # the offer's own (the list carries it)
        if not isinstance(body.get("yes"), bool):
            raise ApiError("not_found")
        if not logic.decide_contact(con, v.id, cid, body["yes"], tok) and not (
            tok and logic.one(con, "SELECT 1 FROM contacts WHERE id = ? AND to_id = ? AND token = ? AND status IN ('accepted', 'declined')", cid, v.id, tok)
        ):
            raise ApiError("not_found")
        return logic.contacts(con, v)

    # ------------------------------------------------------------ the subjects' cards (logic/subjects.py; SUBJECTS_FILE)
    # reviews are forum channel posts: FORUM_CHANNEL off, none of them shows here either
    @api.get("/api/subjects")
    def subjects_list(con: Con, v: SubjRead):
        got = logic.subjects.subjects(con, v, cfg.subjects_file)
        return got if cfg.forum_channel else got | {"reviews": {}}

    @api.get("/api/subjects/reviews")
    def subject_reviews_search(con: Con, v: SubjRead, q: str = ""):
        return logic.subjects.review_search(con, v, cfg.subjects_file, q) if cfg.forum_channel else []

    @api.get("/api/subjects/{sid}")
    def subject_card(sid: str, con: Con, v: SubjRead):
        got = logic.subjects.card(con, v, cfg.subjects_file, sid)
        return got if cfg.forum_channel else got | {"reviews": []}

    @api.put("/api/subjects/{sid}/me")
    async def subject_join(sid: str, con: Con, v: SubjWrite, body: dict = Body(default={})):
        note = logic.subjects.note_of(body)
        s = await run_in_threadpool(logic.subjects.reserve, con, v, cfg.subjects_file, sid)  # a real subject, the hour's count taken
        verdict = await screen(con, v.id, note) if note else True  # only then the AI; no answer: held for a moderator
        return await run_in_threadpool(logic.subjects.join, con, v, cfg.subjects_file, s, note, verdict)

    @api.delete("/api/subjects/{sid}/me", status_code=204)
    def subject_leave(sid: str, con: Con, v: Me):
        logic.subjects.leave(con, v, sid)

    @api.post("/api/subjects/offer")
    def subject_offer(con: Con, v: SubjWrite, body: dict = Body(...)):
        logic.subjects.catalogue(cfg.subjects_file)
        return logic.subjects.offer(con, v, body.get("ask"))

    @api.delete("/api/subjects/offer/{cid}", status_code=204)
    def subject_withdraw_offer(cid: int, con: Con, v: Me):
        logic.subjects.withdraw(con, v, cid)

    @api.post("/api/blocks", status_code=204)  # from any profile, so it works with the forum off too
    @api.post("/api/forum/blocks", status_code=204)  # an app opened before Dec 24
    def forum_block(con: Con, v: Me, body: dict = Body(...)):  # every student: the student forum hides blocked people too
        logic.block(con, v, body.get("user"), body.get("on", True))
