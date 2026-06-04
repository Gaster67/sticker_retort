# -*- coding: utf-8 -*-
"""MonitorLoop — 状态机驱动的截屏监控循环

整合了 cooldown、layout_analyzer、matcher、sender 四大组件。
通过有限状态机驱动截屏 → 气泡检测 → 匹配 → 发送全流程。
"""
from __future__ import annotations

import threading
import time
from enum import Enum, auto
from pathlib import Path
from typing import Callable

from PIL import Image, ImageGrab

from engine.cooldown import CooldownManager, SentStickerCache
from engine.layout_analyzer import LayoutAnalyzer, Side
from engine.matcher import MatchEngine, MatchResult
from engine.sender import SendController, SendResult


# ---------------------------------------------------------------------------
# 状态枚举
# ---------------------------------------------------------------------------


class MonitorState(Enum):
    """监控循环的有限状态机状态"""

    IDLE = auto()      # 空闲：截屏 → 气泡 diff → 有新增 → DETECT
    DETECT = auto()    # 重新截屏 → ANALYZE
    ANALYZE = auto()   # 气泡检测 → 提取 → 贴图判定 → MATCH/IDLE
    MATCH = auto()     # 双区检索匹配 → AWAIT(手动) / SEND(自动)
    AWAIT = auto()     # 等待用户在弹窗中选择/关闭
    SEND = auto()      # 自动发送 top-1 → COOLDOWN
    COOLDOWN = auto()  # 冷却等待 → IDLE


# ---------------------------------------------------------------------------
# 监控循环
# ---------------------------------------------------------------------------


class MonitorLoop:
    """状态机驱动的截屏监控循环。

    通过有限状态机协调截屏、气泡检测、匹配检索、发送全流程。
    支持手动模式（弹出窗口等待用户选择）和自动模式（直接发送 top-1）。

    Args:
        layout_analyzer: 聊天气泡检测器。
        matcher: 双区检索匹配引擎。
        sender: 微信发送控制器。
        cooldown: 冷却管理器（发送后暂停监控）。
        sent_cache: 已发送表情包缓存（防重复发送）。
        interval: 轮询间隔（秒），默认 0.5s。
        mode: 模式，"manual"（手动选择）或 "auto"（自动发送）。
        on_match_ready: 匹配就绪回调，
            在手动模式下 MATCH → AWAIT 时调用 (match_result, query_image)。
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

        # 状态机
        self._state = MonitorState.IDLE
        self._running = False
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

        # 跨状态共享的数据
        self._last_screenshot: Image.Image | None = None
        self._current_screenshot: Image.Image | None = None
        self._current_query_image: Image.Image | None = None
        self._pending_result: MatchResult | None = None
        self._pending_query: Image.Image | None = None
        self._send_path: str | None = None

    # ------------------------------------------------------------------
    # 属性
    # ------------------------------------------------------------------

    @property
    def state(self) -> MonitorState:
        """当前状态机状态（线程安全）。"""
        with self._lock:
            return self._state

    @property
    def mode(self) -> str:
        """当前模式：'manual' 或 'auto'。"""
        return self._mode

    @mode.setter
    def mode(self, value: str) -> None:
        if value not in ("manual", "auto"):
            raise ValueError("mode must be 'manual' or 'auto'")
        self._mode = value

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------

    def start(self) -> None:
        """启动后台守护线程运行监控循环。"""
        if self._thread is not None:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """停止后台监控线程。"""
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    # ------------------------------------------------------------------
    # UI 接口
    # ------------------------------------------------------------------

    def consume_result(self) -> tuple[MatchResult | None, Image | None]:
        """消费等待中的匹配结果。

        UI 调用此方法获取挂起的匹配结果，同一结果只会被消费一次。

        Returns:
            (match_result, query_image) 或 (None, None)。
        """
        with self._lock:
            result = self._pending_result
            query = self._pending_query
            self._pending_result = None
            self._pending_query = None
        return result, query

    def on_user_click(self, image_path: str) -> None:
        """用户在弹窗中点选了某个表情包。

        发送该表情包、更新已发送缓存、启动冷却。

        Args:
            image_path: 用户点选的表情包路径。
        """
        with self._lock:
            if self._state != MonitorState.AWAIT:
                return
            self._state = MonitorState.COOLDOWN
        # 在锁外执行耗时的发送操作
        self._sender.send_image(Path(image_path))
        self._sent_cache.add(image_path)
        self._cooldown.start()

    def on_user_dismiss(self) -> None:
        """用户关闭了弹窗（没有点选表情包）。

        清除挂起的匹配结果，回到 IDLE 状态。
        """
        with self._lock:
            if self._state != MonitorState.AWAIT:
                return
            self._pending_result = None
            self._pending_query = None
            self._state = MonitorState.IDLE

    # ------------------------------------------------------------------
    # 内部循环
    # ------------------------------------------------------------------

    def _loop(self) -> None:
        """后台线程主循环。"""
        while self._running:
            with self._lock:
                self._tick()
            time.sleep(self._interval)

    def _tick(self) -> None:
        """单次状态变迁：根据当前状态派发到对应的 tick handler。"""
        if self._state == MonitorState.IDLE:
            self._tick_idle()
        elif self._state == MonitorState.DETECT:
            self._tick_detect()
        elif self._state == MonitorState.ANALYZE:
            self._tick_analyze()
        elif self._state == MonitorState.MATCH:
            self._tick_match()
        elif self._state == MonitorState.AWAIT:
            self._tick_await()
        elif self._state == MonitorState.SEND:
            self._tick_send()
        elif self._state == MonitorState.COOLDOWN:
            self._tick_cooldown()

    # ------------------------------------------------------------------
    # 各状态 tick handler
    # ------------------------------------------------------------------

    def _tick_idle(self) -> None:
        """IDLE 状态：检查冷却 → 查找窗口 → 截屏 → 气泡 diff。

        状态变迁：
            - 冷却中 → COOLDOWN
            - 窗口未找到 → 保持 IDLE
            - 首次运行（无历史截图）→ 保存截图，保持 IDLE
            - 未检测到新气泡 → 保存截图，保持 IDLE
            - 检测到新气泡 → 保存截图，DETECT
        """
        # 1. 检查冷却
        if self._cooldown.is_cooling():
            self._state = MonitorState.COOLDOWN
            return

        # 2. 查找窗口
        hwnd = self._sender.find_window()
        if hwnd is None:
            return  # 保持 IDLE

        # 3. 截屏
        screenshot = ImageGrab.grab()

        # 4. 首次运行：保存截图但不比较
        if self._last_screenshot is None:
            self._last_screenshot = screenshot
            return

        # 5. 与上一帧 diff
        new_bubbles = self._layout_analyzer.diff_bubbles(
            self._last_screenshot, screenshot, side_filter=Side.LEFT
        )
        self._last_screenshot = screenshot

        if new_bubbles:
            self._current_screenshot = screenshot
            self._state = MonitorState.DETECT

    def _tick_detect(self) -> None:
        """DETECT 状态：重新截屏确保画面稳定 → ANALYZE。"""
        self._current_screenshot = ImageGrab.grab()
        self._state = MonitorState.ANALYZE

    def _tick_analyze(self) -> None:
        """ANALYZE 状态：气泡检测 → 提取 → 贴图判定。

        状态变迁：
            - 无截图 / 无气泡 / 非贴图 → IDLE
            - 是贴图 → 保存查询图片，MATCH
        """
        if self._current_screenshot is None:
            self._state = MonitorState.IDLE
            return

        bubbles = self._layout_analyzer.detect_bubbles(
            self._current_screenshot, side_filter=Side.LEFT
        )
        if not bubbles:
            self._state = MonitorState.IDLE
            return

        # 取最后一个（最新的）左侧气泡
        last_bubble = bubbles[-1]
        bubble_image = self._layout_analyzer.extract_bubble_image(
            self._current_screenshot, last_bubble
        )

        if not self._layout_analyzer.is_sticker_like(bubble_image):
            self._state = MonitorState.IDLE
            return

        # 是贴图 → 进入匹配
        self._current_query_image = bubble_image
        self._state = MonitorState.MATCH

    def _tick_match(self) -> None:
        """MATCH 状态：执行双区检索匹配。

        状态变迁：
            - 无查询图片 / 匹配结果为空 → IDLE
            - 手动模式 → AWAIT（调用 on_match_ready 回调）
            - 自动模式 → SEND（记录 top-1 路径）
        """
        if self._current_query_image is None:
            self._state = MonitorState.IDLE
            return

        result = self._matcher.match(self._current_query_image)

        if result.is_empty:
            self._current_query_image = None
            self._state = MonitorState.IDLE
            return

        # 保存待消费的匹配结果
        self._pending_result = result
        self._pending_query = self._current_query_image
        self._current_query_image = None

        if self._mode == "auto":
            # 自动模式：直接进入发送
            self._send_path = result.all_paths[0]
            self._state = MonitorState.SEND
        else:
            # 手动模式：通知 UI 弹窗，等待用户操作
            if self._on_match_ready is not None:
                self._on_match_ready(result, self._pending_query)
            self._state = MonitorState.AWAIT

    def _tick_await(self) -> None:
        """AWAIT 状态：空转，等待 on_user_click / on_user_dismiss。"""
        pass

    def _tick_send(self) -> None:
        """SEND 状态：发送 top-1 表情包 → 更新缓存 → 启动冷却 → COOLDOWN。"""
        if self._send_path is None:
            self._state = MonitorState.IDLE
            return

        self._sender.send_image(Path(self._send_path))
        self._sent_cache.add(self._send_path)
        self._cooldown.start()
        self._send_path = None
        self._state = MonitorState.COOLDOWN

    def _tick_cooldown(self) -> None:
        """COOLDOWN 状态：冷却结束后回到 IDLE。"""
        if not self._cooldown.is_cooling():
            self._state = MonitorState.IDLE
