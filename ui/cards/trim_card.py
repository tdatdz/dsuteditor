"""Mark time segments that should be removed during export."""

from PySide6.QtWidgets import QDoubleSpinBox, QHBoxLayout, QListWidget, QPushButton

from backend.services.log_service import LogService
from backend.services.video_project_state import TimeSegment, VideoProjectState
from ui.cards.tool_card_base import ToolCard


class TrimCard(ToolCard):
    def __init__(self, state: VideoProjectState, parent=None):
        super().__init__("6. Xóa đoạn thừa", parent, start_expanded=False)
        self._state = state

        self._start = QDoubleSpinBox()
        self._start.setRange(0, 99999)
        self._start.setSuffix(" s")
        self.add_row("Bắt đầu", self._start)

        self._end = QDoubleSpinBox()
        self._end.setRange(0, 99999)
        self._end.setSuffix(" s")
        self.add_row("Kết thúc", self._end)

        actions = QHBoxLayout()
        add_button = QPushButton("+ Thêm đoạn")
        delete_button = QPushButton("Xóa")
        add_button.clicked.connect(self._add_segment)
        delete_button.clicked.connect(self._delete_segment)
        actions.addWidget(add_button)
        actions.addWidget(delete_button)
        self.content_layout.addLayout(actions)

        self._list = QListWidget()
        self._list.setMaximumHeight(90)
        self.content_layout.addWidget(self._list)

    def _add_segment(self) -> None:
        segment = TimeSegment(self._start.value(), self._end.value())
        if segment.end <= segment.start:
            LogService.instance().warning("Thời điểm kết thúc phải lớn hơn bắt đầu.")
            return
        if self._state.metadata and segment.end > self._state.metadata.duration:
            LogService.instance().warning("Đoạn xóa vượt quá thời lượng video.")
            return
        self._state.remove_segments.append(segment)
        self._state.remove_segments.sort(key=lambda item: item.start)
        self._refresh()
        self._state.state_changed.emit()

    def _delete_segment(self) -> None:
        row = self._list.currentRow()
        if 0 <= row < len(self._state.remove_segments):
            self._state.remove_segments.pop(row)
            self._refresh()
            self._state.state_changed.emit()

    def _refresh(self) -> None:
        self._list.clear()
        for segment in self._state.remove_segments:
            self._list.addItem(f"{segment.start:.2f}s → {segment.end:.2f}s")
