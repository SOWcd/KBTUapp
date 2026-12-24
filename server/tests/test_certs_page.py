"""A certificate's public page (logic/certs_page.py): valid with whose, revoked with status only, or none; its codes, old
and new, and the limit on lookups."""
from __future__ import annotations

import re

import pytest

from kbtu import texts
from kbtu.logic import certs
from test_ako import _setup
from test_certs import ALIYA, _csv, _edit, _fresh_throttle, _run, _template  # noqa: F401  (_fresh_throttle is a fixture)
from test_core import env, set_clock  # noqa: F401  (env is a fixture)


def test_the_public_page(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    tid = _template(c, oid)
    assert _run(c, oid, tid, _csv(f"{ALIYA},Mini MBA <b>,28.11.2026,AKO-7", "<script>x</script>,P,D,AKO-8")).status_code == 200
    (cid, code), (cid2, code2) = con.execute("SELECT id, code FROM certs ORDER BY id").fetchall()
    r = c.get(f"/c/{code.lower()}", headers={"Accept-Language": "kk-KZ,ru;q=0.8"})
    assert r.status_code == 200 and ALIYA in r.text and "Mini MBA &lt;b&gt;" in r.text and "AKO-7" in r.text and 'lang="kk"' in r.text
    assert r.headers["x-robots-tag"] == "noindex" and r.headers["cache-control"] == "no-store" and "default-src 'none'" in r.headers["content-security-policy"]
    for lang in ("ru", "kk", "en"):
        valid = c.get(f"/c/{code}", headers={"Accept-Language": lang}).text
        assert all(value in valid for value in (ALIYA, "Mini MBA &lt;b&gt;", "28.11.2026", "AKO-7", "<dd>AKO</dd>", texts.CERT_PAGE[lang]["valid"]))
    assert "<script>x" not in c.get(f"/c/{code2}").text
    assert c.get("/c/ABCDEFGHJK").status_code == 404 and c.get("/c/AKO-7").status_code == 404  # never by its number
    assert _edit(c, oid, cid, code, True).status_code == 204
    gone = c.get(f"/c/{code}", headers={"Accept-Language": "en"})
    assert gone.status_code == 200 and "revoked" in gone.text
    for lang in ("ru", "kk", "en"):
        gone = c.get(f"/c/{code}", headers={"Accept-Language": lang}).text
        assert texts.CERT_PAGE[lang]["revoked"] in gone
        assert all(value not in gone for value in (ALIYA, "Mini MBA", "28.11.2026", "AKO-7", "<dd>AKO</dd>", "<dl>"))
    assert _edit(c, oid, cid, code, False).status_code == 204  # the undo
    assert ALIYA in c.get(f"/c/{code}").text
    assert [a[0] for a in con.execute("SELECT action FROM audit_log WHERE action LIKE 'cert_re%' ORDER BY id")] == ["cert_revoke", "cert_restore"]


def test_codes_use_128_bits_and_legacy_printed_links_still_work(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    tid = _template(c, oid)
    _run(c, oid, tid, _csv('Example A,Mini MBA,28.11.2026,TEST-1', 'Example B,Mini MBA,28.11.2026,TEST-2'))
    codes = [r[0] for r in con.execute('SELECT code FROM certs')]
    assert len(set(codes)) == 2 and all(re.fullmatch('[0-9A-F]{32}', code) for code in codes)
    con.execute('UPDATE certs SET code = ? WHERE code = ?', ('ABCDEFGHJK', codes[0]))
    assert c.get('/c/abcdefghjk').status_code == 200
    assert c.get('/c/' + codes[1].lower()).status_code == 200


def test_verification_throttles_all_guesses_before_database_lookup(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    monkeypatch.setattr(certs, 'VERIFY_PER_MINUTE', 2)
    monkeypatch.setattr(certs, 'VERIFY_TOTAL_PER_MINUTE', 3)
    tid = _template(c, oid)
    _run(c, oid, tid, _csv('Example,Mini MBA,28.11.2026,TEST-1'))
    code = con.execute('SELECT code FROM certs').fetchone()[0]
    a, b = {'CF-Connecting-IP': '203.0.113.1'}, {'CF-Connecting-IP': '203.0.113.2'}
    assert c.get('/c/invalid', headers=a).status_code == 404
    assert c.get('/c/' + '0' * 32, headers=a).status_code == 404
    with monkeypatch.context() as m:
        m.setattr(certs, 'page', lambda *args: pytest.fail('a throttled lookup reached the database'))
        limited = c.get(f'/c/{code}', headers=a)
        assert limited.status_code == 429 and 'Example' not in limited.text
    assert c.get(f'/c/{code}', headers=b).status_code == 200
    assert c.get(f'/c/{code}', headers={'CF-Connecting-IP': '203.0.113.3'}).status_code == 429
    assert '203.0.113.1' not in certs._verify_ips and len(certs._verify_ips) == 2
    set_clock(monkeypatch, lambda: t0 + 60)
    assert c.get(f'/c/{code}', headers=a).status_code == 200 and len(certs._verify_ips) == 1
