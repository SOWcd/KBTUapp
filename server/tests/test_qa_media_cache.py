from unittest.mock import Mock

from PIL import Image
import pytest

from tools import qa


EXTENSIONS = (".webp", ".t.webp", ".jpg")


def test_cached_seed_images_match_uncached_bytes_and_stay_isolated(tmp_path, monkeypatch):
    image = Image.linear_gradient("L").resize((96, 64)).convert("RGB")
    key = b"qa-photo-0"
    expected = qa.store_seed_image(image, key, tmp_path / "uncached")
    original = {ext: (tmp_path / "uncached" / f"{expected['path']}{ext}").read_bytes() for ext in EXTENSIONS}
    encode = Mock(wraps=qa.media.store)
    monkeypatch.setattr(qa.media, "store", encode)
    cache = tmp_path / "cache"

    # A cold cache and a hit give the exact original files and metadata, in separate test directories.
    for name in ("first", "second"):
        assert qa.store_seed_image(image, key, tmp_path / name, cache) == expected
        for ext in EXTENSIONS:
            assert (tmp_path / name / f"{expected['path']}{ext}").read_bytes() == original[ext]
    assert encode.call_count == 1

    # Replacing or deleting one test's media cannot change the cache or a later test's copies.
    for ext in EXTENSIONS:
        path = tmp_path / "first" / f"{expected['path']}{ext}"
        path.write_bytes(b"changed by a test")
        path.unlink()
    assert qa.store_seed_image(image, key, tmp_path / "third", cache) == expected
    for ext in EXTENSIONS:
        for name in ("cache", "second", "third"):
            assert (tmp_path / name / f"{expected['path']}{ext}").read_bytes() == original[ext]
    assert encode.call_count == 1

    # Different synthetic pictures have independent entries, even in the same worker.
    other = qa.store_seed_image(image, b"qa-gallery-0", tmp_path / "third", cache)
    assert other["path"] != expected["path"]
    assert encode.call_count == 2


def test_seed_images_without_a_cache_keep_using_the_encoder(tmp_path, monkeypatch):
    encode = Mock(wraps=qa.media.store)
    monkeypatch.setattr(qa.media, "store", encode)
    for name in ("first", "second"):
        qa.store_seed_image(Image.new("RGB", (16, 16), "red"), b"qa-photo-0", tmp_path / name)
    assert encode.call_count == 2


def test_failed_encoding_is_not_published_in_the_cache(tmp_path, monkeypatch):
    image = Image.new("RGB", (16, 16), "blue")
    key, cache = b"qa-photo-0", tmp_path / "cache"
    store = qa.media.store

    def interrupted(im, data, root):
        store(im, data, root)
        raise OSError("interrupted before publishing the cache entry")

    monkeypatch.setattr(qa.media, "store", interrupted)
    with pytest.raises(OSError, match="interrupted"):
        qa.store_seed_image(image, key, tmp_path / "first", cache)
    assert not (cache / f"{key.hex()}.json").exists()

    encode = Mock(wraps=store)
    monkeypatch.setattr(qa.media, "store", encode)
    saved = qa.store_seed_image(image, key, tmp_path / "second", cache)
    assert encode.call_count == 1
    for ext in EXTENSIONS:
        assert (tmp_path / "second" / f"{saved['path']}{ext}").is_file()
