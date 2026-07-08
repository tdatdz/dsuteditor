"""Reusable PySide6 widgets for the I'm Dsut desktop design system."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)


def refresh_style(widget: QWidget) -> None:
    """Re-polish a widget after changing dynamic QSS properties."""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


class AppButton(QPushButton):
    """Design-system button with a stable variant property.

    Variants are styled globally in ``enterprise_app_stylesheet``.
    """

    VALID_VARIANTS = {"primary", "secondary", "ghost", "danger"}

    def __init__(self, text: str = "", parent=None, *, variant: str = "secondary"):
        super().__init__(text, parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(40)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.set_variant(variant)

    def set_variant(self, variant: str) -> None:
        if variant not in self.VALID_VARIANTS:
            variant = "secondary"
        self.setProperty("variant", variant)
        refresh_style(self)


class AppStatusChip(QLabel):
    """Small semantic status badge used for queues, shell status and logs."""

    VALID_TONES = {"success", "warning", "danger", "info", "accent", "muted"}

    def __init__(self, text: str = "", parent=None, *, tone: str = "muted"):
        super().__init__(text, parent)
        self.setObjectName("AppStatusChip")
        self.setProperty("appRole", "statusChip")
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumHeight(28)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.set_tone(tone)

    def set_tone(self, tone: str) -> None:
        if tone not in self.VALID_TONES:
            tone = "muted"
        self.setProperty("statusTone", tone)
        refresh_style(self)


class AppPanel(QFrame):
    """Panel with an optional header and a public body layout."""

    def __init__(
        self,
        title: str = "",
        hint: str = "",
        parent=None,
        *,
        role: str = "panel",
        compact: bool = False,
    ):
        super().__init__(parent)
        self.setProperty("appRole", role)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        root = QVBoxLayout(self)
        pad = 12 if compact else 16
        root.setContentsMargins(pad, pad, pad, pad)
        root.setSpacing(8 if compact else 10)

        self.title_label: QLabel | None = None
        self.hint_label: QLabel | None = None
        if title or hint:
            header = QVBoxLayout()
            header.setContentsMargins(0, 0, 0, 0)
            header.setSpacing(2)
            if title:
                self.title_label = QLabel(title, self)
                self.title_label.setObjectName("appPanelTitle")
                self.title_label.setWordWrap(True)
                header.addWidget(self.title_label)
            if hint:
                self.hint_label = QLabel(hint, self)
                self.hint_label.setObjectName("appPanelHint")
                self.hint_label.setWordWrap(True)
                header.addWidget(self.hint_label)
            root.addLayout(header)

        self.body = QWidget(self)
        self.body.setAttribute(Qt.WA_StyledBackground, False)
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(8 if compact else 10)
        root.addWidget(self.body, 1)
        refresh_style(self)


class AppCard(AppPanel):
    def __init__(self, title: str = "", hint: str = "", parent=None, *, compact: bool = True):
        super().__init__(title, hint, parent, role="card", compact=compact)


class AppLogPanel(AppPanel):
    """Compact log panel that stays useful without dominating the page."""

    def __init__(self, title: str = "Nhật ký", parent=None, *, max_lines: int = 400):
        super().__init__(title, "", parent, compact=True)
        self.max_lines = max(50, int(max_lines))
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(8)
        header_row.addStretch()
        self.clear_button = AppButton("Xóa", self, variant="ghost")
        self.clear_button.setMinimumHeight(30)
        self.clear_button.clicked.connect(self.clear)
        header_row.addWidget(self.clear_button)
        self.body_layout.insertLayout(0, header_row)

        self.text = QPlainTextEdit(self)
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.text.setMinimumHeight(84)
        self.text.setMaximumHeight(180)
        self.body_layout.addWidget(self.text, 1)

    def append(self, message: str) -> None:
        self.text.appendPlainText(message)
        if self.text.blockCount() > self.max_lines:
            cursor = self.text.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.Start)
            cursor.select(QTextCursor.SelectionType.BlockUnderCursor)
            cursor.removeSelectedText()
            cursor.deleteChar()
        scrollbar = self.text.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def clear(self) -> None:
        self.text.clear()


class AppTable(QTableWidget):
    """Table defaults for queue/editor surfaces."""

    def __init__(self, rows: int = 0, columns: int = 0, parent=None):
        super().__init__(rows, columns, parent)
        self.setObjectName("AppTable")
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setMinimumHeight(140)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(42)
        self.horizontalHeader().setMinimumSectionSize(42)


def horizontal_line(parent=None) -> QFrame:
    line = QFrame(parent)
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFrameShadow(QFrame.Shadow.Plain)
    line.setProperty("appRole", "separator")
    return line
