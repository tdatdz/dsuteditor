"""Compact event log displayed below the preview."""

import html
from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QVBoxLayout
from qfluentwidgets import CardWidget, FluentIcon, PrimaryPushButton, PushButton

from backend.services.log_service import LogService


class LogsPanel(CardWidget):
    export_requested = Signal()
    preview_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(130)
        self.setMaximumHeight(230)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(10)

        actions = QVBoxLayout()
        actions.setSpacing(5)
        export = PrimaryPushButton("Xuất video")
        export.setIcon(FluentIcon.SEND)
        export.setFixedWidth(165)
        export.clicked.connect(self.export_requested)
        preview = PushButton("Xem trước")
        preview.setIcon(FluentIcon.VIEW)
        preview.setFixedWidth(165)
        preview.setToolTip("Mở cửa sổ xem trước")
        preview.clicked.connect(self.preview_requested)
        actions.addWidget(export)
        actions.addWidget(preview)
        layout.addLayout(actions)

        placeholder = QLabel("CHƯA CÓ GÌ\nKhu vực dành cho tính năng tiếp theo")
        self._placeholder = placeholder
        placeholder.setAlignment(Qt.AlignCenter)
        placeholder.setFixedWidth(145)
        layout.addWidget(placeholder)

        log_layout = QVBoxLayout()
        log_layout.setSpacing(3)
        header = QHBoxLayout()
        title = QLabel("NHẬT KÝ")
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
        self._text.setReadOnly(True)
        log_layout.addLayout(header)
        log_layout.addWidget(self._text)
        layout.addLayout(log_layout, 1)
        LogService.instance().log_emitted.connect(self._append)
        self.apply_theme(True)

    def apply_theme(self, dark: bool) -> None:
        self._placeholder.setStyleSheet(
            f"color:{'#52657a' if dark else '#71869a'};"
            f"border:1px dashed {'#2b3a4c' if dark else '#a8b8c8'};"
            "border-radius:7px; font-size:10px;"
        )
        self._title.setStyleSheet(
            "font-size:11px; font-weight:700;"
            f"color:{'#6f8399' if dark else '#556a80'};"
        )
        self._text.setStyleSheet(
            "font:11px Consolas;"
            f"background:{'#090d14' if dark else '#ffffff'};"
            f"color:{'#c9d4e0' if dark else '#25374a'};"
            f"border:1px solid {'#263244' if dark else '#b8c6d4'};"
            "border-radius:6px;"
        )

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
