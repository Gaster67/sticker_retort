# -*- coding: utf-8 -*-
"""MultiStickerPanel — 多贴图回怼候选面板。

无边框 + 置顶 + 右下角滑入。每个检测到的贴图一个分组：
- 原始贴图缩略图
- 对抗区 3 个候选 + 相似区 3 个候选

点击候选即发送，Esc/关闭按钮关闭面板。
"""

from __future__ import annotations

from io import BytesIO

from PySide6.QtWidgets import (
    QApplication,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import Qt, QEasingCurve, QPropertyAnimation, QRect, Signal, QTimer
from PySide6.QtGui import QIcon, QKeyEvent, QPixmap

from config import POPUP_TIMEOUT_SEC, THUMBNAIL_SIZE
from engine.matcher import MatchResult


# ═══════════════════════════════════════════════════════════════════
# StickerButton — 可点击贴图缩略图
# ═══════════════════════════════════════════════════════════════════

class StickerButton(QPushButton):
    """80x80 贴图缩略图按钮，点击发送信号。"""

    clicked_path = Signal(str)

    def __init__(self, image_path: str, size: int = THUMBNAIL_SIZE):
        super().__init__()
        self._image_path = image_path
        self.setFixedSize(size, size)
        self.setIconSize(self.size())
        pix = QPixmap(image_path)
        if not pix.isNull():
            self.setIcon(QIcon(pix))
        else:
            self.setEnabled(False)
            self.setText("无法预览")
        self.setStyleSheet("""
            QPushButton {
                background: transparent; border: 2px solid transparent;
                border-radius: 4px;
            }
            QPushButton:hover { border: 2px solid #07c160; }
        """)
        self.clicked.connect(lambda: self.clicked_path.emit(self._image_path))


# ═══════════════════════════════════════════════════════════════════
# StickerGroupWidget — 一个贴图 + 推荐
# ═══════════════════════════════════════════════════════════════════

class StickerGroupWidget(QWidget):
    """单个检测贴图的分组：原始图缩略图 + 双区候选。"""

    sticker_clicked = Signal(str)

    def __init__(self, query_image, result: MatchResult, index: int, parent=None):
        super().__init__(parent)
        self.setObjectName("stickerGroup")
        self.setStyleSheet("""
            #stickerGroup {
                background: rgba(40, 40, 40, 150);
                border: 1px solid #444;
                border-radius: 6px;
            }
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(8)

        # 左侧：检测到的贴图
        left_col = QVBoxLayout()
        left_col.setSpacing(2)

        label = QLabel(f"📌 #{index + 1}")
        label.setStyleSheet("color: #aaa; font-size: 10px;")
        label.setAlignment(Qt.AlignCenter)
        left_col.addWidget(label)

        # PIL Image → QPixmap
        buf = BytesIO()
        query_image.save(buf, format="PNG")
        pix = QPixmap()
        pix.loadFromData(buf.getvalue())
        thumb = QLabel()
        thumb.setPixmap(pix.scaled(100, 100, Qt.KeepAspectRatio,
                                   Qt.SmoothTransformation))
        thumb.setFixedSize(100, 100)
        thumb.setAlignment(Qt.AlignCenter)
        left_col.addWidget(thumb)

        layout.addLayout(left_col)

        # 右侧：推荐
        right_col = QVBoxLayout()
        right_col.setSpacing(4)

        for title, color, paths in (
            ("😈 对抗", "#ff6b6b", result.aggressive.stickers),
            ("🐱 相似", "#4fc3ff", result.similar.stickers),
        ):
            if not paths:
                continue
            zone_label = QLabel(title)
            zone_label.setStyleSheet(f"color: {color}; font-size: 11px; font-weight: bold;")
            right_col.addWidget(zone_label)
            grid = QGridLayout()
            grid.setSpacing(4)
            grid.setAlignment(Qt.AlignLeft)
            for position, path in enumerate(paths):
                button = StickerButton(path)
                button.clicked_path.connect(self.sticker_clicked.emit)
                grid.addWidget(button, position // 3, position % 3)
            right_col.addLayout(grid)

        layout.addLayout(right_col, 1)


# ═══════════════════════════════════════════════════════════════════
# MultiStickerPanel — 主面板
# ═══════════════════════════════════════════════════════════════════

class MultiStickerPanel(QWidget):
    """多贴图结果面板。"""

    sticker_clicked = Signal(str)
    dismissed = Signal()
    re_recognize = Signal()

    def __init__(self, timeout: float = POPUP_TIMEOUT_SEC, parent=None):
        super().__init__(parent)
        self._timeout = timeout
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_dismiss)

        # 窗口属性
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)

        # 主布局
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)

        # 内容容器
        container = QWidget(self)
        container.setObjectName("panelContainer")
        container.setStyleSheet("""
            #panelContainer {
                background: rgba(30, 30, 30, 220);
                border: 1px solid #555;
                border-radius: 10px;
            }
        """)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        # 标题
        self._title = QLabel("😈 回怼候选")
        self._title.setStyleSheet(
            "color: white; font-size: 14px; font-weight: bold;"
        )
        self._title.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._title)

        # 滚动区域
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setStyleSheet("""
            QScrollArea {
                background: transparent; border: none;
            }
            QScrollBar:vertical {
                background: #333; width: 6px;
            }
            QScrollBar::handle:vertical {
                background: #666; border-radius: 3px;
            }
        """)
        self._scroll_content = QWidget()
        self._scroll_layout = QVBoxLayout(self._scroll_content)
        self._scroll_layout.setContentsMargins(0, 0, 0, 0)
        self._scroll_layout.setSpacing(8)
        self._scroll_layout.addStretch()
        self._scroll.setWidget(self._scroll_content)
        layout.addWidget(self._scroll, 1)

        self._send_error = QLabel()
        self._send_error.setTextFormat(Qt.PlainText)
        self._send_error.setWordWrap(True)
        self._send_error.setStyleSheet("color: #ffb9a9;")
        self._send_error.hide()
        layout.addWidget(self._send_error)

        # 底部按钮
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self._re_btn = QPushButton("🔄 重新识别")
        self._re_btn.setStyleSheet("""
            QPushButton {
                color: white; background: #07c160;
                border: none; border-radius: 4px;
                padding: 6px 14px; font-size: 12px;
            }
            QPushButton:hover { background: #06ad56; }
        """)
        self._re_btn.clicked.connect(self._on_re_recognize)
        btn_row.addWidget(self._re_btn)

        self._close_btn = QPushButton("✕ 关闭")
        self._close_btn.setStyleSheet("""
            QPushButton {
                color: #ccc; background: #444;
                border: none; border-radius: 4px;
                padding: 6px 14px; font-size: 12px;
            }
            QPushButton:hover { background: #666; }
        """)
        self._close_btn.clicked.connect(self._on_dismiss)
        btn_row.addWidget(self._close_btn)

        layout.addLayout(btn_row)

        outer.addWidget(container)

        # 默认尺寸
        self.setFixedWidth(460)

        # 动画
        self._anim = QPropertyAnimation(self, b"geometry")
        self._anim.setDuration(300)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    # ── 公开方法 ──────────────────────────────────────────────────

    def show_with_results(self, groups: list[tuple], *, timeout: float | None = None) -> None:
        """显示多贴图匹配结果。

        Args:
            groups: [(query_image: PIL.Image, result: MatchResult), ...]
        """
        self._send_error.hide()
        # 清空旧内容
        while self._scroll_layout.count() > 1:
            item = self._scroll_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        # 填充分组
        for i, (img, result) in enumerate(groups):
            group = StickerGroupWidget(img, result, i)
            group.sticker_clicked.connect(self._on_sticker_clicked)
            self._scroll_layout.insertWidget(self._scroll_layout.count() - 1, group)

        # 更新标题
        self._title.setText(f"😈 识别到 {len(groups)} 个表情包")

        # 调整高度
        panel_h = min(100 + self._scroll_content.sizeHint().height(), 600)
        self.setFixedHeight(panel_h)

        # 定位 + 动画
        self._position_bottom_right()
        final_geo = self.geometry()
        start_geo = QRect(
            final_geo.x(), final_geo.y() + 40,
            final_geo.width(), final_geo.height(),
        )
        self.setGeometry(start_geo)
        self.show()
        self._anim.setStartValue(start_geo)
        self._anim.setEndValue(final_geo)
        self._anim.start()
        self._timer.start(int((self._timeout if timeout is None else timeout) * 1000))

    def finish_send(self, error: str = "") -> None:
        """发送成功后关闭候选；失败时保留候选和错误提示。"""
        self._timer.stop()
        if error:
            self._send_error.setText(error)
            self._send_error.show()
        else:
            self.hide()

    # ── 内部 ──────────────────────────────────────────────────────

    def _position_bottom_right(self):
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

    def _on_sticker_clicked(self, path: str):
        self._timer.stop()
        self.sticker_clicked.emit(path)

    def _on_dismiss(self):
        self._timer.stop()
        self.dismissed.emit()
        self.hide()

    def _on_re_recognize(self):
        self._timer.stop()
        self.hide()
        self.re_recognize.emit()

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() == Qt.Key_Escape:
            self._on_dismiss()
        else:
            super().keyPressEvent(event)
