# -*- coding: utf-8 -*-
"""MonitorLoop — 状态机驱动的截屏监控循环

整合 cooldown、layout_analyzer、matcher、sender 四大组件。
通过有限状态机驱动截屏 → 帧差分 → 提取贴图 → 匹配 → 发送全流程。
"""
from __future__ import annotations

import threading
import time
from enum import Enum, auto
from pathlib import Path
from typing import Callable

import win32gui
from PIL import Image, ImageGrab

from engine.cooldown import CooldownManager, SentStickerCache
from engine.layout_analyzer import LayoutAnalyzer, Side
from engine.matcher import MatchEngine, MatchResult
from engine.sender import SendController, SendResult


class MonitorState(Enum):
    """监控循环的有限状态机状态"""
    IDLE = auto()
    DETECT = auto()
    ANALYZE = auto()
    MATCH = auto()
    AWAIT = auto()
    SEND = auto()
    COOLDOWN = auto()


class MonitorLoop:
    """状态机驱动的截屏监控循环。

    通过有限状态机协调截屏、帧差分、贴图提取、匹配检索、发送全流程。
    支持手动模式（弹出窗口等待用户选择）和自动模式（直接发送 top-1）。
    """

    def __init__(
        self,
        layout_analyzer: LayoutAnalyzer,
        matcher: MatchEngine,
        sender: SendController,
        cooldown: CooldownManager,
        sent_cache: SentStickerCache,
        interval: float = 0.5,
        mode: str = "manual",
        on_match_ready: Callable[[MatchResult, Image], None] | None = None,
    ):
        self._layout_analyzer = layout_analyzer
        self._matcher = matcher
        self._sender = sender
        self._cooldown = cooldown
        self._sent_cache = sent_cache
        self._interval = interval
        self._mode = mode
        self._on_match_ready = on_match_ready

        self._state = MonitorState.IDLE
        self._running = False
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

        # 跨状态共享
        self._last_screenshot: Image.Image | None = None
        self._current_screenshot: Image.Image | None = None
        self._detected_bbox: tuple[int, int, int, int] | None = None
        self._current_query_image: Image.Image | None = None
        self._pending_result: MatchResult | None = None
        self._pending_query: Image.Image | None = None
        self._send_path: str | None = None

    # ── 属性 ──────────────────────────────────────────────────────

    @property
    def state(self) -> MonitorState:
        with self._lock:
            return self._state

    @property
    def mode(self) -> str:
        return self._mode

    @mode.setter
    def mode(self, value: str) -> None:
        if value not in ("manual", "auto"):
            raise ValueError("mode must be 'manual' or 'auto'")
        self._mode = value

    # ── 生命周期 ──────────────────────────────────────────────────

    def start(self) -> None:
        if self._thread is not None:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    # ── UI 接口 ────────────────────────────────────────────────────

    def consume_result(self) -> tuple[MatchResult | None, Image.Image | None]:
        with self._lock:
            r = self._pending_result
            q = self._pending_query
            self._pending_result = None
            self._pending_query = None
            return r, q

    def on_user_click(self, image_path: str) -> None:
        with self._lock:
            if self._state != MonitorState.AWAIT:
                return
            self._state = MonitorState.COOLDOWN
        self._sender.send_image(Path(image_path))
        self._sent_cache.add(image_path)
        self._cooldown.start()

    def on_user_dismiss(self) -> None:
        with self._lock:
            if self._state != MonitorState.AWAIT:
                return
            self._pending_result = None
            self._pending_query = None
            self._state = MonitorState.IDLE

    # ── 内部循环 ──────────────────────────────────────────────────

    def _loop(self) -> None:
        while self._running:
            with self._lock:
                self._tick()
            time.sleep(self._interval)

    def _tick(self) -> None:
        handlers = {
            MonitorState.IDLE: self._tick_idle,
            MonitorState.DETECT: self._tick_detect,
            MonitorState.ANALYZE: self._tick_analyze,
            MonitorState.MATCH: self._tick_match,
            MonitorState.AWAIT: self._tick_await,
            MonitorState.SEND: self._tick_send,
            MonitorState.COOLDOWN: self._tick_cooldown,
        }
        handlers[self._state]()

    # ── 各状态 handler ────────────────────────────────────────────

    def _capture(self):
        """截取微信窗口，返回 (screenshot, w, h) 或 (None, 0, 0)。"""
        hwnd = self._sender.find_window()
        if hwnd is None:
            return None, 0, 0
        try:
            rect = win32gui.GetWindowRect(hwnd)
            w, h = rect[2] - rect[0], rect[3] - rect[1]
            if w < 200 or h < 200:
                return None, 0, 0
            return ImageGrab.grab(bbox=rect), w, h
        except Exception:
            return None, 0, 0

    def _tick_idle(self) -> None:
        """IDLE：帧差分检测左侧新出现的贴图区域。"""
        if self._cooldown.is_cooling():
            self._state = MonitorState.COOLDOWN
            return

        screenshot, w, h = self._capture()
        if screenshot is None:
            return

        if not hasattr(self, '_started'):
            print(f"[监控] 微信窗口: {w}x{h}")
            self._started = True

        if self._last_screenshot is None:
            self._last_screenshot = screenshot
            return

        # 帧差分
        regions = self._layout_analyzer.diff_bubbles(
            self._last_screenshot, screenshot, side_filter=Side.LEFT
        )

        # 心跳
        if not hasattr(self, '_tick_count'):
            self._tick_count = 0
        self._tick_count += 1
        if self._tick_count % 120 == 0:
            print(f"[监控] 运行中 ({self._tick_count * self._interval:.0f}s)")

        if regions:
            # 取最新（最底部）的区域
            b = regions[-1]
            print(f"[监控] 帧差分发现新区域 @ ({b.bbox[0]},{b.bbox[1]}) {b.bbox[2]-b.bbox[0]}x{b.bbox[3]-b.bbox[1]}")
            self._detected_bbox = b.bbox
            self._current_screenshot = screenshot
            self._last_screenshot = screenshot
            self._state = MonitorState.DETECT
            return

        self._last_screenshot = screenshot

    def _tick_detect(self) -> None:
        """DETECT：重新截屏确认画面稳定 → ANALYZE。"""
        screenshot, _, _ = self._capture()
        if screenshot is None:
            self._state = MonitorState.IDLE
            return
        self._current_screenshot = screenshot
        self._state = MonitorState.ANALYZE

    def _tick_analyze(self) -> None:
        """ANALYZE：从截图中提取贴图区域 → 判定 → MATCH/IDLE。"""
        if self._current_screenshot is None or self._detected_bbox is None:
            self._state = MonitorState.IDLE
            return

        # 裁剪检测到的区域
        try:
            region_img = self._current_screenshot.crop(self._detected_bbox)
        except Exception:
            self._state = MonitorState.IDLE
            return

        # 保存前几个检测区域供调试
        if not hasattr(self, '_dump_count'):
            self._dump_count = 0
        if self._dump_count < 5:
            self._dump_count += 1
            dump_path = Path(__file__).parent.parent / "temp" / f"detected_{self._dump_count}.png"
            region_img.save(str(dump_path))

        if not self._layout_analyzer.is_sticker_like(region_img):
            self._state = MonitorState.IDLE
            return

        print("[监控] 确认贴图 → 开始匹配")
        self._current_query_image = region_img
        self._state = MonitorState.MATCH

    def _tick_match(self) -> None:
        """MATCH：双区检索 → AWAIT(手动) / SEND(自动)。"""
        if self._current_query_image is None:
            self._state = MonitorState.IDLE
            return

        result = self._matcher.match(self._current_query_image)
        if result.is_empty:
            self._current_query_image = None
            self._state = MonitorState.IDLE
            return

        self._pending_result = result
        self._pending_query = self._current_query_image
        self._current_query_image = None

        if self._mode == "auto":
            print(f"[监控] 自动发送: {Path(result.all_paths[0]).name}")
            self._send_path = result.all_paths[0]
            self._state = MonitorState.SEND
        else:
            print(f"[监控] 弹出 {len(result.all_paths)} 个候选")
            if self._on_match_ready is not None:
                self._on_match_ready(result, self._pending_query)
            self._state = MonitorState.AWAIT

    def _tick_await(self) -> None:
        pass  # 等待用户操作

    def _tick_send(self) -> None:
        """SEND：发送 top-1 → 缓存 → 冷却。"""
        if self._send_path is None:
            self._state = MonitorState.IDLE
            return
        self._sender.send_image(Path(self._send_path))
        self._sent_cache.add(self._send_path)
        self._cooldown.start()
        self._send_path = None
        self._state = MonitorState.COOLDOWN

    def _tick_cooldown(self) -> None:
        """COOLDOWN：冷却结束 → IDLE。"""
        if not self._cooldown.is_cooling():
            print("[监控] 冷却结束")
            self._state = MonitorState.IDLE
