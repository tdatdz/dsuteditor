"""Shared enterprise-style UI tokens and stylesheet.

This module keeps the visual language in one place so the app does not drift
into one-off colors per tab.  Page-specific widgets can still override details,
but the defaults below make every mode feel like the same product.
"""

from __future__ import annotations


def enterprise_tokens(dark: bool) -> dict[str, str]:
    """Return the design tokens used by the shell and feature pages."""
    if dark:
        return {
            "window": "#06111d",
            "bg": "#07111d",
            "surface": "#0e1b2a",
            "surface_alt": "#122236",
            "surface_strong": "#17283d",
            "field": "#071421",
            "field_alt": "#0b1b2b",
            "border": "#21364c",
            "border_soft": "#17283a",
            "text": "#f4f8fc",
            "text_soft": "#dce8f4",
            "muted": "#8ca4be",
            "disabled_bg": "#111b29",
            "disabled_text": "#65788f",
            "accent": "#35d7e9",
            "accent_soft": "#0f3340",
            "primary": "#41dff1",
            "danger": "#ff5364",
            "success": "#4dde80",
            "warning": "#ffce48",
            "preview": "#030913",
            "selection_text": "#061117",
        }
    return {
        "window": "#edf3f8",
        "bg": "#f4f7fb",
        "surface": "#ffffff",
        "surface_alt": "#edf4fa",
        "surface_strong": "#e4edf5",
        "field": "#ffffff",
        "field_alt": "#f8fbfd",
        "border": "#c7d4e2",
        "border_soft": "#d9e3ec",
        "text": "#142437",
        "text_soft": "#22364a",
        "muted": "#5d7288",
        "disabled_bg": "#e2eaf2",
        "disabled_text": "#8797a8",
        "accent": "#20bfd1",
        "accent_soft": "#dff7fb",
        "primary": "#28c9dc",
        "danger": "#d94155",
        "success": "#148f66",
        "warning": "#9a6700",
        "preview": "#071019",
        "selection_text": "#ffffff",
    }


def enterprise_app_stylesheet(dark: bool) -> str:
    """Global Qt stylesheet for the product shell and common controls."""
    t = enterprise_tokens(dark)
    return f"""
    QWidget {{
        font-family: "Segoe UI";
        font-size: 13px;
        color: {t["text"]};
        background: {t["bg"]};
    }}

    QWidget:disabled {{
        color: {t["disabled_text"]};
    }}

    QScrollArea, QStackedWidget, QFrame {{
        background: transparent;
        border: none;
    }}

    CardWidget, QFrame#autoPreviewFrame {{
        background: {t["surface"]};
        border: 1px solid {t["border"]};
        border-radius: 14px;
    }}

    QLabel {{
        color: {t["text"]};
        background: transparent;
    }}

    QLabel#autoSectionTitle,
    QLabel#ttsSectionTitle,
    QLabel#ocrSectionTitle,
    QLabel#toolSectionTitle {{
        color: {t["text"]};
        font-weight: 800;
        background: transparent;
    }}

    QLabel#autoSectionHint,
    QLabel#ttsSectionHint,
    QLabel#autoHelper,
    QLabel#ocrHelperText,
    QLabel#toolSectionHelper,
    QLabel#ocrPageHint {{
        color: {t["muted"]};
        background: transparent;
    }}

    QLineEdit, QTextEdit, QPlainTextEdit, QListWidget, QTreeWidget,
    QTableWidget, QTableView, QComboBox, QSpinBox, QDoubleSpinBox {{
        background: {t["field"]};
        color: {t["text"]};
        border: 1px solid {t["border"]};
        border-radius: 9px;
        selection-background-color: {t["accent"]};
        selection-color: {t["selection_text"]};
        padding: 5px 8px;
        min-height: 28px;
    }}

    QComboBox QAbstractItemView {{
        background: {t["field_alt"]};
        color: {t["text"]};
        border: 1px solid {t["border"]};
        border-radius: 8px;
        padding: 4px;
        outline: 0;
        selection-background-color: {t["accent_soft"]};
        selection-color: {t["text"]};
    }}

    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QListWidget:focus,
    QTableWidget:focus, QTableView:focus, QComboBox:focus, QSpinBox:focus,
    QDoubleSpinBox:focus {{
        border: 1px solid {t["accent"]};
        background: {t["field_alt"]};
    }}

    QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled,
    QListWidget:disabled, QTreeWidget:disabled, QTableWidget:disabled,
    QTableView:disabled, QComboBox:disabled, QSpinBox:disabled,
    QDoubleSpinBox:disabled {{
        background: {t["disabled_bg"]};
        color: {t["disabled_text"]};
        border-color: {t["border_soft"]};
    }}

    QPlainTextEdit {{
        font-family: Consolas, "Cascadia Mono", monospace;
        font-size: 11px;
    }}

    QHeaderView::section {{
        background: {t["surface_strong"]};
        color: {t["text"]};
        border: 0;
        border-right: 1px solid {t["border"]};
        border-bottom: 1px solid {t["border"]};
        padding: 7px 8px;
        font-weight: 700;
    }}

    QTableWidget, QTableView {{
        gridline-color: {t["border_soft"]};
        alternate-background-color: {t["surface_alt"]};
    }}

    QTableWidget::item, QTableView::item {{
        padding: 5px 8px;
        border-bottom: 1px solid {t["border_soft"]};
    }}

    QTableWidget::item:selected, QTableView::item:selected {{
        background: {t["accent_soft"]};
        color: {t["text"]};
    }}

    QPushButton {{
        background: {t["surface_strong"]};
        color: {t["text_soft"]};
        border: 1px solid {t["border"]};
        border-radius: 10px;
        padding: 8px 13px;
        min-height: 32px;
        font-weight: 600;
    }}

    QPushButton:hover {{
        background: {t["accent_soft"]};
        color: {t["text"]};
        border-color: {t["accent"]};
    }}

    QPushButton:pressed {{
        background: {t["field_alt"]};
    }}

    PrimaryPushButton {{
        background: {t["primary"]};
        color: #061117;
        border: 1px solid {t["primary"]};
        border-radius: 10px;
        font-weight: 800;
    }}

    PrimaryPushButton:hover {{
        background: #65e9f5;
        border-color: #65e9f5;
        color: #061117;
    }}

    QPushButton:disabled {{
        background: {t["disabled_bg"]};
        color: {t["disabled_text"]};
        border-color: {t["border_soft"]};
    }}

    QCheckBox, QRadioButton {{
        color: {t["text_soft"]};
        background: transparent;
        spacing: 8px;
    }}

    QCheckBox:disabled, QRadioButton:disabled {{
        color: {t["disabled_text"]};
    }}

    QCheckBox::indicator, QRadioButton::indicator {{
        width: 18px;
        height: 18px;
        border: 1px solid {t["border"]};
        background: {t["field"]};
    }}

    QCheckBox::indicator {{
        border-radius: 5px;
    }}

    QRadioButton::indicator {{
        border-radius: 9px;
    }}

    QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
        background: {t["primary"]};
        border-color: {t["primary"]};
    }}

    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 2px;
    }}

    QScrollBar::handle:vertical {{
        background: {t["border"]};
        border-radius: 5px;
        min-height: 36px;
    }}

    QScrollBar::handle:vertical:hover {{
        background: {t["accent"]};
    }}

    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        height: 0;
        background: transparent;
    }}

    QScrollBar:horizontal {{
        background: transparent;
        height: 10px;
        margin: 2px;
    }}

    QScrollBar::handle:horizontal {{
        background: {t["border"]};
        border-radius: 5px;
        min-width: 36px;
    }}

    QScrollBar::handle:horizontal:hover {{
        background: {t["accent"]};
    }}

    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
        width: 0;
        background: transparent;
    }}

    QSplitter::handle {{
        background: {t["border_soft"]};
    }}

    QToolTip {{
        background: {t["surface_strong"]};
        color: {t["text"]};
        border: 1px solid {t["border"]};
        padding: 6px 8px;
        border-radius: 6px;
    }}
    """
