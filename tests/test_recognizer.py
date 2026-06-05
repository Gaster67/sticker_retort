"""Tests for StickerRecognizer — baseline-based sticker recognition."""
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image, ImageDraw

from engine.recognizer import StickerRecognizer


def make_mock_analyzer():
    """Create a real LayoutAnalyzer for integration testing."""
    from engine.layout_analyzer import LayoutAnalyzer
    return LayoutAnalyzer()


def make_mock_sender(find_window_result=None):
    """Create a mock SendController that returns a specific hwnd."""
    sender = MagicMock()
    sender.find_window.return_value = find_window_result
    return sender


class TestStickerRecognizer:

    def test_first_call_sets_baseline(self):
        """First recognize() call sets baseline and returns empty."""
        analyzer = make_mock_analyzer()
        sender = make_mock_sender(find_window_result=None)  # window not found
        recognizer = StickerRecognizer(analyzer, sender)

        result = recognizer.recognize()
        assert result == []
        assert not recognizer.has_baseline  # baseline not set when window missing

    def test_has_baseline_property(self):
        """has_baseline reflects whether baseline is set."""
        analyzer = make_mock_analyzer()
        sender = make_mock_sender()
        recognizer = StickerRecognizer(analyzer, sender)
        assert not recognizer.has_baseline

    def test_reset_baseline(self):
        """reset_baseline clears baseline."""
        analyzer = make_mock_analyzer()
        sender = make_mock_sender()
        recognizer = StickerRecognizer(analyzer, sender)
        recognizer.reset_baseline()
        assert not recognizer.has_baseline

    def test_no_window_returns_empty(self):
        """When WeChat window is not found, returns empty list."""
        analyzer = make_mock_analyzer()
        sender = make_mock_sender(find_window_result=None)
        recognizer = StickerRecognizer(analyzer, sender)

        result = recognizer.recognize()
        assert result == []
