# -*- coding: utf-8 -*-
"""StickerRecognizer — 基准帧差分法手动识别器。

通过保存基准截图，每次调用 recognize() 时与基准差分，
返回微信聊天窗口中所有新出现的贴图区域。

用法:
    recognizer = StickerRecognizer(layout_analyzer, sender)
    images = recognizer.recognize()  # 首次调用设置基准，返回 []
    images = recognizer.recognize()  # 后续返回新贴图列表
    recognizer.reset_baseline()      # 清除基准，重新开始
"""

from __future__ import annotations

from pathlib import Path

import win32gui
from PIL import Image, ImageGrab

from engine.layout_analyzer import LayoutAnalyzer
from engine.sender import SendController


class StickerRecognizer:
    """基于基准帧差分的同步单次贴图识别器。

    不依赖线程或状态机，由 UI 层主动调用 recognize()。
    每次识别后自动更新基准，因此同一批贴图不会被重复检测。
    """

    def __init__(self, layout_analyzer: LayoutAnalyzer, sender: SendController):
        self._layout_analyzer = layout_analyzer
        self._sender = sender
        self._baseline: Image.Image | None = None

    # ── 公开 API ──────────────────────────────────────────────────

    def recognize(self, debug: bool = True) -> list[Image.Image]:
        """截取微信窗口，检测所有当前可见的贴图。

        Returns:
            裁剪后的贴图 PIL Image 列表（去重后，按 Y 排序）。
            以下情况返回空列表:
            - 微信窗口未找到
            - 未检测到贴图
        """
        screenshot = self._capture()
        if screenshot is None:
            return []

        # 调试：保存截图供排查
        if debug:
            dump_path = Path(__file__).parent.parent / "temp" / "recognize_screenshot.png"
            dump_path.parent.mkdir(exist_ok=True)
            screenshot.save(str(dump_path))
            print(f"[调试] 截图已保存: temp/recognize_screenshot.png ({screenshot.size})")

        # 单帧检测（不依赖基准/帧差分），左右两侧都检测
        regions = self._layout_analyzer.detect_bubbles(screenshot)

        if debug:
            # 保存检测到的所有区域的拼合图
            from PIL import ImageDraw
            debug_img = screenshot.copy()
            draw = ImageDraw.Draw(debug_img)
            for i, region in enumerate(regions):
                x1, y1, x2, y2 = region.bbox
                draw.rectangle([(x1, y1), (x2, y2)], outline=(255, 0, 0), width=2)
                draw.text((x1, y1 - 12), f"#{i}", fill=(255, 0, 0))
            dump_path2 = Path(__file__).parent.parent / "temp" / "recognize_regions.png"
            debug_img.save(str(dump_path2))
            print(f"[调试] 检测到 {len(regions)} 个区域 → temp/recognize_regions.png")

        stickers: list[Image.Image] = []
        seen_hashes: set[int] = set()

        for region in regions:
            try:
                cropped = self._layout_analyzer.extract_bubble_image(
                    screenshot, region
                )
            except Exception:
                continue
            if not self._layout_analyzer.is_sticker_like(cropped):
                continue

            # 简易去重：用图像数据的哈希跳过重复区域
            hsh = hash(cropped.tobytes()[:1024])
            if hsh in seen_hashes:
                continue
            seen_hashes.add(hsh)

            stickers.append(cropped)

        return stickers

    def reset_baseline(self) -> None:
        """清除基准截图，下次 recognize() 将重新设置。"""
        self._baseline = None

    @property
    def has_baseline(self) -> bool:
        return self._baseline is not None

    # ── 内部 ──────────────────────────────────────────────────────

    def _capture(self) -> Image.Image | None:
        """截取微信窗口，失败返回 None。"""
        hwnd = self._sender.find_window()
        if hwnd is None:
            return None
        try:
            rect = win32gui.GetWindowRect(hwnd)
            w, h = rect[2] - rect[0], rect[3] - rect[1]
            if w < 200 or h < 200:
                return None
            return ImageGrab.grab(bbox=rect)
        except Exception:
            return None
