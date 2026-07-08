"""Compact event log displayed below the preview."""

import html
import os
from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QPlainTextEdit, QVBoxLayout, QWidget
from qfluentwidgets import CardWidget, FluentIcon, PushButton

from backend.services.log_service import LogService
from ui.enterprise_theme import enterprise_tokens


class LogsPanel(CardWidget):
    export_requested = Signal()
    preview_requested = Signal()
    output_folder_selected = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(150)
        self.setMaximumHeight(214)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(10)

        actions = QVBoxLayout()
        actions.setSpacing(6)
        preview = PushButton("Xem trước")
        preview.setIcon(FluentIcon.VIEW)
        preview.setFixedWidth(145)
        preview.setMinimumHeight(36)
        preview.setToolTip("Mở cửa sổ xem trước")
        preview.clicked.connect(self.preview_requested)
        actions.addStretch(1)
        actions.addWidget(preview)
        actions.addStretch(1)
        layout.addLayout(actions)

        output_panel = QWidget()
        self._output_panel = output_panel
        output_panel.setFixedWidth(176)
        output_layout = QVBoxLayout(output_panel)
        output_layout.setContentsMargins(8, 8, 8, 8)
        output_layout.setSpacing(6)
        self._placeholder = QLabel(
            "NƠI LƯU\nExport sẽ tạo folder\n"
            f"{datetime.now().strftime('%d.%m.%Y_%H.%M')}"
        )
        self._placeholder.setAlignment(Qt.AlignCenter)
        self._choose_output = PushButton("Chọn nơi lưu")
        self._choose_output.setIcon(FluentIcon.FOLDER)
        self._choose_output.clicked.connect(self._choose_output_folder)
        output_layout.addWidget(self._placeholder, 1)
        output_layout.addWidget(self._choose_output)
        layout.addWidget(output_panel)

        log_layout = QVBoxLayout()
        log_layout.setSpacing(3)
        header = QHBoxLayout()
        title = QLabel("MINI LOG")
        self._title = title
        clear = PushButton("Xóa")
        clear.setIcon(FluentIcon.DELETE)
        clear.setFixedHeight(26)
        clear.clicked.connect(lambda: self._text.clear())
        header.addWidget(title)
        header.addStretch()
        header.addWidget(clear)

        self._text = QPlainTextEdit()
        self._text.setMinimumWidth(0)
        self._text.setMinimumHeight(86)
        self._text.setReadOnly(True)
        log_layout.addLayout(header)
        log_layout.addWidget(self._text)
        layout.addLayout(log_layout, 1)
        LogService.instance().log_emitted.connect(self._append)
        self.apply_theme(True)

    def apply_theme(self, dark: bool) -> None:
        t = enterprise_tokens(dark)
        self.setStyleSheet(
            f"LogsPanel {{ background:{t['surface']}; border:1px solid {t['border']}; border-radius:12px; }}"
        )
        self._output_panel.setStyleSheet(
            f"background:{t['surface_alt']};"
            f"border:1px dashed {t['border']};"
            "border-radius:7px;"
        )
        self._placeholder.setStyleSheet(
            f"color:{t['muted']};"
            "background:transparent; border:none; font-size:10px;"
        )
        self._title.setStyleSheet(
            "font-size:11px; font-weight:700;"
            f"color:{t['muted']};"
        )
        self._text.setStyleSheet(
            "font:11px Consolas;"
            f"background:{t['field']};"
            f"color:{t['text_soft']};"
            f"border:1px solid {t['border']};"
            "border-radius:6px;"
        )

    def _choose_output_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Chọn thư mục gốc để lưu video", os.getcwd()
        )
        if not folder:
            return
        folder = os.path.normpath(folder)
        self.output_folder_selected.emit(folder)
        self._placeholder.setText(
            "NƠI LƯU\n"
            f"{folder}\n"
            f"→ {datetime.now().strftime('%d.%m.%Y_%H.%M')}"
        )
        LogService.instance().success(f"Đã chọn thư mục lưu: {folder}")

    def _append(self, level: str, message: str) -> None:
        colors = {
            "info": "#36c5d8",
            "warning": "#f3b340",
            "error": "#ff6677",
            "success": "#44d19d",
        }
        stamp = datetime.now().strftime("%H:%M:%S")
        self._text.appendHtml(
            f'<span style="color:#64748b">{stamp}</span> '
            f'<span style="color:{colors.get(level, "#c9d4e0")}">'
            f'{html.escape(message)}</span>'
        )
        scrollbar = self._text.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())
