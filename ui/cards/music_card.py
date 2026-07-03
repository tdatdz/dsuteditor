"""Background music controls."""

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QLabel,
    QSlider,
)
from qfluentwidgets import FluentIcon, PushButton

from backend.services.log_service import LogService
from backend.services.video_project_state import AudioTrack, VideoProjectState
from ui.cards.tool_card_base import ToolCard


class MusicCard(ToolCard):
    def __init__(self, state: VideoProjectState, parent=None):
        super().__init__("4. Nhạc nền", parent, start_expanded=False)
        self._state = state

        select_button = PushButton("Chọn file âm thanh")
        select_button.setIcon(FluentIcon.MUSIC)
        select_button.clicked.connect(self._pick_file)
        self.content_layout.addWidget(select_button)

        self._name = QLabel("Chưa chọn")
        self._name.setStyleSheet("font-size:11px; background:transparent;")
        self.content_layout.addWidget(self._name)

        volume = QSlider(Qt.Horizontal)
        volume.setRange(0, 100)
        volume.setValue(80)
        self._volume_label = QLabel("80%")
        volume.valueChanged.connect(self._set_volume)
        row = self.add_row("Âm lượng", volume)
        row.addWidget(self._volume_label)

        self._delay = QDoubleSpinBox()
        self._delay.setRange(0, 99999)
        self._delay.setSuffix(" s")
        self._delay.valueChanged.connect(self._update_track)
        self.add_row("Delay", self._delay)

        self._duration = QDoubleSpinBox()
        self._duration.setRange(0, 99999)
        self._duration.setSuffix(" s")
        self._duration.setSpecialValueText("Đến hết")
        self._duration.valueChanged.connect(self._update_track)
        self.add_row("Thời lượng", self._duration)

        self._loop = QCheckBox("Lặp nhạc đến hết video")
        self._loop.toggled.connect(self._update_track)
        self.content_layout.addWidget(self._loop)

    def _pick_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Chọn âm thanh",
            "",
            "Audio (*.mp3 *.wav *.ogg *.aac *.m4a *.flac);;Tất cả tệp (*.*)",
        )
        if not path:
            return
        self._state.audio_tracks = [AudioTrack(path=path)]
        self._name.setText(os.path.basename(path))
        self._update_track()
        LogService.instance().success(f"Đã chọn nhạc: {os.path.basename(path)}")

    def _set_volume(self, value: int) -> None:
        self._volume_label.setText(f"{value}%")
        if self._state.audio_tracks:
            self._state.audio_tracks[0].volume = value / 100
            self._state.state_changed.emit()

    def _update_track(self, *_args) -> None:
        if not self._state.audio_tracks:
            return
        track = self._state.audio_tracks[0]
        track.delay = self._delay.value()
        track.duration = self._duration.value()
        track.loop = self._loop.isChecked()
        self._state.state_changed.emit()
