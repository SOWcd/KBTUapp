"""The creator's notice to a list of people (admin notice): matching, dry counts, preview, dedupe, delivery."""
import asyncio
import json

import httpx
import pytest

from kbtu import admin, db, outbox, outbox_chores, texts
from helpers import push_only
from test_core import env  # noqa: F401  (env: the fixture)

PARAMS = ["--param", "place=room 204", "--param", "contact=@senate_desk"]


@pytest.fixture
def people(env, monkeypatch, tmp_path):
    _, cfg = env
    monkeypatch.setattr(admin.config, "load", lambda: cfg)
    con = db.connect(cfg.db_path)
    try:
        con.execute("""INSERT INTO users (tg_id, tg_username, lang, can_dm, role, is_founder, banned_at, created_at, seen_at) VALUES
            (10, 'Owner', 'ru', 1, 'admin', 1, NULL, 0, 0),
            (11, 'Alpha_one', 'en', 1, 'user', 0, NULL, 0, 0),
            (12, 'betaTwo', 'kk', 1, 'user', 0, NULL, 0, 0),
            (13, 'quiet', 'ru', 0, 'user', 0, NULL, 0, 0),
            (14, 'gamma', 'ru', 1, 'user', 0, NULL, 0, 0)""")
        lst = tmp_path / "list.txt"
        # case, @, t.me links, an ID, a repeat, a blocked bot, unknown and malformed entries
        lst.write_text("@ALPHA_ONE\nhttps://t.me/BetaTwo, t.me/alpha_one\n14\n@quiet\n@nobody_here\n??\n", encoding="utf-8")
        yield con, cfg, str(lst)
    finally:
        con.close()


def test_key_forms():
    assert {admin._notice_key(x) for x in ("@Ab_cd", "ab_CD", "t.me/ab_cd", "https://t.me/Ab_cd/", "http://telegram.me/ab_cd?x=1")} == {"ab_cd"}
    assert admin._notice_key("123") == "123"
    assert admin._notice_key("??") is None and admin._notice_key("@ab") is None


def test_notice_dry_preview_send_dedupe(people, capsys, monkeypatch):
    con, cfg, lst = people
    cmd = ["notice", "senate_note", "--to", lst, *PARAMS]
    push_only(con, con.execute("SELECT id FROM users WHERE tg_id = 13").fetchone()[0])  # @quiet blocked the bot, a live device takes it
    admin.main([*cmd, "--dry"])
    assert capsys.readouterr().out.strip() == "reachable 4, not reachable 0, not found 2"
    con.execute("DELETE FROM push_devices")  # no device either
    admin.main([*cmd, "--dry"])
    assert capsys.readouterr().out.strip() == "reachable 3, not reachable 1, not found 2"
    assert con.execute("SELECT COUNT(*) FROM bot_outbox").fetchone()[0] == 0

    admin.main(["notice", "senate_note", *PARAMS, "--preview", "@owner"])
    admin.main(["notice", "senate_note", *PARAMS, "--preview", "10"])  # a preview goes again
    assert capsys.readouterr().out.split("\n")[:2] == ["queued preview 1", "queued preview 1"]

    admin.main(cmd)
    out = capsys.readouterr().out.strip().split("\n")
    assert out[0] == "queued 3 (already queued 0), not reachable 1, not found 2"
    assert sorted(out[1:]) == ["not found ??", "not found @nobody_here", "not reachable @quiet"]
    admin.main(cmd)  # the same day again: nobody twice
    assert capsys.readouterr().out.startswith("queued 0 (already queued 3)")
    assert con.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'notice'").fetchone()[0] == 4

    messages, holds = [], {11: "ALPHA_ONE", 12: "taken_by_other"}  # 12 gave @betaTwo up and hasn't opened the app since
    monkeypatch.setattr(outbox_chores, "_chores", lambda *_: None)
    monkeypatch.setattr(outbox, "GAP", 0)

    def telegram(request):
        body = json.loads(request.content)
        if request.url.path.endswith("/getChat"):
            return httpx.Response(200, json={"ok": True, "result": {"id": body["chat_id"], "username": holds[body["chat_id"]]}})
        messages.append(body)
        return httpx.Response(200, json={"ok": True})

    async def send():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            await outbox.send_due(cfg, http)

    asyncio.run(send())
    assert sorted(m["chat_id"] for m in messages) == [10, 10, 11, 14]  # 14 is listed by ID: nothing to ask
    by = {m["chat_id"]: m for m in messages}
    assert by[14]["text"] == texts.bot_message("ru", "senate_note", place="room 204", contact="@senate_desk")[0]
    assert con.execute("SELECT b.error FROM bot_outbox b JOIN users u ON u.id = b.user_id WHERE u.tg_id = 12").fetchone()[0] == "username"
    assert "room 204" in by[11]["text"] and "@senate_desk" in by[11]["text"] and "reply_markup" not in by[11]


def test_notice_never_guesses_between_two_accounts(people, capsys, tmp_path):
    """A username given up and taken by someone else is on both rows: neither gets the note, the Telegram ID does it."""
    con, _, _ = people
    con.execute("INSERT INTO users (tg_id, tg_username, can_dm, created_at, seen_at) VALUES (15, 'gamma', 0, 0, 9)")
    lst = tmp_path / "two.txt"
    lst.write_text("@gamma\n15\n14\n", encoding="utf-8")
    admin.main(["notice", "senate_note", "--to", str(lst), *PARAMS])
    out = capsys.readouterr().out
    assert out.startswith("queued 1 (already queued 0), not reachable 1, not found 1") and "@gamma (several accounts" in out
    assert [r[0] for r in con.execute("SELECT u.tg_id FROM bot_outbox b JOIN users u ON u.id = b.user_id")] == [14]


@pytest.mark.parametrize("extra, why", [
    (["--param", "place=x"], "needs --param contact"),
    (["--dry"], "needs --param place"),
])
def test_notice_needs_its_fields(people, extra, why):
    _, _, lst = people
    with pytest.raises(SystemExit, match=why):
        admin.main(["notice", "senate_note", "--to", lst, *extra])


def test_notice_only_its_templates(people):
    _, _, lst = people
    with pytest.raises(SystemExit, match="template is one of"):
        admin.main(["notice", "welcome", "--to", lst, "--dry"])


def test_notice_templates_match_in_three_languages():
    for kind in texts.NOTICES:
        assert len({frozenset(__import__("re").findall(r"{(\w+)}", texts.BOT[lang][kind][0])) for lang in texts.BOT}) == 1
        assert all(texts.BOT[lang][kind][0].startswith("\U0001f48c") for lang in texts.BOT)
