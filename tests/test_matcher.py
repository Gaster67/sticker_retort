"""测试 MatchEngine 双区检索排序"""
import numpy as np
import pytest
from engine.matcher import MatchEngine, MatchResult, ZoneResult
from engine.cooldown import SentStickerCache


class FakeEncoder:
    dim = 512

    @staticmethod
    def _normalize(v: np.ndarray) -> np.ndarray:
        """L2 归一化，模拟 CLIP 输出。"""
        if v.ndim == 1:
            return (v / (np.linalg.norm(v) + 1e-8)).astype(np.float32)
        norms = np.linalg.norm(v, axis=1, keepdims=True) + 1e-8
        return (v / norms).astype(np.float32)

    def encode_image(self, img):
        return self._normalize(np.random.randn(512).astype(np.float32))

    def encode_texts(self, texts):
        return self._normalize(np.random.randn(len(texts), 512).astype(np.float32))


class FakeIndex:
    def __init__(self, n=10):
        self._n = n
        self._paths = [f"/fake/sticker_{i}.png" for i in range(n)]
        # 预生成向量供 reconstruct 使用（归一化，模拟 CLIP 输出）
        raw = np.random.randn(n, 512).astype(np.float32)
        norms = np.linalg.norm(raw, axis=1, keepdims=True) + 1e-8
        self._vecs = (raw / norms).astype(np.float32)

    @property
    def size(self):
        return self._n

    def search(self, query, k=3):
        k = min(k, self._n)
        indices = np.random.choice(self._n, k, replace=False)
        scores = np.random.uniform(0.3, 0.9, len(indices)).astype(np.float32)
        return scores, indices

    def get_path(self, idx):
        return self._paths[idx]

    def reconstruct(self, idx):
        return self._vecs[int(idx)]


class TestMatchResult:
    """MatchResult 数据类本身的行为"""

    def test_empty_result(self):
        empty = MatchResult()
        assert empty.is_empty
        assert empty.all_paths == []

        # 显式传入空区
        empty2 = MatchResult(
            aggressive=ZoneResult(stickers=[], scores=[]),
            similar=ZoneResult(stickers=[], scores=[]),
        )
        assert empty2.is_empty
        assert empty2.all_paths == []

    def test_all_paths_order_aggressive_first_then_similar(self):
        result = MatchResult(
            aggressive=ZoneResult(
                stickers=["/agg/1.png", "/agg/2.png"],
                scores=[0.9, 0.8],
            ),
            similar=ZoneResult(
                stickers=["/sim/1.png"],
                scores=[0.7],
            ),
        )
        assert result.all_paths == ["/agg/1.png", "/agg/2.png", "/sim/1.png"]

    def test_all_paths_no_duplicates(self):
        """即使 aggressive 和 similar 有重叠，all_paths 应去重保留 aggressive 优先"""
        result = MatchResult(
            aggressive=ZoneResult(
                stickers=["/same.png", "/agg.png"],
                scores=[0.9, 0.8],
            ),
            similar=ZoneResult(
                stickers=["/same.png", "/sim.png"],
                scores=[0.7, 0.6],
            ),
        )
        # /same.png 已出现在 aggressive，所以 similar 的 /same.png 被去重
        assert result.all_paths == ["/same.png", "/agg.png", "/sim.png"]

    def test_is_empty_only_when_both_zones_empty(self):
        """只要一个区非空，is_empty 应为 False"""
        only_agg = MatchResult(
            aggressive=ZoneResult(stickers=["/a.png"], scores=[0.9]),
        )
        assert not only_agg.is_empty

        only_sim = MatchResult(
            similar=ZoneResult(stickers=["/s.png"], scores=[0.9]),
        )
        assert not only_sim.is_empty

    def test_partial_zone_empty(self):
        """部分区为空时的 all_paths"""
        result = MatchResult(
            aggressive=ZoneResult(stickers=["/a.png"], scores=[0.9]),
        )
        assert result.all_paths == ["/a.png"]


class TestMatchEngine:
    """MatchEngine 匹配行为"""

    def test_match_returns_double_zone(self):
        """match() 返回带两个区的 MatchResult，各自为 ZoneResult"""
        engine = MatchEngine(FakeEncoder(), FakeIndex(n=20), SentStickerCache())
        result = engine.match("fake_image")
        assert isinstance(result, MatchResult)
        assert isinstance(result.aggressive, ZoneResult)
        assert isinstance(result.similar, ZoneResult)
        # 每区 sticks 与 scores 长度一致
        assert len(result.aggressive.stickers) == len(result.aggressive.scores)
        assert len(result.similar.stickers) == len(result.similar.scores)
        # 相似区每次检索最多 top_k=3 项
        assert len(result.similar.stickers) <= 3
        # 默认 min_score=0.3，scores 范围 0.3~0.9，应都有结果
        assert not result.is_empty

    def test_match_filters_below_threshold(self):
        """min_score=0.99 过滤掉所有随机分数(0.3~0.9) → is_empty"""
        engine = MatchEngine(FakeEncoder(), FakeIndex(n=10), SentStickerCache())
        result = engine.match("fake_image", min_score=0.99)
        assert result.is_empty
        assert result.all_paths == []

    def test_match_excludes_sent_cache(self):
        """将索引中所有路径加入 sent_cache → 全部被过滤 → is_empty"""
        encoder = FakeEncoder()
        index = FakeIndex(n=5)
        cache = SentStickerCache()
        engine = MatchEngine(encoder, index, cache)
        for path in index._paths:
            cache.add(path)
        result = engine.match("fake_image", min_score=0.0)
        assert result.is_empty

    def test_match_no_duplicates_between_zones(self):
        """all_paths 中 aggressive 和 similar 之间无重复"""
        engine = MatchEngine(FakeEncoder(), FakeIndex(n=10), SentStickerCache())
        result = engine.match("fake_image", min_score=0.0)
        all_paths = result.all_paths
        assert len(all_paths) == len(set(all_paths))

    def test_match_result_all_paths_order(self):
        """all_paths 中 aggressive 路径排在 similar 之前"""
        engine = MatchEngine(FakeEncoder(), FakeIndex(n=30), SentStickerCache())
        result = engine.match("fake_image", min_score=0.0)
        all_paths = result.all_paths
        n_agg = len(result.aggressive.stickers)
        # 前 n_agg 个应为 aggressive 路径
        if n_agg > 0:
            assert all_paths[:n_agg] == result.aggressive.stickers
        # 剩余应为 similar 中不在 aggressive 中的路径
        remaining = all_paths[n_agg:]
        expected_sim = [p for p in result.similar.stickers if p not in result.aggressive.stickers]
        assert remaining == expected_sim
