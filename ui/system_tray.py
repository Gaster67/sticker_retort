# -*- coding: utf-8 -*-
"""SystemTray — Windows 系统托盘图标 + 右键菜单。

左键点击托盘图标 = 触发识别，右键打开菜单。
"""

from PySide6.QtWidgets import QSystemTrayIcon, QMenu, QApplication
from PySide6.QtGui import QIcon, QAction, QPixmap, QPainter, QColor
from PySide6.QtCore import QObject, Signal, Qt


def _make_default_icon(size: int = 32) -> QIcon:
    """生成默认托盘图标：绿色圆形 + 白色 "怼" 字。"""
    pixmap = QPixmap(size, size)
    pixmap.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor(7, 193, 96))
    painter.setPen(QColor(0, 0, 0, 0))
    painter.drawEllipse(2, 2, size - 4, size - 4)
    painter.setPen(QColor(255, 255, 255))
    font = painter.font()
    font.setPixelSize(size // 2)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "怼")
    painter.end()
    return QIcon(pixmap)


class SystemTray(QObject):
    """系统托盘管理。"""

    trigger_recognize = Signal()  # 用户点击"识别当前表情包"
    reset_baseline = Signal()     # 用户点击"重置基准"
    open_settings = Signal()      # 用户点击"设置"
    quit_app = Signal()           # 用户点击"退出"

    def __init__(self, app: QApplication):
        super().__init__()
        self._app = app

        self._tray = QSystemTrayIcon()
        self._tray.setIcon(_make_default_icon())
        self._tray.setToolTip("StickerRetort - 表情包自动回怼")
        self._tray.activated.connect(self._on_tray_activated)

        self._build_menu()
        self._tray.show()

    def _build_menu(self) -> None:
        menu = QMenu()

        recognize_action = QAction("🔍 识别当前表情包")
        recognize_action.triggered.connect(lambda: self.trigger_recognize.emit())
        menu.addAction(recognize_action)

        reset_action = QAction("🔄 重置基准")
        reset_action.triggered.connect(lambda: self.reset_baseline.emit())
        menu.addAction(reset_action)

        menu.addSeparator()

        settings_action = QAction("⚙ 设置")
        settings_action.triggered.connect(lambda: self.open_settings.emit())
        menu.addAction(settings_action)

        menu.addSeparator()

        quit_action = QAction("退出")
        quit_action.triggered.connect(lambda: self.quit_app.emit())
        menu.addAction(quit_action)

        self._tray.setContextMenu(menu)

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:  # 左键
            self.trigger_recognize.emit()

    def show_message(self, title: str, message: str) -> None:
        self._tray.showMessage(
            title, message, QSystemTrayIcon.MessageIcon.Information, 3000
        )
