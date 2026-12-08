# -*- coding: utf-8 -*-
"""MiniWindow — 迷你控制面板，替代系统托盘。

无边框 + 置顶 + 右下角。点击按钮触发贴图识别，按钮显示加载状态。
"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import Qt, Signal, QTimer, QPoint
from PySide6.QtGui import QMouseEvent


class MiniWindow(QWidget):
    """迷你控制面板。

    Signals:
        detect_clicked: 用户点击"检测表情包"
        settings_clicked: 用户点击设置
        quit_clicked: 用户点击退出
    """

    detect_clicked = Signal()
    settings_clicked = Signal()
    quit_clicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)

        self._detecting = False
        self._drag_pos: QPoint | None = None

        # ── 窗口属性 ────────────────────────────────────────────
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(260, 170)

        # ── 布局 ────────────────────────────────────────────────
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)

        container = QWidget(self)
        container.setObjectName("miniContainer")
        container.setStyleSheet("""
            #miniContainer {
                background: rgba(28, 28, 32, 235);
                border: 1px solid #555;
                border-radius: 10px;
            }
        """)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(12, 10, 12, 8)
        layout.setSpacing(6)

        # 标题行
        title = QLabel("😈 StickerRetort")
        title.setStyleSheet("color: #ccc; font-size: 12px; font-weight: bold;")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)

        # 主按钮
        self._btn = QPushButton("🔍 检测表情包")
        self._btn.setCursor(Qt.PointingHandCursor)
        self._btn.setFixedHeight(36)
        self._btn.setStyleSheet("""
            QPushButton {
                color: white; background: #07c160;
                border: none; border-radius: 6px;
                font-size: 14px; font-weight: bold;
            }
            QPushButton:hover { background: #06ad56; }
            QPushButton:pressed { background: #05944a; }
            QPushButton:disabled {
                background: #555; color: #999;
            }
        """)
        self._btn.clicked.connect(self._on_detect)
        layout.addWidget(self._btn)

        self._status = QLabel("打开微信聊天窗口后开始检测")
        self._status.setTextFormat(Qt.PlainText)
        self._status.setWordWrap(True)
        self._status.setStyleSheet("color: #ddd; font-size: 12px;")
        layout.addWidget(self._status)

        # 底部链接行
        bottom = QHBoxLayout()
        bottom.setSpacing(12)

        settings_link = QLabel("<a href='#' style='color:#888;'>⚙ 设置</a>")
        settings_link.setCursor(Qt.PointingHandCursor)
        settings_link.linkActivated.connect(lambda: self.settings_clicked.emit())
        bottom.addWidget(settings_link)

        bottom.addStretch()

        quit_link = QLabel("<a href='#' style='color:#666;'>退出</a>")
        quit_link.setCursor(Qt.PointingHandCursor)
        quit_link.linkActivated.connect(lambda: self.quit_clicked.emit())
        bottom.addWidget(quit_link)

        layout.addLayout(bottom)

        outer.addWidget(container)

        # ── 动画计时器（按钮文字轮播） ──────────────────────────
        self._loading_timer = QTimer(self)
        self._loading_timer.timeout.connect(self._animate_loading)
        self._loading_dots = 0

        # 初始定位
        self._position_bottom_right()

    # ── 公开方法 ──────────────────────────────────────────────────

    def set_detecting(self, active: bool) -> None:
        """切换按钮状态：检测中 / 就绪。"""
        self._detecting = active
        if active:
            self._loading_dots = 0
            self._btn.setText("⏳ 正在检测中")
            self._btn.setEnabled(False)
            self._loading_timer.start(500)
        else:
            self._loading_timer.stop()
            self._btn.setText("🔍 检测表情包")
            self._btn.setEnabled(True)

    def show_message(self, title: str, msg: str) -> None:
        """在控制面板显示当前状态。"""
        self._status.setText(msg or title)
        self._status.setToolTip(msg or title)

    # ── 内部 ──────────────────────────────────────────────────────

    def _on_detect(self) -> None:
        if not self._detecting:
            self.detect_clicked.emit()

    def _animate_loading(self) -> None:
        dots = [".", "..", "...", "...."]
        self._loading_dots = (self._loading_dots + 1) % len(dots)
        self._btn.setText(f"⏳ 正在检测中{dots[self._loading_dots]}")

    def _position_bottom_right(self) -> None:
        screen = self.screen()
        if screen is None:
            app = QApplication.instance()
            if app is not None:
                screen = app.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        x = geo.right() - self.width() - 16
        y = geo.bottom() - self.height() - 16
        self.move(x, y)

    # ── 拖拽支持 ─────────────────────────────────────────────────

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_pos is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_pos = None
        super().mouseReleaseEvent(event)
