"""Video transform, playback-preview and output frame-rate controls."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QSlider,
    QSpinBox,
    QWidget,
)

from backend.services.video_project_state import VideoProjectState
from ui.cards.tool_card_base import ToolCard


class TransformCard(ToolCard):
    def __init__(self, state: VideoProjectState, parent=None):
        super().__init__("1. Hình ảnh & tốc độ", parent, start_expanded=True)
        self._state = state

        zoom = QDoubleSpinBox()
        zoom.setRange(100, 300)
        zoom.setValue(100)
        zoom.setSuffix("%")
        zoom.setSingleStep(5)
        zoom.valueChanged.connect(self._set_zoom)
        self.add_row("Thu phóng", zoom)

        speed_control = QWidget()
        speed_layout = QHBoxLayout(speed_control)
        speed_layout.setContentsMargins(0, 0, 0, 0)
        speed_layout.setSpacing(8)
        speed_slider = QSlider(Qt.Horizontal)
        speed_slider.setRange(25, 300)
        speed_slider.setValue(100)
        speed_spin = QDoubleSpinBox()
        speed_spin.setRange(0.25, 3.0)
        speed_spin.setDecimals(2)
        speed_spin.setSingleStep(0.01)
        speed_spin.setValue(1.0)
        speed_spin.setSuffix("×")
        speed_spin.setFixedWidth(94)
        speed_slider.valueChanged.connect(
            lambda value: self._speed_from_slider(value, speed_spin)
        )
        speed_spin.valueChanged.connect(
            lambda value: self._speed_from_spin(value, speed_slider)
        )
        speed_layout.addWidget(speed_slider, 1)
        speed_layout.addWidget(speed_spin)
        self.add_row("Tốc độ", speed_control)

        rotation = QComboBox()
        for label, value in (("Không xoay", 0), ("90°", 90), ("180°", 180), ("270°", 270)):
            rotation.addItem(label, value)
        rotation.currentIndexChanged.connect(
            lambda: self._set_rotation(rotation.currentData())
        )
        self.add_row("Xoay", rotation)

        fps_control = QWidget()
        fps_layout = QHBoxLayout(fps_control)
        fps_layout.setContentsMargins(0, 0, 0, 0)
        fps_layout.setSpacing(8)
        fps_slider = QSlider(Qt.Horizontal)
        fps_slider.setRange(5, 120)
        fps_slider.setValue(60)
        fps_spin = QSpinBox()
        fps_spin.setRange(5, 120)
        fps_spin.setValue(60)
        fps_spin.setSuffix(" fps")
        fps_spin.setFixedWidth(100)
        fps_slider.valueChanged.connect(
            lambda value: self._fps_from_slider(value, fps_spin)
        )
        fps_spin.valueChanged.connect(
            lambda value: self._fps_from_spin(value, fps_slider)
        )
        fps_control.setToolTip(
            "Nhịp cập nhật khi phát preview. Nếu cao hơn FPS gốc, frame sẽ được lặp."
        )
        fps_layout.addWidget(fps_slider, 1)
        fps_layout.addWidget(fps_spin)
        self.add_row("FPS phát", fps_control)

        native_fps = QCheckBox("Khóa theo FPS gốc của video")
        native_fps.setChecked(False)
        native_fps.toggled.connect(
            lambda checked: self._toggle_native_fps(
                checked, fps_control, fps_spin.value()
            )
        )
        self.content_layout.addWidget(native_fps)

        output_fps = QComboBox()
        output_fps.addItem("Giữ FPS gốc", 0.0)
        for value in (24, 25, 30, 50, 60):
            output_fps.addItem(f"{value} fps", float(value))
        output_fps.currentIndexChanged.connect(
            lambda: self._set_output_fps(output_fps.currentData())
        )
        output_fps.setToolTip(
            "FPS của video xuất. Thay đổi FPS không làm video nhanh hoặc chậm."
        )
        self.add_row("FPS xuất", output_fps)

        volume = QSlider(Qt.Horizontal)
        volume.setRange(0, 150)
        volume.setValue(100)
        volume_label = QLabel("100%")
        volume_label.setObjectName("toolValueLabel")
        volume_label.setFixedWidth(40)
        volume.valueChanged.connect(
            lambda value: self._set_volume(value, volume_label)
        )
        volume_row = self.add_row("Âm lượng", volume)
        volume_row.addWidget(volume_label)

        toggles = QHBoxLayout()
        mute = QCheckBox("Tắt tiếng")
        mute.toggled.connect(self._set_mute)
        flip = QCheckBox("Lật ngang")
        flip.toggled.connect(self._set_flip)
        toggles.addWidget(mute)
        toggles.addWidget(flip)
        toggles.addStretch()
        self.content_layout.addLayout(toggles)

        hint = QLabel(
            "Mẹo: kéo trực tiếp chữ, logo hoặc vùng blur trong khung preview."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("font-size: 11px; color: #6f8399; padding-top: 4px;")
        self.content_layout.addWidget(hint)

    def _set_zoom(self, value: float) -> None:
        self._state.zoom = value / 100.0
        self._state.state_changed.emit()

    def _speed_from_slider(self, value: int, spin: QDoubleSpinBox) -> None:
        speed = value / 100
        spin.blockSignals(True)
        spin.setValue(speed)
        spin.blockSignals(False)
        self._state.speed = speed
        self._state.state_changed.emit()

    def _speed_from_spin(self, value: float, slider: QSlider) -> None:
        slider.blockSignals(True)
        slider.setValue(round(value * 100))
        slider.blockSignals(False)
        self._state.speed = float(value)
        self._state.state_changed.emit()

    def _set_rotation(self, value: int) -> None:
        self._state.rotation = int(value)
        self._state.state_changed.emit()

    def _fps_from_slider(self, value: int, spin: QSpinBox) -> None:
        spin.blockSignals(True)
        spin.setValue(value)
        spin.blockSignals(False)
        self._state.preview_fps = float(value)
        self._state.state_changed.emit()

    def _fps_from_spin(self, value: int, slider: QSlider) -> None:
        slider.blockSignals(True)
        slider.setValue(value)
        slider.blockSignals(False)
        self._state.preview_fps = float(value)
        self._state.state_changed.emit()

    def _toggle_native_fps(
        self, checked: bool, control: QWidget, selected_fps: int
    ) -> None:
        control.setEnabled(not checked)
        self._state.preview_fps = 0.0 if checked else float(selected_fps)
        self._state.state_changed.emit()

    def _set_output_fps(self, value: float) -> None:
        self._state.output_fps = float(value)
        self._state.state_changed.emit()

    def _set_volume(self, value: int, label: QLabel) -> None:
        label.setText(f"{value}%")
        self._state.volume = value / 100.0
        self._state.state_changed.emit()

    def _set_mute(self, checked: bool) -> None:
        self._state.mute = checked
        self._state.state_changed.emit()

    def _set_flip(self, checked: bool) -> None:
        self._state.flip_horizontal = checked
        self._state.state_changed.emit()
