"""Spring builder API only: no menu, prefetch, or startup client imports."""
from fastapi import APIRouter, Body

from ..app import Con, Me, NoStore
from ..logic import spring
from .shared import Setup


def add(api: APIRouter, s: Setup) -> None:
    @api.get("/api/spring/courses")
    def courses(con: Con, v: Me, _: NoStore):
        return spring.courses(con, v, s.cfg.subjects_file)

    @api.get("/api/spring/options")
    def options(con: Con, v: Me, _: NoStore, term: str, code: str = "", after: int = 0, ids: str = ""):
        return spring.catalogue(con, v, term, code, after, ids)

    @api.post("/api/spring/options")
    def create(con: Con, v: Me, _: NoStore, body: dict = Body(...)):
        return spring.add_option(con, v, body, subjects_file=s.cfg.subjects_file)

    @api.post("/api/spring/options/{oid}/wrong")
    def wrong(oid: int, con: Con, v: Me, _: NoStore, body: dict = Body(...)):
        return spring.wrong(con, v, oid, body)

    @api.get("/api/spring/plan")
    def plan(con: Con, v: Me, _: NoStore, term: str):
        return spring.plan(con, v, term)

    @api.put("/api/spring/plan")
    def save(con: Con, v: Me, _: NoStore, term: str, body: dict = Body(...)):
        return spring.save_plan(con, v, term, body)

    @api.post("/api/spring/apply")
    def apply(con: Con, v: Me, _: NoStore, term: str, body: dict = Body(...)):
        return spring.apply(con, v, term, body, subjects_file=s.cfg.subjects_file)

    @api.get("/api/spring/export")
    def export(con: Con, v: Me, _: NoStore):
        return spring.export_account(con, v.id)
