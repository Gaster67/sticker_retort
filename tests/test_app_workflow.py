"""覆盖设置持久化、后台检测和候选面板的实际行为。"""
from unittest.mock import Mock

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QApplication

import config
import main
from engine.cooldown import SentStickerCache
from engine.matcher import MatchResult, ZoneResult
from engine.sender import SendResult
from ui.mini_window import MiniWindow
from ui.multi_sticker_panel import MultiStickerPanel, StickerButton
from ui.settings_window import SettingsWindow


@pytest.fixture
def qt_app(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def test_settings_save_and_cancel(qt_app, tmp_path, monkeypatch):
    filename = str(tmp_path / "settings.ini")
    store = QSettings(filename, QSettings.Format.IniFormat)
    sticker_dir = tmp_path / "自定义表情"
    sticker_dir.mkdir()
    monkeypatch.setattr("ui.settings_window.QFileDialog.getExistingDirectory",
                        lambda *_: str(sticker_dir))

    cancelled = SettingsWindow(store=store)
    cancelled._on_add_dir()
    cancelled._topk_spin.setValue(7)
    cancelled.reject()
    assert config.UserSettings.load(store) == config.UserSettings()

    dialog = SettingsWindow(store=store)
    dialog._on_add_dir()
    dialog._cooldown_spin.setValue(4.5)
    dialog._min_score_spin.setValue(0.55)
    dialog._topk_spin.setValue(7)
    dialog._timeout_spin.setValue(12.0)
    dialog._on_save()
    reopened = SettingsWindow(store=QSettings(filename, QSettings.Format.IniFormat))
    assert reopened.values == config.UserSettings(4.5, 0.55, 7, 12.0, (sticker_dir,))


def test_worker_updates_index_after_adding_directory(qt_app, tmp_path, monkeypatch):
    data_dir = tmp_path / "数据"
    monkeypatch.setattr(config, "DATA_DIR", data_dir)
    monkeypatch.setattr(config, "CHINESE_BQB_DIR", data_dir / "ChineseBQB")
    image = Image.new("RGB", (32, 32))
    embedding = np.eye(1, 512, dtype=np.float32)[0]
    encoder = Mock()
    encoder.encode_image.return_value = embedding
    encoder.encode_texts.return_value = embedding.reshape(1, -1)
    monkeypatch.setattr(main, "CLIPEncoder", Mock(return_value=encoder))
    sender = Mock()
    sender.find_window.return_value = 10
    sent_cache = SentStickerCache()
    worker = main.RecognitionWorker(sender, sent_cache)
    worker._recognizer = Mock()
    worker._recognizer.recognize.return_value = [image]
    received = []
    failures = []
    worker.results.connect(lambda hwnd, groups: received.append((hwnd, groups)), Qt.QueuedConnection)
    worker.failed.connect(failures.append, Qt.QueuedConnection)

    sticker_dirs = []
    for count in (1, 2):
        folder = tmp_path / f"表情库{count}"
        folder.mkdir()
        image.save(folder / "表情.PNG")
        sticker_dirs.append(folder)
        worker.settings = config.UserSettings(top_k=5, min_score=0.55, sticker_dirs=tuple(sticker_dirs))
        worker.start()
        assert worker.wait(5_000)
        qt_app.processEvents()
        assert not failures
        hwnd, groups = received[-1]
        assert hwnd == 10
        assert len(groups[0][1].similar.stickers) == count
    worker._recognizer.recognize.assert_called_with(hwnd=10)
    main.CLIPEncoder.assert_called_once()


def test_panel_shows_all_configured_candidates_and_keeps_failed_send(qt_app, tmp_path):
    image = Image.new("RGB", (32, 32))
    sticker_path = tmp_path / "表情.png"
    image.save(sticker_path)
    result = MatchResult(similar=ZoneResult(stickers=[str(sticker_path)] * 5))
    panel = MultiStickerPanel()
    panel.show_with_results([(image, result)], timeout=17)
    assert panel._timer.interval() == 17_000
    assert len(panel.findChildren(StickerButton)) == 5

    panel.sticker_clicked.connect(lambda _path: panel.finish_send("窗口未处于前台"))
    panel.findChild(StickerButton).click()
    assert panel.isVisible()
    assert panel._send_error.text() == "窗口未处于前台"
    assert not panel._timer.isActive()
    panel.finish_send()
    assert not panel.isVisible()


def test_app_only_caches_successful_sends(qt_app, tmp_path, monkeypatch):
    image = Image.new("RGB", (32, 32))
    sticker_path = tmp_path / "表情.png"
    image.save(sticker_path)
    candidates = [(image, MatchResult(similar=ZoneResult(stickers=[str(sticker_path)])))]
    mini = MiniWindow()
    panel = MultiStickerPanel()
    sender = Mock()
    sender.send_image.side_effect = [SendResult.WINDOW_NOT_READY, SendResult.OK]
    cache = SentStickerCache()
    worker = main.RecognitionWorker(sender, cache)
    store = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)

    monkeypatch.setattr(main, "QApplication", lambda _: qt_app)
    monkeypatch.setattr(main, "QSettings", Mock(return_value=store))
    monkeypatch.setattr(main, "MiniWindow", lambda: mini)
    monkeypatch.setattr(main, "MultiStickerPanel", lambda: panel)
    monkeypatch.setattr(main, "SendController", Mock(return_value=sender))
    monkeypatch.setattr(main, "SentStickerCache", lambda: cache)
    monkeypatch.setattr(main, "RecognitionWorker", lambda *_: worker)
    monkeypatch.setattr(main, "signal", Mock())

    def run_event_loop():
        worker.results.emit(127, candidates)
        qt_app.processEvents()
        button = panel.findChild(StickerButton)
        button.click()
        assert panel.isVisible()
        assert len(cache) == 0
        button.click()
        assert not panel.isVisible()
        assert cache.contains(str(sticker_path))
        sender.send_image.assert_called_with(sticker_path, hwnd=127)
        mini.detect_clicked.emit()
        assert "冷却中" in mini._status.text()
        return 0

    monkeypatch.setattr(qt_app, "exec", run_event_loop)
    with pytest.raises(SystemExit) as exit_info:
        main.main()
    assert exit_info.value.code == 0
