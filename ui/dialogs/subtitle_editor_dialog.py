"""Editable SRT/TXT viewer used by the Home editor."""

import os
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QVBoxLayout,
)
from qfluentwidgets import PrimaryPushButton, PushButton

from backend.config import APP_ROOT
from backend.services.subtitle_service import import_as_srt


class SubtitleEditorDialog(QDialog):
    applied = Signal(str)

    def __init__(self, path: str, duration: float = 0.0, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Xem và chỉnh sửa phụ đề")
        self.resize(900, 650)
        self._duration = duration
        self._source_path = path
        layout = QVBoxLayout(self)
        title = QLabel(
            "Có thể sửa nội dung và timestamp trực tiếp. TXT sẽ được chia thời gian "
            "đều theo độ dài video."
        )
        title.setWordWrap(True)
        title.setStyleSheet("color:#8fa2b8;")
        layout.addWidget(title)
        self._editor = QPlainTextEdit()
        self._editor.setStyleSheet(
            "font:13px Consolas; background:#080d15; color:#e4edf6;"
            "border:1px solid #29384b; border-radius:8px; padding:8px;"
        )
        layout.addWidget(self._editor, 1)
        buttons = QHBoxLayout()
        save_as = PushButton("Lưu thành file")
        save_as.clicked.connect(self._save_as)
        cancel = PushButton("Đóng")
        cancel.clicked.connect(self.reject)
        apply = PrimaryPushButton("Áp dụng vào video")
        apply.clicked.connect(self._apply)
        buttons.addWidget(save_as)
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(apply)
        layout.addLayout(buttons)
        self._load()

    def _load(self) -> None:
        path = import_as_srt(self._source_path, self._duration)
        self._editor.setPlainText(
            Path(path).read_text(encoding="utf-8-sig", errors="replace")
        )

    def _save_as(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Lưu phụ đề", "subtitle_edited.srt", "SRT (*.srt);;TXT (*.txt)"
        )
        if path:
            Path(path).write_text(self._editor.toPlainText(), encoding="utf-8")

    def _apply(self) -> None:
        folder = os.path.join(APP_ROOT, ".runtime", "subtitles")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(
            folder, f"edited_{datetime.now().strftime('%Y%m%d_%H%M%S')}.srt"
        )
        Path(path).write_text(self._editor.toPlainText(), encoding="utf-8")
        self.applied.emit(path)
        self.accept()
