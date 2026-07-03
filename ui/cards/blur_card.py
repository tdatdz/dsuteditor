"""Manage multiple editable blur regions."""

from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QHBoxLayout,
    QListWidget,
    QPushButton,
    QSpinBox,
)

from backend.services.video_project_state import BlurRegion, VideoProjectState
from ui.cards.tool_card_base import ToolCard


class BlurCard(ToolCard):
    def __init__(self, state: VideoProjectState, parent=None):
        super().__init__("3. Che mờ (blur)", parent, start_expanded=False)
        self._state = state
        self._loading = False
        self._state.selection_changed.connect(self._sync_external_selection)
        self._state.state_changed.connect(self._refresh_selected_values)

        actions = QHBoxLayout()
        add_button = QPushButton("+ Thêm vùng")
        delete_button = QPushButton("Xóa")
        add_button.clicked.connect(self._add_region)
        delete_button.clicked.connect(self._delete_region)
        actions.addWidget(add_button)
        actions.addWidget(delete_button)
        self.content_layout.addLayout(actions)

        self._list = QListWidget()
        self._list.setMaximumHeight(90)
        self._list.currentRowChanged.connect(self._load_selected)
        self.content_layout.addWidget(self._list)

        self._x = self._spin(0, 9999, 50)
        self.add_row("X", self._x)
        self._y = self._spin(0, 9999, 50)
        self.add_row("Y", self._y)
        self._width = self._spin(1, 9999, 240)
        self.add_row("Rộng", self._width)
        self._height = self._spin(1, 9999, 80)
        self.add_row("Cao", self._height)
        self._strength = self._spin(1, 100, 15)
        self.add_row("Độ mờ", self._strength)

        self._rotation = QDoubleSpinBox()
        self._rotation.setRange(-180, 180)
        self._rotation.setDecimals(1)
        self._rotation.setSuffix("°")
        self._rotation.valueChanged.connect(self._save_selected)
        self.add_row("Góc xoay", self._rotation)

        self._start = QDoubleSpinBox()
        self._start.setRange(0, 99999)
        self._start.setSuffix(" s")
        self._start.valueChanged.connect(self._save_selected)
        self.add_row("Bắt đầu", self._start)

        self._duration = QDoubleSpinBox()
        self._duration.setRange(0, 99999)
        self._duration.setSuffix(" s")
        self._duration.setSpecialValueText("Đến hết")
        self._duration.valueChanged.connect(self._save_selected)
        self.add_row("Thời lượng", self._duration)
        self._set_editor_enabled(False)

    def _spin(self, minimum: int, maximum: int, value: int) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(minimum, maximum)
        spin.setValue(value)
        spin.valueChanged.connect(self._save_selected)
        return spin

    def _set_editor_enabled(self, enabled: bool) -> None:
        for widget in (
            self._x,
            self._y,
            self._width,
            self._height,
            self._strength,
            self._rotation,
            self._start,
            self._duration,
        ):
            widget.setEnabled(enabled)

    def _add_region(self) -> None:
        region = BlurRegion()
        self._state.blur_regions.append(region)
        self._list.addItem(self._label(region))
        self._list.setCurrentRow(len(self._state.blur_regions) - 1)
        self._state.state_changed.emit()

    def _delete_region(self) -> None:
        row = self._list.currentRow()
        if 0 <= row < len(self._state.blur_regions):
            self._state.blur_regions.pop(row)
            self._list.takeItem(row)
            self._set_editor_enabled(bool(self._state.blur_regions))
            self._state.select_item()
            self._state.state_changed.emit()

    def _load_selected(self, row: int) -> None:
        if not 0 <= row < len(self._state.blur_regions):
            self._set_editor_enabled(False)
            return
        region = self._state.blur_regions[row]
        self._loading = True
        self._set_editor_enabled(True)
        self._x.setValue(region.x)
        self._y.setValue(region.y)
        self._width.setValue(region.width)
        self._height.setValue(region.height)
        self._strength.setValue(region.strength)
        self._rotation.setValue(region.rotation)
        self._start.setValue(region.start_time)
        self._duration.setValue(region.duration)
        self._loading = False
        self._state.select_item("blur", row)

    def _save_selected(self, *_args) -> None:
        row = self._list.currentRow()
        if self._loading or not 0 <= row < len(self._state.blur_regions):
            return
        region = self._state.blur_regions[row]
        region.x = self._x.value()
        region.y = self._y.value()
        region.width = self._width.value()
        region.height = self._height.value()
        region.strength = self._strength.value()
        region.rotation = self._rotation.value()
        region.start_time = self._start.value()
        region.duration = self._duration.value()
        self._list.item(row).setText(self._label(region))
        self._state.state_changed.emit()

    def _sync_external_selection(self, kind: str, index: int) -> None:
        if kind != "blur" or not 0 <= index < len(self._state.blur_regions):
            return
        if not self._expanded:
            self.toggle()
        if self._list.currentRow() != index:
            self._list.setCurrentRow(index)

    def _refresh_selected_values(self) -> None:
        if self._list.count() != len(self._state.blur_regions):
            self._list.blockSignals(True)
            self._list.clear()
            for item in self._state.blur_regions:
                self._list.addItem(self._label(item))
            self._list.blockSignals(False)
            if self._state.selected_item_type == "blur":
                self._list.setCurrentRow(self._state.selected_item_index)
        if self._state.selected_item_type != "blur":
            return
        row = self._state.selected_item_index
        if not 0 <= row < len(self._state.blur_regions):
            return
        region = self._state.blur_regions[row]
        self._loading = True
        self._x.setValue(region.x)
        self._y.setValue(region.y)
        self._width.setValue(region.width)
        self._height.setValue(region.height)
        self._rotation.setValue(region.rotation)
        self._loading = False

    @staticmethod
    def _label(region: BlurRegion) -> str:
        return f"Vùng {region.x},{region.y} • {region.width}×{region.height}"
