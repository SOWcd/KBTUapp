"""Bot buttons' colours (Bot API "style"), set once in bot._tg for every keyboard the bot sends."""
import asyncio

from kbtu import bot

APP = "https://t.me/KBTUappBot?startapp=ev_1"


def styles(keyboard):
    return [[b.get("style") for b in row] for row in bot.paint(keyboard)]


def test_the_way_in_is_primary_and_only_the_first():
    assert styles([[{"text": "a", "url": APP}], [{"text": "b", "url": "https://t.me/someone"}]]) == [["primary"], [None]]
    share = {"text": "s", "switch_inline_query_chosen_chat": {"query": "sh_x"}}
    assert styles([[share]]) == [["primary"]]
    # a broadcast: its link blue, the votes and the mute row as they were
    assert styles([[{"text": "w", "url": APP}], [{"text": "+", "callback_data": "bv:1:x"}, {"text": "-", "callback_data": "bv:0:x"}],
                   [{"text": "off", "callback_data": "nf:off:news:0123456789abcdef:" + "0" * 20}]]) == [["primary"], [None, None], [None]]


def test_taps_by_their_meaning():
    tap = lambda data: styles([[{"text": "t", "callback_data": data}]])[0][0]  # noqa: E731
    assert tap("wl:" + "A" * 43) == "success"          # confirm my sign-in
    assert tap("ct:5:0a1b2c3d:y") == "success"         # accept a contact
    assert tap("ct:5:0a1b2c3d:n") == "danger"          # decline it
    assert tap("ee:7:y") == "success"                  # yes, it ended
    assert tap("ee:7:n") is None                       # still on: not a refusal
    for neutral in ("fw:3", "rc:4", "bv:1:x", "nf:undo:news:0123456789abcdef:" + "0" * 20):
        assert tap(neutral) is None
    # a callback row before a link: the link is still the way in
    assert styles([[{"text": "y", "callback_data": "ct:1:aa:y"}, {"text": "n", "callback_data": "ct:1:aa:n"}], [{"text": "a", "url": APP}]]) \
        == [["success", "danger"], ["primary"]]


def test_styled_bodies_and_a_kept_style():
    kept = [[{"text": "a", "url": APP, "style": "danger"}]]
    assert bot.paint(kept) == kept                     # Telegram's own keyboard sent back in an edit
    body = {"chat_id": 1, "text": "x", "reply_markup": {"inline_keyboard": [[{"text": "a", "url": APP}]]}}
    out = bot.styled(body)
    assert out["reply_markup"]["inline_keyboard"][0][0]["style"] == "primary"
    assert "style" not in body["reply_markup"]["inline_keyboard"][0][0]  # the caller's body untouched
    card = {"type": "article", "id": "1", "reply_markup": {"inline_keyboard": [[{"text": "a", "url": APP}]]}}
    assert bot.styled({"inline_query_id": "q", "results": [card]})["results"][0]["reply_markup"]["inline_keyboard"][0][0]["style"] == "primary"
    assert bot.styled({"user_id": 1, "result": card})["result"]["reply_markup"]["inline_keyboard"][0][0]["style"] == "primary"
    for bare in ({"chat_id": 1, "text": "x"}, {"chat_id": 1, "reply_markup": {"inline_keyboard": []}}, {"chat_id": 1, "reply_markup": "{}"}):
        assert bot.styled(bare) == bare


def test_tg_sends_the_styles():
    sent = []

    class Http:
        async def post(self, url, json):
            sent.append(json)

            class R:
                status_code = 200
            return R()
    body = {"chat_id": 1, "text": "x", "reply_markup": {"inline_keyboard": [[{"text": "a", "url": APP}]]}}
    asyncio.run(bot._tg(type("Cfg", (), {"bot_token": "t"})(), Http(), "sendMessage", body))
    assert sent[0]["reply_markup"]["inline_keyboard"][0][0]["style"] == "primary"
