"""Floating Gemini SRT/TXT translation dialog used by the Menu editor."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)
from qfluentwidgets import ProgressBar, isDarkTheme

from backend.config import APP_ROOT
from backend.services.gemini_translation_service import GeminiTranslationWorker
from ui.enterprise_theme import enterprise_tokens


LANGUAGES = [
    "Tiếng Việt",
    "English",
    "中文",
    "日本語",
    "한국어",
    "Español",
    "Français",
]


class SmartTranslationDialog(QDialog):
    applied = Signal(str)

    def __init__(self, source_path: str, target_language: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Dịch thông minh SRT/TXT bằng Gemini")
        self.resize(1080, 680)
        self._source_path = source_path
        self._saved_path = ""
        self._thread = None
        self._worker = None

        source_text = Path(source_path).read_text(
            encoding="utf-8-sig", errors="replace"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        columns = QHBoxLayout()
        columns.setSpacing(14)
        self._source_edit = self._editor("SRT GỐC", source_text)
        self._translated_edit = self._editor("SRT ĐÃ DỊCH", "")
        arrow = QLabel("➜")
        arrow.setStyleSheet("font-size:34px; color:#35d6e7; font-weight:800;")
        arrow.setFixedWidth(42)
        arrow.setAlignment(Qt.AlignCenter)
        columns.addLayout(self._source_edit["layout"], 1)
        columns.addWidget(arrow)
        columns.addLayout(self._translated_edit["layout"], 1)
        root.addLayout(columns, 1)

        option_row = QHBoxLayout()
        option_row.addWidget(QLabel("Dịch sang"))
        self._language = QComboBox()
        self._language.addItems(LANGUAGES)
        if target_language in LANGUAGES:
            self._language.setCurrentText(target_language)
        option_row.addWidget(self._language, 1)
        root.addLayout(option_row)

        self._progress = ProgressBar()
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        root.addWidget(self._progress)

        self._status = QLabel("Sẵn sàng dịch bằng Gemini.")
        self._status.setObjectName("dialogStatus")
        root.addWidget(self._status)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self._cancel = QPushButton("Hủy")
        self._cancel.clicked.connect(self.reject)
        self._translate = QPushButton("Dịch")
        self._translate.clicked.connect(self._start_translation)
        self._save = QPushButton("Lưu thành file")
        self._save.setEnabled(False)
        self._save.clicked.connect(self._save_translation)
        self._apply = QPushButton("Áp dụng vào video")
        self._apply.setEnabled(False)
        self._apply.clicked.connect(self._apply_translation)
        buttons.addWidget(self._cancel)
        buttons.addWidget(self._translate)
        buttons.addWidget(self._save)
        buttons.addWidget(self._apply)
        root.addLayout(buttons)
        self._apply_enterprise_theme()

    @staticmethod
    def _editor(title: str, text: str) -> dict[str, object]:
        layout = QVBoxLayout()
        label = QLabel(title)
        label.setObjectName("dialogColumnTitle")
        label.setStyleSheet("font-weight:800; background:transparent;")
        editor = QPlainTextEdit()
        editor.setPlainText(text)
        editor.setLineWrapMode(QPlainTextEdit.NoWrap)
        layout.addWidget(label)
        layout.addWidget(editor, 1)
        return {"layout": layout, "editor": editor}

    def _apply_enterprise_theme(self) -> None:
        t = enterprise_tokens(isDarkTheme())
        self.setStyleSheet(
            f"QDialog {{ background:{t['bg']}; color:{t['text']}; }}"
            f"QLabel {{ color:{t['text']}; background:transparent; }}"
            f"QLabel#dialogStatus {{ color:{t['muted']}; }}"
            f"QPlainTextEdit {{ background:{t['field']}; color:{t['text']};"
            f" border:1px solid {t['border']}; border-radius:10px; padding:8px;"
            " font:12px Consolas; }}"
            f"QComboBox {{ background:{t['field']}; color:{t['text']};"
            f" border:1px solid {t['border']}; border-radius:8px; padding:6px 10px;"
            " min-height:30px; }}"
            "QPushButton { border-radius:8px; font-weight:600; min-height:32px;"
            " padding:6px 14px; }"
            f"QPushButton:disabled {{ color:{t['disabled_text']}; }}"
        )

    @property
    def _source_text(self) -> QPlainTextEdit:
        return self._source_edit["editor"]

    @property
    def _translated_text(self) -> QPlainTextEdit:
        return self._translated_edit["editor"]

    def _start_translation(self) -> None:
        if self._thread is not None:
            return
        source = self._source_text.toPlainText().strip()
        if not source:
            self._status.setText("SRT gốc đang trống, không thể dịch.")
            return
        self._thread = QThread(self)
        self._worker = GeminiTranslationWorker(source, self._language.currentText())
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self._worker.finished.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)
        self._thread.finished.connect(self._worker.deleteLater)
        self._thread.finished.connect(self._thread.deleteLater)
        self._thread.finished.connect(self._thread_finished)
        self._translate.setEnabled(False)
        self._progress.setValue(0)
        self._status.setText("Đang dịch bằng Gemini… 0%")
        self._thread.start()

    def _on_progress(self, value: int) -> None:
        self._progress.setValue(value)
        self._status.setText(f"Đang dịch bằng Gemini… {value}%")

    def _on_finished(self, text: str) -> None:
        self._translated_text.setPlainText(text.strip() + "\n")
        self._progress.setValue(100)
        self._status.setText("Hoàn tất. Có thể lưu hoặc áp dụng vào video.")
        self._save.setEnabled(True)
        self._apply.setEnabled(True)

    def _on_failed(self, message: str) -> None:
        self._status.setText(f"Gemini thất bại: {message}")

    def _thread_finished(self) -> None:
        self._thread = None
        self._worker = None
        self._translate.setEnabled(True)

    def _save_translation(self) -> str:
        text = self._translated_text.toPlainText().strip()
        if not text:
            self._status.setText("Chưa có nội dung dịch để lưu.")
            return ""
        if not self._saved_path:
            folder = os.path.join(APP_ROOT, ".runtime", "subtitles")
            os.makedirs(folder, exist_ok=True)
            self._saved_path = os.path.join(
                folder,
                f"translated_{datetime.now().strftime('%Y%m%d_%H%M%S')}.srt",
            )
        Path(self._saved_path).write_text(text + "\n", encoding="utf-8")
        self._status.setText(f"Đã lưu: {self._saved_path}")
        return self._saved_path

    def _apply_translation(self) -> None:
        path = self._save_translation()
        if path:
            self.applied.emit(path)
            self.accept()

    def closeEvent(self, event) -> None:
        if self._thread is not None and self._thread.isRunning():
            self._thread.quit()
            self._thread.wait(1000)
        super().closeEvent(event)
