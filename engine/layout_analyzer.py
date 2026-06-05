# -*- coding: utf-8 -*-
"""LayoutAnalyzer — 微信聊天窗口帧差分检测新表情包。

针对新版 PC 微信：表情包/贴图没有气泡，直接浮在聊天背景上。
本模块通过逐帧差分，在聊天区域的左半边检测新出现的中等尺寸图片区域。
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from enum import Enum
from typing import Optional

import numpy as np
from PIL import Image


class Side(Enum):
    """方向枚举。"""
    LEFT = "left"
    RIGHT = "right"


@dataclass
class Bubble:
    """检测到的内容区域。

    Attributes:
        bbox: (x1, y1, x2, y2) 边界框，约定 x2>x1, y2>y1。
        side: LEFT / RIGHT。
        is_sticker: 是否为图片/表情包（由 is_sticker_like 赋值）。
    """
    bbox: tuple[int, int, int, int]
    side: Side
    is_sticker: bool = False


class LayoutAnalyzer:
    """基于帧差分的微信聊天新表情包检测器。

    新版 PC 微信的贴图/表情包直接浮在聊天背景上，没有气泡包裹。
    因此采用更简单鲁棒的策略：

    1. 计算前后两帧的绝对像素差
    2. 限定感兴趣区域 (ROI)：聊天面板左侧区域（对方消息区）
    3. 找差值的连通分量
    4. 按尺寸和位置过滤：太小=文字，太大=全屏变化，靠右=自己发的
    5. 返回最新（最底部）的新区域

    这个策略不依赖背景色检测，在任意主题/暗黑模式下都能工作。
    """

    # ── 可调参数 ─────────────────────────────────────────────────

    # 帧差灰度阈值（0-255），超过此值视为"变化像素"
    DIFF_THRESHOLD: int = 25

    # 单帧检测：与背景色的色差阈值（低于帧差阈值，因为贴图边缘可能接近背景色）
    CONTENT_THRESHOLD: int = 18

    # 聊天区域 ROI（相对于整个窗口的比例）
    # x_start: 聊天面板左边界（MIN_HEIGHT=100 已过滤头像，可放宽）
    ROI_X_START: float = 0.30
    # x_end: 聊天面板右边界（覆盖双方消息区，不含滚动条/输入区边距）
    ROI_X_END: float = 0.85
    # x_mid: 聊天面板内左右分界（< x_mid = 对方, >= x_mid = 自己）
    ROI_X_MID: float = 0.52
    # y_start: 聊天上边界（跳过标题栏）
    ROI_Y_START: float = 0.08
    # y_end: 聊天下边界（跳过输入区域）
    ROI_Y_END: float = 0.82

    # 连通分量尺寸过滤 (像素)
    MIN_WIDTH: int = 60
    MIN_HEIGHT: int = 100
    MAX_WIDTH: int = 350
    MAX_HEIGHT: int = 350

    # 检测区最小像素宽度（窄窗口时自动扩展右边界，保证能容纳贴图）
    MIN_ROI_WIDTH: int = 200

    # ── 公开方法 ─────────────────────────────────────────────────

    def detect_bubbles(
        self,
        screenshot: Image.Image,
        side_filter: Optional[Side] = None,
    ) -> list[Bubble]:
        """单帧贴图检测：自动检测背景色，找与背景不同的贴图区域。

        不依赖帧差分，适合手动"识别当前表情包"场景。
        覆盖聊天区域左右两侧（对方+自己），MIN_HEIGHT=100 过滤头像。
        """
        img = np.array(screenshot.convert("RGB"))
        h, w = img.shape[:2]
        if h < 100 or w < 100:
            return []

        # 0. 自动检测背景色（取聊天区域中部的中位数色）
        ry1, ry2 = int(h * 0.15), int(h * 0.85)
        rx1, rx2 = int(w * 0.35), int(w * 0.50)
        roi = img[ry1:ry2, rx1:rx2]
        bg = np.median(roi.reshape(-1, 3), axis=0).astype(np.int16)

        # 1. 内容掩码：与背景色差异大的像素
        diff = np.abs(img.astype(np.int16) - bg)
        content = np.max(diff, axis=2) > self.CONTENT_THRESHOLD

        # 2. ROI 过滤：聊天区域左右两侧，保证最小宽度
        x_start = int(w * self.ROI_X_START)
        x_end = int(w * self.ROI_X_END)
        if x_end - x_start < self.MIN_ROI_WIDTH:
            x_end = min(w, x_start + self.MIN_ROI_WIDTH)
        y_start = int(h * self.ROI_Y_START)
        y_end = int(h * self.ROI_Y_END)

        roi_mask = np.zeros((h, w), dtype=bool)
        roi_mask[y_start:y_end, x_start:x_end] = True
        content = content & roi_mask

        # 3. 连通分量
        roi_h, roi_w = y_end - y_start, x_end - x_start
        regions = self._find_connected_regions(content, h, w)

        # 4. 过滤尺寸
        bubbles: list[Bubble] = []
        for (ry1, rx1, ry2, rx2) in regions:
            rw = rx2 - rx1
            rh = ry2 - ry1
            if rw < self.MIN_WIDTH or rh < self.MIN_HEIGHT:
                continue
            if rw > self.MAX_WIDTH or rh > self.MAX_HEIGHT:
                continue
            aspect = rw / max(rh, 1)
            if aspect < 0.3 or aspect > 3.0:
                continue

            # 膨胀 2px
            bx1 = max(0, rx1 - 2)
            by1 = max(0, ry1 - 2)
            bx2 = min(w, rx2 + 2)
            by2 = min(h, ry2 + 2)

            side = Side.LEFT if ((bx1 + bx2) / 2) < w * self.ROI_X_MID else Side.RIGHT
            bubbles.append(Bubble(bbox=(bx1, by1, bx2, by2), side=side))

        # 5. IoU 去重 + 排序
        bubbles = self._deduplicate_overlapping(bubbles)
        bubbles.sort(key=lambda b: b.bbox[1])

        if side_filter is not None:
            bubbles = [b for b in bubbles if b.side == side_filter]

        return bubbles

    def diff_bubbles(
        self,
        old_screenshot: Image.Image,
        new_screenshot: Image.Image,
        side_filter: Side = Side.LEFT,
    ) -> list[Bubble]:
        """比较前后两帧截图，返回对方侧新增的图片区域。

        Args:
            old_screenshot: 上一帧截图。
            new_screenshot: 当前帧截图。
            side_filter: 只关注 LEFT（对方）或 RIGHT（自己）。

        Returns:
            新增区域的 Bubble 列表，按 Y 坐标从上到下排序。
        """
        old_gray = np.array(old_screenshot.convert("L")).astype(np.float32)
        new_gray = np.array(new_screenshot.convert("L")).astype(np.float32)
        h, w = old_gray.shape

        if old_gray.shape != new_gray.shape:
            return []

        # 1. 帧差分
        diff = np.abs(new_gray - old_gray)
        changed = diff > self.DIFF_THRESHOLD

        # 2. ROI：聊天面板左侧（对方消息区域）
        x_start = int(w * self.ROI_X_START)
        x_mid = int(w * self.ROI_X_MID)
        y_start = int(h * self.ROI_Y_START)
        y_end = int(h * self.ROI_Y_END)

        # 根据 side_filter 限制水平范围
        if side_filter == Side.LEFT:
            x_end = x_mid
        else:
            x_start = x_mid
            x_end = w

        # 裁剪 ROI
        roi = changed[y_start:y_end, x_start:x_end]
        roi_h, roi_w = roi.shape

        # 3. 找连通分量
        regions = self._find_connected_regions(roi, roi_h, roi_w)

        # 4. 过滤尺寸，转换回全局坐标
        bubbles: list[Bubble] = []
        for (ry1, rx1, ry2, rx2) in regions:
            rw = rx2 - rx1
            rh = ry2 - ry1
            if rw < self.MIN_WIDTH or rh < self.MIN_HEIGHT:
                continue  # 太小（文字/光标）
            if rw > self.MAX_WIDTH or rh > self.MAX_HEIGHT:
                continue  # 太大（窗口变化/滚动）

            gx1 = rx1 + x_start
            gy1 = ry1 + y_start
            gx2 = rx2 + x_start
            gy2 = ry2 + y_start

            # 轻微膨胀确保完整（2px 而不是 4px，避免漏到侧边栏）
            pad = 2
            gx1 = max(0, gx1 - pad)
            gy1 = max(0, gy1 - pad)
            gx2 = min(w, gx2 + pad)
            gy2 = min(h, gy2 + pad)

            bubbles.append(Bubble(
                bbox=(gx1, gy1, gx2, gy2),
                side=side_filter if side_filter else Side.LEFT,
            ))

        # 5. IoU 去重
        bubbles = self._deduplicate_overlapping(bubbles)

        # 6. 按 Y 排序（新的在最下面）
        bubbles.sort(key=lambda b: b.bbox[1])

        return bubbles

    def extract_bubble_image(
        self, screenshot: Image.Image, bubble: Bubble
    ) -> Image.Image:
        """从截图中裁剪出指定气泡/贴图区域。"""
        return screenshot.crop(bubble.bbox)

    def is_sticker_like(self, image: Image.Image) -> bool:
        """判断裁剪区域是否为贴图/表情包（而非文字消息）。

        贴图特征：色彩丰富（方差大）、纹理复杂（Laplacian 方差大）。
        文字消息反之：大面积白色/绿色纯色、纹理简单。
        """
        img = np.array(image.convert("RGB"))
        if img.size == 0:
            return False

        h, w = img.shape[:2]
        if h < 40 or w < 40:
            return False

        color_variance = float(np.std(img))
        gray = np.mean(img, axis=2).astype(np.float64)
        texture_var = self._texture_variance(gray)

        # 贴图通常接近方形，文字气泡是扁的或细长的
        aspect = w / max(h, 1)
        if aspect < 0.4 or aspect > 2.5:
            return False

        # 贴图 vs 文字：贴图色彩+纹理都较高
        result = (color_variance > 15.0 and texture_var > 30.0)
        # 调试：打印前 10 次判定
        if not hasattr(self, '_debug_count'):
            self._debug_count = 0
        if self._debug_count < 10:
            self._debug_count += 1
            print(f"[贴图判定] 色差={color_variance:.1f} 纹理={texture_var:.1f} 宽高比={aspect:.1f} → {'✓贴图' if result else '✗非贴图'}")
        return result

    # ── 连通分量检测 ────────────────────────────────────────────

    @staticmethod
    def _find_connected_regions(
        mask: np.ndarray, h: int, w: int
    ) -> list[tuple[int, int, int, int]]:
        """在二值掩码中查找连通分量（BFS），返回 (y1, x1, y2, x2) 列表。"""
        visited = np.zeros((h, w), dtype=bool)
        regions: list[tuple[int, int, int, int]] = []

        # 采样扫描加速：间隔采样找到变化区域
        sample_step = 3
        for y in range(0, h, sample_step):
            for x in range(0, w, sample_step):
                if mask[y, x] and not visited[y, x]:
                    # BFS 扩展
                    q = deque([(y, x)])
                    visited[y, x] = True
                    min_y, max_y = y, y
                    min_x, max_x = x, x

                    while q:
                        cy, cx = q.popleft()
                        min_y = min(min_y, cy)
                        max_y = max(max_y, cy)
                        min_x = min(min_x, cx)
                        max_x = max(max_x, cx)

                        # 8-邻域
                        for dy in (-1, 0, 1):
                            ny = cy + dy
                            if ny < 0 or ny >= h:
                                continue
                            for dx in (-1, 0, 1):
                                if dy == 0 and dx == 0:
                                    continue
                                nx = cx + dx
                                if nx < 0 or nx >= w:
                                    continue
                                if mask[ny, nx] and not visited[ny, nx]:
                                    visited[ny, nx] = True
                                    q.append((ny, nx))

                    regions.append((min_y, min_x, max_y, max_x))

        return regions

    # ── 去重 ──────────────────────────────────────────────────────

    @staticmethod
    def _area(bbox: tuple[int, int, int, int]) -> float:
        return float((bbox[2] - bbox[0]) * (bbox[3] - bbox[1]))

    @staticmethod
    def _overlap(
        bbox1: tuple[int, int, int, int],
        bbox2: tuple[int, int, int, int],
    ) -> float:
        """计算两个边界框的 IoU。"""
        x1 = max(bbox1[0], bbox2[0])
        y1 = max(bbox1[1], bbox2[1])
        x2 = min(bbox1[2], bbox2[2])
        y2 = min(bbox1[3], bbox2[3])
        if x2 <= x1 or y2 <= y1:
            return 0.0
        inter = (x2 - x1) * (y2 - y1)
        a1 = LayoutAnalyzer._area(bbox1)
        a2 = LayoutAnalyzer._area(bbox2)
        union = a1 + a2 - inter
        return inter / union if union > 0 else 0.0

    @classmethod
    def _deduplicate_overlapping(
        cls, bubbles: list[Bubble], iou_threshold: float = 0.5
    ) -> list[Bubble]:
        """去除重叠的气泡，保留面积大的。"""
        if not bubbles:
            return []
        sorted_bubbles = sorted(bubbles, key=lambda b: cls._area(b.bbox), reverse=True)
        kept: list[Bubble] = []
        for b in sorted_bubbles:
            if not any(cls._overlap(b.bbox, k.bbox) > iou_threshold for k in kept):
                kept.append(b)
        return kept

    # ── 纹理检测 ─────────────────────────────────────────────────

    @staticmethod
    def _texture_variance(gray: np.ndarray) -> float:
        """灰度 Laplacian 方差，衡量纹理复杂度。"""
        if gray.shape[0] < 3 or gray.shape[1] < 3:
            return 0.0
        lap = (
            gray[2:, 1:-1]
            + gray[:-2, 1:-1]
            + gray[1:-1, 2:]
            + gray[1:-1, :-2]
            - 4.0 * gray[1:-1, 1:-1]
        )
        return float(np.var(lap))
