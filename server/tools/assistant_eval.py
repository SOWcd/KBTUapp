"""The assistant's answers to real-sounding questions (assistant_eval.json, made up; ru, kk, en and slang), with the time each
took: the real route on qa.py's seeded server, so a person reads them before a release. Questions with one "in" are one
conversation. The models are the deployment's own (its MUNITO_API_KEY, GROQ_API_KEY, CF_... in the environment); with
none, what needs a model says "unavailable" and what doesn't is still real.

    cd server && .venv/bin/python tools/assistant_eval.py out.json [--db /tmp/eval.db]

EVAL_AI_URL and EVAL_AI_MODEL: another OpenAI-shaped address and its model in place of Munito's EU host (a stand-in)."""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import qa  # noqa: E402

QUESTIONS = Path(__file__).with_name("assistant_eval.json")


def run(db_path: str, pause: float = 0) -> list[dict]:
    from fastapi.testclient import TestClient

    from kbtu import ai, app, auth, db, docs, llm
    from kbtu.logic import assistant_quota
    if url := os.environ.get("EVAL_AI_URL"):
        # the only address asked: the stand-in's key goes to no other provider
        llm.URLS = dict.fromkeys(llm.URLS, url)
        llm.EFFORT_OK, ai.EU_CHAIN = (), f"munitoeu:{os.environ['EVAL_AI_MODEL']}"
        llm.CHAIN = os.environ["AI_CHAIN"] = ai.EU_CHAIN
    qa.seed(db_path)
    qa.clubs(db_path)
    with tempfile.TemporaryDirectory() as empty:  # the students' Q&A alone: the other documents aren't in the repo
        docs.build(Path(empty), Path(db_path).with_name("docs.db"))
    con = db.connect(db_path)
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, 2, 'member', 0)")  # Ali, who asks
    con.executemany("UPDATE orgs SET description = ? WHERE slug = ?", (  # three write about themselves, the rest nothing: both answers show
        ("Teams in CS2 and Dota 2: weekly practice, inter-university cups, newcomers welcome.", "cybersportkbtu"),
        ("We solve business cases in teams and defend our answers before a jury.", "caseclubkbtu"),
        ("A student orchestra of Kazakh folk instruments: rehearsals twice a week, concerts at the university.", "tumarorchestrakbtu")))
    os.environ.update(DB_PATH=db_path, BOT_TOKEN=qa.BOT, TOKEN_KEY=base64.b64encode(os.urandom(32)).decode(), BACKGROUND="0",
                      BOARD="1", FORUM_CHANNEL="-1001", FORUM_GROUP="-1002", ASK="1", DOCS="1")
    head = {"Authorization": "tma " + auth.sign_init_data({"id": 1002, "first_name": "Ali", "language_code": "ru"}, qa.BOT)}
    out, talks = [], {}
    with TestClient(app.create()) as c:
        for x in json.loads(QUESTIONS.read_text()):
            past = talks.setdefault(x["in"], {"history": [], "said": [], "offered": False})
            con.execute("DELETE FROM assist_uses")
            assistant_quota._HITS.clear()  # one student asking all of them in a minute isn't what this measures
            t0 = time.monotonic()
            r = c.post("/api/assistant/stream", headers=head, json={"q": x["q"], "history": past["history"][-6:],
                                                                    "said": past["said"], "supportOffered": past["offered"]})
            took = round(time.monotonic() - t0, 2)
            events = [json.loads(e[6:]) for e in r.text.split("\n\n") if e.startswith("data: ")] if r.status_code == 200 else []
            a = events[-1].get("answer", events[-1]) if events else r.json()
            said = a.get("text") or a.get("help") or f"({a.get('error')})"
            out.append({**x, "a": said, "actions": a.get("actions"), "quick": bool(a.get("quick")), "s": took,
                        "steps": [e["step"] + (f" {e['about']}" if e.get("about") else "") for e in events if e["type"] == "step"]})
            past["history"] += [{"role": "user", "text": x["q"]}, {"role": "assistant", "text": said}]
            past["offered"] |= bool(a.get("support") or a.get("care"))
            if a.get("quick"):
                past["said"].append(said)
            else:
                time.sleep(pause)
    con.close()
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--db", default=str(Path(tempfile.gettempdir()) / "assistant-eval.db"))
    ap.add_argument("--pause", type=float, default=0, help="seconds between model questions (a provider's rate limit)")
    a = ap.parse_args()
    Path(a.out).write_text(json.dumps(run(a.db, a.pause), ensure_ascii=False, indent=1), encoding="utf-8")
