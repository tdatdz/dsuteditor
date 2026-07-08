"""Reusable collapsible cards used by the editor sidebar."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import CardWidget, SubtitleLabel
from ui.enterprise_theme import enterprise_tokens


class ToolCard(CardWidget):
    def __init__(
        self,
        title: str,
        parent=None,
        *,
        collapsible: bool = True,
        start_expanded: bool = False,
    ):
        super().__init__(parent)
        self._expanded = start_expanded
        self._collapsible = collapsible
        self._row_labels = []
        self._badge = None
        self.setObjectName("editorToolCard")

        root = QVBoxLayout(self)
        root.setContentsMargins(1, 1, 1, 1)
        root.setSpacing(0)

        self._header = QWidget()
        self._header.setObjectName("toolCardHeader")
        self._header.setFixedHeight(48)
        self._header.setCursor(Qt.PointingHandCursor if collapsible else Qt.ArrowCursor)
        header_layout = QHBoxLayout(self._header)
        header_layout.setContentsMargins(12, 0, 12, 0)
        header_layout.setSpacing(9)

        number, display_title = self._split_title(title)
        if number:
            badge = QLabel(number)
            self._badge = badge
            badge.setFixedSize(25, 25)
            badge.setAlignment(Qt.AlignCenter)
            badge.setStyleSheet(
                "background:#35d7e9; color:#061117; border-radius:7px;"
                "font-size:12px; font-weight:800;"
            )
            header_layout.addWidget(badge)
        title_label = SubtitleLabel(display_title)
        self._title_label = title_label
        self._chevron = QLabel("⌄" if self._expanded else "›")
        self._chevron.setStyleSheet(
            "color: #61d8e7; font-size: 20px; font-weight:700;"
        )

        header_layout.addWidget(title_label)
        header_layout.addStretch()
        if collapsible:
            header_layout.addWidget(self._chevron)
            self._header.mousePressEvent = lambda _event: self.toggle()

        self._content = QWidget()
        self._content.setObjectName("toolCardContent")
        self.content_layout = QVBoxLayout(self._content)
        self.content_layout.setContentsMargins(12, 10, 12, 13)
        self.content_layout.setSpacing(9)
        self._content.setVisible(self._expanded or not collapsible)

        root.addWidget(self._header)
        root.addWidget(self._content)
        ToolCard.apply_theme(self, True)

    def toggle(self) -> None:
        if not self._collapsible:
            return
        self._expanded = not self._expanded
        self._content.setVisible(self._expanded)
        self._chevron.setText("⌄" if self._expanded else "›")

    @staticmethod
    def _split_title(title: str) -> tuple[str, str]:
        prefix, separator, remainder = title.partition(". ")
        if separator and prefix.isdigit():
            return prefix, remainder
        return "", title

    def add_row(self, label_text: str, widget: QWidget, label_width: int = 84) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        label = QLabel(label_text)
        label.setFixedWidth(label_width)
        label.setStyleSheet("font-size:12px; background:transparent;")
        self._row_labels.append(label)
        row.addWidget(label)
        row.addWidget(widget, 1)
        self.content_layout.addLayout(row)
        return row

    def add_section_title(self, title: str, description: str = "") -> QLabel:
        label = QLabel(title)
        label.setObjectName("toolSectionTitle")
        self.content_layout.addWidget(label)
        if description:
            helper = QLabel(description)
            helper.setObjectName("toolSectionHelper")
            helper.setWordWrap(True)
            self.content_layout.addWidget(helper)
        return label

    def apply_theme(self, dark: bool) -> None:
        self._dark_theme = dark
        t = enterprise_tokens(dark)
        field_background = t["field"]
        field_text = t["text"]
        field_border = t["border"]
        disabled_background = t["disabled_bg"]
        disabled_text = t["disabled_text"]
        checkbox_text = t["text_soft"]
        self.setStyleSheet(
            "#editorToolCard {"
            f"background:{t['surface']};"
            f"border:1px solid {t['border']};"
            f"border-left:3px solid {t['accent']};"
            "border-radius:8px;"
            "}"
            "#editorToolCard QLineEdit,"
            "#editorToolCard QComboBox,"
            "#editorToolCard QSpinBox,"
            "#editorToolCard QDoubleSpinBox,"
            "#editorToolCard QListWidget {"
            f"background:{field_background};"
            f"color:{field_text};"
            f"border:1px solid {field_border};"
            "border-radius:8px;"
            "selection-background-color:#27b9cb;"
            f"selection-color:{'#071116' if dark else '#ffffff'};"
            "font-weight:600;"
            "}"
            "#editorToolCard QLineEdit,"
            "#editorToolCard QListWidget { padding:5px 8px; }"
            "#editorToolCard QComboBox,"
            "#editorToolCard QSpinBox,"
            "#editorToolCard QDoubleSpinBox { padding:6px 8px; min-height:30px; }"
            "#editorToolCard QComboBox QAbstractItemView {"
            f"background:{t['field_alt']}; color:{t['text']};"
            f"border:1px solid {field_border}; border-radius:8px;"
            "padding:4px; outline:0px; selection-background-color:#1f6f84;"
            "}"
            "#editorToolCard QLineEdit:disabled,"
            "#editorToolCard QComboBox:disabled,"
            "#editorToolCard QSpinBox:disabled,"
            "#editorToolCard QDoubleSpinBox:disabled,"
            "#editorToolCard QListWidget:disabled {"
            f"background:{disabled_background};"
            f"color:{disabled_text};"
            f"border:1px solid {t['border_soft']};"
            "}"
            "#editorToolCard QCheckBox {"
            f"color:{checkbox_text}; background:transparent;"
            "}"
            "#editorToolCard QCheckBox:disabled {"
            f"color:{disabled_text}; background:transparent;"
            "}"
            "#editorToolCard QPushButton {"
            f"background:{t['surface_strong']};"
            f"color:{t['text']};"
            f"border:1px solid {field_border};"
            "border-radius:8px; padding:7px 10px; font-weight:800;"
            "}"
            "#editorToolCard QPushButton:hover {"
            f"background:{t['accent_soft']};"
            f"border-color:{t['accent']};"
            "}"
            "#editorToolCard QPushButton:checked {"
            f"background:{t['primary']}; color:#071116; border-color:{t['primary']};"
            "}"
            "#editorToolCard QPushButton:disabled {"
            f"background:{disabled_background}; color:{disabled_text};"
            f"border-color:{t['border_soft']};"
            "}"
            "#editorToolCard QLabel#toolSectionTitle {"
            f"background:{t['surface_strong']};"
            f"color:{t['text']};"
            f"border:1px solid {t['border_soft']}; border-left:3px solid {t['accent']}; border-radius:6px;"
            "padding:6px 8px; font-size:11px; font-weight:900;"
            "}"
            "#editorToolCard QLabel#toolSectionHelper {"
            f"color:{t['muted']};"
            "background:transparent; font-size:11px; padding:0 2px 2px 2px;"
            "}"
            "#editorToolCard QLabel#toolValueLabel {"
            f"color:{field_text}; background:transparent; font-weight:600;"
            "}"
        )
        self._header.setStyleSheet(
            "#toolCardHeader {"
            f"background:{t['surface_alt']};"
            f"border-bottom:1px solid {t['border_soft']};"
            "border-top-left-radius:7px;"
            "border-top-right-radius:7px;"
            "}"
        )
        self._content.setStyleSheet(
            "#toolCardContent {"
            f"background:{t['surface']};"
            "}"
        )
        self._title_label.setStyleSheet(
            "font-size:13px; font-weight:900;"
            f"color:{t['text']};"
            "background:transparent; border:none; padding:0;"
        )
        self._chevron.setStyleSheet(
            f"color:{t['accent']}; font-size:20px; font-weight:900;"
            "background:transparent;"
        )
        for label in self._row_labels:
            label.setStyleSheet(
                "font-size:12px; font-weight:600; background:transparent;"
                f"color:{t['text_soft']};"
            )
        for control_type in (QComboBox, QSpinBox, QDoubleSpinBox):
            for control in self.findChildren(control_type):
                if isinstance(control, QComboBox):
                    control.setMaxVisibleItems(8)
                    control.setMinimumContentsLength(8)
                    view = control.view()
                    if view:
                        view.setMinimumWidth(max(220, control.width()))
                        view.setMaximumHeight(272)
                        view.setTextElideMode(Qt.ElideRight)
                palette = control.palette()
                for group in (QPalette.Active, QPalette.Inactive):
                    palette.setColor(group, QPalette.Text, QColor(field_text))
                    palette.setColor(
                        group, QPalette.ButtonText, QColor(field_text)
                    )
                palette.setColor(
                    QPalette.Disabled, QPalette.Text, QColor(disabled_text)
                )
                palette.setColor(
                    QPalette.Disabled,
                    QPalette.ButtonText,
                    QColor(disabled_text),
                )
                control.setPalette(palette)
