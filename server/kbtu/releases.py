"""The scripts of the last builds, shared by the containers through the database's volume. While a deploy swaps them, the
proxy sends each request to either one: a page of one build asked the other for its scripts and got 404 (an empty screen).
Run once per container, before the server (Dockerfile CMD), so both have every file before the new one takes requests:
python -m kbtu.releases <database> <web dist>."""
from __future__ import annotations

import os
import secrets
import shutil
import sys
import time
from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path

KEEP = 6 * 3600  # builds that left longer ago than this go (about 15 MB of changed files each, 15 a day)


def shared(db_path: str) -> Path:
    return Path(db_path).resolve().parent / "releases"


def _times(out: Path) -> Iterator[tuple[Path, float]]:
    for f in out.iterdir():
        with suppress(FileNotFoundError):  # another container starting now renamed or removed it
            yield f, f.stat().st_mtime


def share(db_path: str, dist: str) -> None:
    out = shared(db_path) / "assets"
    out.mkdir(parents=True, exist_ok=True)
    # counted from the build before (its start is the newest time here), not from now: it is still the one people have
    # open, however long ago it came
    last = max((at for _, at in _times(out)), default=time.time())
    for f in (Path(dist) / "assets").iterdir():
        to = out / f.name
        try:
            os.utime(to)
        except FileNotFoundError:  # whole under its name or not there: the other container may be sending it, or copying it too
            part = out / f".{f.name}.{secrets.token_hex(8)}.part"
            shutil.copyfile(f, part)
            part.replace(to)
    for f, at in _times(out):
        if at < last - KEEP:
            f.unlink(missing_ok=True)


if __name__ == "__main__" and Path(sys.argv[1]).is_file():  # no database: the volume isn't there (config.py DB_MUST_EXIST)
    share(sys.argv[1], sys.argv[2])
