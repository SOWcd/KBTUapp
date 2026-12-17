"""Admin event creation and editing, including transactional cover staging."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from . import admin_common as cli, config, db
from .admin_common import CLI_ID, print
from .logic import ApiError, Viewer, log_action, one


def _event_picture(body: dict, field: str, root: Path) -> dict | None:
    import base64
    from . import media
    raw = body.pop(field, None)
    if raw is None:
        return None
    try:
        data = base64.b64decode(raw, validate=True)
        if not data or len(data) > media.MAX_BYTES:
            raise ValueError
        return media.save(data, root)
    except (TypeError, ValueError):
        sys.exit(f"{field}: not a base64 picture")


def _staged_event(con, cfg: config.Config, v: Viewer, org_id: int, body: dict, src: dict, field: str, then=None, edit: int | None = None, **kw) -> int:
    """A club's event made (or, `edit`, that event changed) by the server, its picture (base64 in src[field]) staged beside
    the public media directory: `then(eid)` runs in the same transaction, and only a kept event moves its picture into the public one."""
    from tempfile import TemporaryDirectory
    from .logic import add_photo, staff_create_event, update_event
    photos = Path(cfg.db_path).resolve().parent / "media"
    with TemporaryDirectory(dir=photos.parent) as staged:
        saved = _event_picture(src, field, Path(staged))
        with db.tx(con):
            if saved:
                body["coverId"] = add_photo(con, v, saved)["id"]
            eid = update_event(con, v, edit, body)["id"] if edit else staff_create_event(con, v, org_id, body, "server", **kw)["id"]
            if then:
                then(eid)
            if saved:
                src_, dst = Path(staged) / saved["path"], photos / saved["path"]
                dst.parent.mkdir(parents=True, exist_ok=True)
                for variant in src_.parent.glob(f"{src_.name}.*"):
                    variant.replace(dst.parent / variant.name)
    return eid


def _event_new(con, cfg: config.Config, org_ref: str, gz: bytes | None = None) -> None:
    from .logic import publish_event
    boss = one(con, "SELECT id FROM users WHERE is_founder = 1")
    if not boss:
        sys.exit("needs the creator (`founder`)")
    org = one(con, "SELECT id FROM orgs WHERE slug = ? AND status = 'active'", org_ref)
    if not org and re.fullmatch(r"[0-9]{1,19}", org_ref) and int(org_ref) < 2**63:
        org = one(con, "SELECT id FROM orgs WHERE id = ? AND status = 'active'", int(org_ref))
    if not org:
        sys.exit("no active organization (see `orgs`)")
    raw = cli._event_input(gz)
    if raw.get("guest_list") is not True or raw.get("age_check") is not True:
        sys.exit("guest_list and age_check must be true")
    fields = ("title", "description", "place")
    if any(not isinstance(raw.get(k), str) for k in fields):
        sys.exit("title, description and place must be strings")
    body = {k: raw[k] for k in fields}
    body.update(startsAt=cli._event_time(raw.get("starts_at"), "starts_at"), emoji="sparkles_3d", color="#3B6BFF", seats=None)  # a guest list: no cap
    if raw.get("ends_at") is not None:
        body["endsAt"] = cli._event_time(raw["ends_at"], "ends_at")
    v = Viewer(boss[0], "admin", True, staff_org=org[0])

    def publish(eid: int) -> None:
        publish_event(con, v, eid, announce=False)
        log_action(con, v.id, "staff_event", f"event:{eid}", json.dumps({"do": "publish", "via": "server"}))
    try:
        eid = _staged_event(con, cfg, v, org[0], body, raw, "poster_b64", publish, guest_list=True)
    except ApiError as exc:
        sys.exit(f"refused: {exc.code} {exc.message or ''}".rstrip())
    print(f"published {eid}")
    print(f"https://t.me/{cfg.bot_username}?startapp=ev_{eid}")


def _event_new_quiet(con, cfg: config.Config, slug: str, raw: bytes) -> None:
    """`event new`: event create's draft, by the editor's own rules, then published in the same transaction with no
    word to anyone (silent_publish: no follower message, no channel post); a refused one leaves nothing behind."""
    import base64
    from .logic import publish_event
    boss = one(con, "SELECT id FROM users WHERE is_founder = 1") or sys.exit("needs the creator (`founder`)")
    org = one(con, "SELECT id FROM orgs WHERE slug = ? AND status = 'active'", slug) or sys.exit(f"no active club {slug!r} (see `orgs`)")
    body = cli._event_input(raw)
    status = body.pop("status", "published")
    if status not in ("draft", "published"):
        sys.exit("status: draft or published")
    for k in ("startsAt", "endsAt"):
        if isinstance(body.get(k), str):
            body[k] = cli._event_time(body[k], k)
    if (cover := body.pop("coverPath", None)) is not None:
        try:
            body["cover"] = base64.b64encode(Path(cover).read_bytes()).decode()
        except (OSError, TypeError):
            sys.exit("coverPath: no such file")
    body = {"emoji": "sparkles_3d", "color": "#3B6BFF", "seats": None} | body
    v = Viewer(boss[0], "admin", True, staff_org=org[0])

    def publish(eid: int) -> None:
        publish_event(con, v, eid, announce=False)
        log_action(con, v.id, "staff_event", f"event:{eid}", json.dumps({"do": "publish", "via": "server"}))
    try:
        eid = _staged_event(con, cfg, v, org[0], body, body, "cover", publish if status == "published" else None)
    except ApiError as exc:  # the code alone: its message may be a field's name, never the event's words
        sys.exit(f"refused: {exc.code} {exc.message or ''}".rstrip())
    print(f"{status} {eid}")
    print(f"https://t.me/{cfg.bot_username}?startapp=ev_{eid}")


# the fields the editor's save always rewrites (evfields.clean_event): an edit starts from the event's own
EDIT_BASE = {"title": "title", "description": "description", "startsAt": "starts_at", "endsAt": "ends_at", "place": "place",
             "placeUrl": "place_url", "emoji": "emoji", "color": "color", "seats": "seats", "regUntil": "reg_until",
             "meetingTag": "meeting_tag", "volunteers": "volunteers", "visibility": "visibility", "leadersFrom": "leaders_from"}
EDIT_FLAGS = {"lateSignup": "late_signup", "firstYear": "first_year", "needsPhone": "needs_phone", "meeting": "meeting",
              "forBoard": "for_board", "volunteersSenior": "volunteers_senior"}


def _event_edit(con, cfg: config.Config, ref: str, raw: bytes) -> None:
    """`event edit`: the given fields of a draft or a published event changed by the editor's own rules (update_event),
    as the creator from Admin (a President's rights there: the price too); the rest kept. In the audit log by field name."""
    import base64
    e = one(con, "SELECT * FROM events WHERE id = ?", int(ref)) if CLI_ID.fullmatch(ref) else None
    boss = one(con, "SELECT id FROM users WHERE is_founder = 1") or sys.exit("needs the creator (`founder`)")
    if not e:
        sys.exit("no such event")
    given = cli._event_input(raw)
    for k in ("startsAt", "endsAt", "regUntil"):
        if isinstance(given.get(k), str):
            given[k] = cli._event_time(given[k], k)
    if (cover := given.pop("coverPath", None)) is not None:
        try:
            given["cover"] = base64.b64encode(Path(cover).read_bytes()).decode()
        except (OSError, TypeError):
            sys.exit("coverPath: no such file")
    body = {k: e[c] for k, c in EDIT_BASE.items()} | {k: bool(e[c]) for k, c in EDIT_FLAGS.items()} | given
    v = Viewer(boss[0], "admin", True, staff_org=e["org_id"], lent_full=True)

    def log(eid: int) -> None:
        log_action(con, v.id, "staff_event", f"event:{eid}", json.dumps({"do": "edit", "via": "server", "fields": sorted(given)}))
    try:
        eid = _staged_event(con, cfg, v, e["org_id"], body, body, "cover", log, edit=e["id"])
    except ApiError as exc:  # the code alone: its message may be a field's name, never the event's words
        sys.exit(f"refused: {exc.code} {exc.message or ''}".rstrip())
    print(f"edited {eid}")
