"""Shared desktop SaaS design system for the I'm Dsut UI.

The app is PySide6/QSS, so this module keeps design tokens and the global
stylesheet together. Feature screens may still have local object names for
layout-specific pieces, but colors, text scale, radii, control heights and
states should come from here.
"""

from __future__ import annotations

from copy import deepcopy


FONT_FAMILY = '"Segoe UI"'


_DARK_TOKENS: dict[str, str] = {
    "BG_APP": "#08111B",
    "BG_TOPBAR": "#0A1420",
    "BG_SURFACE_1": "#0D1927",
    "BG_SURFACE_2": "#122235",
    "BG_SURFACE_3": "#162A40",
    "BG_INPUT": "#0A1724",
    "BG_PREVIEW": "#02070F",
    "BORDER_SUBTLE": "#24384C",
    "BORDER_DEFAULT": "#31506A",
    "BORDER_ACTIVE": "#39D0FF",
    "TEXT_PRIMARY": "#F4F8FC",
    "TEXT_SECONDARY": "#B6C5D5",
    "TEXT_MUTED": "#7F93A8",
    "TEXT_DISABLED": "#5E7186",
    "DISABLED_BG": "#152233",
    "ACCENT": "#39D0FF",
    "ACCENT_HOVER": "#54DBFF",
    "SUCCESS": "#19C37D",
    "WARNING": "#F3B64F",
    "DANGER": "#F05D6C",
    "INFO": "#4DA3FF",
    "SELECTION_TEXT": "#061117",
    "RADIUS_XS": "6px",
    "RADIUS_SM": "8px",
    "RADIUS_MD": "10px",
    "RADIUS_LG": "12px",
    "SPACE_1": "4px",
    "SPACE_2": "8px",
    "SPACE_3": "12px",
    "SPACE_4": "16px",
    "SPACE_5": "20px",
    "FONT_APP_TITLE": "24px",
    "FONT_PAGE_TITLE": "22px",
    "FONT_SECTION_TITLE": "16px",
    "FONT_LABEL": "13px",
    "FONT_BODY": "14px",
    "FONT_META": "12px",
    "WEIGHT_REGULAR": "500",
    "WEIGHT_LABEL": "600",
    "WEIGHT_STRONG": "700",
    "WEIGHT_HEAVY": "800",
    "CONTROL_HEIGHT": "40px",
    "BUTTON_HEIGHT": "40px",
}


_LIGHT_TOKENS: dict[str, str] = {
    "BG_APP": "#EFF5FA",
    "BG_TOPBAR": "#F8FBFE",
    "BG_SURFACE_1": "#FFFFFF",
    "BG_SURFACE_2": "#E8F1F8",
    "BG_SURFACE_3": "#D8E8F2",
    "BG_INPUT": "#FFFFFF",
    "BG_PREVIEW": "#071019",
    "BORDER_SUBTLE": "#C5D5E2",
    "BORDER_DEFAULT": "#8EA9BE",
    "BORDER_ACTIVE": "#16B8CC",
    "TEXT_PRIMARY": "#102235",
    "TEXT_SECONDARY": "#2F4963",
    "TEXT_MUTED": "#667D94",
    "TEXT_DISABLED": "#7D90A3",
    "DISABLED_BG": "#DDE8F1",
    "ACCENT": "#16B8CC",
    "ACCENT_HOVER": "#0FA7BB",
    "SUCCESS": "#148F66",
    "WARNING": "#A86F00",
    "DANGER": "#D94155",
    "INFO": "#236FD8",
    "SELECTION_TEXT": "#FFFFFF",
    "RADIUS_XS": "6px",
    "RADIUS_SM": "8px",
    "RADIUS_MD": "10px",
    "RADIUS_LG": "12px",
    "SPACE_1": "4px",
    "SPACE_2": "8px",
    "SPACE_3": "12px",
    "SPACE_4": "16px",
    "SPACE_5": "20px",
    "FONT_APP_TITLE": "24px",
    "FONT_PAGE_TITLE": "22px",
    "FONT_SECTION_TITLE": "16px",
    "FONT_LABEL": "13px",
    "FONT_BODY": "14px",
    "FONT_META": "12px",
    "WEIGHT_REGULAR": "500",
    "WEIGHT_LABEL": "600",
    "WEIGHT_STRONG": "700",
    "WEIGHT_HEAVY": "800",
    "CONTROL_HEIGHT": "40px",
    "BUTTON_HEIGHT": "40px",
}


def _hex_to_rgb(value: str) -> tuple[int, int, int]:
    value = value.strip().lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def with_alpha(hex_color: str, alpha: int) -> str:
    """Return a Qt-compatible rgba() color using an alpha value from 0 to 255."""
    r, g, b = _hex_to_rgb(hex_color)
    return f"rgba({r},{g},{b},{max(0, min(255, int(alpha)))})"


def enterprise_tokens(dark: bool) -> dict[str, str]:
    """Return design tokens plus legacy aliases used by existing screens."""
    t = deepcopy(_DARK_TOKENS if dark else _LIGHT_TOKENS)
    t.update(
        {
            # Legacy aliases kept stable for existing UI modules.
            "window": t["BG_TOPBAR"],
            "bg": t["BG_APP"],
            "surface": t["BG_SURFACE_1"],
            "surface_alt": t["BG_SURFACE_2"],
            "surface_strong": t["BG_SURFACE_3"],
            "field": t["BG_INPUT"],
            "field_alt": t["BG_SURFACE_2"],
            "border": t["BORDER_DEFAULT"],
            "border_soft": t["BORDER_SUBTLE"],
            "border_active": t["BORDER_ACTIVE"],
            "text": t["TEXT_PRIMARY"],
            "text_soft": t["TEXT_SECONDARY"],
            "muted": t["TEXT_MUTED"],
            "disabled_bg": t["DISABLED_BG"],
            "disabled_text": t["TEXT_DISABLED"],
            "accent": t["ACCENT"],
            "accent_hover": t["ACCENT_HOVER"],
            "accent_soft": with_alpha(t["ACCENT"], 34 if dark else 28),
            "primary": t["ACCENT"],
            "success": t["SUCCESS"],
            "warning": t["WARNING"],
            "danger": t["DANGER"],
            "info": t["INFO"],
            "preview": t["BG_PREVIEW"],
            "selection_text": t["SELECTION_TEXT"],
            "radius": t["RADIUS_SM"],
            "control_height": t["CONTROL_HEIGHT"],
            "button_height": t["BUTTON_HEIGHT"],
            "font_body": t["FONT_BODY"],
            "font_label": t["FONT_LABEL"],
            "font_meta": t["FONT_META"],
        }
    )
    return t


def status_background(tokens: dict[str, str], tone: str) -> str:
    colors = {
        "success": tokens["SUCCESS"],
        "warning": tokens["WARNING"],
        "danger": tokens["DANGER"],
        "info": tokens["INFO"],
        "accent": tokens["ACCENT"],
        "muted": tokens["TEXT_MUTED"],
    }
    return with_alpha(colors.get(tone, tokens["TEXT_MUTED"]), 34)


def enterprise_app_stylesheet(dark: bool) -> str:
    """Global Qt stylesheet for the product shell and shared controls."""
    t = enterprise_tokens(dark)
    return f"""
    QWidget {{
        font-family: {FONT_FAMILY};
        font-size: {t["FONT_BODY"]};
        font-weight: {t["WEIGHT_REGULAR"]};
        color: {t["TEXT_PRIMARY"]};
        background: {t["BG_APP"]};
    }}

    QWidget:disabled {{
        color: {t["TEXT_DISABLED"]};
    }}

    QLabel {{
        color: {t["TEXT_PRIMARY"]};
        background: transparent;
    }}

    QLabel#appPageTitle {{
        color: {t["TEXT_PRIMARY"]};
        font-size: {t["FONT_PAGE_TITLE"]};
        font-weight: {t["WEIGHT_STRONG"]};
        background: transparent;
    }}

    QLabel#autoSectionTitle,
    QLabel#ttsSectionTitle,
    QLabel#ocrSectionTitle,
    QLabel#toolSectionTitle {{
        color: {t["TEXT_PRIMARY"]};
        font-size: {t["FONT_SECTION_TITLE"]};
        font-weight: {t["WEIGHT_STRONG"]};
        background: transparent;
    }}

    QLabel#autoSectionHint,
    QLabel#ttsSectionHint,
    QLabel#autoHelper,
    QLabel#ocrHelperText,
    QLabel#toolSectionHelper,
    QLabel#ocrPageHint,
    QLabel#appPanelHint {{
        color: {t["TEXT_MUTED"]};
        font-size: {t["FONT_META"]};
        background: transparent;
    }}

    QLabel#appPanelTitle {{
        color: {t["TEXT_PRIMARY"]};
        font-size: {t["FONT_SECTION_TITLE"]};
        font-weight: {t["WEIGHT_STRONG"]};
        background: transparent;
    }}

    QScrollArea, QStackedWidget, QFrame {{
        background: transparent;
        border: none;
    }}

    CardWidget,
    QFrame[appRole="panel"],
    QWidget[appRole="panel"] {{
        background: {t["BG_SURFACE_1"]};
        border: 1px solid {t["BORDER_DEFAULT"]};
        border-radius: {t["RADIUS_SM"]};
    }}

    QFrame[appRole="card"],
    QWidget[appRole="card"] {{
        background: {t["BG_SURFACE_2"]};
        border: 1px solid {t["BORDER_SUBTLE"]};
        border-radius: {t["RADIUS_SM"]};
    }}

    QFrame[appRole="separator"] {{
        color: {t["BORDER_SUBTLE"]};
        background: {t["BORDER_SUBTLE"]};
        max-height: 1px;
        border: 0;
    }}

    QLineEdit, QTextEdit, QPlainTextEdit, QListWidget, QTreeWidget,
    QTableWidget, QTableView, QComboBox, QSpinBox, QDoubleSpinBox {{
        background: {t["BG_INPUT"]};
        color: {t["TEXT_PRIMARY"]};
        border: 1px solid {t["BORDER_DEFAULT"]};
        border-radius: {t["RADIUS_SM"]};
        selection-background-color: {t["ACCENT"]};
        selection-color: {t["SELECTION_TEXT"]};
        padding: 7px 10px;
        min-height: {t["CONTROL_HEIGHT"]};
        font-weight: {t["WEIGHT_REGULAR"]};
    }}

    QLineEdit:hover, QTextEdit:hover, QPlainTextEdit:hover, QListWidget:hover,
    QTreeWidget:hover, QTableWidget:hover, QTableView:hover, QComboBox:hover,
    QSpinBox:hover, QDoubleSpinBox:hover {{
        border-color: {t["BORDER_ACTIVE"]};
        background: {t["BG_SURFACE_2"]};
    }}

    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QListWidget:focus,
    QTableWidget:focus, QTableView:focus, QComboBox:focus, QSpinBox:focus,
    QDoubleSpinBox:focus {{
        border-color: {t["BORDER_ACTIVE"]};
        background: {t["BG_SURFACE_2"]};
    }}

    QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled,
    QListWidget:disabled, QTreeWidget:disabled, QTableWidget:disabled,
    QTableView:disabled, QComboBox:disabled, QSpinBox:disabled,
    QDoubleSpinBox:disabled {{
        background: {t["DISABLED_BG"]};
        color: {t["TEXT_DISABLED"]};
        border-color: {t["BORDER_SUBTLE"]};
    }}

    QComboBox {{
        padding-right: 34px;
    }}

    QComboBox::drop-down {{
        border: 0;
        border-left: 1px solid {t["BORDER_SUBTLE"]};
        width: 34px;
        background: {t["BG_SURFACE_3"]};
        border-top-right-radius: {t["RADIUS_SM"]};
        border-bottom-right-radius: {t["RADIUS_SM"]};
    }}

    QComboBox QAbstractItemView {{
        background: {t["BG_SURFACE_2"]};
        color: {t["TEXT_PRIMARY"]};
        border: 1px solid {t["BORDER_DEFAULT"]};
        border-radius: {t["RADIUS_SM"]};
        padding: 4px;
        outline: 0;
        selection-background-color: {t["accent_soft"]};
        selection-color: {t["TEXT_PRIMARY"]};
    }}

    QPlainTextEdit {{
        font-family: Consolas, "Cascadia Mono", monospace;
        font-size: {t["FONT_META"]};
    }}

    QHeaderView::section {{
        background: {t["BG_SURFACE_3"]};
        color: {t["TEXT_PRIMARY"]};
        border: 0;
        border-right: 1px solid {t["BORDER_DEFAULT"]};
        border-bottom: 1px solid {t["BORDER_DEFAULT"]};
        padding: 8px 10px;
        font-weight: {t["WEIGHT_HEAVY"]};
        min-height: 34px;
    }}

    QTableWidget, QTableView {{
        gridline-color: {t["BORDER_SUBTLE"]};
        alternate-background-color: {t["BG_SURFACE_2"]};
    }}

    QTableWidget::item, QTableView::item {{
        padding: 6px 8px;
        border-bottom: 1px solid {t["BORDER_SUBTLE"]};
    }}

    QTableWidget::item:selected, QTableView::item:selected {{
        background: {t["accent_soft"]};
        color: {t["TEXT_PRIMARY"]};
    }}

    QPushButton {{
        background: {t["BG_SURFACE_3"]};
        color: {t["TEXT_SECONDARY"]};
        border: 1px solid {t["BORDER_DEFAULT"]};
        border-radius: {t["RADIUS_SM"]};
        padding: 7px 13px;
        min-height: {t["BUTTON_HEIGHT"]};
        font-size: {t["FONT_BODY"]};
        font-weight: {t["WEIGHT_LABEL"]};
    }}

    QPushButton:hover {{
        background: {t["accent_soft"]};
        color: {t["TEXT_PRIMARY"]};
        border-color: {t["BORDER_ACTIVE"]};
    }}

    QPushButton:focus {{
        border-color: {t["BORDER_ACTIVE"]};
    }}

    QPushButton:pressed {{
        background: {t["BG_INPUT"]};
        border-color: {t["ACCENT_HOVER"]};
    }}

    QPushButton:disabled {{
        background: {t["DISABLED_BG"]};
        color: {t["TEXT_DISABLED"]};
        border-color: {t["BORDER_SUBTLE"]};
    }}

    PrimaryPushButton,
    QPushButton[variant="primary"] {{
        background: {t["ACCENT"]};
        color: {t["SELECTION_TEXT"]};
        border: 1px solid {t["ACCENT"]};
        font-weight: {t["WEIGHT_HEAVY"]};
    }}

    PrimaryPushButton:hover,
    QPushButton[variant="primary"]:hover {{
        background: {t["ACCENT_HOVER"]};
        border-color: {t["ACCENT_HOVER"]};
        color: {t["SELECTION_TEXT"]};
    }}

    QPushButton[variant="ghost"] {{
        background: transparent;
        color: {t["TEXT_SECONDARY"]};
        border-color: transparent;
    }}

    QPushButton[variant="ghost"]:hover {{
        background: {t["BG_SURFACE_2"]};
        border-color: {t["BORDER_SUBTLE"]};
        color: {t["TEXT_PRIMARY"]};
    }}

    QPushButton[variant="danger"] {{
        background: {with_alpha(t["DANGER"], 32)};
        color: {t["DANGER"]};
        border-color: {with_alpha(t["DANGER"], 140)};
    }}

    QPushButton[variant="danger"]:hover {{
        background: {with_alpha(t["DANGER"], 48)};
        border-color: {t["DANGER"]};
    }}

    QCheckBox, QRadioButton {{
        color: {t["TEXT_SECONDARY"]};
        background: transparent;
        spacing: 8px;
    }}

    QCheckBox:disabled, QRadioButton:disabled {{
        color: {t["TEXT_DISABLED"]};
    }}

    QCheckBox::indicator, QRadioButton::indicator {{
        width: 18px;
        height: 18px;
        border: 1px solid {t["BORDER_DEFAULT"]};
        background: {t["BG_INPUT"]};
    }}

    QCheckBox::indicator {{
        border-radius: {t["RADIUS_XS"]};
    }}

    QRadioButton::indicator {{
        border-radius: 9px;
    }}

    QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
        background: {t["ACCENT"]};
        border-color: {t["ACCENT"]};
    }}

    QSlider::groove:horizontal {{
        height: 4px;
        background: {t["BORDER_SUBTLE"]};
        border-radius: 2px;
    }}

    QSlider::sub-page:horizontal {{
        background: {t["ACCENT"]};
        border-radius: 2px;
    }}

    QSlider::add-page:horizontal {{
        background: {t["BORDER_SUBTLE"]};
        border-radius: 2px;
    }}

    QSlider::handle:horizontal {{
        width: 16px;
        height: 16px;
        margin: -6px 0;
        border-radius: 8px;
        background: {t["TEXT_PRIMARY"]};
        border: 1px solid {t["ACCENT"]};
    }}

    QProgressBar {{
        background: {t["BORDER_SUBTLE"]};
        color: {t["TEXT_PRIMARY"]};
        border: 1px solid {t["BORDER_SUBTLE"]};
        border-radius: {t["RADIUS_XS"]};
        min-height: 8px;
        text-align: center;
    }}

    QProgressBar::chunk {{
        background: {t["ACCENT"]};
        border-radius: {t["RADIUS_XS"]};
    }}

    QLabel[appRole="statusChip"] {{
        border-radius: {t["RADIUS_SM"]};
        padding: 5px 10px;
        font-size: {t["FONT_META"]};
        font-weight: {t["WEIGHT_STRONG"]};
        background: {status_background(t, "muted")};
        color: {t["TEXT_SECONDARY"]};
        border: 1px solid {t["BORDER_SUBTLE"]};
    }}

    QLabel[statusTone="success"] {{
        color: {t["SUCCESS"]};
        background: {status_background(t, "success")};
        border-color: {with_alpha(t["SUCCESS"], 130)};
    }}

    QLabel[statusTone="warning"] {{
        color: {t["WARNING"]};
        background: {status_background(t, "warning")};
        border-color: {with_alpha(t["WARNING"], 130)};
    }}

    QLabel[statusTone="danger"] {{
        color: {t["DANGER"]};
        background: {status_background(t, "danger")};
        border-color: {with_alpha(t["DANGER"], 130)};
    }}

    QLabel[statusTone="info"],
    QLabel[statusTone="accent"] {{
        color: {t["ACCENT"]};
        background: {status_background(t, "accent")};
        border-color: {with_alpha(t["ACCENT"], 130)};
    }}

    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 2px;
    }}

    QScrollBar::handle:vertical {{
        background: {t["BORDER_DEFAULT"]};
        border-radius: 5px;
        min-height: 36px;
    }}

    QScrollBar::handle:vertical:hover {{
        background: {t["ACCENT"]};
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
        background: {t["BORDER_DEFAULT"]};
        border-radius: 5px;
        min-width: 36px;
    }}

    QScrollBar::handle:horizontal:hover {{
        background: {t["ACCENT"]};
    }}

    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
        width: 0;
        background: transparent;
    }}

    QSplitter::handle {{
        background: {t["BORDER_SUBTLE"]};
    }}

    QToolTip {{
        background: {t["BG_SURFACE_3"]};
        color: {t["TEXT_PRIMARY"]};
        border: 1px solid {t["BORDER_DEFAULT"]};
        padding: 6px 8px;
        border-radius: {t["RADIUS_XS"]};
    }}
    """
