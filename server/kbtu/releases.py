"""The scripts of the last builds, shared by the containers through the database's volume. While a deploy swaps them, the
proxy sends each request to either one: a page of one build asked the other for its scripts and got 404 (an empty screen).
Run once per container, before the server (Dockerfile CMD), so both have every file before the new one takes requests:
python -m kbtu.releases <database> <web dist>."""
from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path

KEEP = 6 * 3600  # builds that left longer ago than this go (about 15 MB of changed files each, 15 a day)


def shared(db_path: str) -> Path:
    return Path(db_path).resolve().parent / "releases"


def share(db_path: str, dist: str) -> None:
    out = shared(db_path) / "assets"
    out.mkdir(parents=True, exist_ok=True)
    # counted from the build before (its start is the newest time here), not from now: it is still the one people have
    # open, however long ago it came
    last = max((f.stat().st_mtime for f in out.iterdir()), default=time.time())
    for f in (Path(dist) / "assets").iterdir():
        to = out / f.name
        if not to.is_file():  # whole under its name or not there: the other container may be sending it
            part = out / f".{f.name}.part"
            shutil.copyfile(f, part)
            part.replace(to)
        os.utime(to)
    for f in out.iterdir():
        if f.stat().st_mtime < last - KEEP:
            f.unlink()


if __name__ == "__main__" and Path(sys.argv[1]).is_file():  # no database: the volume isn't there (config.py DB_MUST_EXIST)
    share(sys.argv[1], sys.argv[2])
