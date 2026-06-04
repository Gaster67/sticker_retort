"""SettingsWindow — 配置界面

提供图形化编辑 ``config.py`` 中所有用户可调参数的能力，
包括监控间隔、冷却时间、匹配阈值、悬浮窗超时和贴图目录。

- 载入/保存直读 config 模块属性
- 保存时发射 ``settings_changed`` 信号
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QDoubleSpinBox,
    QVBoxLayout,
    QWidget,
    QFileDialog,
)
from PySide6.QtCore import Qt, Signal

import config


# ---------------------------------------------------------------------------
# SettingsWindow
# ---------------------------------------------------------------------------

class SettingsWindow(QDialog):
    """Modal settings dialog.

    Signals
    -------
    settings_changed() : emitted after all values are written back to config.
    """

    settings_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("StickerRetort 设置")
        self.setFixedSize(400, 500)
        self.setModal(True)

        # ---- Widgets (built in _build_*) ----
        self._interval_spin: QSpinBox | None = None
        self._cooldown_spin: QDoubleSpinBox | None = None
        self._min_score_spin: QDoubleSpinBox | None = None
        self._topk_spin: QSpinBox | None = None
        self._timeout_spin: QDoubleSpinBox | None = None
        self._dir_list: QWidget | None = None
        self._dir_layout: QVBoxLayout | None = None

        self._build_ui()
        self._load_config()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        """Build the complete dialog layout."""
        # Scroll area so everything fits inside 400×500
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setSpacing(12)
        layout.setContentsMargins(12, 12, 12, 12)

        # -- 监控 --
        mon_group = QGroupBox("监控")
        mon_form = QFormLayout(mon_group)
        self._interval_spin = QSpinBox()
        self._interval_spin.setRange(200, 3000)
        self._interval_spin.setSuffix(" ms")
        mon_form.addRow("截图间隔", self._interval_spin)

        self._cooldown_spin = QDoubleSpinBox()
        self._cooldown_spin.setRange(0.5, 30.0)
        self._cooldown_spin.setSingleStep(0.5)
        self._cooldown_spin.setSuffix(" s")
        mon_form.addRow("冷却时间", self._cooldown_spin)
        layout.addWidget(mon_group)

        # -- 匹配 --
        match_group = QGroupBox("匹配")
        match_form = QFormLayout(match_group)
        self._min_score_spin = QDoubleSpinBox()
        self._min_score_spin.setRange(0.0, 1.0)
        self._min_score_spin.setSingleStep(0.05)
        self._min_score_spin.setDecimals(2)
        match_form.addRow("最低得分", self._min_score_spin)

        self._topk_spin = QSpinBox()
        self._topk_spin.setRange(1, 10)
        match_form.addRow("Top-K", self._topk_spin)
        layout.addWidget(match_group)

        # -- 悬浮窗 --
        popup_group = QGroupBox("悬浮窗")
        popup_form = QFormLayout(popup_group)
        self._timeout_spin = QDoubleSpinBox()
        self._timeout_spin.setRange(3.0, 60.0)
        self._timeout_spin.setSingleStep(1.0)
        self._timeout_spin.setSuffix(" s")
        popup_form.addRow("超时关闭", self._timeout_spin)
        layout.addWidget(popup_group)

        # -- 贴图目录 --
        dir_group = QGroupBox("贴图目录")
        dir_outer = QVBoxLayout(dir_group)

        dir_top_bar = QHBoxLayout()
        add_btn = QPushButton("+")
        add_btn.setFixedSize(28, 28)
        add_btn.setToolTip("添加贴图目录")
        add_btn.clicked.connect(self._on_add_dir)
        dir_top_bar.addWidget(add_btn)
        dir_top_bar.addStretch()
        dir_outer.addLayout(dir_top_bar)

        self._dir_layout = QVBoxLayout()
        self._dir_layout.setSpacing(2)
        dir_outer.addLayout(self._dir_layout)

        layout.addWidget(dir_group)
        layout.addStretch()

        # -- Save / Cancel --
        btn_bar = QHBoxLayout()
        btn_bar.addStretch()

        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        btn_bar.addWidget(cancel_btn)

        save_btn = QPushButton("保存")
        save_btn.setStyleSheet(
            "QPushButton { background: #07c160; color: white; "
            "border: none; border-radius: 4px; padding: 6px 20px; }"
            "QPushButton:hover { background: #06ad56; }"
        )
        save_btn.clicked.connect(self._on_save)
        btn_bar.addWidget(save_btn)

        layout.addLayout(btn_bar)

        scroll.setWidget(content)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

    # ------------------------------------------------------------------
    # Data I/O
    # ------------------------------------------------------------------

    def _load_config(self) -> None:
        """Populate all widgets from the current ``config`` module values."""
        self._interval_spin.setValue(config.MONITOR_INTERVAL_MS)
        self._cooldown_spin.setValue(config.COOLDOWN_SECONDS)
        self._min_score_spin.setValue(config.MATCH_MIN_SCORE)
        self._topk_spin.setValue(config.MATCH_TOP_K)
        self._timeout_spin.setValue(config.POPUP_TIMEOUT_SEC)
        self._rebuild_dir_list()

    def _rebuild_dir_list(self) -> None:
        """Clear and re-populate the directory list from ``config.STICKER_DIRS``."""
        # Clear existing labels
        while self._dir_layout.count():
            item = self._dir_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for d in config.STICKER_DIRS:
            label = QLabel(str(d))
            label.setWordWrap(True)
            label.setStyleSheet("color: #ccc; font-size: 12px; padding: 2px 4px;")
            self._dir_layout.addWidget(label)

    def _on_add_dir(self) -> None:
        """Open a directory chooser and append the selected path."""
        chosen = QFileDialog.getExistingDirectory(self, "选择贴图目录")
        if chosen:
            from pathlib import Path
            p = Path(chosen)
            if p not in config.STICKER_DIRS:
                config.STICKER_DIRS.append(p)
                self._rebuild_dir_list()

    def _on_save(self) -> None:
        """Write widget values back to ``config`` and emit ``settings_changed``."""
        config.MONITOR_INTERVAL_MS = self._interval_spin.value()
        config.COOLDOWN_SECONDS = self._cooldown_spin.value()
        config.MATCH_MIN_SCORE = self._min_score_spin.value()
        config.MATCH_TOP_K = self._topk_spin.value()
        config.POPUP_TIMEOUT_SEC = self._timeout_spin.value()
        # STICKER_DIRS already updated live via _on_add_dir
        self.settings_changed.emit()
        self.accept()
