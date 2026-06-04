"""Tests for LayoutAnalyzer — WeChat bubble detection."""

import numpy as np
from PIL import Image, ImageDraw
import pytest

from engine.layout_analyzer import LayoutAnalyzer, Side, Bubble


def make_wechat_mock(width=600, height=400, left_bubbles=0, right_bubbles=0):
    """Generate a mock WeChat chat screenshot with the requested bubbles.

    Args:
        width: Image width in pixels.
        height: Image height in pixels.
        left_bubbles: Number of left-side (white) chat bubbles to draw.
        right_bubbles: Number of right-side (green) chat bubbles to draw.

    Returns:
        PIL Image simulating a WeChat chat window.
    """
    img = Image.new("RGB", (width, height), (245, 245, 245))
    draw = ImageDraw.Draw(img)

    # Bottom input bar (white with gray border)
    bar_y = height - 60
    draw.rectangle(
        [(0, bar_y), (width - 1, height - 1)],
        fill=(255, 255, 255),
        outline=(200, 200, 200),
    )

    # LEFT bubbles: white rectangles with gray border, positioned on left side
    for i in range(left_bubbles):
        y = 30 + i * 80
        draw.rectangle(
            [(20, y), (220, y + 50)],
            fill=(255, 255, 255),
            outline=(200, 200, 200),
        )

    # RIGHT bubbles: green rectangles, positioned on right side
    for i in range(right_bubbles):
        y = 30 + i * 80
        draw.rectangle(
            [(380, y), (580, y + 50)],
            fill=(149, 236, 105),
            outline=(100, 180, 70),
        )

    return img


class TestLayoutAnalyzer:
    """Suite of tests for LayoutAnalyzer bubble detection."""

    def setup_method(self):
        self.analyzer = LayoutAnalyzer()

    def test_no_bubbles_returns_empty(self):
        """No bubbles on screen → detect_bubbles returns empty list."""
        img = make_wechat_mock(left_bubbles=0, right_bubbles=0)
        bubbles = self.analyzer.detect_bubbles(img)
        assert len(bubbles) == 0

    def test_detect_left_bubbles(self):
        """2 left-side white bubbles → 2 detected, side=LEFT."""
        img = make_wechat_mock(left_bubbles=2, right_bubbles=0)
        bubbles = self.analyzer.detect_bubbles(img)
        assert len(bubbles) == 2
        for b in bubbles:
            assert b.side == Side.LEFT

    def test_detect_right_bubbles(self):
        """2 right-side green bubbles → 2 detected, side=RIGHT."""
        img = make_wechat_mock(left_bubbles=0, right_bubbles=2)
        bubbles = self.analyzer.detect_bubbles(img)
        assert len(bubbles) == 2
        for b in bubbles:
            assert b.side == Side.RIGHT

    def test_detect_both_sides(self):
        """2 left + 2 right → 4 total bubbles detected."""
        img = make_wechat_mock(left_bubbles=2, right_bubbles=2)
        bubbles = self.analyzer.detect_bubbles(img)
        assert len(bubbles) == 4

    def test_filter_left_only(self):
        """side_filter=LEFT returns only left-side bubbles."""
        img = make_wechat_mock(left_bubbles=2, right_bubbles=2)
        bubbles = self.analyzer.detect_bubbles(img, side_filter=Side.LEFT)
        assert len(bubbles) == 2
        for b in bubbles:
            assert b.side == Side.LEFT

    def test_diff_returns_new_bubbles(self):
        """Old has 1 left, new has 3 left → diff returns exactly 2 new."""
        old = make_wechat_mock(left_bubbles=1, right_bubbles=0)
        new = make_wechat_mock(left_bubbles=3, right_bubbles=0)
        diff = self.analyzer.diff_bubbles(old, new, side_filter=Side.LEFT)
        assert len(diff) == 2

    def test_bubble_has_bbox(self):
        """Every bubble has a valid bbox with x2>x1 and y2>y1."""
        img = make_wechat_mock(left_bubbles=1, right_bubbles=1)
        bubbles = self.analyzer.detect_bubbles(img)
        for b in bubbles:
            x1, y1, x2, y2 = b.bbox
            assert x2 > x1
            assert y2 > y1

    def test_is_sticker_like(self):
        """Colorful image → True; plain uniform area → False."""
        # Colorful: random noise — high color and texture variance
        colorful = Image.fromarray(
            np.random.randint(0, 256, (50, 200, 3), dtype=np.uint8)
        )
        # Plain: uniform near-white — zero color/texture variance
        plain = Image.fromarray(
            np.full((50, 200, 3), 240, dtype=np.uint8)
        )
        assert self.analyzer.is_sticker_like(colorful) is True
        assert self.analyzer.is_sticker_like(plain) is False
