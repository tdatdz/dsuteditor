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
            "window": "#030b14",
            "bg": "#071421",
            "surface": "#102337",
            "surface_alt": "#162e47",
            "surface_strong": "#1d3a57",
            "field": "#051321",
            "field_alt": "#0c2238",
            "border": "#426b8c",
            "border_soft": "#315370",
            "text": "#f7fbff",
            "text_soft": "#e8f3ff",
            "muted": "#c2d5e8",
            "disabled_bg": "#18283b",
            "disabled_text": "#9eb2c8",
            "accent": "#39dff1",
            "accent_soft": "#123f4f",
            "primary": "#45e4f2",
            "danger": "#ff5364",
            "success": "#4dde80",
            "warning": "#ffce48",
            "preview": "#010814",
            "selection_text": "#061117",
        }
    return {
        "window": "#e7eff7",
        "bg": "#f2f6fb",
        "surface": "#ffffff",
        "surface_alt": "#e7f0f8",
        "surface_strong": "#d6e5f0",
        "field": "#ffffff",
        "field_alt": "#f7fbff",
        "border": "#8fa9bf",
        "border_soft": "#b4c6d7",
        "text": "#102235",
        "text_soft": "#20384e",
        "muted": "#3e5872",
        "disabled_bg": "#dfe8f1",
        "disabled_text": "#657b91",
        "accent": "#16b8cc",
        "accent_soft": "#d7f4f8",
        "primary": "#20c6d8",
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
        font-weight: 500;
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
        border-radius: 9px;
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
        font-size: 14px;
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
        border-radius: 8px;
        selection-background-color: {t["accent"]};
        selection-color: {t["selection_text"]};
        padding: 6px 9px;
        min-height: 30px;
    }}

    QLineEdit:hover, QTextEdit:hover, QPlainTextEdit:hover, QListWidget:hover,
    QTreeWidget:hover, QTableWidget:hover, QTableView:hover, QComboBox:hover,
    QSpinBox:hover, QDoubleSpinBox:hover {{
        border-color: {t["accent"]};
        background: {t["field_alt"]};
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
        padding: 8px 9px;
        font-weight: 800;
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
        border-radius: 8px;
        padding: 8px 13px;
        min-height: 34px;
        font-weight: 800;
    }}

    QPushButton:hover {{
        background: {t["accent_soft"]};
        color: {t["text"]};
        border-color: {t["accent"]};
    }}

    QPushButton:pressed {{
        background: {t["field_alt"]};
        border-color: {t["primary"]};
    }}

    PrimaryPushButton {{
        background: {t["primary"]};
        color: #061117;
        border: 1px solid {t["primary"]};
        border-radius: 8px;
        font-weight: 900;
    }}

    PrimaryPushButton:hover {{
        background: #65e9f5;
        border-color: #65e9f5;
        color: #061117;
    }}

    PrimaryPushButton:disabled {{
        background: {t["disabled_bg"]};
        color: {t["disabled_text"]};
        border: 1px solid {t["border_soft"]};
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

    QCheckBox::indicator:hover, QRadioButton::indicator:hover {{
        border-color: {t["accent"]};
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
