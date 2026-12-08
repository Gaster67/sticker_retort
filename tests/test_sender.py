# -*- coding: utf-8 -*-
"""测试 SendController 微信表情包发送"""

from __future__ import annotations
from pathlib import Path
from unittest.mock import MagicMock, patch, call

import pytest
import win32con
from pywintypes import error as Win32Error

from engine.sender import SendController, SendResult


class TestSendResult:
    """SendResult 枚举行为"""

    def test_ok_is_success(self):
        assert SendResult.OK.is_success is True

    def test_window_not_found_is_not_success(self):
        assert SendResult.WINDOW_NOT_FOUND.is_success is False

    def test_clipboard_failed_is_not_success(self):
        assert SendResult.CLIPBOARD_FAILED.is_success is False

    def test_max_retries_exceeded_is_not_success(self):
        assert SendResult.MAX_RETRIES_EXCEEDED.is_success is False


class TestSendController:
    """SendController 发送控制"""

    @pytest.fixture(autouse=True)
    def skip_windows_input_delays(self):
        with patch("engine.sender.time"):
            yield

    @pytest.fixture
    def sample_image_path(self, tmp_path: Path) -> Path:
        """创建测试用临时图片文件"""
        img_path = tmp_path / "test_sticker.png"
        from PIL import Image
        img = Image.new("RGB", (50, 50), color=(255, 0, 0))
        img.save(img_path)
        return img_path

    # ------------------------------------------------------------------
    # find_window
    # ------------------------------------------------------------------

    @patch("engine.sender.win32gui")
    def test_find_window_exact_match(self, mock_win32gui):
        """FindWindow 精确匹配返回句柄"""
        mock_win32gui.FindWindow.return_value = 0xABC123
        ctrl = SendController(window_title="微信")
        hwnd = ctrl.find_window()
        assert hwnd == 0xABC123
        mock_win32gui.FindWindow.assert_called_once_with(None, "微信")

    @patch("engine.sender.win32gui")
    def test_find_window_returns_none_when_not_found(self, mock_win32gui):
        """FindWindow=0 且 EnumWindows 不完全匹配 → None"""
        mock_win32gui.FindWindow.return_value = 0

        def enum_side_effect(callback, _):
            # 枚举两个不匹配的窗口
            callback(0x100, None)  # hwnd, _ — 这里只是触发回调用假数据
            callback(0x200, None)
            return None

        # EnumWindows 回调由 win32gui.EnumWindows 触发，这里模拟回调行为
        # 我们需要 mock EnumWindows 让它在调用时遍历假窗口列表
        # 窗口标题通过 GetWindowText 返回
        def fake_enum_proc(enum_callback, _):
            for hwnd, title in [(0x100, "其他窗口"), (0x200, "QQ")]:
                enum_callback(hwnd, title)
            return None

        mock_win32gui.EnumWindows.side_effect = fake_enum_proc
        mock_win32gui.GetWindowText.side_effect = lambda hwnd: {
            0x100: "其他窗口",
            0x200: "QQ",
        }.get(hwnd, "")

        ctrl = SendController(window_title="微信")
        hwnd = ctrl.find_window()
        assert hwnd is None

    @patch("engine.sender.win32gui")
    def test_find_window_partial_match(self, mock_win32gui):
        """EnumWindows 找到部分匹配如 '微信(3)' → 返回对应句柄"""
        mock_win32gui.FindWindow.return_value = 0

        def fake_enum_proc(enum_callback, _):
            for hwnd, title in [(0x100, "其他窗口"), (0x300, "微信(3)"), (0x200, "QQ")]:
                enum_callback(hwnd, title)
            return None

        mock_win32gui.EnumWindows.side_effect = fake_enum_proc
        mock_win32gui.GetWindowText.side_effect = lambda hwnd: {
            0x100: "其他窗口",
            0x300: "微信(3)",
            0x200: "QQ",
        }.get(hwnd, "")

        ctrl = SendController(window_title="微信")
        hwnd = ctrl.find_window()
        assert hwnd == 0x300

    # ------------------------------------------------------------------
    # send_image
    # ------------------------------------------------------------------

    @patch("engine.sender.win32gui")
    @patch("engine.sender.win32clipboard")
    @patch("engine.sender.pyautogui")
    @patch("engine.sender.Image")
    def test_send_window_not_found(
        self, mock_Image, mock_pyautogui, mock_clipboard, mock_win32gui,
        sample_image_path,
    ):
        """窗口未找到 → 返回 WINDOW_NOT_FOUND"""
        mock_win32gui.FindWindow.return_value = 0

        def fake_enum_proc(cb, _):
            return None
        mock_win32gui.EnumWindows.side_effect = fake_enum_proc

        ctrl = SendController(window_title="微信")
        result = ctrl.send_image(sample_image_path)
        assert result == SendResult.WINDOW_NOT_FOUND
        # 不应该继续执行设置前景、剪贴板等操作
        mock_win32gui.SetForegroundWindow.assert_not_called()
        mock_clipboard.OpenClipboard.assert_not_called()
        mock_pyautogui.hotkey.assert_not_called()

    @patch("engine.sender.win32gui")
    @patch("engine.sender.win32clipboard")
    @patch("engine.sender.pyautogui")
    @patch("engine.sender.Image")
    def test_send_success_path(
        self, mock_Image, mock_pyautogui, mock_clipboard, mock_win32gui,
        sample_image_path,
    ):
        """完整发送成功路径 → OK, 调用 Ctrl+V 和 Enter"""
        mock_win32gui.FindWindow.return_value = 0xABC123
        mock_win32gui.GetWindowText.return_value = "微信"
        mock_win32gui.GetForegroundWindow.return_value = 0xABC123

        # mock PIL Image.open
        mock_pil_img = MagicMock()
        mock_pil_img.convert.return_value = mock_pil_img
        mock_Image.open.return_value.__enter__.return_value = mock_pil_img

        ctrl = SendController(window_title="微信")
        result = ctrl.send_image(sample_image_path)

        assert result == SendResult.OK
        # 验证流程
        mock_win32gui.SetForegroundWindow.assert_called_once_with(0xABC123)
        mock_clipboard.OpenClipboard.assert_called_once_with(mock_win32gui.CreateWindow.return_value)
        mock_clipboard.EmptyClipboard.assert_called_once()
        mock_clipboard.SetClipboardData.assert_called_once()
        # 验证 Ctrl+V 和 Enter
        mock_pyautogui.hotkey.assert_any_call("ctrl", "v")
        mock_pyautogui.press.assert_any_call("enter")
        mock_clipboard.CloseClipboard.assert_called_once()
        mock_win32gui.DestroyWindow.assert_called_once_with(mock_win32gui.CreateWindow.return_value)

    @patch("engine.sender.win32gui")
    @patch("engine.sender.win32clipboard")
    @patch("engine.sender.pyautogui")
    @patch("engine.sender.Image")
    def test_clipboard_failure_triggers_retry(
        self, mock_Image, mock_pyautogui, mock_clipboard, mock_win32gui,
        sample_image_path,
    ):
        """剪贴板操作失败 → 重试, 仍然失败 → CLIPBOARD_FAILED"""
        mock_win32gui.FindWindow.return_value = 0xABC123
        mock_win32gui.GetWindowText.return_value = "微信"
        mock_win32gui.GetForegroundWindow.return_value = 0xABC123

        mock_pil_img = MagicMock()
        mock_pil_img.convert.return_value = mock_pil_img
        mock_Image.open.return_value.__enter__.return_value = mock_pil_img

        # 让 OpenClipboard 持续失败
        mock_clipboard.OpenClipboard.side_effect = Win32Error(5, "OpenClipboard", "clipboard busy")

        ctrl = SendController(window_title="微信", max_retries=2)
        result = ctrl.send_image(sample_image_path)

        assert result == SendResult.CLIPBOARD_FAILED
        # 应该重试了 max_retries 次 (2次)
        assert mock_clipboard.OpenClipboard.call_count == 2

    @patch("engine.sender.win32gui")
    @patch("engine.sender.win32clipboard")
    @patch("engine.sender.pyautogui")
    @patch("engine.sender.Image")
    def test_clipboard_recovers_on_retry(
        self, mock_Image, mock_pyautogui, mock_clipboard, mock_win32gui,
        sample_image_path,
    ):
        """剪贴板第一次失败, 重试成功 → OK"""
        mock_win32gui.FindWindow.return_value = 0xABC123
        mock_win32gui.GetWindowText.return_value = "微信"
        mock_win32gui.GetForegroundWindow.return_value = 0xABC123

        mock_pil_img = MagicMock()
        mock_pil_img.convert.return_value = mock_pil_img
        mock_Image.open.return_value.__enter__.return_value = mock_pil_img

        # 第一次失败, 第二次成功
        mock_clipboard.OpenClipboard.side_effect = [Win32Error(5, "OpenClipboard", "busy"), None]

        ctrl = SendController(window_title="微信", max_retries=2)
        result = ctrl.send_image(sample_image_path)

        assert result == SendResult.OK
        assert mock_clipboard.OpenClipboard.call_count == 2

    # ------------------------------------------------------------------
    # history
    # ------------------------------------------------------------------

    @patch("engine.sender.win32gui")
    @patch("engine.sender.win32clipboard")
    @patch("engine.sender.pyautogui")
    @patch("engine.sender.Image")
    def test_history_tracks_results(
        self, mock_Image, mock_pyautogui, mock_clipboard, mock_win32gui,
        sample_image_path,
    ):
        """多次发送 → history 正确记录每条结果"""
        mock_win32gui.FindWindow.return_value = 0xABC123
        mock_win32gui.GetWindowText.return_value = "微信"
        mock_win32gui.GetForegroundWindow.return_value = 0xABC123

        mock_pil_img = MagicMock()
        mock_pil_img.convert.return_value = mock_pil_img
        mock_Image.open.return_value.__enter__.return_value = mock_pil_img

        ctrl = SendController(window_title="微信", max_retries=1)

        # 第一次发送成功
        result1 = ctrl.send_image(sample_image_path)
        assert result1 == SendResult.OK

        # 第二次让 clipboard 失败
        mock_clipboard.OpenClipboard.side_effect = Win32Error(5, "OpenClipboard", "busy")
        result2 = ctrl.send_image(sample_image_path)
        assert result2 == SendResult.CLIPBOARD_FAILED

        # 验证历史
        assert len(ctrl.history) == 2
        assert ctrl.history[0] == SendResult.OK
        assert ctrl.history[1] == SendResult.CLIPBOARD_FAILED

    @patch("engine.sender.win32gui")
    @patch("engine.sender.win32clipboard")
    @patch("engine.sender.pyautogui")
    @patch("engine.sender.Image")
    def test_history_max_100(
        self, mock_Image, mock_pyautogui, mock_clipboard, mock_win32gui,
        sample_image_path,
    ):
        """history 超过 100 条时自动裁剪"""
        mock_win32gui.FindWindow.return_value = 0xABC123
        mock_win32gui.GetWindowText.return_value = "微信"
        mock_win32gui.GetForegroundWindow.return_value = 0xABC123
        mock_pil_img = MagicMock()
        mock_pil_img.convert.return_value = mock_pil_img
        mock_Image.open.return_value.__enter__.return_value = mock_pil_img

        ctrl = SendController(window_title="微信", max_retries=1)

        for _ in range(105):
            ctrl.send_image(sample_image_path)

        assert len(ctrl.history) == 100

    # ------------------------------------------------------------------
    # _copy_to_clipboard
    # ------------------------------------------------------------------

    @patch("engine.sender.win32gui")
    @patch("engine.sender.win32clipboard")
    @patch("engine.sender.pyautogui")
    @patch("engine.sender.Image")
    def test_copy_to_clipboard_converts_to_bmp(
        self, mock_Image, mock_pyautogui, mock_clipboard, mock_win32gui,
        sample_image_path,
    ):
        """_copy_to_clipboard 将 PIL Image 转 BMP 后通过 CF_DIB 设置"""
        mock_win32gui.FindWindow.return_value = 0xABC123
        mock_win32gui.GetWindowText.return_value = "微信"
        mock_win32gui.GetForegroundWindow.return_value = 0xABC123

        mock_pil_img = MagicMock()
        mock_pil_img.convert.return_value = mock_pil_img
        # simulate BytesIO output
        mock_pil_img.tobitmap.return_value = b"fake_bmp_data"
        mock_Image.open.return_value.__enter__.return_value = mock_pil_img

        ctrl = SendController(window_title="微信")
        ctrl.send_image(sample_image_path)

        # verify BMP conversion path
        mock_pil_img.convert.assert_called_once_with("RGB")
        mock_clipboard.SetClipboardData.assert_called_once()
        args, _ = mock_clipboard.SetClipboardData.call_args
        assert args[0] == win32con.CF_DIB

    @pytest.mark.parametrize(("foreground_windows", "expected", "pasted"), [
        ([20], SendResult.WINDOW_NOT_READY, False),
        ([10, 20], SendResult.WINDOW_NOT_READY, False),
        ([10, 10, 20], SendResult.FOCUS_LOST_AFTER_PASTE, True),
    ])
    def test_losing_focus_stops_input(self, sample_image_path, foreground_windows, expected, pasted):
        sender = SendController()
        with patch("engine.sender.win32gui") as gui, patch("engine.sender.pyautogui") as keyboard, \
             patch.object(sender, "_copy_to_clipboard"), patch.object(sender, "find_window") as find:
            gui.GetForegroundWindow.side_effect = foreground_windows
            assert sender.send_image(sample_image_path, hwnd=10) is expected
            find.assert_not_called()
            assert keyboard.hotkey.called is pasted
            keyboard.press.assert_not_called()
