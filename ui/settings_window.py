"""编辑表情目录、匹配阈值、冷却时间和候选面板设置。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QListWidget,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QDoubleSpinBox,
    QVBoxLayout,
    QWidget,
    QFileDialog,
)
from PySide6.QtCore import QSettings, Signal

from config import UserSettings


# ---------------------------------------------------------------------------
# SettingsWindow
# ---------------------------------------------------------------------------

class SettingsWindow(QDialog):
    """只有保存成功后才应用对话框中的设置。"""

    settings_changed = Signal()

    def __init__(self, parent=None, *, store=None):
        super().__init__(parent)
        self._store = store if store is not None else QSettings(
            QSettings.Format.IniFormat, QSettings.Scope.UserScope, "StickerRetort", "StickerRetort"
        )
        self.values = UserSettings.load(self._store)
        self._dirs = list(self.values.sticker_dirs)
        self.setWindowTitle("StickerRetort 设置")
        self.setFixedSize(400, 500)
        self.setModal(True)

        self._build_ui()
        self._load_config()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        # Scroll area so everything fits inside 400×500
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setSpacing(12)
        layout.setContentsMargins(12, 12, 12, 12)

        # -- 通用 --
        gen_group = QGroupBox("通用")
        gen_form = QFormLayout(gen_group)

        self._cooldown_spin = QDoubleSpinBox()
        self._cooldown_spin.setRange(0.5, 30.0)
        self._cooldown_spin.setSingleStep(0.5)
        self._cooldown_spin.setSuffix(" s")
        gen_form.addRow("冷却时间", self._cooldown_spin)
        layout.addWidget(gen_group)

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
        dir_group = QGroupBox("自定义表情目录")
        dir_outer = QVBoxLayout(dir_group)

        dir_top_bar = QHBoxLayout()
        add_btn = QPushButton("添加目录")
        add_btn.clicked.connect(self._on_add_dir)
        dir_top_bar.addWidget(add_btn)
        remove_btn = QPushButton("移除所选")
        remove_btn.clicked.connect(self._on_remove_dir)
        dir_top_bar.addWidget(remove_btn)
        dir_top_bar.addStretch()
        dir_outer.addLayout(dir_top_bar)

        self._dir_list = QListWidget()
        dir_outer.addWidget(self._dir_list)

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
        self._cooldown_spin.setValue(self.values.cooldown)
        self._min_score_spin.setValue(self.values.min_score)
        self._topk_spin.setValue(self.values.top_k)
        self._timeout_spin.setValue(self.values.popup_timeout)
        self._dir_list.addItems([str(path) for path in self._dirs])

    def _on_add_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "选择贴图目录")
        if chosen:
            path = Path(chosen)
            if path not in self._dirs:
                self._dirs.append(path)
                self._dir_list.addItem(str(path))

    def _on_remove_dir(self) -> None:
        row = self._dir_list.currentRow()
        if row >= 0:
            self._dirs.pop(row)
            self._dir_list.takeItem(row)

    def _on_save(self) -> None:
        values = UserSettings(
            cooldown=self._cooldown_spin.value(),
            min_score=self._min_score_spin.value(),
            top_k=self._topk_spin.value(),
            popup_timeout=self._timeout_spin.value(),
            sticker_dirs=tuple(self._dirs),
        )
        try:
            values.save(self._store)
        except OSError as error:
            QMessageBox.warning(self, "保存失败", str(error))
            return
        self.values = values
        self.settings_changed.emit()
        self.accept()
