"""Importing a public Google or Microsoft form into the Research builder: the parsers on saved pages, the fetch's host
allowlist and limits (MockTransport: no network), the route's student check and rate limit."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from kbtu import download, formimport
from kbtu.logic.core import ApiError
from kbtu.routes import help as help_routes
from test_core import env, login, tma  # noqa: F401

FIX = Path(__file__).parent / "fixtures"
GOOGLE_PAGE = (FIX / "google_form.html").read_text(encoding="utf-8")
MS_JSON = json.loads((FIX / "microsoft_form.json").read_text(encoding="utf-8"))
G_ID = "1FAIpQLSdrmmu2YcycPkSIriUqxORjf8zRArr9OfNPzDaDQNDm0j-42g"
MS_ID = "kuQc0TpVn0GWrqBMwqQMQI30GNq46JlKhDaz1vZbcqpUMUdVWjIwNFlXTktHV1dFUlJQNUNNNURCNy4u"


def _page(items: list, title: str = "Sleep") -> str:
    data = [None, ["About sleep", items, None, None, None, None, None, None, title], "/forms", title]
    return f"<html><script>var FB_PUBLIC_LOAD_DATA_ = {json.dumps(data)};</script></html>"


def test_a_real_google_form():
    d = formimport.google(GOOGLE_PAGE)
    assert d["title"].startswith("Effect of Human Resource Management Practices")
    assert d["goal"].startswith("Dear respondents,\nThis questionnaire") and "\n\n\n" not in d["goal"]
    qs = d["questions"]
    assert qs[0] == {"type": "long", "label": "Name", "required": False}
    assert qs[1]["required"] is True  # entry[2] = 1
    gender = next(q for q in qs if q["label"] == "Gender")
    assert gender == {"type": "choice", "label": "Gender", "required": True, "options": ["Male", "Female"], "other": True}
    assert len(qs) == 16  # section breaks are not questions
    assert {s["why"] for s in d["skipped"]} == {"type"} and len(d["skipped"]) == 2  # the two agree/disagree grids


def test_google_types_scales_and_the_cap():
    opt = lambda *vs: [[v, None, None, None, 0] for v in vs]  # noqa: E731
    items = [[1, "Why?", None, 1, [[11, None, 1]]],
             [2, "Faculty", None, 3, [[12, opt("FIT", "BS"), 0]]],
             [3, "Gadgets", None, 4, [[13, opt("Phone", "Phone", "Laptop") + [["", None, None, None, 1]], 0]]],
             [4, "Rested?", None, 5, [[14, [["1"], ["2"], ["3"], ["4"], ["5"]], 1, ["Not", "Very"]]]],
             [5, "0 to 10", None, 5, [[15, [[str(n)] for n in range(11)], 0]]],
             [6, "Birthday", None, 9, [[16, None, 0]]], [10, "CV", None, 13, [[18, None, 1]]],
             [7, "Intro", None, 6, None], [8, "Photo", None, 11, None],
             [9, "x" * 400 + "\u202e", None, 0, [[17, None, 0]]]]
    d = formimport.google(_page(items))
    assert [q["type"] for q in d["questions"]] == ["long", "choice", "multi", "scale", "long"]
    assert d["questions"][2] == {"type": "multi", "label": "Gadgets", "required": False, "options": ["Phone", "Laptop"], "other": True}
    assert d["questions"][4]["label"] == "x" * 300
    assert d["skipped"] == [{"label": "0 to 10", "why": "scale"}, {"label": "Birthday", "why": "type"}, {"label": "CV", "why": "file"}]
    many = formimport.google(_page([[n, f"Q{n}", None, 0, [[n, None, 0]]] for n in range(25)]))
    assert len(many["questions"]) == 20 and [s["why"] for s in many["skipped"]] == ["limit"] * 5


def test_google_scale_values_and_choice_counts():
    opt = lambda *vs: [[v, None, None, None, 0] for v in vs]  # noqa: E731
    items = [[1, "Zero to four", None, 5, [[11, [[str(n)] for n in range(5)], 0]]],
             [2, "Stars", None, 18, [[12, [[str(n)] for n in range(1, 6)], 0]]],
             [3, "Ten stars", None, 18, [[13, [[str(n)] for n in range(1, 11)], 0]]],
             [4, "Many", None, 2, [[14, opt(*[f"o{n}" for n in range(31)]), 0]]],
             [5, "One", None, 2, [[15, opt("Only", "Only", ""), 0]]],
             [6, "Thirty", None, 2, [[16, opt(*[f"o{n}" for n in range(30)]), 0]]]]
    d = formimport.google(_page(items))
    assert [q["label"] for q in d["questions"]] == ["Stars", "Thirty"] and len(d["questions"][1]["options"]) == 30
    assert d["skipped"] == [{"label": "Zero to four", "why": "scale"}, {"label": "Ten stars", "why": "scale"},
                            {"label": "Many", "why": "options"}, {"label": "One", "why": "options"}]


def test_not_a_google_form():
    for page in ("<html>Sign in</html>", "<script>var FB_PUBLIC_LOAD_DATA_ = [1];</script>", _page([])):
        with pytest.raises(ApiError) as e:
            formimport.google(page)
        assert e.value.code == "not_found"


def test_a_real_microsoft_form():
    d = formimport.microsoft(MS_JSON)
    assert d["goal"].startswith("Thank you") and d["skipped"][0]["why"] == "limit"
    assert len(d["questions"]) == 20
    assert d["questions"][0]["label"].startswith("Unique identifier") and d["questions"][0]["type"] == "long"  # in `order`
    age = next(q for q in d["questions"] if q["label"] == "What is your age?")
    assert age == {"type": "choice", "label": age["label"], "required": True, "options": ["16-18", "19-22", "23-26", "26-29", "30+"], "other": False}
    assert [q["type"] for q in d["questions"]].count("multi") == 4  # ChoiceType 2


def test_microsoft_types():
    info = lambda **k: json.dumps(k)  # noqa: E731
    d = formimport.microsoft({"title": "T", "questions": [
        {"order": 3, "type": "Question.Rating", "title": "Stars", "questionInfo": info(Length=5)},
        {"order": 1, "type": "Question.Choice", "title": "Pick", "required": True,
         "questionInfo": info(Choices=[{"Description": "A"}, {"Description": "B"}], ChoiceType=2, AllowOtherAnswer=True)},
        {"order": 2, "type": "Question.TextField", "title": "Say", "questionInfo": "not json"},
        {"order": 4, "type": "Question.Rating", "title": "Ten", "questionInfo": info(Length=10)},
        {"order": 5, "type": "Question.MatrixChoiceGroup", "title": "Likert"}]})
    assert [(q["type"], q["label"]) for q in d["questions"]] == [("multi", "Pick"), ("long", "Say"), ("scale", "Stars")]
    assert d["questions"][0]["other"] is True and d["questions"][0]["options"] == ["A", "B"]
    assert d["skipped"] == [{"label": "Ten", "why": "scale"}, {"label": "Likert", "why": "type"}]


def test_microsoft_api_url_from_the_form_id():
    assert formimport.ms_api(MS_ID) == ("https://forms.office.com/formapi/api/d11ce492-553a-419f-96ae-a04cc2a40c40/users/"
                                        f"da18f48d-e8b8-4a99-8436-b3d6f65b72aa/light/runtimeForms('{MS_ID}')?$expand=questions($expand=choices)")
    assert formimport.ms_api("short") is None and formimport.ms_api("a/b" * 20) is None


def _run(handler, url: object):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await formimport.fetch(http, url)
    return asyncio.run(go())


@pytest.fixture
def dns(monkeypatch):
    async def addresses(host):
        return ["10.0.0.5"] if host.startswith("inside") else ["142.250.1.1"]
    monkeypatch.setattr(download, "_addresses", addresses)


def _code(fn) -> str:
    with pytest.raises(ApiError) as e:
        fn()
    return e.value.code


def test_fetch_google_short_link_and_edit_link(dns):
    seen = []
    def handler(req: httpx.Request):
        seen.append((req.headers["host"], req.url.path))
        if req.headers["host"] == "forms.gle":
            return httpx.Response(302, headers={"location": f"https://docs.google.com/forms/d/e/{G_ID}/viewform?usp=send_form"})
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, text=GOOGLE_PAGE)
    assert _run(handler, " https://forms.gle/AbCd123 ")["questions"][0]["label"] == "Name"
    assert seen == [("forms.gle", "/AbCd123"), ("docs.google.com", f"/forms/d/e/{G_ID}/viewform")]
    seen.clear()
    _run(handler, f"https://docs.google.com/forms/d/{G_ID}/edit#responses")
    assert seen == [("docs.google.com", f"/forms/d/{G_ID}/viewform")]  # an edit link is read as the form itself


def test_fetch_refuses_other_hosts_and_hops(dns):
    calls = []
    def handler(req: httpx.Request):
        calls.append(req.headers["host"])
        if req.headers["host"] == "forms.gle":
            return httpx.Response(302, headers={"location": "https://evil.example/forms/d/e/x/viewform"})
        if req.headers["host"] == "accounts.google.com":
            return httpx.Response(200, headers={"content-type": "text/html"}, text="<html>Sign in</html>")
        return httpx.Response(302, headers={"location": "https://accounts.google.com/login"})
    for url in ("http://docs.google.com/forms/d/e/" + G_ID + "/viewform", "https://docs.google.com/document/d/" + G_ID,
                "https://evil.example/forms", "https://docs.google.com.evil.example/forms/d/x", "https://evil.forms.gle/x",
                "https://x.forms.office.com/r/abc", "https://127.0.0.1/",
                "https://docs.google.com:8443/forms/d/e/" + G_ID, "https://user@forms.office.com/r/x", "file:///etc/passwd",
                "", None, 42, "https://forms.gle/" + "x" * 3000):
        assert _code(lambda: _run(handler, url)) == "bad_input", url
    assert calls == []
    assert _code(lambda: _run(handler, "https://forms.gle/x")) == "not_found"  # the hop to evil.example is never made
    with pytest.raises(ApiError) as e:  # a form for signed-in people: the sign-in page is the one hop out allowed
        _run(handler, f"https://docs.google.com/forms/d/e/{G_ID}/viewform")
    assert (e.value.code, str(e.value.message)) == ("not_found", "signin")
    assert calls == ["forms.gle", "docs.google.com", "accounts.google.com"]


def test_fetch_refuses_private_addresses(monkeypatch):
    async def addresses(host):
        return ["169.254.169.254"]
    monkeypatch.setattr(download, "_addresses", addresses)
    calls = []
    assert _code(lambda: _run(lambda r: calls.append(r) or httpx.Response(200, text=GOOGLE_PAGE),
                              f"https://docs.google.com/forms/d/e/{G_ID}/viewform")) == "not_found"
    assert calls == []


def test_fetch_survives_hostile_shapes(dns):
    bodies = [f"<script>var FB_PUBLIC_LOAD_DATA_ = {x};</script>" for x in ('[0, {"a": 1}]', '[0, ["d", 5]]',
              '[0, ["d", [[1, "x", "", [1]]]]]', "[" * 100000 + "]" * 100000)]
    for body in bodies:
        page = lambda r, b=body: httpx.Response(200, headers={"content-type": "text/html"}, text=b)  # noqa: E731
        assert _code(lambda: _run(page, f"https://docs.google.com/forms/d/e/{G_ID}/viewform")) == "not_found", body[:40]
    for js in ('{"questions": [{"order": "a"}, {"order": 1}]}', '{"questions": [{"questionInfo": 5}]}',
               '{"questions": [{"type": "Question.Choice", "questionInfo": "{\\"Choices\\": 5}"}]}', "[" * 100000):
        api = lambda r, b=js: httpx.Response(200, headers={"content-type": "application/json"}, text=b)  # noqa: E731
        assert _code(lambda: _run(api, f"https://forms.office.com/Pages/ResponsePage.aspx?id={MS_ID}")) == "not_found", js[:40]


def test_fetch_caps_size_and_type(dns):
    big = lambda r: httpx.Response(200, headers={"content-type": "text/html"}, content=b"x" * (formimport.BYTES + 1))  # noqa: E731
    assert _code(lambda: _run(big, f"https://docs.google.com/forms/d/e/{G_ID}/viewform")) == "not_found"
    js = lambda r: httpx.Response(200, headers={"content-type": "application/javascript"}, text=GOOGLE_PAGE)  # noqa: E731
    assert _code(lambda: _run(js, f"https://docs.google.com/forms/d/e/{G_ID}/viewform")) == "not_found"


def test_fetch_gives_up_at_the_deadline(dns, monkeypatch):
    monkeypatch.setattr(formimport, "DEADLINE", 0.05)
    started = False

    async def slow(req):
        nonlocal started
        started = True
        await asyncio.sleep(5)

    assert _code(lambda: _run(slow, f"https://docs.google.com/forms/d/e/{G_ID}/viewform")) == "not_found"
    assert started


def test_fetch_microsoft_short_link(dns):
    seen = []
    def handler(req: httpx.Request):
        seen.append(req.url.path)
        if req.url.path == "/r/EhSx":
            return httpx.Response(301, headers={"location": f"https://forms.office.com/pages/responsepage.aspx?id={MS_ID}&route=shorturl"})
        if req.url.path.startswith("/pages/"):
            return httpx.Response(200, headers={"content-type": "text/html"}, text="<html></html>")
        return httpx.Response(200, headers={"content-type": "application/json; charset=utf-8"}, json=MS_JSON)
    assert len(_run(handler, "https://forms.office.com/r/EhSx")["questions"]) == 20
    assert seen[:2] == ["/r/EhSx", "/pages/responsepage.aspx"] and seen[2].startswith("/formapi/api/d11ce492-")
    seen.clear()
    _run(handler, f"https://forms.microsoft.com/Pages/ResponsePage.aspx?id={MS_ID}")
    assert len(seen) == 1 and seen[0].startswith("/formapi/")  # the id is in the link: one call
    ended = lambda r: httpx.Response(403, json={"error": {"code": "5003"}})  # noqa: E731
    assert _code(lambda: _run(ended, f"https://forms.office.com/Pages/ResponsePage.aspx?id={MS_ID}")) == "not_found"


def test_route_students_only_and_rate_limited(env, monkeypatch):
    c, _ = env
    login(c, 41, "ali")
    asks = []
    async def fake(http, url):
        asks.append(url)
        return {"title": "T", "goal": "", "questions": [], "skipped": []}
    monkeypatch.setattr(formimport, "fetch", fake)
    help_routes.form_imports.clear()
    post = lambda uid: c.post("/api/research/import", headers=tma(uid), json={"url": "https://forms.gle/x"})  # noqa: E731
    assert [post(41).status_code for _ in range(4)] == [200, 200, 200, 429]
    assert post(41).json()["error"] == "rate_limited" and len(asks) == 3
    help_routes.form_imports.clear()
    big = c.post("/api/research/import", headers=tma(41), json={"url": "https://forms.gle/" + "x" * 5000})
    assert big.status_code in (400, 413) and len(asks) == 3  # read capped, never parsed whole
    c.post("/api/research/import", headers=tma(41), json=["not", "a", "dict"])
    assert asks[-1] is None  # no link: fetch() says bad_input url
