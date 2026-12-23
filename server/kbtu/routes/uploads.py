"""Uploads: photos, videos, the avatar, Kaspi receipts (media.py, video.py, receipt.py, logic/receipts.py)."""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import APIRouter, Body, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from .. import db, logic, media, receipt, video
from ..app import Con, Me, _picture, read_upload
from ..logic import ApiError
from .shared import Setup


def add(api: APIRouter, s: Setup) -> None:
    cfg, photos, receipts = s.cfg, s.photos, s.receipts

    # ------------------------------------------------------------ photos

    @api.post("/api/photos")
    async def upload_photo(request: Request, con: Con, v: Me, logo: bool = False):
        """The file itself is the body (no multipart). Decoding and re-encoding run off the event loop. logo: a club's
        logo, its baked-in dark frame cut off (media.trim_frame)."""
        if not await run_in_threadpool(logic.organizes, con, v):  # before the body is read: a stranger's is never taken in
            raise ApiError("forbidden")
        await run_in_threadpool(logic.core.upload_attempt, con, v, "cover")
        data = await read_upload(request)
        with TemporaryDirectory(dir=photos.parent) as staged:
            saved = await _picture(lambda d: media.save(d, Path(staged), logo=logo), data)

            def keep() -> dict:
                with db.tx(con):
                    cover = logic.add_photo(con, v, saved)
                    gone = logic.account.trim_covers(con, v.id, cover["id"])
                    src, dst = Path(staged) / saved["path"], photos / saved["path"]
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    for variant in src.parent.glob(f"{src.name}.*"):
                        variant.replace(dst.parent / variant.name)
                if gone:
                    with db.tx(con):
                        media.drop(photos, [path for path in gone if logic.photo_free(con, path)])
                return cover
            return await run_in_threadpool(keep)

    # an event's video (video.py): the size first, then the file in pieces at their offsets, then "done"; a piece sent
    # again after a lost answer is told where the file stands instead of being added twice
    uploads = Path(cfg.db_path).resolve().parent / "uploads"   # originals: never under /media, deleted once compressed
    piece_cap = 5 * ((video.MAX_BYTES + video.PIECE - 1) // video.PIECE)  # four full uploads and one upload's worth of retries

    @api.post("/api/videos")
    def new_video(body: dict, con: Con, v: Me):
        return logic.new_video(con, v, body.get("size"), body.get("wide", False), uploads)

    @api.put("/api/videos/{vid}")
    async def video_piece(vid: int, at: int, request: Request, con: Con, v: Me):
        path = uploads / str(vid)
        have, size = await run_in_threadpool(logic.queues.video_offset, con, v, vid, path)
        if have != at:
            return {"at": have}
        # no one_upload here: a retry racing its lost first try must get the offset (video_part settles it), not a 429
        await run_in_threadpool(logic.core.rate_attempt, con, v.id, "video_piece", piece_cap)
        data = await read_upload(request, min(2 * video.PIECE, size - have))
        return await run_in_threadpool(logic.queues.video_part, con, v, vid, path, at, data)

    @api.post("/api/videos/{vid}/done")
    def video_done(vid: int, con: Con, v: Me):
        return logic.video_uploaded(con, v, vid, uploads / str(vid))

    @api.get("/api/videos/{vid}")
    def video_state(vid: int, con: Con, v: Me):
        return logic.video_shape(logic.my_video(con, v, vid))

    @api.delete("/api/me/photo")
    def drop_my_photo(con: Con, v: Me):
        media.drop(photos, logic.drop_my_photo(con, v))
        return logic.me(con, v)

    # my own photo instead of Telegram's: the body as in /api/photos; the one it replaces leaves the disk
    @api.post("/api/me/photo")
    async def upload_my_photo(request: Request, con: Con, v: Me):
        logic.need_student(v)  # before the body is read
        await run_in_threadpool(logic.core.upload_attempt, con, v, "avatar")
        data = await read_upload(request)
        saved = await _picture(media.save, data, photos)

        def done() -> dict:
            try:
                gone = logic.set_photo(con, v, saved)
            except BaseException:  # no copy of my face left on /media without a row that shows it
                if logic.photo_free(con, saved["path"]):
                    media.drop(photos, [saved["path"]])
                raise
            media.drop(photos, gone)
            return logic.me(con, v)
        return await run_in_threadpool(done)

    # paid events: the receipt is the body, like /api/photos; its image only through the API, to whom may see it
    @api.post("/api/events/{eid}/receipt")
    async def upload_receipt(eid: int, request: Request, con: Con, v: Me):
        await run_in_threadpool(logic.receipt_open, con, v, eid)  # before the body is read, not only after it
        data = await read_upload(request, receipt.MAX_UPLOAD_BYTES)
        try:  # Kaspi's PDF or a phone image; read by OCR right here, before issuing the ticket
            saved, read = await _picture(receipt.take, data, receipts)
        except receipt.NotReceipt:
            raise ApiError("bad_input", "not_receipt") from None

        def keep() -> dict:
            try:
                c, gone = logic.add_receipt(con, v, eid, saved, read)
            except ApiError:  # the hold ran out meanwhile: the new picture leaves the disk too, unless a row has the same one
                media.drop(receipts, [] if logic.one(con, "SELECT 1 FROM files WHERE path = ?", saved["path"]) else [saved["path"]])
                raise
            media.drop(receipts, gone)  # the one it replaced
            return c
        return await run_in_threadpool(keep)

    @api.get("/api/receipts/{rid}/image")
    def receipt_image(rid: int, con: Con, v: Me):
        return FileResponse(receipts / f"{logic.receipt_path(con, v, rid)}.webp", media_type="image/webp", headers={"Cache-Control": "private, no-store"})

    @api.post("/api/receipts/{rid}/review", status_code=204)
    def review_receipt(rid: int, con: Con, v: Me, body: dict = Body(...)):
        logic.review_receipt(con, v, rid, body.get("reject"), body.get("why"))
