"""双区检索排序引擎 — 对抗区(情感文本检索) + 相似区(图像检索)

架构：
  输入图片 → 图像编码 → 相似区检索(Similar zone)
           → 情感文本编码 → 对抗区检索(Aggressive zone)
           → 双区去重(相似区优先) → 过滤已发送缓存 → MatchResult
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from engine.cooldown import SentStickerCache


# ---------------------------------------------------------------------------
# 数据类
# ---------------------------------------------------------------------------

@dataclass
class ZoneResult:
    """单个检索区的结果"""
    stickers: list[str] = field(default_factory=list)
    scores: list[float] = field(default_factory=list)


@dataclass
class MatchResult:
    """双区检索最终结果"""
    aggressive: ZoneResult = field(default_factory=ZoneResult)
    similar: ZoneResult = field(default_factory=ZoneResult)

    @property
    def is_empty(self) -> bool:
        """两个区都没有结果时返回 True"""
        return (len(self.aggressive.stickers) == 0
                and len(self.similar.stickers) == 0)

    @property
    def all_paths(self) -> list[str]:
        """合并两区路径，对抗区在前、相似区在后，跨区去重(对抗区优先)"""
        seen = set(self.aggressive.stickers)
        result = list(self.aggressive.stickers)
        for p in self.similar.stickers:
            if p not in seen:
                result.append(p)
                seen.add(p)
        return result


# ---------------------------------------------------------------------------
# 匹配引擎
# ---------------------------------------------------------------------------

class MatchEngine:
    """双区检索排序引擎

    使用流程：
        1. 相似区：将输入图片编码后检索，找出视觉上最相似的表情包
        2. 对抗区：对多组情感文本分别编码检索，收集去重结果
        3. 对抗区排除已在相似区的路径（相似区优先）
        4. 两区分别过滤已发送缓存和最低分数阈值
    """

    def __init__(
        self,
        encoder,
        index,
        sent_cache: SentStickerCache,
        emotions: list[str] | None = None,
    ):
        self._encoder = encoder
        self._index = index
        self.sent_cache = sent_cache
        self._emotions = emotions or [
            "不屑", "反击", "嫌弃", "碾压", "嘲笑", "冷漠",
        ]

    def match(
        self,
        query_image,
        top_k: int = 3,
        min_score: float = 0.3,
    ) -> MatchResult:
        """执行双区检索

        Args:
            query_image: 输入图片 (PIL Image 或任意 encoder 支持的格式)
            top_k: 每个检索请求返回的最多结果数
            min_score: 最低余弦相似度分数(低于此值的被过滤)

        Returns:
            MatchResult 包含对抗区和相似区
        """
        # ------ 1. Similar zone: 图像编码 → 检索 → 过滤 ------
        query_emb = self._encoder.encode_image(query_image)
        sim_scores, sim_indices = self._index.search(query_emb, top_k)

        similar_paths: list[str] = []
        similar_scores: list[float] = []
        for score, idx in zip(sim_scores, sim_indices):
            path = self._index.get_path(int(idx))
            if score >= min_score and not self.sent_cache.contains(path):
                similar_paths.append(path)
                similar_scores.append(float(score))

        similar = ZoneResult(stickers=similar_paths, scores=similar_scores)

        # ------ 2. Aggressive zone: 情感文本编码 → 批量检索 → 收集去重 ------
        emotion_embs = self._encoder.encode_texts(self._emotions)
        agg_candidates: dict[str, float] = {}  # path -> 最高分数

        for emb in emotion_embs:
            agg_scores, agg_indices = self._index.search(emb, top_k)
            for score, idx in zip(agg_scores, agg_indices):
                path = self._index.get_path(int(idx))
                if path not in agg_candidates or score > agg_candidates[path]:
                    agg_candidates[path] = score

        # 过滤：剔除已发送、低分、以及相似区已存在的路径
        aggressive_paths: list[str] = []
        aggressive_scores: list[float] = []
        for path, score in agg_candidates.items():
            if (score >= min_score
                    and not self.sent_cache.contains(path)
                    and path not in similar_paths):
                aggressive_paths.append(path)
                aggressive_scores.append(float(score))

        aggressive = ZoneResult(
            stickers=aggressive_paths,
            scores=aggressive_scores,
        )

        return MatchResult(aggressive=aggressive, similar=similar)
