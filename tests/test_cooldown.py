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
        assert len(cache._cache) == 3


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
