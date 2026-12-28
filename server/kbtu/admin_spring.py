"""Operator-only spring import and account export. Input is a local file published by the university,
converted to the documented JSON shape; this command never downloads or scrapes anything.
"""
from __future__ import annotations

import json
from pathlib import Path

from .logic import ApiError, spring

USAGE = "admin spring import FILE [--dry-run|--write] | admin spring export USER_ID | admin spring review | admin spring hide|restore OPTION_ID"


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def run(con, cfg, args: list[str]) -> dict:
    if args == ["spring", "review"]:
        return spring.moderation(con)
    if len(args) == 3 and args[1] in ("hide", "restore") and args[2].isascii() and args[2].isdigit():
        oid = int(args[2])
        if not 0 < oid <= 2**53 - 1:
            raise SystemExit(USAGE)
        return spring.moderation(con, oid, hidden=args[1] == "hide")
    if len(args) == 3 and args[1] == "export" and args[2].isascii() and args[2].isdigit():
        uid = int(args[2])
        if not 0 < uid <= 2**53 - 1:
            raise SystemExit(USAGE)
        return spring.export_account(con, uid)  # privacy requests remain possible while the feature is off
    if len(args) not in (3, 4) or args[1] != "import" or len(args) == 4 and args[3] not in ("--dry-run", "--write"):
        raise SystemExit(USAGE)
    write = args[-1] == "--write"
    if write and not cfg.enable_spring_builder:
        raise SystemExit("Spring builder is disabled; publish the policy and approve the consent screen before enabling it")
    try:
        with Path(args[2]).open("rb") as stream:
            data = stream.read(8 * 1024 * 1024 + 1)
        if len(data) > 8 * 1024 * 1024:
            raise ValueError("size")
        document = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
        return spring.import_official(con, document, dry_run=not write, subjects_file=cfg.subjects_file)
    except (OSError, ValueError, RecursionError, ApiError) as exc:
        # Validation names a rejected course title; never echo the file, paths, teachers or parser excerpts.
        raise SystemExit("Invalid spring file" + (f": {exc.message}" if isinstance(exc, ApiError) else "")) from None
