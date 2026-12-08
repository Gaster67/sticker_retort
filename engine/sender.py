"""SendController — 模拟 Windows 输入发送表情包

通过 Win32 API 找到微信窗口, 将图片复制到剪贴板后模拟 Ctrl+V + Enter 发送。
支持部分匹配窗口标题、自动剪贴板重试、历史记录追踪。

依赖:
    - pywin32 (win32gui, win32clipboard)
    - pyautogui (键盘模拟)
    - Pillow (图片格式转换)
"""
from __future__ import annotations

import io
import time
from enum import Enum, auto
from pathlib import Path
import pyautogui
import win32clipboard
import win32con
import win32gui
from PIL import Image
from pywintypes import error as Win32Error

# ---------------------------------------------------------------------------
# 发送结果枚举
# ---------------------------------------------------------------------------


class SendResult(Enum):
    """表情包发送结果"""

    OK = auto()
    WINDOW_NOT_FOUND = auto()
    CLIPBOARD_FAILED = auto()
    MAX_RETRIES_EXCEEDED = auto()
    WINDOW_NOT_READY = auto()
    FOCUS_LOST_AFTER_PASTE = auto()
    IMAGE_FAILED = auto()
    INPUT_FAILED = auto()

    @property
    def is_success(self) -> bool:
        """是否成功"""
        return self is SendResult.OK


# ---------------------------------------------------------------------------
# 发送控制器
# ---------------------------------------------------------------------------


class SendController:
    """模拟 Windows 输入发送表情包到微信窗口

    Usage::

        ctrl = SendController(window_title="微信")
        result = ctrl.send_image(Path("sticker.png"))
        if result.is_success:
            print("发送成功")
    """

    MAX_HISTORY = 100

    def __init__(self, window_title: str = "微信", max_retries: int = 3):
        self._window_title = window_title
        self._max_retries = max_retries
        self._history: list[SendResult] = []

    # ------------------------------------------------------------------
    # 窗口查找
    # ------------------------------------------------------------------

    def find_window(self) -> int | None:
        """查找微信窗口句柄

        先尝试精确匹配 (FindWindow), 失败后枚举所有顶层窗口进行部分匹配。
        部分匹配忽略大小写。

        Returns:
            窗口句柄 (int) 或 None (未找到)
        """
        # 1. 精确匹配
        hwnd = win32gui.FindWindow(None, self._window_title)
        if hwnd != 0:
            return hwnd

        # 2. 部分匹配 — 枚举所有顶层窗口
        target_lower = self._window_title.lower()
        found: list[int] = []

        def enum_callback(hwnd: int, _: int) -> bool:
            if win32gui.IsWindowVisible(hwnd):
                title = win32gui.GetWindowText(hwnd)
                if target_lower in title.lower():
                    found.append(hwnd)
            return True  # 继续枚举

        win32gui.EnumWindows(enum_callback, None)

        return found[0] if found else None

    # ------------------------------------------------------------------
    # 剪贴板操作
    # ------------------------------------------------------------------

    @staticmethod
    def _copy_to_clipboard(image_path: Path) -> None:
        """将图片复制到系统剪贴板 (CF_DIB 格式)"""
        with Image.open(image_path) as img:
            # 转换为 RGB 并转为 BMP 字节流 (CF_DIB)
            img_rgb = img.convert("RGB")
            with io.BytesIO() as buf:
                img_rgb.save(buf, format="BMP")
                bmp_data = buf.getvalue()

        # EmptyClipboard 需要把所有权交给一个有效窗口，才能设置新内容。
        owner = win32gui.CreateWindow("Static", "", 0, 0, 0, 0, 0, win32con.HWND_MESSAGE, 0, 0, None)
        try:
            win32clipboard.OpenClipboard(owner)
            try:
                win32clipboard.EmptyClipboard()
                # CF_DIB 需要去掉 BMP 的 14 字节文件头。
                win32clipboard.SetClipboardData(win32con.CF_DIB, bmp_data[14:])
            finally:
                win32clipboard.CloseClipboard()
        finally:
            win32gui.DestroyWindow(owner)

    # ------------------------------------------------------------------
    # 发送流程
    # ------------------------------------------------------------------

    def send_image(self, image_path: Path, *, hwnd: int | None = None) -> SendResult:
        """发送一张表情包到微信窗口

        Args:
            image_path: 要发送的图片路径
            hwnd: 检测时使用的窗口句柄。未提供时按标题查找。

        Returns:
            SendResult 表示发送结果

        流程:
            1. 查找微信窗口
            2. 激活窗口 (SetForegroundWindow)
            3. 复制图片到剪贴板
            4. 模拟 Ctrl+V 粘贴 + Enter 发送
            5. 剪贴板操作失败时按指数退避重试 (0.5s * attempt)
        """
        # 1. 查找窗口
        if hwnd is None:
            hwnd = self.find_window()
        if hwnd is None or not win32gui.IsWindow(hwnd):
            return self._record(SendResult.WINDOW_NOT_FOUND)

        # 2. 激活窗口
        try:
            win32gui.SetForegroundWindow(hwnd)
        except Win32Error:
            return self._record(SendResult.WINDOW_NOT_READY)
        time.sleep(0.1)  # 等待窗口激活
        if win32gui.GetForegroundWindow() != hwnd:
            return self._record(SendResult.WINDOW_NOT_READY)

        # 3-4. 剪贴板 + 发送 (带重试)
        for attempt in range(1, self._max_retries + 1):
            try:
                self._copy_to_clipboard(image_path)
            except Win32Error:
                if attempt < self._max_retries:
                    time.sleep(0.5 * attempt)  # 退避
                continue
            except OSError:
                return self._record(SendResult.IMAGE_FAILED)
            else:
                # 剪贴板成功 → 模拟粘贴发送
                time.sleep(0.05)
                try:
                    if win32gui.GetForegroundWindow() != hwnd:
                        return self._record(SendResult.WINDOW_NOT_READY)
                    pyautogui.hotkey("ctrl", "v")
                    time.sleep(0.1)
                    if win32gui.GetForegroundWindow() != hwnd:
                        return self._record(SendResult.FOCUS_LOST_AFTER_PASTE)
                    pyautogui.press("enter")
                except pyautogui.FailSafeException:
                    return self._record(SendResult.INPUT_FAILED)
                return self._record(SendResult.OK)

        return self._record(SendResult.CLIPBOARD_FAILED)

    # ------------------------------------------------------------------
    # 历史记录
    # ------------------------------------------------------------------

    def _record(self, result: SendResult) -> SendResult:
        """记录发送结果到历史, 并自动裁剪超过 MAX_HISTORY 的条目"""
        self._history.append(result)
        if len(self._history) > self.MAX_HISTORY:
            self._history = self._history[-self.MAX_HISTORY:]
        return result

    @property
    def history(self) -> list[SendResult]:
        """发送历史记录 (最多 100 条, 最新在末尾)"""
        return list(self._history)
