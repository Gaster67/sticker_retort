"""StickerRetort 手动检测与发送的程序入口。"""
import signal
import sys
from pathlib import Path

from PySide6.QtCore import QSettings, QThread, Qt, Signal
from PySide6.QtWidgets import QApplication, QDialog

import config
from data.build_builtin_index import collect_stickers, encode_stickers
from data.sticker_index import StickerIndex
from engine.clip_encoder import CLIPEncoder
from engine.cooldown import CooldownManager, SentStickerCache
from engine.layout_analyzer import LayoutAnalyzer
from engine.matcher import MatchEngine
from engine.recognizer import StickerRecognizer
from engine.sender import SendController, SendResult
from ui.mini_window import MiniWindow
from ui.multi_sticker_panel import MultiStickerPanel
from ui.settings_window import SettingsWindow


SEND_ERRORS = {
    SendResult.WINDOW_NOT_FOUND: "原微信窗口已关闭，请重新检测。",
    SendResult.WINDOW_NOT_READY: "微信窗口未处于前台，未粘贴。请打开原聊天窗口后重试。",
    SendResult.FOCUS_LOST_AFTER_PASTE: "图片可能已粘贴到微信输入框，请切回原聊天窗口检查后再发送。",
    SendResult.IMAGE_FAILED: "无法读取这张表情，请尝试其他候选。",
    SendResult.CLIPBOARD_FAILED: "无法写入剪贴板，请稍后重试。",
    SendResult.MAX_RETRIES_EXCEEDED: "无法写入剪贴板，请稍后重试。",
    SendResult.INPUT_FAILED: "模拟输入已中断，请先检查微信输入框。",
}


class RecognitionWorker(QThread):
    """在后台完成截图、模型加载、索引构建和候选匹配。"""

    progress = Signal(str)
    results = Signal(object, object)
    no_results = Signal(str)
    failed = Signal(str)

    def __init__(self, sender, sent_cache, parent=None):
        super().__init__(parent)
        self._sender = sender
        self._sent_cache = sent_cache
        self._recognizer = StickerRecognizer(LayoutAnalyzer(), sender)
        self._encoder = None
        self._matcher = None
        self._indexed_dirs = None
        self.settings = config.UserSettings()

    def run(self) -> None:
        try:
            hwnd = self._sender.find_window()
            if hwnd is None:
                self.no_results.emit("未找到微信窗口，请先打开微信聊天。")
                return
            images = self._recognizer.recognize(hwnd=hwnd)
            if not images:
                self.no_results.emit("当前聊天区域未检测到表情。")
                return

            settings = self.settings
            if self._indexed_dirs != settings.sticker_dirs:
                self._load_matcher(settings.sticker_dirs)
            self.progress.emit("正在匹配表情候选…")
            groups = []
            for image in images[:config.MAX_STICKERS_PER_RECOGNITION]:
                result = self._matcher.match(image, top_k=settings.top_k, min_score=settings.min_score)
                if not result.is_empty:
                    groups.append((image, result))
            if groups:
                self.results.emit(hwnd, groups)
            else:
                self.no_results.emit("检测到了表情，但没有达到最低得分的候选。")
        except Exception as error:
            self.failed.emit(str(error) or type(error).__name__)

    def _load_matcher(self, sticker_dirs: tuple[Path, ...]) -> None:
        self.progress.emit("正在检查表情库…")
        index = StickerIndex(config.DATA_DIR)
        if config.CHINESE_BQB_DIR.is_dir():
            index.load(builtin_dir=config.BUILTIN_DIR)
        paths = collect_stickers(sticker_dirs)
        if not index.size and not paths:
            raise FileNotFoundError("请按 README 准备 ChineseBQB 表情库，或在设置中添加表情目录。")

        if self._encoder is None:
            self.progress.emit("正在加载 CLIP 模型，首次运行会下载模型…")
            self._encoder = CLIPEncoder(model_name=config.CLIP_MODEL)
        if paths:
            self.progress.emit("正在为自定义表情建立索引…")
            indexed_paths = {Path(index.get_path(i)) for i in range(index.size)}
            paths = [path for path in paths if path not in indexed_paths]
            for path, embedding in zip(paths, encode_stickers(self._encoder, paths)):
                index.add(path, embedding)

        self._matcher = MatchEngine(self._encoder, index, self._sent_cache, emotions=config.RETORT_EMOTIONS)
        self._indexed_dirs = sticker_dirs


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    store = QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope, "StickerRetort", "StickerRetort")
    settings = config.UserSettings.load(store)
    cooldown = CooldownManager(settings.cooldown)
    sent_cache = SentStickerCache()
    sender = SendController(window_title=config.WECHAT_WINDOW_TITLE)
    worker = RecognitionWorker(sender, sent_cache, app)
    panel = MultiStickerPanel()
    mini = MiniWindow()
    target_hwnd = None

    def on_recognize():
        if worker.isRunning():
            return
        if cooldown.is_cooling():
            mini.show_message("冷却中", f"发送后冷却中，请在 {cooldown.remaining:.1f} 秒后重试。")
            return
        panel.finish_send()
        mini.set_detecting(True)
        mini.show_message("", "正在分析微信窗口…")
        worker.settings = settings
        worker.start()

    def on_results(hwnd, groups):
        nonlocal target_hwnd
        target_hwnd = hwnd
        mini.show_message("", f"找到 {len(groups)} 组候选。")
        panel.show_with_results(groups, timeout=settings.popup_timeout)

    def on_send(path: str):
        result = sender.send_image(Path(path), hwnd=target_hwnd)
        if result.is_success:
            sent_cache.add(path)
            cooldown.start()
            mini.show_message("", "已向微信触发发送，请在聊天窗口确认。")
            panel.finish_send()
        else:
            panel.finish_send(SEND_ERRORS[result])

    def on_settings():
        nonlocal settings
        dialog = SettingsWindow(mini, store=store)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            settings = dialog.values
            cooldown.set_duration(settings.cooldown)
            if not worker.isRunning():
                mini.show_message("", "设置已保存，下次检测时生效。")

    worker.progress.connect(lambda message: mini.show_message("", message), Qt.QueuedConnection)
    worker.no_results.connect(lambda message: mini.show_message("", message), Qt.QueuedConnection)
    worker.failed.connect(lambda message: mini.show_message("", f"检测失败：{message}"), Qt.QueuedConnection)
    worker.results.connect(on_results, Qt.QueuedConnection)
    worker.finished.connect(lambda: mini.set_detecting(False), Qt.QueuedConnection)

    mini.detect_clicked.connect(on_recognize)
    mini.quit_clicked.connect(app.quit)
    mini.settings_clicked.connect(on_settings)
    panel.sticker_clicked.connect(on_send)
    panel.re_recognize.connect(on_recognize)

    signal.signal(signal.SIGINT, lambda *_: app.quit())
    signal.signal(signal.SIGTERM, lambda *_: app.quit())
    app.aboutToQuit.connect(worker.wait)
    mini.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
