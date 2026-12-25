"""Certificates a club issues in bulk and their public page (logic/certs.py)."""
from __future__ import annotations

from fastapi import APIRouter, Body, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.background import BackgroundTask

from .. import logic
from ..app import Con, Me, _attachment, _img, _visitor_ip, read_upload
from .shared import Setup


def add(api: APIRouter, s: Setup) -> None:
    cfg = s.cfg

    # certificates an org issues in bulk (logic/certs.py): Studio's templates and runs (head and up), a public verify page
    _private = {"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"}

    @api.get("/api/orgs/{oid}/certs")
    def certs_desk(oid: int, con: Con, v: Me):
        return JSONResponse(logic.certs.desk(con, v, oid), headers=_private)

    @api.post("/api/orgs/{oid}/certs/templates")
    async def cert_template_new(oid: int, request: Request, con: Con, v: Me, name: str = ""):
        await run_in_threadpool(logic.certs.team, con, v, oid)  # before the body is read
        await run_in_threadpool(logic.core.upload_attempt, con, v, "cert_template")
        data = await read_upload(request, logic.certs.TEMPLATE_BYTES)
        return await _img(logic.certs.add_template, con, v, oid, name, data)  # in the picture threads

    @api.patch("/api/orgs/{oid}/certs/templates/{tid}")
    def cert_template_edit(oid: int, tid: int, con: Con, v: Me, body: dict = Body(...)):
        return logic.certs.update_template(con, v, oid, tid, body)

    @api.delete("/api/orgs/{oid}/certs/templates/{tid}", status_code=204)
    def cert_template_drop(oid: int, tid: int, con: Con, v: Me):
        logic.certs.drop_template(con, v, oid, tid)

    @api.post("/api/orgs/{oid}/certs/runs")  # the body is the CSV file itself (Excel's cp1251 decodes here, not in a browser)
    async def cert_run(oid: int, request: Request, con: Con, v: Me, template: int = 0, dry: bool = False, consent: str = ""):
        await run_in_threadpool(logic.certs.team, con, v, oid)
        if not dry:
            await run_in_threadpool(logic.core.rate_attempt, con, v.id, "cert_csv", 12)
        data = await read_upload(request, logic.certs.CSV_BYTES)
        result = await run_in_threadpool(logic.certs.run, con, v, oid, template, data, dry, consent)
        return JSONResponse(result, headers=_private)

    @api.patch("/api/orgs/{oid}/certs/{cid}", status_code=204)
    def cert_edit(oid: int, cid: int, con: Con, v: Me, body: dict = Body(...)):
        logic.certs.update_cert(con, v, oid, cid, body)

    @api.delete("/api/orgs/{oid}/certs/{cid}", status_code=204)
    def cert_drop(oid: int, cid: int, con: Con, v: Me, code: str = ""):
        logic.certs.drop_cert(con, v, oid, cid, code)

    @api.get("/api/orgs/{oid}/certs/templates/{tid}/preview")  # the app shows it as a blob: its own headers go along
    def cert_preview(oid: int, tid: int, con: Con, v: Me):
        return Response(logic.certs.preview(con, v, oid, tid, cfg.domain), media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})

    # a run's ZIP, one certificate's PDF: signed five-minute links, as the AKO documents above
    @api.get("/api/orgs/{oid}/certs/runs/{rid}/link")
    def cert_zip_link(oid: int, rid: int, con: Con, v: Me):
        return JSONResponse(logic.certs.link(con, v, oid, "z", rid, cfg.token_key), headers=_private)

    @api.get("/api/orgs/{oid}/certs/{cid}/link")
    def cert_pdf_link(oid: int, cid: int, con: Con, v: Me, code: str = ""):
        return JSONResponse(logic.certs.link(con, v, oid, "f", cid, cfg.token_key, code), headers=_private)

    @api.get("/api/certs/f/{cid}")
    def cert_pdf(cid: int, con: Con, e: str = "", s: str = "", u: int = 0):
        data, name = logic.certs.pdf_of(con, cid, cfg.domain, cfg.token_key, e, s, u)
        return Response(data, media_type="application/pdf", headers={**_private, "Content-Disposition": _attachment(name)})

    @api.get("/api/certs/z/{rid}")
    def cert_zip(rid: int, con: Con, e: str = "", s: str = "", u: int = 0):
        path, name = logic.certs.zip_of(con, rid, cfg.domain, cfg.token_key, e, s, u)
        return FileResponse(path, media_type="application/zip", background=BackgroundTask(path.unlink, missing_ok=True),
                            headers={**_private, "Content-Disposition": _attachment(name)})

    # A certificate's public page (its QR) always reflects revocation and stays out of search indexes.
    @api.get("/c/{code}", include_in_schema=False)
    def cert_page(code: str, request: Request, con: Con):
        logic.certs.throttle(logic.ako.who_of(_visitor_ip(request), cfg.token_key))
        status, body = logic.certs.page(con, code, logic.certs.lang_of(request.headers.get("accept-language", "")))
        return Response(body, status_code=status, media_type="text/html", headers={
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex",
            "Content-Security-Policy": logic.certs.CSP})
