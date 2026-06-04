# -*- coding: utf-8 -*-
"""LayoutAnalyzer — 微信聊天气泡识别与区域提取。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

import numpy as np
from PIL import Image


class Side(Enum):
    """气泡方向枚举。"""
    LEFT = "left"
    RIGHT = "right"


@dataclass
class Bubble:
    """单个聊天气泡。

    Attributes:
        bbox: (x1, y1, x2, y2) 边界框，约定 x2>x1, y2>y1。
        side: 气泡方向 (LEFT / RIGHT)。
        is_sticker: 是否为图片/表情包（由 is_sticker_like 赋值）。
    """
    bbox: tuple[int, int, int, int]
    side: Side
    is_sticker: bool = False


class LayoutAnalyzer:
    """微信聊天截图气泡检测器。

    检测流程：
        1. 逐行扫描内容像素 → 分组为连续行带
        2. 对每个行带确定水平边界 → 剔除全宽元素（输入栏等）
        3. 按中线（图像宽度 45 %）分类左/右侧
        4. 垂直扩展至气泡实际边界
        5. IoU 去重（保留面积较大的）
        6. 按 Y 排序
        7. 可选 side_filter 过滤
    """

    # 聊天背景色 (RGB)
    BG_COLOR: np.ndarray = np.array([245, 245, 245])
    # 内容像素判别阈值 (任一通道差值 > 此值即视为内容)
    CONTENT_THRESHOLD: int = 15
    # 左右分类中线比例 (图像宽度的 45%)
    MIDLINE_RATIO: float = 0.45
    # 宽度过滤比 — 超过此比例视为全宽元素（输入栏等）
    MAX_WIDTH_RATIO: float = 0.80
    # 边缘扩展像素 — 在检测到的内容边界外额外扩大的范围
    EDGE_EXPAND: int = 5

    # ── 公开方法 ─────────────────────────────────────────────────

    def detect_bubbles(
        self,
        screenshot: Image.Image,
        side_filter: Optional[Side] = None,
    ) -> list[Bubble]:
        """检测截图中所有聊天气泡。

        Args:
            screenshot: 微信聊天截图 (PIL Image)。
            side_filter: 可选，只返回指定方向的气泡。

        Returns:
            按 Y 排序的 Bubble 列表。
        """
        img = np.array(screenshot.convert("RGB"))
        h, w = img.shape[:2]

        # 1. 建立内容像素掩码
        diff = np.abs(img.astype(np.int16) - self.BG_COLOR.astype(np.int16))
        content_mask = np.max(diff, axis=2) > self.CONTENT_THRESHOLD

        # 2. 找出有内容像素的行
        content_rows = np.any(content_mask, axis=1)

        # 3. 分组为连续行带
        bands = self._group_content_bands(content_rows, h)

        midline = w * self.MIDLINE_RATIO
        bubbles: list[Bubble] = []

        for y1, y2 in bands:
            # 4. 在水平方向上将每行带拆分为独立的列簇
            band_mask = content_mask[y1 : y2 + 1]
            col_has_content = np.any(band_mask, axis=0)

            # 分组连续列，形成独立的水平区域
            col_clusters = self._group_col_clusters(col_has_content)
            if not col_clusters:
                continue

            for x1, x2 in col_clusters:
                # 5. 剔除全宽元素（输入栏、系统提示等）
                if (x2 - x1) > w * self.MAX_WIDTH_RATIO:
                    continue

                # 6. 向外扩展以囊括完整气泡边界
                by1 = self._find_bubble_top(img, x1, x2, y1)
                by2 = self._find_bubble_bottom(img, x1, x2, y2)

                # 7. 左右分类
                center_x = (x1 + x2) / 2.0
                side = Side.LEFT if center_x < midline else Side.RIGHT

                bubbles.append(Bubble(bbox=(x1, by1, x2, by2), side=side))

        # 8. IoU 去重（保留面积较大的）
        bubbles = self._deduplicate_overlapping(bubbles)

        # 9. 按 Y 排序
        bubbles.sort(key=lambda b: b.bbox[1])

        # 10. side_filter
        if side_filter is not None:
            bubbles = [b for b in bubbles if b.side == side_filter]

        return bubbles

    def diff_bubbles(
        self,
        old_screenshot: Image.Image,
        new_screenshot: Image.Image,
        side_filter: Side = Side.LEFT,
    ) -> list[Bubble]:
        """比较两帧截图，返回 **新增** 的气泡（默认只关注左侧）。

        Args:
            old_screenshot: 旧帧截图。
            new_screenshot: 新帧截图。
            side_filter: 只考虑此方向的气泡。

        Returns:
            新出现（在旧帧中没有显著重叠）的气泡列表。
        """
        old_bubbles = self.detect_bubbles(old_screenshot, side_filter=side_filter)
        new_bubbles = self.detect_bubbles(new_screenshot, side_filter=side_filter)

        result: list[Bubble] = []
        for nb in new_bubbles:
            if not any(
                self._overlap(nb.bbox, ob.bbox) > 0.5 for ob in old_bubbles
            ):
                result.append(nb)
        return result

    def extract_bubble_image(
        self, screenshot: Image.Image, bubble: Bubble
    ) -> Image.Image:
        """从截图中裁剪出指定气泡区域。"""
        return screenshot.crop(bubble.bbox)

    def is_sticker_like(self, bubble_image: Image.Image) -> bool:
        """启发式判断气泡内是否为图片/表情包。

        同时满足以下条件则认为是贴图：
          - 色彩方差 (std) > 30
          - 纹理方差 (Laplacian 响应方差) > 40
        """
        img = np.array(bubble_image.convert("RGB"))
        if img.size == 0:
            return False

        # 色彩方差：所有像素值（展平后）的标准差
        color_variance = float(np.std(img))

        # 纹理方差：灰度 Laplacian 方差
        gray = np.mean(img, axis=2).astype(np.float64)
        texture_variance = self._texture_variance(gray)

        return color_variance > 30.0 and texture_variance > 40.0

    # ── 私有辅助方法 ──────────────────────────────────────────────

    @staticmethod
    def _group_content_bands(
        content_rows: np.ndarray, height: int
    ) -> list[tuple[int, int]]:
        """将 content_rows boolean 数组中的连续 True 行分组为 (y1, y2) 列表。"""
        bands: list[tuple[int, int]] = []
        in_band = False
        start = 0
        for y in range(height):
            if content_rows[y] and not in_band:
                start = y
                in_band = True
            elif not content_rows[y] and in_band:
                bands.append((start, y - 1))
                in_band = False
        if in_band:
            bands.append((start, height - 1))
        return bands

    @staticmethod
    def _group_col_clusters(
        col_mask: np.ndarray,
    ) -> list[tuple[int, int]]:
        """将列掩码中的连续 True 列分组为 (x1, x2) 列表。

        用于在同一行带内分离左右两侧的气泡。
        """
        clusters: list[tuple[int, int]] = []
        in_cluster = False
        start = 0
        for x in range(len(col_mask)):
            if col_mask[x] and not in_cluster:
                start = x
                in_cluster = True
            elif not col_mask[x] and in_cluster:
                clusters.append((start, x - 1))
                in_cluster = False
        if in_cluster:
            clusters.append((start, len(col_mask) - 1))
        return clusters

    def _find_bubble_top(
        self, img: np.ndarray, x1: int, x2: int, y: int
    ) -> int:
        """从当前行 y 向上扫描，找到气泡上边界。"""
        while y > 0:
            row = img[y - 1, x1 : x2 + 1]
            diff = np.max(
                np.abs(row.astype(np.int16) - self.BG_COLOR.astype(np.int16)),
                axis=1,
            )
            if np.any(diff > self.CONTENT_THRESHOLD):
                y -= 1
            else:
                break
        # 再向上额外扩展一点以包含可能的边框
        y = max(0, y - self.EDGE_EXPAND)
        return y

    def _find_bubble_bottom(
        self, img: np.ndarray, x1: int, x2: int, y: int
    ) -> int:
        """从当前行 y 向下扫描，找到气泡下边界。"""
        h = img.shape[0]
        while y < h - 1:
            row = img[y + 1, x1 : x2 + 1]
            diff = np.max(
                np.abs(row.astype(np.int16) - self.BG_COLOR.astype(np.int16)),
                axis=1,
            )
            if np.any(diff > self.CONTENT_THRESHOLD):
                y += 1
            else:
                break
        # 再向下额外扩展一点以包含可能的边框
        y = min(h - 1, y + self.EDGE_EXPAND)
        return y

    def _area(self, bbox: tuple[int, int, int, int]) -> float:
        """计算边界框面积。"""
        return float((bbox[2] - bbox[0]) * (bbox[3] - bbox[1]))

    def _overlap(
        self,
        bbox1: tuple[int, int, int, int],
        bbox2: tuple[int, int, int, int],
    ) -> float:
        """计算两个边界框的 IoU (Intersection over Union)。"""
        x1 = max(bbox1[0], bbox2[0])
        y1 = max(bbox1[1], bbox2[1])
        x2 = min(bbox1[2], bbox2[2])
        y2 = min(bbox1[3], bbox2[3])

        if x2 <= x1 or y2 <= y1:
            return 0.0

        intersection = (x2 - x1) * (y2 - y1)
        area1 = self._area(bbox1)
        area2 = self._area(bbox2)
        union = area1 + area2 - intersection
        return intersection / union if union > 0 else 0.0

    def _deduplicate_overlapping(
        self, bubbles: list[Bubble], iou_threshold: float = 0.5
    ) -> list[Bubble]:
        """去除显著重叠的气泡，保留面积较大的。"""
        if not bubbles:
            return []

        sorted_bubbles = sorted(
            bubbles, key=lambda b: self._area(b.bbox), reverse=True
        )
        kept: list[Bubble] = []
        for b in sorted_bubbles:
            if not any(
                self._overlap(b.bbox, k.bbox) > iou_threshold for k in kept
            ):
                kept.append(b)
        return kept

    def _texture_variance(self, gray: np.ndarray) -> float:
        """计算灰度图的纹理方差（Laplacian 响应方差）。"""
        if gray.shape[0] < 3 or gray.shape[1] < 3:
            return 0.0
        # 离散拉普拉斯: L(x,y) = I(x-1,y)+I(x+1,y)+I(x,y-1)+I(x,y+1) - 4*I(x,y)
        lap = (
            gray[2:, 1:-1]
            + gray[:-2, 1:-1]
            + gray[1:-1, 2:]
            + gray[1:-1, :-2]
            - 4.0 * gray[1:-1, 1:-1]
        )
        return float(np.var(lap))
