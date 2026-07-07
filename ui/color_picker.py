"""Shared themed color picker for editor and batch render screens."""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QColorDialog, QPushButton
from qfluentwidgets import isDarkTheme

from ui.enterprise_theme import enterprise_tokens


class ThemedColorPickerDialog(QColorDialog):
    """Full Qt color picker styled to match the app's dark editor UI."""

    def __init__(self, initial: str = "#FFFFFF", parent=None):
        color = QColor(initial)
        if not color.isValid():
            color = QColor("#FFFFFF")
        super().__init__(color, parent)
        self.setWindowTitle("Select Color")
        self.setModal(True)
        self.setOption(QColorDialog.DontUseNativeDialog, True)
        self.setOption(QColorDialog.ShowAlphaChannel, False)
        self.setCurrentColor(color)
        self.resize(660, 470)
        self._apply_theme()
        QTimer.singleShot(0, self._hide_screen_picker_buttons)

    def _apply_theme(self) -> None:
        dark = self._is_dark_context()
        t = enterprise_tokens(dark)
        if dark:
            dialog_bg = "#171b22"
            panel_bg = "#101722"
            field_bg = "#071421"
            field_alt = "#0d2033"
            border = "#2d4056"
            text = "#f4f8fc"
            muted = "#a7b9ce"
            button_bg = "#1c2634"
            button_hover = "#123a4b"
            accent = "#41dff1"
        else:
            dialog_bg = t["surface"]
            panel_bg = t["field_alt"]
            field_bg = t["field"]
            field_alt = t["surface_alt"]
            border = t["border"]
            text = t["text"]
            muted = t["muted"]
            button_bg = t["surface_strong"]
            button_hover = t["accent_soft"]
            accent = t["accent"]

        palette = self.palette()
        palette.setColor(QPalette.Window, QColor(dialog_bg))
        palette.setColor(QPalette.Base, QColor(field_bg))
        palette.setColor(QPalette.AlternateBase, QColor(field_alt))
        palette.setColor(QPalette.Button, QColor(button_bg))
        palette.setColor(QPalette.Text, QColor(text))
        palette.setColor(QPalette.WindowText, QColor(text))
        palette.setColor(QPalette.ButtonText, QColor(text))
        palette.setColor(QPalette.PlaceholderText, QColor(muted))
        self.setPalette(palette)

        self.setStyleSheet(
            f"QColorDialog {{ background:{dialog_bg}; color:{text}; }}"
            f"QWidget {{ background:{dialog_bg}; color:{text}; }}"
            f"QLabel {{ color:{text}; background:transparent; }}"
            f"QGroupBox {{ color:{text}; border:0px; background:transparent; font-weight:700; }}"
            f"QFrame {{ background:{panel_bg}; border:0px; }}"
            f"QLineEdit, QSpinBox {{"
            f" background:{field_bg}; color:{text}; border:1px solid {border};"
            " border-radius:4px; min-height:24px; padding:3px 8px;"
            " selection-background-color:#29c7d8; selection-color:#061117;"
            "}"
            f"QLineEdit:focus, QSpinBox:focus {{ border-color:{accent}; background:{field_alt}; }}"
            f"QSpinBox::up-button, QSpinBox::down-button {{"
            f" background:{field_alt}; border-left:1px solid {border}; width:18px;"
            "}"
            f"QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background:{button_hover}; }}"
            f"QPushButton {{"
            f" background:{button_bg}; color:{text}; border:1px solid {border};"
            " border-radius:6px; padding:6px 12px; min-height:28px; font-weight:600;"
            "}"
            f"QPushButton:hover {{ background:{button_hover}; border-color:{accent}; color:{text}; }}"
            f"QPushButton:pressed {{ background:{field_alt}; }}"
            f"QPushButton:disabled {{ background:{panel_bg}; color:{muted}; border-color:{border}; }}"
        )

    def _is_dark_context(self) -> bool:
        if isDarkTheme():
            return True
        for widget in (self.parentWidget(), QApplication.instance()):
            if widget is None:
                continue
            try:
                if widget.palette().color(QPalette.Window).lightness() < 128:
                    return True
            except Exception:
                continue
        return False

    def _hide_screen_picker_buttons(self) -> None:
        for button in self.findChildren(QPushButton):
            text = button.text().casefold()
            if "screen" in text or "pick" in text:
                button.hide()
                button.setEnabled(False)

    def selected_color(self) -> QColor:
        color = self.selectedColor()
        if color.isValid():
            return color
        color = self.currentColor()
        return color if color.isValid() else QColor("#FFFFFF")
