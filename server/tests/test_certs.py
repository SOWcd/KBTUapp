"""Certificates (logic/certs.py): the org's head and up run them, a list is issued all or none (numbers once per org),
the daily cap and the audit log hold the bulk run, downloads are signed links, and the public page says valid with
whose, revoked with status only, or none."""
from __future__ import annotations

import dataclasses
import io
import json
import os
import re
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from kbtu import app as server, db, texts
from kbtu.logic import account, certs
from test_ako import HEAD, MEMBER, STRANGER, _jpeg, _pdf, _setup
from test_core import env, set_clock, tma  # noqa: F401  (env is a fixture)

FIELDS = [{"key": "name", "x": 0.5, "y": 0.45, "size": 0.06, "bold": True, "width": 0.8},
          {"key": "program", "x": 0.5, "y": 0.58, "size": 0.035},
          {"key": "date", "x": 0.1, "y": 0.9, "size": 0.025, "align": "left"},
          {"key": "number", "x": 0.9, "y": 0.9, "size": 0.025, "align": "right", "color": "#333333"},
          {"key": "qr", "x": 0.9, "y": 0.75, "size": 0.15, "align": "right"}]
# Russian and Kazakh written as \u escapes (the hook keeps Cyrillic out of tests)
RU_HEAD = "\u0424\u0418\u041e;\u041f\u0440\u043e\u0433\u0440\u0430\u043c\u043c\u0430;\u0414\u0430\u0442\u0430;\u041d\u043e\u043c\u0435\u0440"
ALIYA = "\u04d8\u043b\u0438\u044f \u049a\u0430\u0441\u044b\u043c\u043e\u0432\u0430"  # Kazakh letters: UTF-8 only
ALIA = "\u0410\u043b\u0438\u044f \u041a\u0430\u0441\u044b\u043c\u043e\u0432\u0430"  # Russian: fits cp1251


def _template(c, oid, fields=FIELDS) -> int:
    r = c.post(f"/api/orgs/{oid}/certs/templates?name=Mini%20MBA", headers=tma(HEAD), content=_jpeg(1600, 1131))
    assert r.status_code == 200, r.text
    tid = r.json()["id"]
    assert c.patch(f"/api/orgs/{oid}/certs/templates/{tid}", headers=tma(HEAD), json={"fields": fields}).status_code == 200
    return tid


def _run(c, oid, tid, body: bytes, dry=False, consent=certs.CONSENT):
    params = {"template": tid, "dry": int(dry)}
    if consent is not None:
        params["consent"] = consent
    return c.post(f"/api/orgs/{oid}/certs/runs", params=params, headers=tma(HEAD), content=body)


@pytest.fixture(autouse=True)
def _fresh_throttle(monkeypatch):
    monkeypatch.setattr(certs, "_verify_minute", -1)


def _csv(*rows: str) -> bytes:
    return "\n".join(rows).encode()


def _edit(c, oid, cid, code, revoked):
    return c.patch(f"/api/orgs/{oid}/certs/{cid}", headers=tma(HEAD), json={"code": code, "revoked": revoked})


def _drop(c, oid, cid, code):
    return c.delete(f"/api/orgs/{oid}/certs/{cid}", headers=tma(HEAD), params={"code": code})


def _pdf_link(c, oid, cid, code, who=HEAD):
    return c.get(f"/api/orgs/{oid}/certs/{cid}/link", headers=tma(who), params={"code": code})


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


def test_a_list_is_issued_all_or_none(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    tid = _template(c, oid)
    # Excel from a Russian Windows: cp1251, semicolons, the header in Russian, columns in its own order
    body = (RU_HEAD + "\n" + f"{ALIA};Mini MBA;28.11.2026;AKO-1\n\n" + "Erlan S;Executive MBA;28.11.2026;AKO-2\n").encode("cp1251")
    dry = _run(c, oid, tid, body, dry=True)
    assert dry.status_code == 200, dry.text
    assert dry.headers["cache-control"] == "private, no-store"
    assert [(r["row"], r["name"], r["number"]) for r in dry.json()["rows"]] == [(2, ALIA, "AKO-1"), (4, "Erlan S", "AKO-2")]
    assert dry.json()["errors"] == [] and con.execute("SELECT COUNT(*) FROM certs").fetchone()[0] == 0
    r = _run(c, oid, tid, body)
    assert r.status_code == 200 and r.json()["count"] == 2, r.text
    log = con.execute("SELECT data FROM audit_log WHERE action = 'cert_run'").fetchone()
    assert json.loads(log[0]) == {"run": r.json()["run"], "template": tid, "count": 2, "consent": certs.CONSENT}
    # again: both numbers are issued, a third row is fine, and nothing of it is issued
    again = _run(c, oid, tid, _csv("Dana K,Mini MBA,1.12.2026,AKO-3", "Erlan S,Executive MBA,28.11.2026,AKO-2"))
    assert again.status_code == 400 and again.json()["errors"] == [{"row": 2, "field": "number", "why": "issued"}]
    assert con.execute("SELECT COUNT(*) FROM certs").fetchone()[0] == 2


def test_a_lists_mistakes_come_back_by_row(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    tid = _template(c, oid)
    r = _run(c, oid, tid, _csv("A,P,D,N1", "B,,D,N2", "C,P,D,N1", "x" * 121 + ",P,D,N3"), dry=True)  # no header: name, program, date, number
    assert r.json()["errors"] == [{"row": 2, "field": "program", "why": "empty"}, {"row": 3, "field": "number", "why": "repeated", "first": 1},
                                  {"row": 4, "field": "name", "why": "long"}]
    assert _run(c, oid, tid, _csv("A,P,D,N1", "B,,D,N2")).status_code == 400
    assert _run(c, oid, tid, b"\n\n").json()["message"] == "cert_empty"
    # a header naming only some columns is refused, never issued as a certificate
    part = _run(c, oid, tid, _csv("", "Name,Program,Date", "A,P,D"), dry=True)
    assert part.status_code == 400 and part.json()["message"] == "cert_columns", part.text
    # one known word is enough: an export's own header is never issued as a certificate
    other = _run(c, oid, tid, _csv("Student,Course,Completion Date,Certificate ID", "A,P,D,N1"), dry=True)
    assert other.status_code == 400 and other.json()["message"] == "cert_columns", other.text
    # no header and a fifth column (an index first): every field would shift, so the row is refused (Excel's blank
    # ";;;" line above is skipped)
    shifted = _run(c, oid, tid, _csv(";;;", "1;A;P;D;N1"), dry=True)
    assert shifted.json()["errors"] == [{"row": 2, "field": "columns", "why": "extra"}], shifted.text
    assert _run(c, oid, tid, b'A,"P,D,N1\n' + b"x" * 200_000).json()["message"] == "bad_file"  # an unclosed quote
    # Excel's "Unicode text": UTF-16 with tabs, a header after a blank line
    u16 = _run(c, oid, tid, ("\n" + RU_HEAD.replace(";", "\t") + f"\n{ALIYA}\tMini MBA\t28.11.2026\tAKO-9\n").encode("utf-16"), dry=True)
    assert [(r["row"], r["name"]) for r in u16.json()["rows"]] == [(3, ALIYA)] and u16.json()["errors"] == [], u16.text
    assert _run(c, oid, tid, _csv(*[f"A,P,D,N{i}" for i in range(certs.MAX_ROWS + 1)])).json()["message"] == "cert_too_many"
    bare = c.post(f"/api/orgs/{oid}/certs/templates", headers=tma(HEAD), content=_jpeg(1600, 1131)).json()["id"]
    assert _run(c, oid, bare, _csv("A,P,D,N1")).json()["message"] == "cert_no_fields"  # nothing placed: a blank page
    assert _run(c, oid, 999, _csv("A,P,D,N1")).status_code == 404


def test_the_daily_cap_counts_runs(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    monkeypatch.setattr(certs, "CERTS_A_DAY", 3)
    tid = _template(c, oid)
    assert _run(c, oid, tid, _csv("A,P,D,1", "B,P,D,2")).status_code == 200
    cid, code = con.execute("SELECT id, code FROM certs WHERE number = '1'").fetchone()
    assert _drop(c, oid, cid, code).status_code == 204  # deleting gives no room back
    r = _run(c, oid, tid, _csv("C,P,D,3", "D,P,D,4"))
    assert r.status_code == 429 and r.json()["message"] == "cert_runs"
    set_clock(monkeypatch, lambda: t0 + 86401)
    assert _run(c, oid, tid, _csv("C,P,D,3", "D,P,D,4")).status_code == 200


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


def test_downloads_are_signed_links_of_the_org(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    tid = _template(c, oid)
    rid = _run(c, oid, tid, _csv(f"{ALIYA},Mini MBA,28.11.2026,AKO/1", "Erlan S,Mini MBA,28.11.2026,AKO-2", "Dana,Mini MBA,1.1.2027,AKO-3")).json()["run"]
    cid, code = con.execute("SELECT id, code FROM certs WHERE number = 'AKO-2'").fetchone()
    assert _pdf_link(c, oid, cid, code, MEMBER).status_code == 403
    link = _pdf_link(c, oid, cid, code)
    assert link.headers["cache-control"] == "private, no-store"
    url = link.json()["url"]
    pdf = c.get(url)
    assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-" and "AKO-2 Erlan S.pdf" in pdf.headers["content-disposition"]
    assert c.get(url.replace("s=", "s=0")).status_code == 404 and c.get(url.replace(f"/f/{cid}", f"/f/{cid + 1}")).status_code == 404
    other = con.execute("""INSERT INTO orgs (slug, kind, name, short, emoji, official, created_at)
        VALUES ('x', 'club', 'X', 'X', 'briefcase_3d', 0, 1)""").lastrowid
    con.commit()
    assert _pdf_link(c, other, cid, code).status_code == 403
    first, first_code = con.execute("SELECT id, code FROM certs WHERE number = 'AKO/1'").fetchone()
    early = _pdf_link(c, oid, first, first_code).json()["url"]
    assert _edit(c, oid, first, first_code, True).status_code == 204
    no = _pdf_link(c, oid, first, first_code)  # never printed while its page says revoked
    assert no.status_code == 409 and no.json()["message"] == "cert_revoked"
    assert c.get(early).status_code == 404  # a link made before the revoke prints nothing either
    z = c.get(c.get(f"/api/orgs/{oid}/certs/runs/{rid}/link", headers=tma(HEAD)).json()["url"])
    assert z.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert sorted(names) == ["AKO-2 Erlan S.pdf", "AKO-3 Dana.pdf"]  # the revoked one left out; no "/" ever in a name
    assert con.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'cert_download'").fetchone()[0] == 3
    redeemed = con.execute("SELECT actor_id, data FROM audit_log WHERE action = 'cert_download_redeem' ORDER BY id")
    assert [(r[0], json.loads(r[1])) for r in redeemed] == [(None, {"f": cid}), (None, {"z": rid})]
    set_clock(monkeypatch, lambda: t0 + certs.LINK_TTL + 1)
    assert c.get(url).status_code == 404


def test_a_run_zip_is_drawn_in_ako_folder_where_orphans_are_swept(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    rid = _run(c, oid, _template(c, oid), _csv("Erlan S,Mini MBA,28.11.2026,AKO-2")).json()["run"]
    made, real = [], certs.tempfile.mkstemp
    monkeypatch.setattr(certs.tempfile, "mkstemp", lambda **kw: made.append(real(**kw)) or made[-1])
    assert c.get(c.get(f"/api/orgs/{oid}/certs/runs/{rid}/link", headers=tma(HEAD)).json()["url"]).status_code == 200
    (_, tmp), = made
    root = certs.ako.root_of(con)
    assert Path(tmp).parent == root and Path(tmp).name.startswith(".zip-")  # ako._orphans' glob, not the system /tmp
    Path(tmp).write_bytes(b"left by a send that died")
    old = time.time() - 2 * 86400
    os.utime(tmp, (old, old))
    certs.ako._orphans(con)
    assert not Path(tmp).exists()


def test_templates_in_use_stay_and_revoked_certificates_go(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    tid = _template(c, oid)
    spare = c.post(f"/api/orgs/{oid}/certs/templates", headers=tma(HEAD), content=_jpeg(1600, 1131)).json()["id"]
    _run(c, oid, tid, _csv("A,P,D,1", "B,P,D,2"))
    assert c.delete(f"/api/orgs/{oid}/certs/templates/{tid}", headers=tma(HEAD)).status_code == 409
    assert c.delete(f"/api/orgs/{oid}/certs/templates/{spare}", headers=tma(HEAD)).status_code == 204
    cid, code = con.execute("SELECT id, code FROM certs WHERE number = '1'").fetchone()
    assert _edit(c, oid, cid, code, True).status_code == 204
    set_clock(monkeypatch, lambda: t0 + certs.REVOKED_KEEP)
    assert c.get(f"/c/{code}").status_code == 404
    assert _edit(c, oid, cid, code, False).status_code == 404
    certs.sweep(con)
    assert [r[0] for r in con.execute("SELECT number FROM certs")] == ["2"]


def test_publication_requires_each_holders_consent(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    tid = _template(c, oid)
    body = _csv('Example A,Mini MBA,2026-11-28,TEST-1', 'Example B,Mini MBA,2026-11-28,TEST-2')
    notice = c.get(f'/api/orgs/{oid}/certs', headers=tma(HEAD)).json()['consent']
    assert notice == {'version': certs.CONSENT, 'text': texts.CERT_CONSENT}
    assert set(notice['text']) == {'ru', 'kk', 'en'} and "each holder's consent" in notice['text']['en']
    assert _run(c, oid, tid, body, dry=True, consent=None).status_code == 200
    for consent in (None, '', 'true', 'false', 'outdated'):
        denied = _run(c, oid, tid, body, consent=consent)
        assert denied.status_code == 403 and denied.json()['message'] == 'cert_consent'
        assert con.execute('SELECT COUNT(*) FROM cert_runs').fetchone()[0] == 0
        assert con.execute('SELECT COUNT(*) FROM certs').fetchone()[0] == 0
    issued = _run(c, oid, tid, body, consent=notice['version'])
    assert issued.status_code == 200 and issued.json()['count'] == 2
    row = con.execute('SELECT by, at, consent_version FROM cert_runs').fetchone()
    head = con.execute('SELECT id FROM users WHERE tg_id = ?', (HEAD,)).fetchone()[0]
    assert tuple(row) == (head, t0, certs.CONSENT)


def test_certificate_erasure_and_revocation_survive_startup_restore(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    tid = _template(c, oid)
    assert _run(c, oid, tid, _csv('Example A,Mini MBA,28.11.2026,TEST-1', 'Example B,Mini MBA,28.11.2026,TEST-2')).status_code == 200
    (revoked, rev_code), (deleted, del_code) = con.execute('SELECT id, code FROM certs ORDER BY id').fetchall()
    snapshot = Path(cfg.db_path).with_name('before-certificate-changes.db')
    con.execute('VACUUM INTO ?', (str(snapshot),))
    assert _edit(c, oid, revoked, rev_code, True).status_code == 204
    assert _drop(c, oid, deleted, del_code).status_code == 204
    journal = Path(cfg.db_path).with_name('deletions.log').read_text()
    assert all(value not in journal for value in (rev_code, del_code, 'Example', 'TEST-', 'Mini MBA'))
    restored_cfg = dataclasses.replace(cfg, db_path=str(snapshot))
    app = server.create(restored_cfg)  # replay completes before the first route can answer
    with TestClient(app) as restored:
        page = restored.get(f'/c/{rev_code}', headers={'Accept-Language': 'en'})
        assert page.status_code == 200 and 'revoked' in page.text and 'Example A' not in page.text
        assert restored.get(f'/c/{del_code}').status_code == 404
    old = db.connect(str(snapshot))
    assert [tuple(r) for r in old.execute('SELECT id, revoked_at FROM certs')] == [(revoked, t0)]
    assert account.replay_deletions(old) == (0, 2)  # another restart is harmless
    assert [tuple(r) for r in old.execute('SELECT id, revoked_at FROM certs')] == [(revoked, t0)]
    old.close()


def test_revoke_retries_keep_first_timestamp_and_restore_is_journaled(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    tid = _template(c, oid)
    _run(c, oid, tid, _csv('Example,Mini MBA,28.11.2026,TEST-1'))
    cid, code = con.execute('SELECT id, code FROM certs').fetchone()
    snapshots = []
    for i, (at, revoked) in enumerate(((1, True), (2, True), (3, False), (4, True), (5, True))):
        snapshot = Path(cfg.db_path).with_name(f'cycle-{i}.db')
        con.execute('VACUUM INTO ?', (str(snapshot),))
        snapshots.append(snapshot)
        set_clock(monkeypatch, lambda at=at: t0 + at)
        assert _edit(c, oid, cid, code, revoked).status_code == 204
        want = None if at == 3 else t0 + (1 if at <= 2 else 4)
        assert con.execute('SELECT revoked_at FROM certs').fetchone()[0] == want
    for snapshot in snapshots:
        old = db.connect(str(snapshot))
        account.replay_deletions(old)
        assert old.execute('SELECT revoked_at FROM certs').fetchone()[0] == t0 + 4
        old.close()
    # An explicit undo must survive a backup restored from the revoked period, too.
    assert _edit(c, oid, cid, code, False).status_code == 204
    old = db.connect(str(snapshots[-1]))
    account.replay_deletions(old)
    assert old.execute('SELECT revoked_at FROM certs').fetchone()[0] is None
    old.close()


@pytest.mark.parametrize('drop', [False, True])
def test_certificate_changes_fail_closed_when_journal_cannot_be_written(env, monkeypatch, drop):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    tid = _template(c, oid)
    _run(c, oid, tid, _csv('Example,Mini MBA,28.11.2026,TEST-1'))
    cid, code = con.execute('SELECT id, code FROM certs').fetchone()
    def failed(*args):
        raise OSError('journal unavailable')
    monkeypatch.setattr(account.journal, '_durable_text', failed)
    with pytest.raises(OSError, match='journal unavailable'):
        if drop:
            _drop(c, oid, cid, code)
        else:
            _edit(c, oid, cid, code, True)
    assert con.execute('SELECT revoked_at FROM certs WHERE id = ?', (cid,)).fetchone()[0] is None
    assert con.execute("SELECT COUNT(*) FROM audit_log WHERE action IN ('cert_drop', 'cert_revoke')").fetchone()[0] == 0


@pytest.mark.parametrize("restart", [False, True])
def test_certificate_journal_recovers_after_crash_and_rejects_stale_copy(env, monkeypatch, restart):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    tid = _template(c, oid)
    _run(c, oid, tid, _csv('Example,Mini MBA,28.11.2026,TEST-1'))
    cid, code = con.execute('SELECT id, code FROM certs').fetchone()
    write = account._certificate_log
    def interrupted(*args):
        write(*args)
        raise OSError('interrupted after fsync')
    with monkeypatch.context() as m:
        m.setattr(account, '_certificate_log', interrupted)
        with pytest.raises(OSError, match='after fsync'):
            _edit(c, oid, cid, code, True)
    assert con.execute('SELECT revoked_at FROM certs').fetchone()[0] is None
    set_clock(monkeypatch, lambda: t0 + 1)
    if restart:
        server.create(cfg)
    else:
        assert _edit(c, oid, cid, code, True).status_code == 204
    assert con.execute('SELECT revoked_at FROM certs').fetchone()[0] == t0
    journal = Path(cfg.db_path).with_name('deletions.log')
    journal.write_text('')
    with pytest.raises(RuntimeError, match='latest deletions.log'):
        server.create(cfg)


def test_deleted_certificate_ids_and_old_links_never_select_a_new_holder(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    tid = _template(c, oid)
    _run(c, oid, tid, _csv('Example A,Mini MBA,28.11.2026,TEST-1'))
    cid, code = con.execute('SELECT id, code FROM certs').fetchone()
    url = _pdf_link(c, oid, cid, code).json()['url']
    assert _drop(c, oid, cid, code).status_code == 204
    _run(c, oid, tid, _csv('Example B,Mini MBA,28.11.2026,TEST-2'))
    replacement = con.execute('SELECT id FROM certs').fetchone()[0]
    assert replacement > cid
    assert _edit(c, oid, cid, code, True).status_code == 404
    assert _drop(c, oid, cid, code).status_code == 404
    assert c.get(url).status_code == 404
    assert con.execute('SELECT name, revoked_at FROM certs').fetchone()[:] == ('Example B', None)


def test_upgrade_preserves_legacy_codes_and_journals_existing_revocations(tmp_path):
    live = str(tmp_path / "live.db")
    snapshot = str(tmp_path / "before-legacy-revocation.db")
    with db.connect(live) as con:
        con.executescript(db.SCHEMA)
        con.executescript(dict(db.MIGRATIONS)[268])
        con.execute("PRAGMA user_version = 268")
        oid = con.execute("""INSERT INTO orgs (slug, kind, name, short, emoji, created_at)
            VALUES ('ako', 'office', 'AKO', 'A', 'briefcase_3d', 1)""").lastrowid
        tid = con.execute("""INSERT INTO cert_templates (org_id, name, image, w, h, created_at)
            VALUES (?, 'Test', X'00', 1, 1, 1)""", (oid,)).lastrowid
        rid = con.execute("""INSERT INTO cert_runs (org_id, template_id, fields, count, at)
            VALUES (?, ?, '[]', 2, 1)""", (oid, tid)).lastrowid
        insert = """INSERT INTO certs (org_id, run_id, template_id, code, number, name, program, date, created_at)
            VALUES (?, ?, ?, ?, ?, 'Example', 'Mini MBA', '28.11.2026', 1)"""
        cid = con.execute(insert, (oid, rid, tid, "ABCDEFGHJK", "1")).lastrowid
        deleted = con.execute(insert, (oid, rid, tid, "BCDEFGHJKL", "2")).lastrowid
        con.execute("VACUUM INTO ?", (snapshot,))
        con.execute("UPDATE certs SET revoked_at = 9 WHERE id = ?", (cid,))
        con.execute("DELETE FROM certs WHERE id = ?", (deleted,))

    db.init(live, after=account.seed_certificate_revocations)
    with db.connect(live) as con:
        assert tuple(con.execute("SELECT id, code, revoked_at FROM certs").fetchone()) == (cid, "ABCDEFGHJK", 9)
        assert con.execute("SELECT consent_version FROM cert_runs").fetchone()[0] is None
        assert con.execute(insert, (oid, rid, tid, "CDEFGHJKLM", "3")).lastrowid > deleted
    db.init(snapshot, after=account.replay_deletions)
    with db.connect(snapshot) as con:
        assert con.execute("SELECT revoked_at FROM certs WHERE id = ?", (cid,)).fetchone()[0] == 9


def test_pdf_retrieval_is_bound_to_the_certificate_authorized(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    tid = _template(c, oid)
    _run(c, oid, tid, _csv('Example A,Mini MBA,28.11.2026,TEST-1'))
    cid, code = con.execute('SELECT id, code FROM certs').fetchone()
    url = _pdf_link(c, oid, cid, code).json()['url']
    authorize = certs._check_signature
    def raced(*args):
        authorize(*args)
        # A concurrent replacement cannot alter the read snapshot already authorized.
        con.execute("UPDATE certs SET code = ?, name = 'Example B' WHERE id = ?", ('F' * 32, cid))
    monkeypatch.setattr(certs, '_check_signature', raced)
    pdf = c.get(url)
    assert pdf.status_code == 200 and "Example A" in pdf.headers["content-disposition"]
    assert c.get(url).status_code == 404
    assert _edit(c, oid, cid, code, True).status_code == 404
    assert _drop(c, oid, cid, code).status_code == 404
    assert _pdf_link(c, oid, cid, code).status_code == 404
    assert con.execute("SELECT name, revoked_at FROM certs").fetchone()[:] == ("Example B", None)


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
