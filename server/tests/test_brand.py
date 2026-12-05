"""The deploy's brand (BRAND_NAME, BRAND_SHORT): KBTU's deploy writes every byte as before, another's its own name."""
from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

from kbtu import config, texts
from kbtu.logic import certs, evcal
from kbtu.routes import pages

MODULES = ("bot", "bot_ru", "bot_kk", "bot_en", "channels", "exports", "pages", "share")


def _tables():
    for n in MODULES:
        m = sys.modules[f"kbtu.texts.{n}"]
        yield from ((f"{n}.{k}", v) for k, v in vars(m).items() if not k.startswith("__") and isinstance(v, (str, tuple, dict, list)))


def test_default_brand_changes_nothing():
    """KBTU's deploy: the swap, were it to run, gives back every table as written; the other places say KBTU App."""
    assert (config.BRAND_NAME, config.BRAND_SHORT) == ("KBTU App", "KBTU")
    for name, v in _tables():
        assert texts.rebrand(copy.deepcopy(v), "KBTU App", "KBTU") == v, name
    assert texts.BOT["en"]["welcome"][1] == "🚀 Open KBTU App" and texts.CHANNEL_BUTTON == "📝 KBTU App"
    assert '<p class="foot">__TITLE__ · KBTU App</p>' in certs._HTML
    assert evcal._calendar([], "X-WR-CALNAME:KBTU App").startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//KBTU App//EN\r\n")
    assert pages.BRAND_HTML == "KBTU App" and "<title>__BRAND__</title>" in pages.MS_HTML


def test_other_brand():
    """Another deploy: its name in every bot text and share card, the bare word where the place is named; handles
    (@KBTUappBot), kbtu.kz logins and the university's own letters (memo.py) untouched."""
    code = (f"import json, sys; from kbtu import texts, config; ms = {MODULES!r}; "
            "print(json.dumps([config.BRAND_NAME, texts.BOT['en']['welcome'], texts.SHARE_POST['en'], texts.CHANNEL_LINK, "
            "texts.MS_PAGE['en']['notKbtu'], texts.MEMO2_DORM, texts.COMMANDS['all_private_chats']['kk'], "
            "[k for n in ms for k, v in vars(sys.modules['kbtu.texts.' + n]).items() if 'KBTU' in repr(v) and not k.startswith('__')]]))")
    out = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True,
                         env={"PATH": "/usr/bin:/bin", "BRAND_NAME": "Unorta", "BRAND_SHORT": "Uni"}, check=True).stdout
    name, welcome, post, link, ms, dorm, cmds, left = json.loads(out)
    assert name == "Unorta" and welcome == ["👋 This is <b>Unorta</b>: events and clubs, your class schedule and the campus map.\n"
                                            "It's all inside the app — open it 👇", "🚀 Open Unorta"]
    assert post[0] == "Post on the Uni forum" and link == "Unorta →" and cmds == [["start", texts.COMMANDS["all_private_chats"]["kk"][0][1].replace("KBTU App", "Unorta")]]
    assert "s_lastname@kbtu.kz" in ms[1] and "KBTU Jastar City" in dorm
    assert left == []  # no table keeps the old brand
