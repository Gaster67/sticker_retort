from PySide6.QtWidgets import QSystemTrayIcon, QMenu, QApplication
from PySide6.QtGui import QIcon, QAction, QPixmap, QPainter, QColor
from PySide6.QtCore import QObject, Signal


def _make_default_icon(size=32):
    """Generate a default tray icon: green circle with "怼" text"""
    pixmap = QPixmap(size, size)
    pixmap.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor(7, 193, 96))  # WeChat green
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
    toggle_monitor = Signal(bool)    # True=start, False=stop
    toggle_mode = Signal(str)        # "manual" | "auto"
    open_settings = Signal()
    quit_app = Signal()

    def __init__(self, app: QApplication, default_mode: str = "manual"):
        super().__init__()
        self._app = app
        self._mode = default_mode
        self._monitoring = False

        self._tray = QSystemTrayIcon()
        self._tray.setIcon(_make_default_icon())
        self._tray.setToolTip("StickerRetort - 表情包自动回怼")
        self._build_menu()
        self._tray.show()

    def _build_menu(self):
        menu = QMenu()
        # ▶ 启动监控 / ⏸ 停止监控
        self._toggle_action = QAction("▶ 启动监控")
        self._toggle_action.triggered.connect(self._on_toggle_monitor)
        menu.addAction(self._toggle_action)
        menu.addSeparator()
        # 模式切换
        self._mode_action = QAction("当前模式：弹窗候选")
        self._mode_action.triggered.connect(self._on_toggle_mode)
        menu.addAction(self._mode_action)
        menu.addSeparator()
        # ⚙ 设置
        settings_action = QAction("⚙ 设置")
        settings_action.triggered.connect(lambda: self.open_settings.emit())
        menu.addAction(settings_action)
        menu.addSeparator()
        # 退出
        quit_action = QAction("退出")
        quit_action.triggered.connect(lambda: self.quit_app.emit())
        menu.addAction(quit_action)
        self._tray.setContextMenu(menu)

    def _on_toggle_monitor(self):
        self._monitoring = not self._monitoring
        if self._monitoring:
            self._toggle_action.setText("⏸ 停止监控")
        else:
            self._toggle_action.setText("▶ 启动监控")
        self.toggle_monitor.emit(self._monitoring)

    def _on_toggle_mode(self):
        self._mode = "auto" if self._mode == "manual" else "manual"
        self._mode_action.setText(f"当前模式：{'弹窗候选' if self._mode == 'manual' else '全自动'}")
        self.toggle_mode.emit(self._mode)

    def set_monitoring_status(self, monitoring: bool):
        self._monitoring = monitoring
        self._toggle_action.setText("⏸ 停止监控" if monitoring else "▶ 启动监控")

    def show_message(self, title: str, message: str):
        self._tray.showMessage(title, message, QSystemTrayIcon.MessageIcon.Information, 3000)
