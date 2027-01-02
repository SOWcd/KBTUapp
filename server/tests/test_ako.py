"""Admissions (logic/ako.py): the applicant's link is the only credential (kept as a digest, never read back from a GET),
documents reach the org's own people alone and never the applicant again, interview seats can't be double-booked,
sending asks only for the first documents, the calendar invite, the managers' moves, and retention."""
from __future__ import annotations

import hashlib
import io
import time
from pathlib import Path

import pytest
from PIL import Image

from kbtu import db
from kbtu.logic import ApiError, ako, core
from test_core import env, login, set_clock, tma  # noqa: F401  (env is a fixture)

HEAD, MEMBER, STRANGER = 11, 12, 13
TEAMS = "https://teams.microsoft.com/l/meetup-join/19%3ameeting_x%40thread.v2/0"


def _jpeg(w=900, h=1200) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (w, h), (240, 240, 236)).save(out, "JPEG")
    return out.getvalue()


def _pdf() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (600, 800), "white").save(out, "PDF")
    return out.getvalue()


def _day(t: int, days: int) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime((core.day_of(t) + days) * 86400))


def _setup(env, monkeypatch):
    c, cfg = env
    t0 = int(time.time())
    set_clock(monkeypatch, lambda: t0)
    ids = {u: login(c, u, n)["id"] for u, n in ((HEAD, "head"), (MEMBER, "member"), (STRANGER, "stranger"))}
    con = db.connect(cfg.db_path)
    with db.tx(con):
        oid = con.execute("""INSERT INTO orgs (slug, kind, name, short, emoji, official, created_at)
            VALUES ('ako', 'office', 'AKO', 'A', 'briefcase_3d', 1, ?)""", (t0,)).lastrowid
        con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, 'head', ?), (?, ?, 'member', ?), (?, ?, 'member', ?)",
                    (oid, ids[HEAD], t0, oid, ids[MEMBER], t0, oid, ids[STRANGER], t0))
        con.execute("INSERT INTO ako_reviewers (org_id, user_id) VALUES (?, ?)", (oid, ids[MEMBER]))  # a member alone reads nothing
    ako.seed(con, oid)
    return c, cfg, con, oid, t0


def _new(c, oid, program="emba", name="Erlan S", phone="8 701 234 56 71", ready=False) -> str:
    r = c.post(f"/api/orgs/{oid}/ako/apps", headers=tma(HEAD), json={"program": program, "name": name, "phone": phone})
    assert r.status_code == 200, r.text
    tok = r.json()["token"]
    if ready:  # agreed and the first documents in: what a seat asks for
        c.patch("/api/ako/a", headers={"X-Ako": tok}, json={"consent": True})
        for doc in ("cv", "diploma"):
            assert c.post(f"/api/ako/a/files?doc={doc}", headers={"X-Ako": tok}, content=_jpeg(300, 400)).status_code == 200
    return tok


def _slots(c, oid, t0, times=("10:00", "10:30"), days=3, cap=1):
    r = c.post(f"/api/orgs/{oid}/ako/slots", headers=tma(HEAD), json={"day": _day(t0, days), "times": list(times), "minutes": 30,
                                                                        "cap": cap, "teams": TEAMS, "who": "Dr. A"})
    assert r.status_code == 204, r.text
    return [s["id"] for s in c.get(f"/api/orgs/{oid}/ako", headers=tma(HEAD)).json()["slots"]]


def test_public_link_makes_a_draft_only_on_a_post(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    page = c.get("/api/ako/o/ako")
    assert page.status_code == 200 and [p["key"] for p in page.json()["programs"]][:2] == ["mba", "mba-law"]
    assert c.get("/api/ako/o/nope").status_code == 404
    c.get("/ako/o/ako")  # the page itself, as a link preview fetches it
    assert con.execute("SELECT COUNT(*) FROM ako_apps").fetchone()[0] == 0
    r = c.get("/ako/whatever")
    assert '<base href="/">' in r.text  # the build's relative links resolve from the root, not /ako/
    assert r.headers["referrer-policy"] == "no-referrer" and "no-store" in r.headers["cache-control"] and r.headers["x-robots-tag"] == "noindex"
    tok = c.post("/api/ako/o/ako", json={"program": "dba", "lang": "en"}).json()["token"]
    row = con.execute("SELECT token, status, lang FROM ako_apps").fetchone()
    assert row["token"] == hashlib.sha256(tok.encode()).digest() and tok.encode() not in bytes(row["token"])
    assert (row["status"], row["lang"]) == ("draft", "en") and "testclient" not in con.execute("SELECT ip FROM ako_starts").fetchone()[0]
    assert c.post("/api/ako/o/ako", json={"program": "nope"}).status_code == 404
    assert c.post("/api/ako/o/ako", json={"program": ["dba"]}).status_code == 404
    monkeypatch.setattr(ako, "STARTS_A_DAY", 2)
    assert c.post("/api/ako/o/ako", json={"program": "dba"}).status_code == 200
    # a sent or deleted draft still counts for its day
    con.execute("DELETE FROM ako_apps")
    assert c.post("/api/ako/o/ako", json={"program": "dba"}).status_code == 429
    # no cap for the org as a whole: other addresses still start (a few addresses can't shut the link for everyone)
    for n in range(3):
        r = c.post("/api/ako/o/ako", json={"program": "dba"}, headers={"CF-Connecting-IP": f"203.0.113.{n + 1}"})
        assert r.status_code == 200, r.text
    assert not hasattr(ako, "ORG_STARTS_A_DAY")


def test_the_secret_rides_in_the_fragment(env, monkeypatch):
    """/ako#<secret>: a browser never sends a fragment, so the page's own request (and every log of it) has no secret."""
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    r = c.get("/ako")
    assert r.status_code == 200 and '<base href="/">' in r.text and r.headers["referrer-policy"] == "no-referrer"
    web = Path(__file__).resolve().parents[2] / "web" / "src"
    for f in ("screens/club/AkoNewSheet.svelte", "screens/club/AkoAppSheet.svelte"):
        src = (web / f).read_text(encoding="utf-8")
        assert "/ako#${token}" in src and "/ako/${token}" not in src, f
    assert "location.hash" in (web / "screens/ako/Ako.svelte").read_text(encoding="utf-8")


def test_the_link_is_the_credential(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    tok = _new(c, oid)
    v = c.get("/api/ako/a", headers={"X-Ako": tok}).json()
    assert (v["program"], v["name"], v["phone"], v["status"], v["consent"]) == ("emba", "Erlan S", "+77012345671", "draft", False)
    for bad in ("", "x" * 43, tok[:-1], tok + "a"):
        assert c.get("/api/ako/a", headers={"X-Ako": bad}).status_code == 404
    # a document waits for the notice agreed to
    assert c.post("/api/ako/a/files?doc=cv", headers={"X-Ako": tok}, content=_jpeg()).status_code == 403
    assert c.patch("/api/ako/a", headers={"X-Ako": tok}, json={"consent": True, "email": "e@mail.kz"}).status_code == 204
    assert c.patch("/api/ako/a", headers={"X-Ako": tok}, json={"email": "nope"}).status_code == 400
    assert c.patch("/api/ako/a", headers={"X-Ako": tok}, json={"phone": "call me"}).status_code == 400
    f = c.post("/api/ako/a/files?doc=cv", headers={"X-Ako": tok}, content=_jpeg(4000, 3000)).json()
    assert f["mime"] == "image/jpeg"
    path = Path(cfg.db_path).parent / "ako" / con.execute("SELECT path FROM ako_files WHERE id = ?", (f["id"],)).fetchone()[0]
    assert max(Image.open(path).size) == ako.SIDE  # re-encoded: no byte of the upload survives
    pdf = c.post("/api/ako/a/files?doc=diploma", headers={"X-Ako": tok}, content=_pdf()).json()
    assert pdf["mime"] == "application/pdf"
    kept = (Path(cfg.db_path).parent / "ako" / con.execute("SELECT path FROM ako_files WHERE id = ?", (pdf["id"],)).fetchone()[0]).read_bytes()
    assert kept[:5] == b"%PDF-" and kept != _pdf()  # rebuilt from its pages' pictures
    assert c.post("/api/ako/a/files?doc=diploma", headers={"X-Ako": tok}, content=b"%PDF-1.4 broken").status_code == 400
    assert c.post("/api/ako/a/files?doc=diploma", headers={"X-Ako": tok}, content=b"<html>").status_code == 400
    assert c.post("/api/ako/a/files?doc=passport", headers={"X-Ako": tok}, content=_jpeg()).status_code == 400
    assert c.post("/api/ako/a/files?doc=cv", headers={"X-Ako": "y" * 43}, content=_jpeg()).status_code == 404
    # the applicant sees names and sizes, never a way to the contents
    v = c.get("/api/ako/a", headers={"X-Ako": tok}).json()
    assert [x["doc"] for x in v["files"]] == ["cv", "diploma"] and not any("path" in x or "url" in x for x in v["files"])
    # a page taken back is gone from the disk too
    assert c.delete(f"/api/ako/a/files/{f['id']}", headers={"X-Ako": tok}).status_code == 204 and not path.exists()
    assert c.delete(f"/api/ako/a/files/{f['id']}", headers={"X-Ako": tok}).status_code == 404
    monkeypatch.setattr(ako, "MAX_FILES", 2)
    assert c.post("/api/ako/a/files?doc=cv", headers={"X-Ako": tok}, content=_jpeg()).status_code == 200
    assert c.post("/api/ako/a/files?doc=cv", headers={"X-Ako": tok}, content=_jpeg()).status_code == 429
    assert len(list((Path(cfg.db_path).parent / "ako").rglob("*.*"))) == 2  # the refused one left nothing
    assert con.execute("SELECT consent FROM ako_apps").fetchone()[0] == ako.CONSENT == "ako-2"  # the notice naming health data and reviewers


def test_uploads_are_capped_a_day(env, monkeypatch):
    """Tries count before the body is read: a failed rebuild and a replaced page too. Caps per link, per address, the
    bytes kept per address, and the org's disk guard; a link id used again starts afresh."""
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    up = lambda tok, ip="198.51.100.1", body=None, doc="cv": c.post(  # noqa: E731
        f"/api/ako/a/files?doc={doc}", headers={"X-Ako": tok, "CF-Connecting-IP": ip}, content=body or _jpeg(300, 400))
    refused = lambda r: r.status_code == 429 and r.json()["message"] == "ako_uploads"  # noqa: E731
    tok = _new(c, oid)
    c.patch("/api/ako/a", headers={"X-Ako": tok}, json={"consent": True})
    monkeypatch.setattr(ako, "UPLOADS_A_DAY", 3)
    assert up(tok, body=b"%PDF-1.4 broken").status_code == 400  # a failed rebuild is a try
    f = up(tok)
    assert f.status_code == 200 and c.delete(f"/api/ako/a/files/{f.json()['id']}", headers={"X-Ako": tok}).status_code == 204
    assert up(tok).status_code == 200
    assert refused(up(tok)) and refused(up(tok, ip="198.51.100.2"))  # the link's own cap, from any address
    # one address, many links
    monkeypatch.setattr(ako, "UPLOADS_A_DAY", 99)
    monkeypatch.setattr(ako, "ADDR_UPLOADS_A_DAY", 3)
    other = _new(c, oid, name="Gulnara A")
    c.patch("/api/ako/a", headers={"X-Ako": other}, json={"consent": True})
    assert refused(up(other)) and up(other, ip="198.51.100.3").status_code == 200
    # bytes kept: per address, then the org's disk guard for everyone
    monkeypatch.setattr(ako, "ADDR_UPLOADS_A_DAY", 999)
    kept = lambda where, *a: con.execute(f"SELECT SUM(bytes) FROM ako_uploads WHERE {where}", a).fetchone()[0]  # noqa: E731
    monkeypatch.setattr(ako, "ADDR_BYTES_A_DAY", kept("ip = ?", ako.who_of("198.51.100.3", cfg.token_key)))
    assert refused(up(other, ip="198.51.100.3")) and up(other, ip="198.51.100.4").status_code == 200
    monkeypatch.setattr(ako, "ADDR_BYTES_A_DAY", 1 << 40)
    monkeypatch.setattr(ako, "ORG_BYTES_A_DAY", kept("org_id = ?", oid))
    assert refused(up(other, ip="198.51.100.5"))
    monkeypatch.setattr(ako, "ORG_BYTES_A_DAY", 1 << 40)
    # an id used again by a newer link doesn't inherit the old one's tries
    monkeypatch.setattr(ako, "UPLOADS_A_DAY", 3)
    aid = con.execute("SELECT id FROM ako_apps WHERE token = ?", (hashlib.sha256(tok.encode()).digest(),)).fetchone()[0]
    set_clock(monkeypatch, lambda: t0 + 60)
    con.execute("DELETE FROM ako_apps WHERE id = ?", (aid,))
    fresh, digest = ako.new_token()
    con.execute("""INSERT INTO ako_apps (id, org_id, token, program_id, consent, created_at, updated_at)
        SELECT ?, ?, ?, id, ?, ?, ? FROM ako_programs WHERE org_id = ? AND key = 'emba'""", (aid, oid, digest, ako.CONSENT, t0 + 60, t0 + 60, oid))
    assert up(fresh, ip="198.51.100.6").status_code == 200
    # a day on: room again, and the night sweeps the old rows
    set_clock(monkeypatch, lambda: t0 + 86461)
    assert up(other, ip="198.51.100.3").status_code == 200
    ako.sweep(con)
    assert con.execute("SELECT COUNT(*) FROM ako_uploads").fetchone()[0] == 1


def test_a_third_pdf_at_once_is_refused_not_parked(env, monkeypatch):
    """Two PDFs rebuild at a time; a third gets 429 ako_busy at once instead of holding a thread every route shares."""
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    tok = _new(c, oid)
    c.patch("/api/ako/a", headers={"X-Ako": tok}, json={"consent": True})
    assert ako._pdf.acquire(blocking=False) and ako._pdf.acquire(blocking=False)
    try:
        r = c.post("/api/ako/a/files?doc=diploma", headers={"X-Ako": tok}, content=_pdf())
        assert r.status_code == 429 and r.json()["message"] == "ako_busy"
        assert c.post("/api/ako/a/files?doc=cv", headers={"X-Ako": tok}, content=_jpeg()).status_code == 200  # photos never wait
    finally:
        ako._pdf.release()
        ako._pdf.release()
    assert c.post("/api/ako/a/files?doc=diploma", headers={"X-Ako": tok}, content=_pdf()).status_code == 200


def test_photos_wait_off_the_shared_threads_and_only_so_many(env, monkeypatch):
    """A stranger's photo is decoded one at a time on a limiter of its own; past the places one address,
    or all of them, may hold, the next is told to come back before its body is read or its try counted."""
    from types import SimpleNamespace
    from kbtu.routes import ako as routes
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    tok = _new(c, oid)
    c.patch("/api/ako/a", headers={"X-Ako": tok}, json={"consent": True})
    used, run = [], routes.anyio.to_thread.run_sync

    async def spy(fn, *a, limiter=None, **kw):
        used.append(limiter)
        return await run(fn, *a, limiter=limiter, **kw)
    with monkeypatch.context() as m:
        m.setattr(routes, "anyio", SimpleNamespace(to_thread=SimpleNamespace(run_sync=spy)))
        for body in (_jpeg(), _pdf()):
            assert c.post("/api/ako/a/files?doc=cv", headers={"X-Ako": tok}, content=body).status_code == 200
    assert used == [routes._photos, None] and routes._photos.total_tokens == 1
    tries = con.execute("SELECT COUNT(*) FROM ako_uploads").fetchone()[0]
    assert not routes._under_way                                                         # every place given back
    mine = ako.who_of("198.51.100.9", cfg.token_key)
    up = lambda: c.post("/api/ako/a/files?doc=cv", headers={"X-Ako": tok, "CF-Connecting-IP": "198.51.100.9"}, content=_jpeg())  # noqa: E731
    for held in ({mine: routes.EACH}, {"others": routes.MOST}):
        monkeypatch.setattr(routes, "_under_way", routes.Counter(held))
        r = up()
        assert r.status_code == 429 and r.json()["message"] == "ako_busy"
    assert con.execute("SELECT COUNT(*) FROM ako_uploads").fetchone()[0] == tries
    monkeypatch.setattr(routes, "_under_way", routes.Counter({"others": routes.EACH}))
    assert up().status_code == 200


def test_a_nearly_full_disk_takes_no_more_files(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    tok = _new(c, oid)
    c.patch("/api/ako/a", headers={"X-Ako": tok}, json={"consent": True})
    monkeypatch.setattr(ako, "DISK_FREE", 1 << 60)
    assert c.post("/api/ako/a/files?doc=cv", headers={"X-Ako": tok}, content=_jpeg()).status_code == 429
    monkeypatch.setattr(ako, "DISK_FREE", 0)
    assert c.post("/api/ako/a/files?doc=cv", headers={"X-Ako": tok}, content=_jpeg()).status_code == 200


def test_one_package_zip_is_written_at_a_time(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    _new(c, oid)
    aid = con.execute("SELECT id FROM ako_apps").fetchone()[0]
    assert ako._zip.acquire(blocking=False)
    try:
        with pytest.raises(ApiError) as busy:
            ako.zip_of(con, aid)
        assert busy.value.message == "ako_busy" and not list(ako.root_of(con).glob(".zip-*"))
    finally:
        ako._zip.release()
    out, _ = ako.zip_of(con, aid)
    assert out.is_file()


def test_me_reads_admissions_once_for_all_memberships(env, monkeypatch):
    """/api/me: two reads of the admissions' tables however many memberships, never one or two per membership."""
    from kbtu import logic
    from kbtu.logic.core import Viewer
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    uid = con.execute("SELECT user_id FROM org_members WHERE org_id = ? AND role = 'head'", (oid,)).fetchone()[0]
    with db.tx(con):
        for n in range(3):
            o = con.execute("""INSERT INTO orgs (slug, kind, name, short, emoji, official, created_at)
                VALUES (?, 'office', 'X', 'X', 'briefcase_3d', 1, ?)""", (f"x{n}", t0)).lastrowid
            con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, 'head', ?)", (o, uid, t0))
    seen: list[str] = []
    con.set_trace_callback(lambda q: seen.append(q) if "ako_" in q else None)
    me = logic.account.me(con, Viewer(id=uid, role="user", student=True))
    con.set_trace_callback(None)
    assert len(seen) == 2, seen
    assert {m["org"]["id"]: m.get("ako") for m in me["memberships"]}[oid] == "manage" and sum("ako" in m for m in me["memberships"]) == 1


def test_the_creators_lent_studio_shows_no_admissions(env):
    """X-Staff-Org lends a President's Studio, but ako._access refuses it (health data): no Admissions row that 403s."""
    from test_admin_create_event import _org
    from test_admin_full import _full_setup
    c, con, ids = _full_setup(env)
    ako.seed(con, 1)
    lent = c.get("/api/orgs/1/lent", headers=_org(60)).json()["membership"]
    assert "ako" not in lent
    assert c.get("/api/orgs/1/ako", headers=_org(60)).status_code == 403


def test_documents_reach_the_team_alone(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    tok = _new(c, oid)
    c.patch("/api/ako/a", headers={"X-Ako": tok}, json={"consent": True})
    fid = c.post("/api/ako/a/files?doc=cv", headers={"X-Ako": tok}, content=_jpeg()).json()["id"]
    aid = con.execute("SELECT id FROM ako_apps").fetchone()[0]
    for who in (HEAD, MEMBER):
        url = c.get(f"/api/orgs/{oid}/ako/files/{fid}/link", headers=tma(who)).json()["url"]
        r = c.get(url)  # no session: the signature is the key, for five minutes
        assert r.status_code == 200 and r.headers["content-disposition"].startswith("attachment;") and "no-store" in r.headers["cache-control"]
        assert c.get(f"/api/orgs/{oid}/ako/apps/{aid}", headers=tma(who)).json()["files"][0]["doc"] == "cv"
    z = c.get(c.get(f"/api/orgs/{oid}/ako/apps/{aid}/link", headers=tma(MEMBER)).json()["url"])
    assert z.status_code == 200 and z.content[:2] == b"PK"
    url = c.get(f"/api/orgs/{oid}/ako/files/{fid}/link", headers=tma(HEAD)).json()["url"]
    assert c.get(url.replace(f"/f/{fid}?", f"/f/{fid + 1}?")).status_code == 404  # a signature names its one file
    assert c.get(url.replace("&s=", "&s=0")).status_code == 404 and c.get(f"/api/ako/f/{fid}").status_code == 404
    set_clock(monkeypatch, lambda: t0 + ako.LINK_TTL + 1)
    assert c.get(url).status_code == 404
    set_clock(monkeypatch, lambda: t0)
    for path in (f"/api/orgs/{oid}/ako", f"/api/orgs/{oid}/ako/apps/{aid}", f"/api/orgs/{oid}/ako/files/{fid}/link", f"/api/orgs/{oid}/ako/apps/{aid}/link"):
        assert c.get(path, headers=tma(STRANGER)).status_code == 403  # an org member, not named a reviewer
        assert c.get(path, headers={"X-Ako": tok}).status_code in (401, 403)
    # a reviewer reads, never changes
    assert c.patch(f"/api/orgs/{oid}/ako/apps/{aid}", headers=tma(MEMBER), json={"note": "x"}).status_code == 403
    assert c.post(f"/api/orgs/{oid}/ako/apps", headers=tma(MEMBER), json={"program": "mba"}).status_code == 403
    me = {m["org"]["id"]: m.get("ako") for m in c.get("/api/me", headers=tma(MEMBER)).json()["memberships"]}
    assert me[oid] == "review"
    assert {m["org"]["id"]: m.get("ako") for m in c.get("/api/me", headers=tma(STRANGER)).json()["memberships"]}[oid] is None
    # a link names its one file: a later file that takes a removed one's id is not served by it
    url = c.get(f"/api/orgs/{oid}/ako/files/{fid}/link", headers=tma(HEAD)).json()["url"]
    con.execute("UPDATE ako_files SET path = 'other/x.jpg' WHERE id = ?", (fid,))
    assert c.get(url).status_code == 404
    assert c.get(url.replace("&s=", "&s=\u00e9")).status_code == 404
    assert {m["org"]["id"]: m.get("ako") for m in c.get("/api/me", headers=tma(HEAD)).json()["memberships"]}[oid] == "manage"


def test_a_reviewer_out_of_the_org_reads_nothing(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    tok = _new(c, oid, ready=True)
    aid = con.execute("SELECT id FROM ako_apps").fetchone()[0]
    fid = con.execute("SELECT id FROM ako_files LIMIT 1").fetchone()[0]
    uid = con.execute("SELECT id FROM users WHERE tg_id = ?", (MEMBER,)).fetchone()[0]
    paths = (f"/api/orgs/{oid}/ako", f"/api/orgs/{oid}/ako/apps/{aid}", f"/api/orgs/{oid}/ako/files/{fid}/link", f"/api/orgs/{oid}/ako/apps/{aid}/link")
    assert all(c.get(p, headers=tma(MEMBER)).status_code == 200 for p in paths)
    # a reviewer row left behind (named before membership checks, or by hand) opens nothing without the membership
    con.execute("DELETE FROM org_members WHERE org_id = ? AND user_id = ?", (oid, uid))
    con.commit()
    assert con.execute("SELECT 1 FROM ako_reviewers WHERE user_id = ?", (uid,)).fetchone()
    assert all(c.get(p, headers=tma(MEMBER)).status_code == 403 for p in paths)
    # leaving the org drops the reviewer's row: coming back as a member never reopens the documents by itself
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, 'member', ?)", (oid, uid, t0))
    con.commit()
    assert c.get(paths[0], headers=tma(MEMBER)).status_code == 200
    assert c.delete(f"/api/orgs/{oid}/members/{uid}", headers=tma(MEMBER)).status_code in (200, 204)  # leaves
    assert not con.execute("SELECT 1 FROM ako_reviewers WHERE user_id = ?", (uid,)).fetchone()
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, 'member', ?)", (oid, uid, t0))
    con.commit()
    assert all(c.get(p, headers=tma(MEMBER)).status_code == 403 for p in paths)
    assert c.get("/api/ako/a", headers={"X-Ako": tok}).status_code == 200


def test_one_seat_one_person(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    s1, s2 = _slots(c, oid, t0)
    assert c.post("/api/ako/a/slot", headers={"X-Ako": _new(c, oid)}, json={"slot": s1}).status_code == 400  # no documents yet
    a, b = _new(c, oid, ready=True), _new(c, oid, name="Gulnara A", ready=True)
    assert c.post("/api/ako/a/slot", headers={"X-Ako": a}, json={"slot": 10 ** 30}).status_code == 404
    v = c.post("/api/ako/a/slot", headers={"X-Ako": a}, json={"slot": s1}).json()
    assert v["slot"]["id"] == s1 and v["slot"]["teams"] == TEAMS
    assert c.post("/api/ako/a/slot", headers={"X-Ako": b}, json={"slot": s1}).status_code == 409
    assert [s["id"] for s in c.get("/api/ako/a", headers={"X-Ako": b}).json()["slots"]] == [s2]  # a full time isn't offered
    # moving frees the old seat in the same write
    assert c.post("/api/ako/a/slot", headers={"X-Ako": a}, json={"slot": s2}).json()["slot"]["id"] == s2
    assert c.post("/api/ako/a/slot", headers={"X-Ako": b}, json={"slot": s1}).status_code == 200
    # a program without an interview has no times
    assert c.post("/api/ako/a/slot", headers={"X-Ako": _new(c, oid, program="mini-mba")}, json={"slot": s1}).status_code == 400
    # the cutoff: inside it, neither booking nor giving back by hand
    first = max(x["at"] for x in c.get(f"/api/orgs/{oid}/ako", headers=tma(HEAD)).json()["slots"])
    set_clock(monkeypatch, lambda: first - ako.CUTOFF + 60)
    late = _new(c, oid, name="Late", ready=True)
    for slot in (s1, s2):
        assert c.post("/api/ako/a/slot", headers={"X-Ako": late}, json={"slot": slot}).status_code in (409,)
    assert c.post("/api/ako/a/slot", headers={"X-Ako": a}, json={"slot": None}).status_code == 409


def test_an_idle_draft_gives_its_seat_up(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    s1, s2 = _slots(c, oid, t0)
    a, b, d = (_new(c, oid, name=n, ready=True) for n in ("Erlan S", "Gulnara A", "Dana K"))
    con.execute("UPDATE ako_apps SET created_by = NULL")  # as if from the public link: the team's own drafts keep seats
    assert c.post("/api/ako/a/slot", headers={"X-Ako": a}, json={"slot": s1}).status_code == 200  # a draft
    assert c.post("/api/ako/a/slot", headers={"X-Ako": b}, json={"slot": s2}).status_code == 200
    assert c.post("/api/ako/a/submit", headers={"X-Ako": b}).status_code == 200  # sent: holds for good
    assert c.get("/api/ako/a", headers={"X-Ako": d}).json()["slots"] == []
    set_clock(monkeypatch, lambda: t0 + ako.DRAFT_HOLD + 1)
    assert [s["id"] for s in c.get("/api/ako/a", headers={"X-Ako": d}).json()["slots"]] == [s1]  # the idle draft's seat only
    assert c.post("/api/ako/a/slot", headers={"X-Ako": d}, json={"slot": s2}).status_code == 409
    assert c.post("/api/ako/a/slot", headers={"X-Ako": d}, json={"slot": s1}).status_code == 200
    assert c.get("/api/ako/a", headers={"X-Ako": a}).json()["slot"] is None  # its draft picks again
    # a draft the team made keeps the seat the team booked
    staff = c.post(f"/api/orgs/{oid}/ako/apps", headers=tma(HEAD), json={"program": "emba", "name": "Aru B", "phone": "8 701 234 56 72"})
    aid = con.execute("SELECT id FROM ako_apps WHERE created_by IS NOT NULL").fetchone()[0]
    set_clock(monkeypatch, lambda: t0 + 2 * ako.DRAFT_HOLD + 2)  # d idle now: the team's booking takes its seat
    assert staff.status_code == 200 and c.patch(f"/api/orgs/{oid}/ako/apps/{aid}", headers=tma(HEAD), json={"slot": s1}).status_code == 200
    set_clock(monkeypatch, lambda: t0 + 4 * ako.DRAFT_HOLD)
    ako.sweep(con)
    assert con.execute("SELECT slot_id FROM ako_apps WHERE id = ?", (aid,)).fetchone()[0] == s1


def test_a_removed_time_asks_its_people_to_pick_again(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    s1, s2 = _slots(c, oid, t0)
    a = _new(c, oid, ready=True)
    c.post("/api/ako/a/slot", headers={"X-Ako": a}, json={"slot": s1})
    r = c.delete(f"/api/orgs/{oid}/ako/slots/{s1}", headers=tma(HEAD))
    assert r.status_code == 409 and r.json()["error"] == "conflict"
    assert c.delete(f"/api/orgs/{oid}/ako/slots/{s1}?force=true&reason=The%20panel%20moved", headers=tma(HEAD)).json() == {"booked": 1}
    v = c.get("/api/ako/a", headers={"X-Ako": a}).json()
    assert v["slot"] is None and v["rebook"] == "The panel moved" and [s["id"] for s in v["slots"]] == [s2]
    assert c.post("/api/ako/a/slot", headers={"X-Ako": a}, json={"slot": s2}).json()["rebook"] is None
    # the team moves someone, even over the cutoff, but never over a seat; taking a time away needs a reason
    b = _new(c, oid, name="B")
    bid = con.execute("SELECT id FROM ako_apps WHERE name = 'B'").fetchone()[0]
    assert c.patch(f"/api/orgs/{oid}/ako/apps/{bid}", headers=tma(HEAD), json={"slot": s2}).status_code == 409
    assert c.patch(f"/api/orgs/{oid}/ako/apps/{bid}", headers=tma(HEAD), json={"slot": None}).status_code == 200
    aid = con.execute("SELECT id FROM ako_apps WHERE slot_id = ?", (s2,)).fetchone()[0]
    assert c.patch(f"/api/orgs/{oid}/ako/apps/{aid}", headers=tma(HEAD), json={"slot": None}).status_code == 400
    assert c.patch(f"/api/orgs/{oid}/ako/apps/{aid}", headers=tma(HEAD), json={"slot": None, "reason": "Ill"}).status_code == 200
    assert c.get("/api/ako/a", headers={"X-Ako": a}).json()["rebook"] == "Ill"
    del b


def test_sending_asks_only_for_the_first_documents(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    s1, _ = _slots(c, oid, t0)
    tok = _new(c, oid, name="")
    h = {"X-Ako": tok}
    r = c.post("/api/ako/a/submit", headers=h)
    assert r.status_code == 400 and r.json()["error"] == "bad_input"
    c.patch("/api/ako/a", headers=h, json={"consent": True, "name": "Erlan Saparov"})
    c.post("/api/ako/a/files?doc=cv", headers=h, content=_jpeg())
    r = c.post("/api/ako/a/submit", headers=h)
    assert r.status_code == 400 and r.json()["missing"] == ["diploma"]
    c.post("/api/ako/a/files?doc=diploma", headers=h, content=_pdf())
    assert c.post("/api/ako/a/submit", headers=h).json()["error"] == "bad_input"  # a time to pick, and none picked
    c.post("/api/ako/a/slot", headers=h, json={"slot": s1})
    v = c.post("/api/ako/a/submit", headers=h).json()
    assert v["status"] == "sent" and v["sentAt"] == t0
    # later documents come by the same link; what was sent stays, a page added since may be replaced
    sent = con.execute("SELECT id FROM ako_files WHERE doc = 'cv'").fetchone()[0]
    assert c.delete(f"/api/ako/a/files/{sent}", headers=h).status_code == 409
    set_clock(monkeypatch, lambda: t0 + 60)
    med = c.post("/api/ako/a/files?doc=med", headers=h, content=_jpeg()).json()["id"]
    assert c.delete(f"/api/ako/a/files/{med}", headers=h).status_code == 204
    assert c.post("/api/ako/a/files?doc=med", headers=h, content=_jpeg()).status_code == 200
    assert c.patch("/api/ako/a", headers=h, json={"program": "dba"}).status_code == 409
    ics = c.get("/api/ako/a/ics", headers=h)
    assert ics.status_code == 200 and ics.headers["content-type"].startswith("text/calendar")
    body = ics.text.replace("\r\n ", "")
    assert "TRIGGER:-P1D" in body and "TRIGGER:-PT1H" in body and TEAMS.replace(",", "\\,") in body and "DTSTART:" in body
    # a decided package is closed to the link
    aid = con.execute("SELECT id FROM ako_apps").fetchone()[0]
    for status in ("review", "accepted"):
        assert c.patch(f"/api/orgs/{oid}/ako/apps/{aid}", headers=tma(HEAD), json={"status": status}).status_code == 200
    assert c.post("/api/ako/a/files?doc=photo", headers=h, content=_jpeg()).status_code == 409
    # a program without an interview sends with nothing first asked
    t2 = _new(c, oid, program="mini-mba")
    c.patch("/api/ako/a", headers={"X-Ako": t2}, json={"consent": True})
    assert c.post("/api/ako/a/submit", headers={"X-Ako": t2}).json()["status"] == "sent"


def test_a_new_link_stops_the_old_one_and_a_drop_takes_the_files(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    old = _new(c, oid)
    c.patch("/api/ako/a", headers={"X-Ako": old}, json={"consent": True})
    c.post("/api/ako/a/files?doc=cv", headers={"X-Ako": old}, content=_jpeg())
    aid = con.execute("SELECT id FROM ako_apps").fetchone()[0]
    new = c.patch(f"/api/orgs/{oid}/ako/apps/{aid}", headers=tma(HEAD), json={"newLink": True}).json()["token"]
    assert c.get("/api/ako/a", headers={"X-Ako": old}).status_code == 404
    assert c.get("/api/ako/a", headers={"X-Ako": new}).status_code == 200
    assert c.patch(f"/api/orgs/{oid}/ako/apps/{aid}", headers=tma(HEAD), json={"status": "review"}).status_code == 400  # a draft
    folder = Path(cfg.db_path).parent / "ako"
    assert list(folder.rglob("*.jpg"))
    assert c.delete(f"/api/orgs/{oid}/ako/apps/{aid}", headers=tma(HEAD)).status_code == 204
    assert not list(folder.rglob("*.jpg")) and c.get("/api/ako/a", headers={"X-Ako": new}).status_code == 404


def test_teams_links_are_microsofts(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    day = _day(t0, 4)
    for bad in ("https://evil.example/teams", "http://teams.microsoft.com/l/x", "javascript:alert(1)",
                "https://teams.microsoft.com", "https://teams.microsoft.com/", "https://teams.live.com/" + "x" * 479):
        assert c.post(f"/api/orgs/{oid}/ako/slots", headers=tma(HEAD), json={"day": day, "times": ["10:00"], "teams": bad}).status_code == 400
    assert c.post(f"/api/orgs/{oid}/ako/slots", headers=tma(HEAD), json={"day": _day(t0, -1), "times": ["10:00"]}).status_code == 400
    assert c.put(f"/api/orgs/{oid}/ako/days", headers=tma(HEAD), json={"day": day, "teams": TEAMS}).status_code == 204
    assert c.get(f"/api/orgs/{oid}/ako", headers=tma(HEAD)).json()["days"] == {day: TEAMS}


def test_retention(env, monkeypatch):
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    draft, sent = _new(c, oid), _new(c, oid, program="mini-mba")
    for t in (draft, sent):
        c.patch("/api/ako/a", headers={"X-Ako": t}, json={"consent": True})
        c.post("/api/ako/a/files?doc=cv", headers={"X-Ako": t}, content=_jpeg())
    c.post("/api/ako/a/submit", headers={"X-Ako": sent})
    folder = Path(cfg.db_path).parent / "ako"
    set_clock(monkeypatch, lambda: t0 + ako.DRAFT_KEEP + 1)
    ako.sweep(con)
    assert c.get("/api/ako/a", headers={"X-Ako": draft}).status_code == 404 and len(list(folder.rglob("*.jpg"))) == 1
    set_clock(monkeypatch, lambda: t0 + ako.KEEP + 1)
    ako.sweep(con)
    assert con.execute("SELECT COUNT(*) FROM ako_apps").fetchone()[0] == 0 and not list(folder.rglob("*.jpg"))


def _slot(c, oid, sid):
    return next(s for s in c.get(f"/api/orgs/{oid}/ako", headers=tma(HEAD)).json()["slots"] if s["id"] == sid)


def test_a_slot_edited_by_its_managers_only(env, monkeypatch):
    """update_slot: its own Teams link (Microsoft's only, empty clears it), its interviewer's name (one clean line), and
    its seats (1..50, never under those still booked; an idle public draft gives its seat up first)."""
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    s1, s2 = _slots(c, oid, t0, cap=2)
    url = f"/api/orgs/{oid}/ako/slots/{s1}"
    for who in (MEMBER, STRANGER):  # a reviewer reads, never edits; a plain member has no say
        assert c.patch(url, headers=tma(who), json={"who": "Me"}).status_code == 403
    assert c.patch(f"/api/orgs/{oid}/ako/slots/999999", headers=tma(HEAD), json={"who": "X"}).status_code == 404
    other = con.execute("""INSERT INTO orgs (slug, kind, name, short, emoji, official, created_at)
        VALUES ('ako2', 'office', 'AKO 2', 'B', 'briefcase_3d', 1, ?)""", (t0,)).lastrowid
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) SELECT ?, user_id, 'head', ? FROM org_members WHERE org_id = ? AND role = 'head'", (other, t0, oid))
    ako.seed(con, other)
    assert c.patch(f"/api/orgs/{other}/ako/slots/{s1}", headers=tma(HEAD), json={"who": "X"}).status_code == 404  # another org's slot

    assert c.patch(url, headers=tma(HEAD), json={"who": "  Dr.\tB\n Smith ", "teams": ""}).status_code == 204
    s = _slot(c, oid, s1)
    assert (s["who"], s["teams"], s["cap"]) == ("Dr. B Smith", None, 2)
    assert c.patch(url, headers=tma(HEAD), json={"who": "W" * 200}).status_code == 204 and len(_slot(c, oid, s1)["who"]) == 80
    for bad in ("https://evil.example/teams", "http://teams.microsoft.com/l/x", "https://teams.microsoft.com.evil.example/x"):
        assert c.patch(url, headers=tma(HEAD), json={"teams": bad}).status_code == 400
    assert c.patch(url, headers=tma(HEAD), json={"teams": f" {TEAMS} "}).status_code == 204 and _slot(c, oid, s1)["teams"] == TEAMS
    assert _slot(c, oid, s2)["who"] == "Dr. A"  # only that slot changed

    for bad in (0, 51, True, 1.5, "2", None):
        r = c.patch(url, headers=tma(HEAD), json={"cap": bad})
        assert r.status_code == 400 and r.json()["message"] == "cap", bad
    # two booked: the seats can't go under them
    for name in ("A", "B"):
        tok = _new(c, oid, name=name, ready=True)
        assert c.post("/api/ako/a/slot", headers={"X-Ako": tok}, json={"slot": s1}).status_code == 200
    assert c.patch(url, headers=tma(HEAD), json={"cap": 1}).status_code == 400
    assert c.patch(url, headers=tma(HEAD), json={"cap": 50}).status_code == 204 and _slot(c, oid, s1)["cap"] == 50
    # a public draft left idle past DRAFT_HOLD frees its seat, so it no longer holds the cap up
    con.execute("UPDATE ako_apps SET created_by = NULL, updated_at = ? WHERE name = 'B'", (t0,))
    assert c.patch(url, headers=tma(HEAD), json={"cap": 1}).status_code == 400
    set_clock(monkeypatch, lambda: t0 + ako.DRAFT_HOLD + 1)
    assert c.patch(url, headers=tma(HEAD), json={"cap": 1}).status_code == 204 and _slot(c, oid, s1)["cap"] == 1
    assert con.execute("SELECT slot_id FROM ako_apps WHERE name = 'B'").fetchone()[0] is None


def test_my_time_is_the_one_listed_at_its_start(env, monkeypatch):
    # two interviewers at one time: the list shows my own seat there, never a free twin the page draws beside it
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    s1, = _slots(c, oid, t0, times=("10:00",))
    r = c.post(f"/api/orgs/{oid}/ako/slots", headers=tma(HEAD), json={"day": _day(t0, 3), "times": ["10:00"], "minutes": 30, "who": "Dr. B"})
    assert r.status_code == 204
    s2 = con.execute("SELECT id FROM ako_slots WHERE who = 'Dr. B'").fetchone()[0]
    a = _new(c, oid, ready=True)
    assert c.post("/api/ako/a/slot", headers={"X-Ako": a}, json={"slot": s2}).status_code == 200
    assert [s["id"] for s in c.get("/api/ako/a", headers={"X-Ako": a}).json()["slots"]] == [s2]
    assert [s["id"] for s in c.get("/api/ako/a", headers={"X-Ako": _new(c, oid, name="B", ready=True)}).json()["slots"]] == [s1]


def test_a_drafts_past_time_is_never_sent(env, monkeypatch):
    # a draft that booked, then came back after its time: it picks again, and is never sent with a time already gone
    c, cfg, con, oid, t0 = _setup(env, monkeypatch)
    s1, s2 = _slots(c, oid, t0)
    _slots(c, oid, t0, times=("12:00",), days=6)
    a = _new(c, oid, ready=True)
    assert c.post("/api/ako/a/slot", headers={"X-Ako": a}, json={"slot": s1}).status_code == 200
    con.execute("UPDATE ako_apps SET created_by = NULL")  # as if from the public link
    starts = con.execute("SELECT starts_at FROM ako_slots WHERE id = ?", (s2,)).fetchone()[0]
    set_clock(monkeypatch, lambda: starts + 3600)
    r = c.post("/api/ako/a/submit", headers={"X-Ako": a})
    assert r.status_code == 400 and r.json()["message"] == "ako_slot_needed", r.text
    later = c.get("/api/ako/a", headers={"X-Ako": a}).json()["slots"][0]["id"]
    assert c.post("/api/ako/a/slot", headers={"X-Ako": a}, json={"slot": later}).status_code == 200
    assert c.post("/api/ako/a/submit", headers={"X-Ako": a}).json()["slot"]["id"] == later
    # no time left to pick: sent without one, not with the past one
    b = _new(c, oid, name="B", ready=True)
    con.execute("UPDATE ako_apps SET slot_id = ?, created_by = NULL WHERE name = 'B'", (s2,))
    # the team's own draft, booked by them and interviewed before the documents came: sent with that interview
    t = _new(c, oid, name="T", ready=True)
    con.execute("UPDATE ako_apps SET slot_id = ? WHERE name = 'T'", (s1,))
    set_clock(monkeypatch, lambda: starts + 7 * 86400)
    assert c.post("/api/ako/a/submit", headers={"X-Ako": b}).json()["slot"] is None
    assert c.post("/api/ako/a/submit", headers={"X-Ako": t}).json()["slot"]["id"] == s1
