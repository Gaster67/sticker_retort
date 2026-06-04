"""FloatingPanel — 候选表情悬浮窗

提供 Frameless + AlwaysOnTop 的半透明悬浮窗，显示双区检索结果：

- 对抗区（aggressive）："😈 对抗"
- 相似区（similar）："🐱 相似"

用户点击缩略图即发射 sticker_clicked 信号，超时或按 Esc 自动关闭。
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
from PySide6.QtCore import Qt, QEasingCurve, QPropertyAnimation, QRect, Signal, QTimer
from PySide6.QtGui import QIcon, QKeyEvent, QPixmap

from config import POPUP_TIMEOUT_SEC, THUMBNAIL_SIZE
from engine.matcher import MatchResult


# ---------------------------------------------------------------------------
# StickerButton
# ---------------------------------------------------------------------------

class StickerButton(QPushButton):
    """Clickable sticker thumbnail, 80x80.

    Emits ``clicked_path`` with the image path when clicked.
    Displays a green border (#07c160) on hover.
    """

    clicked_path = Signal(str)

    def __init__(self, image_path: str, size: int = THUMBNAIL_SIZE):
        super().__init__()
        self._image_path = image_path
        self.setFixedSize(size, size)
        self.setIconSize(self.size())

        pix = QPixmap(image_path)
        if not pix.isNull():
            self.setIcon(QIcon(pix))

        self.setStyleSheet(self._style())
        self.clicked.connect(self._on_click)

    # ------------------------------------------------------------------
    def _style(self) -> str:
        return """\
QPushButton {
    background: transparent;
    border: 2px solid transparent;
    border-radius: 4px;
}
QPushButton:hover {
    border: 2px solid #07c160;
}
"""

    def _on_click(self) -> None:
        self.clicked_path.emit(self._image_path)


# ---------------------------------------------------------------------------
# FloatingPanel
# ---------------------------------------------------------------------------

class FloatingPanel(QWidget):
    """Borderless, always-on-top floating panel for sticker candidates.

    Signals
    -------
    sticker_clicked(str) : user selected a sticker by path.
    dismissed()          : panel closed without a selection.
    mode_toggled(str)    : manual <-> auto mode switch.
    """

    sticker_clicked = Signal(str)
    dismissed = Signal()
    mode_toggled = Signal(str)

    def __init__(self, timeout: float = POPUP_TIMEOUT_SEC, parent=None):
        super().__init__(parent)

        self._timeout = timeout
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)

        # ---------------------------------------------------------------
        # Window flags: borderless, always-on-top, no taskbar entry
        # ---------------------------------------------------------------
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)

        # ---------------------------------------------------------------
        # Styled container
        # ---------------------------------------------------------------
        self._container = QWidget(self)
        self._container.setObjectName("floatingContainer")
        self._container.setStyleSheet("""\
#floatingContainer {
    background: rgba(30, 30, 30, 200);
    border: 1px solid #555;
    border-radius: 8px;
}
""")

        layout = QVBoxLayout(self._container)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(4)

        # -- Title --
        title = QLabel("\U0001f608 回怼候选")
        title.setStyleSheet("color: white; font-size: 14px; font-weight: bold;")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)

        # -- Aggressive zone --
        self._agg_label = QLabel("对抗")
        self._agg_label.setStyleSheet("color: #ff6b6b; font-size: 12px;")
        self._agg_label.setAlignment(Qt.AlignLeft)
        layout.addWidget(self._agg_label)

        self._agg_row = QHBoxLayout()
        self._agg_row.setSpacing(4)
        layout.addLayout(self._agg_row)

        # -- Similar zone --
        self._sim_label = QLabel("相似")
        self._sim_label.setStyleSheet("color: #4fc3ff; font-size: 12px;")
        self._sim_label.setAlignment(Qt.AlignLeft)
        layout.addWidget(self._sim_label)

        self._sim_row = QHBoxLayout()
        self._sim_row.setSpacing(4)
        layout.addLayout(self._sim_row)

        # -- Bottom bar --
        bottom_bar = QHBoxLayout()
        bottom_bar.setSpacing(8)

        self._mode_btn = QPushButton("⚡ 切换全自动")
        self._mode_btn.setStyleSheet("""\
QPushButton {
    color: white; background: #07c160;
    border: none; border-radius: 4px;
    padding: 4px 10px; font-size: 12px;
}
QPushButton:hover { background: #06ad56; }
""")
        self._mode_btn.clicked.connect(self._on_mode_toggle)
        bottom_bar.addWidget(self._mode_btn)

        self._close_btn = QPushButton("✕ 关闭")
        self._close_btn.setStyleSheet("""\
QPushButton {
    color: #ccc; background: #444;
    border: none; border-radius: 4px;
    padding: 4px 10px; font-size: 12px;
}
QPushButton:hover { background: #666; }
""")
        self._close_btn.clicked.connect(self._on_dismiss)
        bottom_bar.addWidget(self._close_btn)

        layout.addLayout(bottom_bar)

        # -- Outer layout (provides transparent margin for shadow/glow area) --
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.addWidget(self._container)

        self.setFixedSize(340, 280)

        # ---------------------------------------------------------------
        # Slide-up animation
        # ---------------------------------------------------------------
        self._animation = QPropertyAnimation(self, b"geometry")
        self._animation.setDuration(300)
        self._animation.setEasingCurve(QEasingCurve.OutCubic)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def show_with_result(self, result: MatchResult) -> None:
        """Fill panel with *result* and display with slide-in animation.

        * Populates aggressive zone (up to 3 items) and similar zone (up to 3).
        * Positions the panel at the bottom-right corner of the screen.
        * Starts a slide-up animation and an auto-dismiss timer.
        """
        self._clear_layout(self._agg_row)
        self._clear_layout(self._sim_row)

        # Aggressive zone
        for path in result.aggressive.stickers[:3]:
            btn = StickerButton(path)
            btn.clicked_path.connect(self._on_sticker_clicked)
            self._agg_row.addWidget(btn)
        self._agg_label.setVisible(len(result.aggressive.stickers) > 0)

        # Similar zone
        for path in result.similar.stickers[:3]:
            btn = StickerButton(path)
            btn.clicked_path.connect(self._on_sticker_clicked)
            self._sim_row.addWidget(btn)
        self._sim_label.setVisible(len(result.similar.stickers) > 0)

        # Position at final location, then offset down for slide-up
        self._position_bottom_right()
        final_geo = self.geometry()
        start_geo = QRect(
            final_geo.x(),
            final_geo.y() + 40,
            final_geo.width(),
            final_geo.height(),
        )
        self.setGeometry(start_geo)

        # Show and animate
        self.show()
        self._animation.setStartValue(start_geo)
        self._animation.setEndValue(final_geo)
        self._animation.start()

        # Auto-dismiss timer
        self._timer.start(int(self._timeout * 1000))

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _position_bottom_right(self) -> None:
        """Place the panel in the bottom-right corner of the screen."""
        screen = self.screen()
        if screen is None:
            app = QApplication.instance()
            if app is not None:
                screen = app.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        x = geo.right() - self.width() - 20
        y = geo.bottom() - self.height() - 20
        self.move(x, y)

    def _on_timeout(self) -> None:
        """Auto-dismiss when the timer fires."""
        self._on_dismiss()

    def _on_sticker_clicked(self, path: str) -> None:
        self._timer.stop()
        self.sticker_clicked.emit(path)
        self.close()

    def _on_dismiss(self) -> None:
        self._timer.stop()
        self.dismissed.emit()
        self.close()

    def _on_mode_toggle(self) -> None:
        self._timer.stop()
        self.mode_toggled.emit("auto")
        self.close()

    # ------------------------------------------------------------------
    # Event overrides
    # ------------------------------------------------------------------

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key_Escape:
            self._on_dismiss()
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        """Click on panel background (not on a child button) -> dismiss."""
        self._on_dismiss()

    # ------------------------------------------------------------------
    # Layout helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _clear_layout(layout) -> None:
        """Remove all items from *layout* and schedule their widgets for deletion."""
        if layout is None:
            return
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
