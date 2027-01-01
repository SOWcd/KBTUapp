"""GPA Quest's top-level browser handoff. The frame's existing consent and pass routes are in me.py."""
from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

from ..app import Con, Me, json_body
from ..db import tx
from ..logic import ApiError, gpaquest, gpaquest_web
from .shared import Setup

_NO_STORE = {"Cache-Control": "no-store"}
_CORS = {"Access-Control-Allow-Origin": gpaquest_web.ORIGIN}
read_json = json_body(1024)


def add(api: APIRouter, s: Setup) -> None:
    cfg = s.cfg

    @api.get("/api/gpaquest/browser")
    def browser(request: Request, con: Con, v: Me):
        if not getattr(request.state, "web_token", "") or not v.student:
            raise ApiError("not_found")
        with tx(con, write=False):
            name = gpaquest_web.name(cfg, con, v.id)
            if not name:
                raise ApiError("not_found")
            return {"account": v.id, "name": name, "agreed": gpaquest.yes(con, v.id) is True}

    @api.post("/api/gpaquest/browser")
    async def approve(request: Request, con: Con, v: Me):
        token = getattr(request.state, "web_token", "")
        body = await read_json(request)
        if not token or not gpaquest_web.valid_request(body):
            raise ApiError("bad_input")
        code = await run_in_threadpool(gpaquest_web.authorize, cfg, con, v, token, body)
        return JSONResponse({"code": code}, headers=_NO_STORE)

    @api.api_route("/api/gpaquest/token", methods=["OPTIONS"])
    def preflight(request: Request):
        requested = request.headers.get("access-control-request-headers", "")
        headers = {**_NO_STORE, "Vary": "Origin, Access-Control-Request-Method, Access-Control-Request-Headers"}
        if (request.headers.getlist("origin") != [gpaquest_web.ORIGIN]
                or request.headers.get("access-control-request-method") != "POST"
                or {h.strip().lower() for h in requested.split(",")} - {"", "content-type"}):
            return Response(status_code=400, headers=headers)
        return Response(status_code=204, headers={**headers, **_CORS, "Access-Control-Allow-Methods": "POST",
                                                  "Access-Control-Allow-Headers": "Content-Type"})

    @api.post("/api/gpaquest/token")
    async def exchange(request: Request, con: Con):
        origins = request.headers.getlist("origin")
        headers = {**_NO_STORE, "Vary": "Origin"}
        if origins == [gpaquest_web.ORIGIN]:
            headers.update(_CORS)
        elif origins:
            return JSONResponse({"error": "bad_input"}, status_code=400, headers=headers)
        media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        try:
            body = await read_json(request) if media_type == "application/json" else None
        except ApiError:
            body = None
        if result := await run_in_threadpool(gpaquest_web.exchange, cfg, con, body):
            return JSONResponse({"pass": result}, headers=headers)
        return JSONResponse({"error": "bad_input"}, status_code=400, headers=headers)
