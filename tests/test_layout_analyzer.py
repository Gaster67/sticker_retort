"""Tests for LayoutAnalyzer — frame-differencing based detection."""

import numpy as np
from PIL import Image, ImageDraw
import pytest

from engine.layout_analyzer import LayoutAnalyzer, Side, Bubble


def make_frame(width=600, height=400):
    """Generate a base WeChat window frame (gray bg + bottom bar)."""
    img = Image.new("RGB", (width, height), (245, 245, 245))
    draw = ImageDraw.Draw(img)
    # Bottom input bar
    bar_y = height - 60
    draw.rectangle(
        [(0, bar_y), (width - 1, height - 1)],
        fill=(255, 255, 255),
        outline=(200, 200, 200),
    )
    return img


def add_left_region(img: Image.Image, x, y, w=80, h=80, color=(255, 0, 0)):
    """Draw a colored rectangle on the LEFT side (within ROI) to simulate a new sticker."""
    draw = ImageDraw.Draw(img)
    draw.rectangle([(x, y), (x + w, y + h)], fill=color)
    return img


class TestLayoutAnalyzer:

    def setup_method(self):
        self.analyzer = LayoutAnalyzer()

    # ── detect_bubbles (single-frame sticker detection) ─────────

    def test_detect_bubbles_finds_content(self):
        """在聊天区域画彩色区域 → 单帧检测应找到它。"""
        img = make_frame()
        add_left_region(img, x=230, y=150, w=80, h=100, color=(255, 100, 100))
        result = self.analyzer.detect_bubbles(img, side_filter=Side.LEFT)
        assert len(result) >= 1, f"单帧检测应找到彩色区域, got {len(result)}"

    def test_detect_bubbles_empty_frame(self):
        """空帧（全灰色背景）→ 不应检测到任何贴图。"""
        img = make_frame()
        result = self.analyzer.detect_bubbles(img, side_filter=Side.LEFT)
        assert len(result) == 0, f"空帧不应有贴图, got {len(result)}"

    # ── diff_bubbles (frame differencing) ────────────────────────

    def test_diff_no_change(self):
        """Two identical frames → no new regions."""
        old = make_frame()
        new = make_frame()
        result = self.analyzer.diff_bubbles(old, new, side_filter=Side.LEFT)
        assert len(result) == 0

    def test_diff_new_left_region(self):
        """Adding a colored rectangle on the LEFT side → detected as new region."""
        old = make_frame()
        new = make_frame()
        # Draw a sticker-like rectangle in the left ROI
        # ROI is: x in [0.36*w, 0.52*w], y in [0.08*h, 0.82*h]
        # For 600x400: x in [216, 312], y in [32, 328]
        add_left_region(new, x=230, y=100, w=80, h=100, color=(255, 100, 100))
        result = self.analyzer.diff_bubbles(old, new, side_filter=Side.LEFT)
        assert len(result) >= 1, f"Expected >=1 new region, got {len(result)}"
        assert result[0].side == Side.LEFT

    def test_diff_new_right_region_ignored(self):
        """Adding a region on the RIGHT side → ignored when filtering LEFT."""
        old = make_frame()
        new = make_frame()
        # Draw in right ROI (x > 0.52*w = 312 for 600px)
        add_left_region(new, x=400, y=100, w=80, h=80, color=(100, 255, 100))
        result = self.analyzer.diff_bubbles(old, new, side_filter=Side.LEFT)
        assert len(result) == 0

    def test_diff_multiple_new_regions(self):
        """Two new left-side regions → both detected."""
        old = make_frame()
        new = make_frame()
        add_left_region(new, x=230, y=80, w=70, h=100, color=(255, 0, 0))
        add_left_region(new, x=230, y=200, w=70, h=100, color=(0, 0, 255))
        result = self.analyzer.diff_bubbles(old, new, side_filter=Side.LEFT)
        assert len(result) == 2

    def test_diff_small_change_ignored(self):
        """Tiny change (like cursor blink) → filtered by min size."""
        old = make_frame()
        new = make_frame()
        add_left_region(new, x=230, y=150, w=10, h=10, color=(0, 0, 0))
        result = self.analyzer.diff_bubbles(old, new, side_filter=Side.LEFT)
        assert len(result) == 0

    # ── bbox ─────────────────────────────────────────────────────

    def test_diff_result_has_valid_bbox(self):
        """detected region has valid bbox."""
        old = make_frame()
        new = make_frame()
        add_left_region(new, x=230, y=100, w=80, h=100, color=(255, 100, 100))
        result = self.analyzer.diff_bubbles(old, new, side_filter=Side.LEFT)
        assert len(result) >= 1
        x1, y1, x2, y2 = result[0].bbox
        assert x2 > x1
        assert y2 > y1

    # ── is_sticker_like ──────────────────────────────────────────

    def test_is_sticker_like_colorful(self):
        """High-color-variance image → sticker-like."""
        img = Image.fromarray(
            np.random.randint(0, 256, (80, 80, 3), dtype=np.uint8)
        )
        assert self.analyzer.is_sticker_like(img) is True

    def test_is_sticker_like_plain(self):
        """Uniform solid-color region → not sticker-like."""
        img = Image.fromarray(
            np.full((80, 80, 3), 240, dtype=np.uint8)
        )
        assert self.analyzer.is_sticker_like(img) is False

    def test_is_sticker_like_small(self):
        """Too small → rejected."""
        img = Image.fromarray(
            np.random.randint(0, 256, (10, 10, 3), dtype=np.uint8)
        )
        assert self.analyzer.is_sticker_like(img) is False
