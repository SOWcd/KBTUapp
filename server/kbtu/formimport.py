"""A public Google or Microsoft form's questions as a Research builder draft (logic/research.py checks what is sent).
Only the forms hosts are fetched (download.py: HTTPS, each redirect hop rechecked, public addresses pinned), within
DEADLINE and BYTES; what doesn't map onto the builder comes back by label in `skipped`."""
from __future__ import annotations

import asyncio
import base64
import json
import re
import uuid

import httpx

from . import download
from .logic.core import ApiError
from .logic.forms import OTHER

GOOGLE = ("docs.google.com", "forms.gle")  # forms.gle redirects only to docs.google.com: any other hop is refused
SIGN_IN = ("accounts.google.com",)  # a form for signed-in people redirects there: that hop alone is made, to say so
MICROSOFT = ("forms.office.com", "forms.microsoft.com", "forms.cloud.microsoft")
DEADLINE = 8      # seconds for the whole import, redirects included
BYTES = 2 << 20   # a form page or its JSON
QUESTIONS, LABEL, OPTION, OPTIONS, TITLE, GOAL = 20, 300, 120, 30, 120, 1200  # research.QUESTIONS, forms.check_spec caps
_GOOGLE_PATH = re.compile(r"/forms/(?:u/\d+/)?d/(e/)?([\w-]{20,200})(?:/|$)")
_MS_ID = re.compile(r"[\w-]{40,300}")
_BAD = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ud800-\udfff]")  # control, zero-width, bidi
# Google's item type numbers in FB_PUBLIC_LOAD_DATA_; 6 text, 8 section, 11 image, 12 video are not questions
_G_TYPES = {0: "long", 1: "long", 2: "choice", 3: "choice", 4: "multi", 5: "scale", 18: "scale"}
_G_SKIP = {6, 8, 11, 12}
_G_FILE = 13  # a file upload


def _clean(s: object, cap: int) -> str:
    return " ".join(_BAD.sub(" ", s).split())[:cap] if isinstance(s, str) else ""


def _text(s: object, cap: int) -> str:
    """A description: its line breaks kept, the rest of the whitespace folded."""
    lines = [_clean(x, cap) for x in s.replace("\r", "").split("\n")] if isinstance(s, str) else []
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()[:cap]


def _question(kind: str, label: str, required: bool, options: list[str] = (), other: bool = False, points: int = 5) -> dict | str:
    """The builder's question, or why not: 'type' (no builder kind; 'file' for an upload), 'scale' (not 1 to 5), 'options' (not 2 to 30
    different ones: forms.check_spec's rule)."""
    if kind == "scale" and points != 5:
        return "scale"
    q = {"type": kind, "label": label, "required": required}
    if kind in ("choice", "multi"):
        opts = list(dict.fromkeys(o for o in (_clean(o, OPTION) for o in options) if o and o != OTHER))
        if not 2 <= len(opts) <= OPTIONS:
            return "options"
        q |= {"options": opts, "other": other}
    return q


def _draft(title: object, goal: object, found: list[tuple[str, dict | str]]) -> dict:
    questions, skipped = [], []
    for label, q in found:
        if isinstance(q, str) or len(questions) >= QUESTIONS:
            skipped.append({"label": label, "why": q if isinstance(q, str) else "limit"})
        else:
            questions.append(q)
    if not questions and not skipped:
        raise ApiError("not_found", "form")
    return {"title": _clean(title, TITLE), "goal": _text(goal, GOAL), "questions": questions, "skipped": skipped}


def google(page: str) -> dict:
    """FB_PUBLIC_LOAD_DATA_ in a Google form's page: [_, [description, items, ..., title(8)], _, file name]; an item is
    [id, title, help, type, [[entry, options, required, scale ends, ...], ...]], an option [value, ..., is_other(4)]."""
    m = re.search(r"FB_PUBLIC_LOAD_DATA_\s*=\s*(\[.*?\]);\s*</script>", page, re.S)
    try:
        data = json.loads(m.group(1)) if m else None
        info = data[1]
        items = info[1] or []
    except (ValueError, TypeError, IndexError):
        raise ApiError("not_found", "form") from None
    found = []
    for it in items:
        if not isinstance(it, list) or len(it) < 4 or it[3] in _G_SKIP:
            continue
        label = _clean(it[1], LABEL) or "?"
        kind = _G_TYPES.get(it[3])
        entry = it[4][0] if len(it) > 4 and isinstance(it[4], list) and it[4] and isinstance(it[4][0], list) else []
        if not kind or not entry:
            found.append((label, "file" if it[3] == _G_FILE else "type"))
            continue
        opts = [o for o in (entry[1] if len(entry) > 1 and isinstance(entry[1], list) else []) if isinstance(o, list) and o]
        other = any(len(o) > 4 and o[4] for o in opts)
        found.append((label, _question(kind, label, bool(len(entry) > 2 and entry[2]),
                                       [o[0] for o in opts if not (len(o) > 4 and o[4])], other,
                                       points=_g_points(opts) if it[3] in (5, 18) else 0)))
    return _draft((len(info) > 8 and info[8]) or (len(data) > 3 and data[3]), info[0], found)


def _g_points(opts: list) -> int:
    """A Google linear scale's or rating's levels when they are 1 to N (a 0 to 4 scale is not the builder's 1 to 5); else 0."""
    values = [str(o[0]) for o in opts]
    return len(values) if values == [str(n) for n in range(1, len(values) + 1)] else 0


def microsoft(data: object) -> dict:
    """A Microsoft form's runtimeForms JSON: questions in `order`, their details in the questionInfo JSON string."""
    if not isinstance(data, dict) or not isinstance(data.get("questions"), list):
        raise ApiError("not_found", "form")
    found = []
    for q in sorted((q for q in data["questions"] if isinstance(q, dict)), key=lambda q: q.get("order") or 0):
        label = _clean(q.get("title"), LABEL) or "?"
        try:
            info = json.loads(q.get("questionInfo") or "{}")
        except ValueError:
            info = {}
        info = info if isinstance(info, dict) else {}
        kind, required = q.get("type"), q.get("required") is True
        if kind == "Question.TextField":
            found.append((label, _question("long", label, required)))
        elif kind == "Question.Choice":
            opts = [c.get("Description") for c in info.get("Choices") or [] if isinstance(c, dict)]
            found.append((label, _question("multi" if info.get("ChoiceType") == 2 else "choice", label, required, opts,
                                           info.get("AllowOtherAnswer") is True)))
        elif kind == "Question.Rating":
            found.append((label, _question("scale", label, required, points=info.get("Length", 5))))
        else:  # Likert, ranking, date, file upload, Net Promoter
            found.append((label, "type"))
    return _draft(data.get("title"), data.get("description"), found)


def ms_api(form_id: str) -> str | None:
    """The public JSON of a form: its id starts with the tenant's and the owner's GUIDs (.NET byte order)."""
    if not _MS_ID.fullmatch(form_id):
        return None
    try:
        raw = base64.urlsafe_b64decode(form_id + "=" * (-len(form_id) % 4))
    except ValueError:
        return None
    if len(raw) < 32:
        return None
    tenant, owner = uuid.UUID(bytes_le=raw[:16]), uuid.UUID(bytes_le=raw[16:32])
    return f"https://forms.office.com/formapi/api/{tenant}/users/{owner}/light/runtimeForms('{form_id}')?$expand=questions($expand=choices)"


async def fetch(http: httpx.AsyncClient, link: object) -> dict:
    """The draft for a pasted link. bad_input url: not a Google or Microsoft form link; not_found form: unreachable,
    private, closed or not a form; not_found signin: a Google form for signed-in people only."""
    try:
        url = httpx.URL(link.strip()) if isinstance(link, str) and len(link) <= 2000 else None
    except (ValueError, httpx.InvalidURL):
        url = None
    # the pasted host exactly (download.allowed also takes subdomains)
    if url is None or url.host not in GOOGLE + MICROSOFT or not download.allowed(url, GOOGLE + MICROSOFT):
        raise ApiError("bad_input", "url")
    end = asyncio.get_running_loop().time() + DEADLINE
    left = lambda: max(0.1, end - asyncio.get_running_loop().time())  # noqa: E731
    if download.host_allowed(url.host, GOOGLE):
        if download.host_allowed(url.host, ("docs.google.com",)):
            m = _GOOGLE_PATH.match(url.path)
            if not m:
                raise ApiError("bad_input", "url")
            url = httpx.URL(f"https://docs.google.com/forms/d/{m[1] or ''}{m[2]}/viewform")  # an /edit link opens no form
        got = await download.fetch_at(http, str(url), GOOGLE + SIGN_IN, BYTES, types=("text/html",), seconds=left())
        if got is None:
            raise ApiError("not_found", "form")
        if download.host_allowed(httpx.URL(got[1]).host, SIGN_IN):
            raise ApiError("not_found", "signin")
        return _parsed(google, got[0].decode("utf-8", "replace"))
    form_id = url.params.get("id")
    if not form_id:  # a short /r/ or /e/ link: its redirect names the form; the page itself is not read
        try:
            async with asyncio.timeout(left()), download.stream(http, str(url), MICROSOFT) as r:
                form_id = r.request.url.params.get("id") if r is not None and r.status_code == 200 else None
        except (OSError, ValueError, httpx.HTTPError):  # TimeoutError is an OSError
            form_id = None
    api = ms_api(form_id or "")
    raw = api and await download.fetch(http, api, MICROSOFT, BYTES, types=("application/json",), seconds=left())
    if not raw:
        raise ApiError("not_found", "form")
    return _parsed(lambda raw: microsoft(json.loads(raw)), raw)


def _parsed(parse, raw):
    """Any shape the parsers didn't expect (a wrong type, a missing key, nesting past the recursion limit) is no form."""
    try:
        return parse(raw)
    except (ValueError, TypeError, LookupError, RecursionError, AttributeError):
        raise ApiError("not_found", "form") from None
