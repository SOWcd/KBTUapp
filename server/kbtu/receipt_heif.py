"""Convert the primary image of an original phone receipt in a bounded child, like receipt PDFs."""
from __future__ import annotations

import subprocess
import sys


def matches(data: bytes) -> bool:
    return data[4:8] == b"ftyp" and data[8:12] in (
        b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"hevm", b"hevs", b"mif1", b"msf1",
    )


def render(data: bytes, side: int, seconds: int, memory: int, pixels: int) -> bytes:
    try:
        run = subprocess.run([sys.executable, "-I", __file__, str(side), str(seconds), str(memory), str(pixels)],
                             input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=seconds, env={})
    except subprocess.TimeoutExpired:
        raise ValueError("not_heif") from None
    if run.returncode != 0:
        raise ValueError("not_heif")
    return run.stdout


def _child() -> None:
    import io
    import resource

    side, seconds, memory, pixels = map(int, sys.argv[1:5])
    resource.setrlimit(resource.RLIMIT_CPU, (seconds, seconds))
    resource.setrlimit(resource.RLIMIT_AS, (memory, memory))

    from PIL import Image, ImageOps
    from pillow_heif import register_heif_opener

    register_heif_opener(thumbnails=False, depth_images=False, aux_images=False, decode_threads=1)
    Image.MAX_IMAGE_PIXELS = pixels
    with Image.open(io.BytesIO(sys.stdin.buffer.read()), formats=("HEIF",)) as im:
        if im.width * im.height > pixels:
            sys.exit(2)
        im.thumbnail((side, side), Image.Resampling.LANCZOS)
        im = ImageOps.exif_transpose(im)
        im.info.clear()
        im.save(sys.stdout.buffer, "PNG", compress_level=1)


if __name__ == "__main__":
    _child()
