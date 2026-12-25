"""Admissions (logic/ako.py): the applicant's page and API, and the club's side."""
from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager

import anyio
from fastapi import APIRouter, Body, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from starlette.background import BackgroundTask

from .. import logic
from ..app import Con, Me, _attachment, _visitor_ip, json_body, read_upload
from ..logic import ApiError
from .shared import Setup

# strangers' photos are decoded one at a time, waiting on the loop, never in the threads every route shares; the app's
# own pictures keep media's other slot
_photos = anyio.CapacityLimiter(1)
# uploads under way in this worker, by address: each holds its body in memory (up to FILE_BYTES), from before it is read
# until it is kept. Past either cap the page is told to come back; a sender slower than SLOW gives its place up
_under_way: Counter[str] = Counter()
MOST, EACH, SLOW = 24, 6, 300


@contextmanager
def _place(who: str) -> Iterator[None]:
    if _under_way.total() >= MOST or _under_way[who] >= EACH:
        raise ApiError("rate_limited", "ako_busy")
    _under_way[who] += 1
    try:
        yield
    finally:
        _under_way[who] -= 1
        if not _under_way[who]:
            del _under_way[who]


def add(api: APIRouter, s: Setup) -> None:
    cfg, dist = s.cfg, s.dist

    # admissions (logic/ako.py). The applicant has no account: the secret in /ako#<secret> is the credential. A fragment
    # never leaves the browser, so no access log (ours, Cloudflare's) holds it; the page sends it as X-Ako (never in an
    # API path or a query); the page itself never leaks its address (no-referrer) nor is kept or indexed. A GET changes
    # nothing (WhatsApp previews fetch links).
    def ako_token(request: Request) -> str:
        return request.headers.get("x-ako", "")

    @api.get("/ako", include_in_schema=False)
    @api.get("/ako/{rest:path}", include_in_schema=False)
    def ako_page(rest: str = ""):
        # the build's links are relative (./assets/...): from /ako/o/<org> they'd resolve under /ako/, so the page says
        # where it lives
        html = (dist / "index.html").read_text(encoding="utf-8").replace("<head>", '<head><base href="/">', 1)
        return Response(html, media_type="text/html", headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                                                               "X-Robots-Tag": "noindex"})

    @api.get("/api/ako/o/{slug}")
    def ako_public(slug: str, con: Con):
        return logic.ako.public(con, slug)

    @api.post("/api/ako/o/{slug}")
    def ako_start(slug: str, request: Request, con: Con, body: dict = Depends(json_body(4096))):
        return logic.ako.start(con, slug, body if isinstance(body, dict) else {}, _visitor_ip(request), cfg.token_key)

    @api.get("/api/ako/a")
    def ako_view(request: Request, con: Con):
        return logic.ako.view(con, ako_token(request))

    @api.patch("/api/ako/a", status_code=204)
    def ako_patch(request: Request, con: Con, body: dict = Depends(json_body(4096))):
        logic.ako.patch(con, ako_token(request), body if isinstance(body, dict) else {})

    @api.post("/api/ako/a/files")
    async def ako_file(request: Request, con: Con, doc: str = ""):
        token, who = ako_token(request), logic.ako.who_of(_visitor_ip(request), cfg.token_key)
        with _place(who):
            # a stranger's body, or one with no room, is never read; a try counts before it is
            tried = await run_in_threadpool(logic.ako.may_add, con, token, doc, who)
            try:
                async with asyncio.timeout(SLOW):
                    data = await read_upload(request, logic.ako.FILE_BYTES)
            except TimeoutError:
                raise ApiError("rate_limited", "ako_busy") from None
            # a PDF never waits: its own two slots (ako._pdf) refuse the third
            return await anyio.to_thread.run_sync(logic.ako.add_file, con, token, doc, data, who, tried, limiter=None if data[:5] == b"%PDF-" else _photos)

    @api.delete("/api/ako/a/files/{fid}", status_code=204)
    def ako_file_drop(fid: int, request: Request, con: Con):
        logic.ako.drop_file(con, ako_token(request), fid)

    @api.post("/api/ako/a/slot")
    def ako_book(request: Request, con: Con, body: dict = Depends(json_body(1024))):
        return logic.ako.book(con, ako_token(request), body.get("slot") if isinstance(body, dict) else None)

    @api.post("/api/ako/a/submit")
    def ako_submit(request: Request, con: Con):
        return logic.ako.submit(con, ako_token(request))

    @api.get("/api/ako/a/ics")
    def ako_ics(request: Request, con: Con):
        return Response(logic.ako.ics(con, ako_token(request)), media_type="text/calendar; charset=utf-8", headers={
            "Cache-Control": "no-store", "Content-Disposition": 'attachment; filename="interview.ics"'})

    @api.get("/api/ako/ics/{aid}")
    def ako_ics_tap(aid: int, con: Con, s: str = ""):
        # the invite in one tap: a plain link the phone hands to its calendar (no header); the signature opens it alone
        return Response(logic.ako.signed_ics(con, aid, s), media_type="text/calendar; charset=utf-8", headers={
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "Content-Disposition": 'inline; filename="interview.ics"'})

    # the org's own people (Studio): head and up run it, a member reads (logic/ako.py _team)
    @api.get("/api/orgs/{oid}/ako")
    def ako_desk(oid: int, con: Con, v: Me):
        return logic.ako.desk(con, v, oid)

    @api.post("/api/orgs/{oid}/ako/apps")
    def ako_new(oid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.ako.new_app(con, v, oid, body)

    @api.get("/api/orgs/{oid}/ako/apps/{aid}")
    def ako_package(oid: int, aid: int, con: Con, v: Me):
        return logic.ako.package(con, v, oid, aid)

    @api.patch("/api/orgs/{oid}/ako/apps/{aid}")
    def ako_update(oid: int, aid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.ako.update_app(con, v, oid, aid, body)

    @api.delete("/api/orgs/{oid}/ako/apps/{aid}", status_code=204)
    def ako_drop(oid: int, aid: int, con: Con, v: Me):
        logic.ako.drop_app(con, v, oid, aid)

    # a document or a whole package for the team: a signed five-minute link (logic.ako.link), opened by Telegram's
    # downloadFile or a browser tab, neither of which sends our headers
    @api.get("/api/orgs/{oid}/ako/files/{fid}/link")
    def ako_file_link(oid: int, fid: int, con: Con, v: Me):
        return logic.ako.link(con, v, oid, "f", fid, cfg.token_key)

    @api.get("/api/orgs/{oid}/ako/apps/{aid}/link")
    def ako_zip_link(oid: int, aid: int, con: Con, v: Me):
        return logic.ako.link(con, v, oid, "z", aid, cfg.token_key)

    @api.get("/api/ako/f/{fid}")
    def ako_file_get(fid: int, con: Con, e: str = "", s: str = "", u: int = 0):
        logic.ako.signed(con, "f", fid, e, s, cfg.token_key, u)
        path, mime, name = logic.ako.file_for(con, fid)
        if not path.is_file():
            raise ApiError("not_found")
        return FileResponse(path, media_type=mime, headers={"Cache-Control": "private, no-store", "Content-Disposition": _attachment(name),
                                                            "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"})

    @api.get("/api/ako/z/{aid}")
    def ako_zip(aid: int, con: Con, e: str = "", s: str = "", u: int = 0):
        logic.ako.signed(con, "z", aid, e, s, cfg.token_key, u)
        path, name = logic.ako.zip_of(con, aid)
        return FileResponse(path, media_type="application/zip", background=BackgroundTask(path.unlink, missing_ok=True),
                            headers={"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer", "Content-Disposition": _attachment(name)})

    @api.post("/api/orgs/{oid}/ako/slots", status_code=204)
    def ako_slots(oid: int, con: Con, v: Me, body: dict = Body(...)):
        logic.ako.add_slots(con, v, oid, body)

    @api.put("/api/orgs/{oid}/ako/days", status_code=204)
    def ako_day(oid: int, con: Con, v: Me, body: dict = Body(...)):
        logic.ako.set_day(con, v, oid, body)

    @api.patch("/api/orgs/{oid}/ako/slots/{sid}", status_code=204)
    def ako_slot(oid: int, sid: int, con: Con, v: Me, body: dict = Body(...)):
        logic.ako.update_slot(con, v, oid, sid, body)

    @api.delete("/api/orgs/{oid}/ako/slots/{sid}")
    def ako_slot_drop(oid: int, sid: int, con: Con, v: Me, force: bool = False, reason: str = ""):
        return {"booked": logic.ako.drop_slot(con, v, oid, sid, force, reason)}
