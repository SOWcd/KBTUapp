"""How well the timetable's pictures are read (logic/timetable_photo.py), on made-up weeks only: no real student's picture.

    .venv/bin/python tools/tt_eval.py draw OUT_DIR              # the pictures and truth.json; needs Chromium (CHROMIUM=path)
    MUNITO_API_KEY=... .venv/bin/python tools/tt_eval.py ask OUT_DIR [--most N] [--gap SECONDS]   # asks the EU host, prints the table

60 weeks like the portal's page (tests/fixtures/portal_week.html): phone (one day) and computer (the whole week), three
languages, both themes; each also tilted, blurred, moire and cut; and 20 pictures that are no timetable. The bar to switch
the feature on: screenshots 98% of classes right in day, time and room, photos 90%, wrong and unmarked at most 1%, no class
out of a picture that is no timetable. It asks as the server does (the same picture, prompt and parser), one at a time, and
adds up seconds and tokens (320 requests)."""
from __future__ import annotations

import argparse
import html
import json
import math
import os
import random
import shutil
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from kbtu import portal  # noqa: E402
from kbtu.config import Config  # noqa: E402
from kbtu.logic import subjects, teams, timetable_photo as tt  # noqa: E402

HOST = "https://api.eu.munito.ai/inference/v1/chat/completions"
HOUR, FIRST, HOURS = 64, 8, 13  # the portal's hour in px, its first hour, how many it draws
SUBJECTS = {"en": ("Imaginary Algebra II", "History of Made-Up Things", "Physical Education", "Principles of Invented Programming", "Chess"),
            "ru": ("\u041c\u043d\u0438\u043c\u0430\u044f \u0430\u043b\u0433\u0435\u0431\u0440\u0430 II", "\u0418\u0441\u0442\u043e\u0440\u0438\u044f \u0432\u044b\u0434\u0443\u043c\u0430\u043d\u043d\u044b\u0445 \u0432\u0435\u0449\u0435\u0439", "\u0424\u0438\u0437\u0438\u0447\u0435\u0441\u043a\u0430\u044f \u043a\u0443\u043b\u044c\u0442\u0443\u0440\u0430", "\u041e\u0441\u043d\u043e\u0432\u044b \u043f\u0440\u0438\u0434\u0443\u043c\u0430\u043d\u043d\u043e\u0433\u043e \u043f\u0440\u043e\u0433\u0440\u0430\u043c\u043c\u0438\u0440\u043e\u0432\u0430\u043d\u0438\u044f", "\u0428\u0430\u0445\u043c\u0430\u0442\u044b"),
            "kk": ("\u049a\u0438\u044f\u043b \u0430\u043b\u0433\u0435\u0431\u0440\u0430\u0441\u044b II", "\u041e\u0439\u0434\u0430\u043d \u0448\u044b\u0493\u0430\u0440\u044b\u043b\u0493\u0430\u043d \u0442\u0430\u0440\u0438\u0445", "\u0414\u0435\u043d\u0435 \u0448\u044b\u043d\u044b\u049b\u0442\u044b\u0440\u0443", "\u041e\u0439\u0434\u0430\u043d \u0431\u0430\u0493\u0434\u0430\u0440\u043b\u0430\u043c\u0430\u043b\u0430\u0443 \u043d\u0435\u0433\u0456\u0437\u0434\u0435\u0440\u0456", "\u0428\u0430\u0445\u043c\u0430\u0442")}
TEACHERS, ROOMS = ("Teacher O.", "Example P.", "Sample Q."), ("251", "305", "462a", "160", "Online")
CSS = """*{box-sizing:border-box;margin:0}body{font:12px/1.25 Arial,'DejaVu Sans',sans-serif;background:var(--bg);color:var(--fg)}
.page{padding:12px;background:var(--bg)}.flex{display:flex}.bar{display:flex;justify-content:space-between;padding:8px 0 16px;font-size:14px}
.hours{flex:0 0 56px;text-align:right;padding-right:8px;font-family:monospace;color:var(--mute)}.col{flex:1;min-width:0}
.head{height:48px;text-align:center}.day{position:relative;border-left:1px solid var(--line)}.line{position:absolute;left:0;right:0;border-top:1px solid var(--line)}
.block{position:absolute;left:2px;right:2px;padding:6px 8px;overflow:hidden;border-radius:4px;background:var(--card);border-left:3px solid #6d8df5}
.block *{overflow:hidden;white-space:nowrap;text-overflow:ellipsis}.name{font-weight:600;color:#6d8df5}.mute{color:var(--mute)}"""
THEMES = {"light": "--bg:#fff;--fg:#1c2330;--mute:#7a8496;--line:#d9dee8;--card:#eaf0ff", "dark": "--bg:#12161f;--fg:#e8ecf4;--mute:#8791a5;--line:#2a3140;--card:#1d2740"}


def made_up(rnd: random.Random, lang: str, days: int) -> list[dict]:
    out = []
    for day in range(1, days + 1):
        h = FIRST + rnd.randint(0, 3)
        for _ in range(rnd.randint(2, 4)):
            long = rnd.random() < .4
            ends = h * 60 + (120 if long else 60)
            out.append({"weekday": day, "begins": f"{h:02d}:00", "ends": portal._hhmm(ends), "subject": rnd.choice(SUBJECTS[lang]),
                        "room": rnd.choice(ROOMS), "teacher": rnd.choice(TEACHERS), "long": long})
            h = ends // 60 + rnd.randint(0, 1)
    return out


def page(week: list[dict], lang: str, theme: str, phone: bool) -> str:
    hours = "".join(f'<div style="height:{HOUR}px">{h:02d}:00</div>' for h in range(FIRST, FIRST + HOURS))
    cols = []
    for day in ([week[0]["weekday"]] if phone else range(1, 7)):
        blocks = "".join(f'<div class="line" style="top:{i * HOUR}px"></div>' for i in range(1, HOURS))
        for c in (c for c in week if c["weekday"] == day):
            begins, ends = tt._minutes(c["begins"]), tt._minutes(c["ends"])
            blocks += (f'<div class="block" style="top:{(begins - FIRST * 60) / 60 * HOUR}px;height:{(ends - begins) / 60 * HOUR - 2}px">'
                       f'<div class="name">{html.escape(c["subject"])}</div><div>{c["teacher"]}</div><div>{c["room"]}</div>'
                       + (f'<div class="mute">{c["begins"]}&ndash;{c["ends"]}</div>' if c["long"] else "") + "</div>")
        name = portal.DAY_NAMES[lang][day - 1].title()
        cols.append(f'<div class="col"><div class="head">{name}<div class="mute">{day + 1:02d}/02</div></div><div class="day" style="height:{HOUR * HOURS}px">{blocks}</div></div>')
    bar = "" if phone else '<div class="bar"><span>00X000000</span><span>Testov A.</span></div>'
    return (f'<!doctype html><meta charset="utf-8"><style>:root{{{THEMES[theme]}}}{CSS}</style><div class="page" style="width:{390 if phone else 1280}px">{bar}'
            f'<div class="flex"><div class="hours"><div class="head"></div>{hours}</div>{"".join(cols)}</div></div>')


def shoot(chrome: str, src: Path, out: Path, phone: bool) -> None:
    scale = 2 if phone else 1.5
    subprocess.run([chrome, "--headless", "--no-sandbox", "--hide-scrollbars", f"--force-device-scale-factor={scale}", "--window-size=1280,960",
                    f"--screenshot={out}", src.resolve().as_uri()], check=True, capture_output=True, timeout=60)
    im = Image.open(out).convert("RGB")
    im.crop((0, 0, int((390 if phone else 1280) * scale), im.height)).save(out)


def spoilt(im: Image.Image, how: str) -> Image.Image:
    w, h = im.size
    if how == "tilt":
        return im.rotate(4, Image.Resampling.BICUBIC, expand=True, fillcolor=(90, 80, 70))
    if how == "blur":
        return im.filter(ImageFilter.GaussianBlur(w / 900))
    if how == "moire":
        wave = Image.new("L", (w, h))
        wave.putdata([int(128 + 60 * math.sin(x * 1.9 + y * .07) * math.sin(y * 1.7)) for y in range(h) for x in range(w)])
        return Image.blend(im, Image.merge("RGB", [wave] * 3), .18)
    return im.crop((0, int(h * .35), w, h))  # cut: the day's name and the first hours are out of view


def not_one(rnd: random.Random, i: int) -> Image.Image:
    """A receipt, a list of grades, a chat or a plain colour: nothing with classes at hours."""
    im = Image.new("RGB", (780, 1400), tuple(rnd.randint(150, 255) for _ in range(3)))
    d = ImageDraw.Draw(im)
    for y in range(80, 1300, 90) if i % 4 else ():
        words = (f"Payment {rnd.randint(1, 9)} 000 T", f"Imaginary Algebra   {rnd.randint(50, 100)}", f"{rnd.randint(8, 20)}:{rnd.randint(10, 59)}  see you in 305")[i % 4 - 1]
        d.rounded_rectangle((60, y, 720, y + 66), 14, fill="white")
        d.text((90, y + 18), words, fill="black", font_size=26)
    return im


def draw(out: Path) -> None:
    chrome = os.environ.get("CHROMIUM") or shutil.which("chromium") or shutil.which("google-chrome") or sys.exit("no Chromium: set CHROMIUM")
    out.mkdir(parents=True, exist_ok=True)
    rnd, truth = random.Random(7), {}
    for n in range(60):
        phone, lang, theme = n % 4 != 3, tt.LANGS[n % 3], ("light", "dark")[n // 2 % 2]
        week = made_up(rnd, lang, 6)
        if phone:
            week = [c for c in week if c["weekday"] == n % 6 + 1]
        name = f"{n:02d}-{'phone' if phone else 'computer'}-{lang}-{theme}"
        (src := out / "page.html").write_text(page(week, lang, theme, phone), encoding="utf-8")
        shoot(chrome, src, out / f"{name}.png", phone)
        truth[f"{name}.png"] = week
        for how in ("tilt", "blur", "moire", "cut"):
            spoilt(Image.open(out / f"{name}.png"), how).save(out / f"{name}-{how}.jpg", quality=85)
            truth[f"{name}-{how}.jpg"] = week
    for i in range(20):
        not_one(rnd, i).save(out / f"none-{i:02d}.jpg")
        truth[f"none-{i:02d}.jpg"] = []
    (out / "page.html").unlink()
    (out / "truth.json").write_text(json.dumps(truth, ensure_ascii=False), encoding="utf-8")
    print(f"{len(truth)} pictures in {out}")


def score(want: list[dict], got: list[dict]) -> tuple[int, int]:
    """(classes right in day, time, room and name; classes wrong with no mark on them). A cut name counts while it is marked."""
    left, right, silent = list(want), 0, 0
    for c in got:
        name, room = subjects.fold(c["subject"]), teams.room_key(c["room"] or "")
        hit = next((w for w in left if all(w[k] == c[k] for k in ("weekday", "begins", "ends")) and teams.room_key(w["room"]) == room
                    and (subjects.fold(w["subject"]) == name or "subject" in c["check"] and subjects.fold(w["subject"]).startswith(name))), None)
        if hit:
            left.remove(hit)
            right += 1
        elif not c["check"]:
            silent += 1
    return right, silent


def ask(folder: Path, most: int | None, gap: float) -> None:
    key = os.environ.get("MUNITO_API_KEY") or sys.exit("no MUNITO_API_KEY")
    model = os.environ.get("TIMETABLE_PHOTO_MODEL") or sys.exit("no TIMETABLE_PHOTO_MODEL")
    truth = json.loads((folder / "truth.json").read_text(encoding="utf-8"))
    names = random.Random(1).sample(sorted(truth), min(most or len(truth), len(truth)))
    cfg = Config(bot_token="", token_key=b"", db_path="", web_dist="")  # no catalogue and no free rooms: the model's own marks and the map's
    sums, secs, tokens, failed = defaultdict(lambda: [0, 0, 0, 0]), [], [], 0
    with httpx.Client(timeout=tt.WAIT, headers={"Authorization": f"Bearer {key}"}) as http:
        for i, name in enumerate(names):
            time.sleep(gap if i else 0)
            t, status, got = time.monotonic(), "", None
            try:
                r = http.post(HOST, json={"model": model, "max_tokens": tt.TOKENS, "temperature": 0, "reasoning_effort": "none",
                                          "messages": tt.messages(tt._picture((folder / name).read_bytes()))})
                status = r.status_code
                if not i:
                    print({k: v for k, v in r.headers.items() if k.startswith("x-ratelimit-limit")})
                got = tt.parse(r.json()["choices"][0]["message"]["content"] or "") if status == 200 else None
            except httpx.HTTPError as exc:
                status = type(exc).__name__
            if got is None:
                failed += 1
                print(name, "no answer:", status)
                continue
            secs.append(time.monotonic() - t)
            tokens.append((r.json()["usage"]["prompt_tokens"], r.json()["usage"]["completion_tokens"]))
            classes = tt._checked(cfg, got["classes"]) if got["timetable"] else []
            right, silent = score(truth[name], classes)
            how = "none" if name.startswith("none") else name.rsplit("-", 1)[1][:-4] if name.endswith(".jpg") else "screenshot"
            for row in (how, "all photos") if how in ("tilt", "blur", "moire") else (how,):
                sums[row] = [a + b for a, b in zip(sums[row], (len(truth[name]), right, silent, len(classes)))]
    print("| pictures | classes | right | wrong and unmarked | read |\n|---|---|---|---|---|")
    for row, (n, right, silent, read) in sorted(sums.items()):
        print(f"| {row} | {n} | {right / n:.1%} | {silent / n:.1%} | {read} |" if n else f"| {row} | 0 | | | {read} |")
    if secs:
        secs.sort()
        print(f"{len(secs)} answered, {failed} failed; seconds: median {secs[len(secs) // 2]:.1f}, worst {secs[-1]:.1f}; "
              f"tokens a picture: {sum(a for a, _ in tokens) / len(tokens):.0f} in, {sum(b for _, b in tokens) / len(tokens):.0f} out")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("do", choices=("draw", "ask"))
    ap.add_argument("folder", type=Path)
    ap.add_argument("--most", type=int)
    ap.add_argument("--gap", type=float, default=13, help="seconds between requests (the lowest paid tier takes 5 a minute)")
    a = ap.parse_args()
    draw(a.folder) if a.do == "draw" else ask(a.folder, a.most, a.gap)
