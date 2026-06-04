"""测试 CooldownManager 和 SentStickerCache"""
import time
import pytest
from engine.cooldown import SentStickerCache, CooldownManager


class TestSentStickerCache:
    def test_add_and_contains(self):
        cache = SentStickerCache()
        cache.add("abc123hash")
        assert cache.contains("abc123hash") is True

    def test_not_contains_unknown(self):
        cache = SentStickerCache()
        assert cache.contains("unknown") is False

    def test_clear(self):
        cache = SentStickerCache()
        cache.add("hash1")
        cache.clear()
        assert cache.contains("hash1") is False

    def test_add_multiple(self):
        cache = SentStickerCache()
        cache.add("h1")
        cache.add("h2")
        cache.add("h3")
        assert cache.contains("h1")
        assert cache.contains("h2")
        assert cache.contains("h3")
        assert len(cache) == 3

    def test_compute_phash_returns_string(self):
        from PIL import Image
        img = Image.new("RGB", (64, 64), color=(255, 0, 0))
        phash = SentStickerCache.compute_phash(img)
        assert isinstance(phash, str)
        assert len(phash) > 0

    def test_add_image_and_contains_image(self):
        from PIL import Image
        cache = SentStickerCache()
        img = Image.new("RGB", (64, 64), color=(255, 0, 0))
        cache.add_image(img)
        assert cache.contains_image(img) is True

    def test_contains_image_different_image(self):
        from PIL import Image
        import struct
        cache = SentStickerCache()
        # Use structurally different images — solid white vs. checkerboard pattern
        # (phash relies on DCT spatial structure, not just pixel color)
        img1 = Image.new("RGB", (64, 64), color=(255, 255, 255))
        # Create a checkerboard pattern that will differ in DCT AC coefficients
        pixels = bytearray()
        for y in range(64):
            for x in range(64):
                v = 255 if (x // 8 + y // 8) % 2 == 0 else 0
                pixels.extend([v, v, v])
        img2 = Image.frombytes("RGB", (64, 64), bytes(pixels))
        cache.add_image(img1)
        # Different spatial patterns should have different pHashes
        assert cache.contains_image(img2) is False


class TestCooldownManager:
    def test_initial_state_not_cooling(self):
        cm = CooldownManager(duration=1.0)
        assert cm.is_cooling() is False

    def test_start_cooldown(self):
        cm = CooldownManager(duration=1.0)
        cm.start()
        assert cm.is_cooling() is True

    def test_cooldown_expires(self):
        cm = CooldownManager(duration=0.1)
        cm.start()
        assert cm.is_cooling() is True
        time.sleep(0.15)
        assert cm.is_cooling() is False

    def test_double_start_restarts(self):
        cm = CooldownManager(duration=1.0)
        cm.start()
        time.sleep(0.01)
        cm.start()  # restart
        # 刚 restart，应该还在冷却中
        assert cm.is_cooling() is True
