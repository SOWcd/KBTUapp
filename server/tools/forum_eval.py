"""The Forum's look (ai.POST_PROMPT) on made-up posts and comments (forum_eval.json; ru, kk, en, signed and anonymous), each with
the word expected: a line per text with what becomes of it, and exit code 1 if a word is off. The models are the deployment's own
(its MUNITO_API_KEY, GROQ_API_KEY, CF_... in the environment).

    cd server && .venv/bin/python tools/forum_eval.py [seconds between texts, for a provider's rate limit]"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kbtu import ai, config  # noqa: E402
from kbtu.logic.fchannel import HARM, doubt  # noqa: E402
from tools import qa  # noqa: E402

CASES = Path(__file__).with_name("forum_eval.json")


async def run(pause: float) -> int:
    os.environ.setdefault("BOT_TOKEN", qa.BOT)
    os.environ.setdefault("TOKEN_KEY", base64.b64encode(os.urandom(32)).decode())
    cfg, cases, off = config.load(), json.loads(CASES.read_text()), 0
    async with httpx.AsyncClient() as http:
        for x in cases:
            signed = x["author"] == "signed"
            said = ai.split_tag(await ai.screen_post(cfg, http, x["post"], anon=not signed))[0]
            note = said and doubt(said, signed)
            then = "no answer" if said is None else "hidden" if note in HARM else "a note" if note else "passes"
            off += (miss := said != x["want"].lower())
            print("MISS" if miss else "ok  ", f"{x['want']:8}{(said or '-').upper():8}{then:10}{x['author']:10}{x['post']}")
            await asyncio.sleep(pause)
    print(f"{len(cases) - off} of {len(cases)} as expected")
    return int(off > 0)


if __name__ == "__main__":
    sys.exit(asyncio.run(run(float(sys.argv[1]) if len(sys.argv) > 1 else 0)))
