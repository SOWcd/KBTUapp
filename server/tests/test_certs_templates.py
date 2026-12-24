"""A certificate's templates (logic/certs_templates.py): who may keep them, a PDF's first page, the fields' check."""
from __future__ import annotations

import io

from PIL import Image

from test_ako import HEAD, MEMBER, STRANGER, _jpeg, _pdf, _setup
from test_certs import FIELDS, _template
from test_core import env, tma  # noqa: F401  (env is a fixture)


def test_only_the_head_runs_certificates(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    for who in (MEMBER, STRANGER):  # a reviewer of admissions, a plain member: nothing
        assert c.get(f"/api/orgs/{oid}/certs", headers=tma(who)).status_code == 403
        assert c.post(f"/api/orgs/{oid}/certs/templates", headers=tma(who), content=_jpeg()).status_code == 403
    tid = _template(c, oid)
    response = c.get(f"/api/orgs/{oid}/certs", headers=tma(HEAD))
    assert response.headers["cache-control"] == "private, no-store"
    d = response.json()
    assert [t["id"] for t in d["templates"]] == [tid] and d["templates"][0]["fields"][0]["key"] == "name"
    assert c.get(f"/api/orgs/{oid}/certs/templates/{tid}/preview", headers=tma(MEMBER)).status_code == 403
    p = c.get(f"/api/orgs/{oid}/certs/templates/{tid}/preview", headers=tma(HEAD))
    assert p.status_code == 200 and p.headers["content-type"] == "image/jpeg" and Image.open(io.BytesIO(p.content)).width == 1600


def test_a_pdf_template_keeps_its_first_page(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    r = c.post(f"/api/orgs/{oid}/certs/templates", headers=tma(HEAD), content=_pdf())
    assert r.status_code == 200, r.text
    assert r.json()["h"] > r.json()["w"] and r.json()["name"] == "Certificate"
    assert c.post(f"/api/orgs/{oid}/certs/templates", headers=tma(HEAD), content=b"%PDF-1.4 broken").status_code == 400
    assert c.post(f"/api/orgs/{oid}/certs/templates", headers=tma(HEAD), content=b"<svg/>").status_code == 400


def test_fields_are_checked(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    tid = _template(c, oid)
    for bad in ([{"key": "email", "x": 0.5, "y": 0.5, "size": 0.05}], [{"key": "name", "x": 1.5, "y": 0.5, "size": 0.05}],
                [{"key": "name", "x": 0.5, "y": 0.5, "size": 0.05, "color": "red"}], [{"key": "name", "x": True, "y": 0.5, "size": 0.05}],
                "name", [FIELDS[0]] * 13):
        assert c.patch(f"/api/orgs/{oid}/certs/templates/{tid}", headers=tma(HEAD), json={"fields": bad}).status_code == 400, bad
