"""Logo and watermark controls."""

import os

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QDoubleSpinBox, QFileDialog, QLabel, QLineEdit, QSpinBox
from qfluentwidgets import FluentIcon, PushButton

from backend.services.log_service import LogService
from backend.services.video_project_state import LogoOverlay, VideoProjectState
from ui.cards.tool_card_base import ToolCard


class BrandingCard(ToolCard):
    def __init__(self, state: VideoProjectState, parent=None):
        super().__init__("5. Thương hiệu", parent, start_expanded=False)
        self._state = state
        self._loading = False
        self._state.selection_changed.connect(self._sync_external_selection)
        self._state.state_changed.connect(self._refresh_logo_values)

        select_button = PushButton("Chọn logo")
        select_button.setIcon(FluentIcon.PHOTO)
        select_button.clicked.connect(self._pick_logo)
        self.content_layout.addWidget(select_button)

        self._logo_name = QLabel("Chưa chọn")
        self._logo_name.setStyleSheet("font-size:11px; background:transparent;")
        self.content_layout.addWidget(self._logo_name)

        self._width = QSpinBox()
        self._width.setRange(10, 2000)
        self._width.setValue(120)
        self._width.valueChanged.connect(self._update_logo)
        self.add_row("Rộng logo", self._width)

        self._height = QSpinBox()
        self._height.setRange(10, 2000)
        self._height.setValue(120)
        self._height.valueChanged.connect(self._update_logo)
        self.add_row("Cao logo", self._height)

        self._rotation = QDoubleSpinBox()
        self._rotation.setRange(-180, 180)
        self._rotation.setDecimals(1)
        self._rotation.setSuffix("°")
        self._rotation.valueChanged.connect(self._update_logo)
        self.add_row("Góc xoay", self._rotation)

        self._x = QSpinBox()
        self._x.setRange(0, 9999)
        self._x.setValue(20)
        self._x.valueChanged.connect(self._update_logo)
        self.add_row("Vị trí X", self._x)

        self._y = QSpinBox()
        self._y.setRange(0, 9999)
        self._y.setValue(20)
        self._y.valueChanged.connect(self._update_logo)
        self.add_row("Vị trí Y", self._y)

        self._watermark = QLineEdit()
        self._watermark.setPlaceholderText("Watermark dạng chữ...")
        self._watermark.textChanged.connect(self._set_watermark)
        self.add_row("Watermark", self._watermark)

    def _pick_logo(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Chọn logo",
            "",
            "Ảnh (*.png *.jpg *.jpeg *.webp);;Tất cả tệp (*.*)",
        )
        if path:
            image = QImage(path)
            aspect_ratio = (
                image.width() / image.height()
                if not image.isNull() and image.height() > 0
                else 1.0
            )
            self._state.logo = LogoOverlay(
                path=path,
                aspect_ratio=aspect_ratio,
                height=round(120 / max(aspect_ratio, 0.01)),
            )
            self._loading = True
            self._height.setValue(self._state.logo.height)
            self._loading = False
            self._logo_name.setText(os.path.basename(path))
            self._update_logo()
            self._state.select_item("logo", 0)
            LogService.instance().success(f"Đã chọn logo: {os.path.basename(path)}")

    def _update_logo(self, *_args) -> None:
        if self._loading or not self._state.logo:
            return
        self._state.logo.width = self._width.value()
        self._state.logo.height = self._height.value()
        self._state.logo.rotation = self._rotation.value()
        self._state.logo.x = self._x.value()
        self._state.logo.y = self._y.value()
        self._state.state_changed.emit()

    def _set_watermark(self, text: str) -> None:
        self._state.watermark_text = text
        self._state.state_changed.emit()

    def _sync_external_selection(self, kind: str, index: int) -> None:
        if kind == "logo" and index == 0:
            if not self._expanded:
                self.toggle()
            self._refresh_logo_values()

    def _refresh_logo_values(self) -> None:
        if not self._state.logo:
            self._logo_name.setText("Chưa chọn")
            return
        self._logo_name.setText(os.path.basename(self._state.logo.path))
        if self._state.selected_item_type != "logo":
            return
        self._loading = True
        self._width.setValue(self._state.logo.width)
        self._height.setValue(
            self._state.logo.height
            or round(self._state.logo.width / max(self._state.logo.aspect_ratio, 0.01))
        )
        self._rotation.setValue(self._state.logo.rotation)
        self._x.setValue(self._state.logo.x)
        self._y.setValue(self._state.logo.y)
        self._loading = False
