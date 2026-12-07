"""auth.check_widget, the legacy Telegram Login Widget proof (web sign-in, linking Telegram to an Apple account): every
way a forged, stale or malformed callback is refused before or at the signature, and what a good one returns."""
from __future__ import annotations

import hashlib
import hmac

import pytest

from kbtu import auth
from test_core import BOT

NOW = 1_800_000_000


def _signed(token: str = BOT, **fields) -> dict:
    data = {"id": 715, "first_name": "Test", "auth_date": NOW, **fields}
    check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    return {**data, "hash": hmac.new(hashlib.sha256(token.encode()).digest(), check.encode(), hashlib.sha256).hexdigest()}


def test_a_good_proof_comes_back_with_integer_ids():
    got = auth.check_widget(_signed(username="tester", photo_url="https://t.me/i/u.jpg"), BOT, NOW)
    assert got is not None and got["id"] == 715 and got["auth_date"] == NOW and got["username"] == "tester"
    # the ids as strings, as a form post would send them, sign the same text
    as_text = _signed(id="715", auth_date=str(NOW))
    assert auth.check_widget(as_text, BOT, NOW) == {**as_text, "id": 715, "auth_date": NOW}


@pytest.mark.parametrize("token", ["", "123", "0:" + "a" * 32, "123:short", "123:" + "a" * 31, "123:" + "a" * 32 + "!"])
def test_a_malformed_bot_token_verifies_nothing(token):
    """Signed with that very token, so only the token's own shape refuses it."""
    assert auth.check_widget(_signed(token), token, NOW) is None


def test_a_field_outside_the_widgets_is_refused():
    assert auth.check_widget(_signed(is_admin=True), BOT, NOW) is None
    assert auth.check_widget(_signed(lang="en"), BOT, NOW) is None


@pytest.mark.parametrize("fields", [
    {"first_name": "Te\nst"},            # a line break would forge another "key=value" line of the checked text
    {"last_name": "x\r"},
    {"first_name": 5},                   # only id and auth_date may be numbers
    {"id": True},                        # a bool is no integer here
    {"id": 7.0},
    {"username": None},
    {"photo_url": ["https://t.me/i/u.jpg"]},
])
def test_values_of_the_wrong_kind_are_refused(fields):
    assert auth.check_widget(_signed(**fields), BOT, NOW) is None


@pytest.mark.parametrize("digest", [None, 5, "", "A" * 64, "g" * 64, "a" * 63, "a" * 65])
def test_the_hash_must_be_64_lowercase_hex(digest):
    data = _signed()
    if digest is None:
        del data["hash"]
    else:
        data["hash"] = digest
    assert auth.check_widget(data, BOT, NOW) is None


@pytest.mark.parametrize("fields", [{"id": 0}, {"id": "0715"}, {"id": "-5"}, {"id": "1" * 17}, {"id": "7a"},
                                    {"auth_date": "1" * 13}, {"auth_date": "-1"}, {"auth_date": ""}])
def test_ids_and_dates_out_of_shape_are_refused(fields):
    """Signed correctly: the shape check alone refuses them."""
    assert auth.check_widget(_signed(**fields), BOT, NOW) is None


def test_a_missing_id_or_date_is_refused():
    for key in ("id", "auth_date"):
        data = {k: v for k, v in _signed().items() if k not in (key, "hash")}
        check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
        data["hash"] = hmac.new(hashlib.sha256(BOT.encode()).digest(), check.encode(), hashlib.sha256).hexdigest()
        assert auth.check_widget(data, BOT, NOW) is None


def test_the_age_window():
    data = _signed()
    assert auth.check_widget(data, BOT, NOW + auth.WIDGET_MAX_AGE - 1) is not None
    assert auth.check_widget(data, BOT, NOW + auth.WIDGET_MAX_AGE) is None    # too old
    assert auth.check_widget(data, BOT, NOW - 30) is not None                 # a client clock a little ahead
    assert auth.check_widget(data, BOT, NOW - 31) is None                     # from the future


def test_a_name_that_cannot_be_encoded_is_refused_not_raised():
    """A lone surrogate survives JSON decoding but not UTF-8: no 500, just no sign-in."""
    data = {**_signed(), "first_name": "\ud800"}
    assert auth.check_widget(data, BOT, NOW) is None


def test_a_changed_value_or_another_bots_proof_is_refused():
    assert auth.check_widget({**_signed(), "first_name": "Changed"}, BOT, NOW) is None
    assert auth.check_widget({**_signed(), "id": 716}, BOT, NOW) is None
    other = "456:" + "z" * 36
    assert auth.check_widget(_signed(other), BOT, NOW) is None
    assert auth.check_widget(_signed(other), other, NOW) is not None
