"""SMP applications and the organizing club's private list, under ENABLE_MC_SMP."""
from fastapi import APIRouter, Body
from fastapi.responses import Response

from ..app import Con, Me, NoStore
from ..logic import mc_smp
from .shared import Setup


def add(api: APIRouter, s: Setup) -> None:
    @api.get("/api/mc")
    def mc_view(con: Con, v: Me, _: NoStore):
        return mc_smp.view(con, v, s.cfg)

    @api.put("/api/mc")
    def mc_save(con: Con, v: Me, _: NoStore, body: dict = Body(...)):
        return mc_smp.save(con, v, s.cfg, body)

    @api.delete("/api/mc")
    def mc_withdraw(con: Con, v: Me, _: NoStore):
        return mc_smp.withdraw(con, v, s.cfg)

    @api.get("/api/mc/apps")
    def mc_apps(con: Con, v: Me, _: NoStore):
        return mc_smp.applications(con, v, s.cfg)

    @api.post("/api/mc/csv")
    def mc_csv_link(con: Con, v: Me, _: NoStore):
        return mc_smp.csv_link(con, v, s.cfg)

    @api.get("/api/mc/csv")
    def mc_csv(con: Con, u: int, o: int, e: int, k: str):
        return Response(mc_smp.export(con, s.cfg, u, o, e, k), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="kbtu-smp.csv"', "Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
