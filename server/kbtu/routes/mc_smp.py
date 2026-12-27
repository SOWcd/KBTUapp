"""SMP applications and the organizing club's private list, under ENABLE_MC_SMP."""
from fastapi import APIRouter, Body, Header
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

    @api.get("/api/mc/grads")
    def mc_grads(con: Con, v: Me, _: NoStore):
        return mc_smp.graduates(con, v, s.cfg)

    @api.post("/api/mc/grads")
    def mc_grad_add(con: Con, v: Me, _: NoStore, body: dict = Body(...)):
        return mc_smp.graduate_add(con, v, s.cfg, body)

    @api.delete("/api/mc/grads/{gid}")
    def mc_grad_remove(con: Con, v: Me, _: NoStore, gid: int):
        return mc_smp.graduate_remove(con, v, s.cfg, gid)

    @api.post("/api/mc/csv")
    def mc_csv_link(con: Con, v: Me, _: NoStore):
        return mc_smp.csv_link(con, v, s.cfg)

    @api.get("/api/mc/csv")
    def mc_csv(con: Con, u: int, o: int, e: int, k: str):
        return Response(mc_smp.export(con, s.cfg, u, o, e, k), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="kbtu-smp.csv"', "Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})

    @api.get("/api/mc/sync-token")
    def mc_sync_state(con: Con, v: Me, _: NoStore):
        return mc_smp.sync_state(con, v, s.cfg)

    @api.post("/api/mc/sync-token")
    def mc_sync_rotate(con: Con, v: Me, _: NoStore):
        return mc_smp.sync_rotate(con, v, s.cfg)

    @api.delete("/api/mc/sync-token")
    def mc_sync_revoke(con: Con, v: Me, _: NoStore):
        return mc_smp.sync_revoke(con, v, s.cfg)

    @api.get("/api/mc/whitelist")  # the organizer's game server, with its token; no app session
    def mc_sync_pull(con: Con, _: NoStore, authorization: str = Header("")):
        return mc_smp.sync_pull(con, s.cfg, authorization)
