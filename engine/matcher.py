"""双区检索排序引擎 — 对抗区(图片驱动+情绪排序) + 相似区(图像检索)

架构：
  输入图片 → 图像编码 → 相似区检索(Similar zone)
           → 图像检索宽网 → 情绪文本重排序 → 对抗区(Aggressive zone)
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
        1. 相似区：图像编码检索，找视觉最相似的 top_k
        2. 对抗区：图像检索宽网(30个) → 用情绪文本重排序 → 返回 top_k
        3. 对抗区排除已在相似区的路径（相似区优先）
        4. 两区分别过滤已发送缓存和最低分数阈值

    对抗区不再用固定文本直接搜全库，而是先以输入图片为锚点找到
    视觉相近的候选池，再从中挑最"有攻击性"的——每次输入不同，
    对抗结果自然不同。
    """

    # 对抗区宽网候选数（先取这么多，再按情绪重排序）
    AGG_POOL_SIZE: int = 30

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
        # 缓存情绪文本嵌入（不随输入变化）
        self._emotion_embs: np.ndarray | None = None

    def match(
        self,
        query_image,
        top_k: int = 3,
        min_score: float = 0.3,
    ) -> MatchResult:
        """执行双区检索

        Args:
            query_image: 输入图片 (PIL Image)
            top_k: 每区返回的最多结果数
            min_score: 最低余弦相似度分数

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

        # ------ 2. Aggressive zone: 图像宽网 → 情绪重排序 ------
        # 2a. 先以图片向量检索宽网候选
        pool_size = min(self.AGG_POOL_SIZE, self._index.size)
        pool_scores, pool_indices = self._index.search(query_emb, pool_size)

        # 2b. 缓存情绪嵌入（只编码一次）
        if self._emotion_embs is None:
            self._emotion_embs = self._encoder.encode_texts(self._emotions)

        # 2c. 对每个候选计算"攻击性"得分 = max(与各情绪文本的相似度)
        agg_scored: list[tuple[str, float]] = []
        for score, idx in zip(pool_scores, pool_indices):
            path = self._index.get_path(int(idx))

            # 跳过相似区已有的、已发送的
            if path in similar_paths or self.sent_cache.contains(path):
                continue

            # 取候选向量，算与情绪文本的相似度
            try:
                cand_emb = self._index.reconstruct(int(idx))
            except RuntimeError:
                continue
            text_sims = np.dot(self._emotion_embs, cand_emb)
            agg_score = float(np.max(text_sims))

            if agg_score >= min_score:
                agg_scored.append((path, agg_score))

        # 2d. 按攻击性得分排序，取 top_k
        agg_scored.sort(key=lambda x: x[1], reverse=True)
        aggressive_paths = [p for p, _ in agg_scored[:top_k]]
        aggressive_scores = [s for _, s in agg_scored[:top_k]]

        aggressive = ZoneResult(
            stickers=aggressive_paths,
            scores=aggressive_scores,
        )

        return MatchResult(aggressive=aggressive, similar=similar)
