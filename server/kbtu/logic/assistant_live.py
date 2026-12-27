"""KRI's answer while it is written (POST /api/assistant/stream): the events the app gets, and what of a half-written
model answer may be shown. The words go out only once the model has said "not care, not support, not psychologist"
(those answers are the app's own fixed texts, never the model's words), a whole word at a time, through the same contact
filter as the finished answer. `done` carries the finished answer, the one that counts."""
from __future__ import annotations

import json
import re
import time
from collections.abc import Callable

from .assistant import _answer_text  # facts: their text, or its contacts() worked out once

_TEXT = re.compile(r'"text"\s*:\s*"((?:[^"\\]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*)("?)')
_NUMBER = re.compile(r"[+\uff0b(\d][\d\s().+-]*$")  # a phone still being written: judged when whole
FIXED = ("care", "support", "psychologist")


def begun(raw: str, facts: str | set[str]) -> str:
    """The part of a half-written JSON answer a student may read now; "" while it can't be told."""
    start = raw.find("{")
    m = _TEXT.search(raw, start) if start >= 0 else None
    if not m:
        return ""
    try:
        head = json.loads(raw[start:m.start()].rstrip().removesuffix(",") + "}")
        text = json.loads(f'"{m[1]}"')
    except (ValueError, RecursionError):
        return ""
    if any(head.get(k) is not False for k in FIXED):
        return ""
    if not m[2]:  # the last word may be half a word, half a link or half an emoji
        text = _NUMBER.sub("", text[:max(text.rfind(" "), text.rfind("\n")) + 1])
    return _answer_text(text, facts)


class Live:
    """One question's events, in order: step*, then thought, delta*, done. A model that fails midway: reset, and again."""

    def __init__(self, send: Callable[[dict], None], allowed: Callable[[], None]) -> None:
        self.send, self.allowed = send, allowed  # allowed: raises when the answer may no longer go to this request
        self.at, self.facts, self.shown, self.thought = time.monotonic(), "", "", False
        self.own: Callable[[str], str] = lambda text: text  # the student's own facts put in (assistant_quick.filler)

    def step(self, name: str, about: str = "") -> None:
        """What is read right now, and what of it (a room, a document) when there is one."""
        self.send({"type": "step", "step": name} | ({"about": about} if about else {}))

    def _thought(self) -> None:
        if not self.thought:
            self.thought = True
            self.send({"type": "thought", "ms": round((time.monotonic() - self.at) * 1000)})

    def hear(self, raw: str | None) -> bool:
        """llm.chat's live=: the model's text so far (None: it failed); is any of it on the screen?"""
        if raw is None:
            self.shown, self.thought = "", False
            self.send({"type": "reset"})
            self.step("thinking")
            return False
        text = self.own(begun(raw, self.facts))
        # a line that turned out to hold an unknown contact leaves the text: nothing more goes out, `done` puts it right
        if len(text) > len(self.shown) and text.startswith(self.shown):
            self.allowed()
            self._thought()
            self.send({"type": "delta", "text": text[len(self.shown):]})
            self.shown = text
        return bool(self.shown)

    def done(self, answer: dict) -> None:
        self.allowed()
        if not answer.get("quick"):  # nothing was thought about
            self._thought()
        self.send({"type": "done", "answer": answer})
