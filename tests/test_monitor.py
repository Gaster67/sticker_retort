"""Tests for MonitorLoop — state machine-driven screenshot monitor."""
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

from engine.monitor import MonitorLoop, MonitorState


@pytest.fixture
def mock_deps():
    """Create fully mocked dependencies for MonitorLoop."""
    layout_analyzer = MagicMock()
    matcher = MagicMock()
    sender = MagicMock()
    cooldown = MagicMock()
    sent_cache = MagicMock()
    return layout_analyzer, matcher, sender, cooldown, sent_cache


@pytest.fixture
def loop(mock_deps):
    """Create a MonitorLoop with all mock dependencies."""
    layout_analyzer, matcher, sender, cooldown, sent_cache = mock_deps
    return MonitorLoop(
        layout_analyzer=layout_analyzer,
        matcher=matcher,
        sender=sender,
        cooldown=cooldown,
        sent_cache=sent_cache,
    )


class TestMonitorLoop:
    """MonitorLoop state machine tests."""

    def test_initial_state_is_idle(self, loop):
        """A new MonitorLoop starts in IDLE state."""
        assert loop.state == MonitorState.IDLE

    def test_mode_switching(self, loop):
        """Mode setter accepts 'manual' and 'auto', rejects other values."""
        assert loop.mode == "manual"
        loop.mode = "auto"
        assert loop.mode == "auto"
        loop.mode = "manual"
        assert loop.mode == "manual"
        with pytest.raises(ValueError, match="mode must be 'manual' or 'auto'"):
            loop.mode = "invalid"

    def test_cooldown_blocks_idle(self, loop, mock_deps):
        """When cooldown.is_cooling() is True, IDLE transitions to COOLDOWN."""
        _, _, _, cooldown, _ = mock_deps
        cooldown.is_cooling.return_value = True

        loop._tick_idle()

        assert loop.state == MonitorState.COOLDOWN

    def test_idle_without_window(self, loop, mock_deps):
        """When sender.find_window returns None, IDLE stays IDLE."""
        _, _, sender, cooldown, _ = mock_deps
        cooldown.is_cooling.return_value = False
        sender.find_window.return_value = None

        loop._tick_idle()

        assert loop.state == MonitorState.IDLE

    def test_match_produces_result(self, loop, mock_deps):
        """In MATCH state, matcher.match is called and result is accessible."""
        _, matcher, _, _, _ = mock_deps
        match_result = MagicMock()
        match_result.is_empty = False
        match_result.all_paths = ["sticker1.png", "sticker2.png"]
        matcher.match.return_value = match_result

        # Set up MATCH state
        loop._state = MonitorState.MATCH
        loop._current_query_image = Image.new("RGB", (10, 10))
        on_match_ready = MagicMock()
        loop._on_match_ready = on_match_ready

        loop._tick_match()

        # Should transition to AWAIT and call callback
        assert loop.state == MonitorState.AWAIT
        on_match_ready.assert_called_once()

        # Result should be consumable
        result, query = loop.consume_result()
        assert result is match_result
        assert query is not None

        # Second consume should return None
        result2, query2 = loop.consume_result()
        assert result2 is None
        assert query2 is None

    def test_auto_mode_skips_await(self, loop, mock_deps):
        """In auto mode, after match the state goes to SEND, not AWAIT."""
        _, matcher, _, _, _ = mock_deps
        match_result = MagicMock()
        match_result.is_empty = False
        match_result.all_paths = ["auto_sticker.png"]
        matcher.match.return_value = match_result

        loop._mode = "auto"
        loop._state = MonitorState.MATCH
        loop._current_query_image = Image.new("RGB", (10, 10))

        loop._tick_match()

        # Should skip AWAIT and go straight to SEND
        assert loop.state == MonitorState.SEND
        assert loop._send_path == "auto_sticker.png"

        # Should NOT have called on_match_ready (None in this test)
        # and NOT be in AWAIT state

    def test_on_user_click_sends_and_cools(self, loop, mock_deps):
        """on_user_click triggers send, cache update, and cooldown."""
        _, _, sender, cooldown, sent_cache = mock_deps

        loop._state = MonitorState.AWAIT
        loop.on_user_click("/path/to/sticker.png")

        assert loop.state == MonitorState.COOLDOWN
        sender.send_image.assert_called_once()
        sent_cache.add.assert_called_once_with("/path/to/sticker.png")
        cooldown.start.assert_called_once()

    def test_on_user_dismiss_returns_to_idle(self, loop):
        """on_user_dismiss goes back to IDLE and clears pending result."""
        loop._state = MonitorState.AWAIT
        loop._pending_result = MagicMock()
        loop._pending_query = Image.new("RGB", (10, 10))

        loop.on_user_dismiss()

        assert loop.state == MonitorState.IDLE
        # Pending result should be cleared
        result, query = loop.consume_result()
        assert result is None
        assert query is None
