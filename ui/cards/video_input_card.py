"""Video picker and compact metadata summary."""

import os

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFileDialog, QLabel
from qfluentwidgets import FluentIcon, PrimaryPushButton

from backend.services.log_service import LogService
from backend.services.video_metadata_service import probe_video
from backend.services.video_project_state import VideoProjectState
from ui.cards.tool_card_base import ToolCard


class VideoInputCard(ToolCard):
    video_loaded = Signal(str)

    def __init__(self, state: VideoProjectState, parent=None):
        super().__init__("Video đầu vào", parent, collapsible=False, start_expanded=True)
        self._state = state

        open_button = PrimaryPushButton("Chọn video")
        open_button.setIcon(FluentIcon.FOLDER)
        open_button.clicked.connect(self._open_file)
        self.content_layout.addWidget(open_button)

        self._file_label = QLabel("Chưa chọn video")
        self._file_label.setWordWrap(True)
        self._file_label.setStyleSheet("font-size:12px; background:transparent;")
        self.content_layout.addWidget(self._file_label)

        self._meta_label = QLabel("Thời lượng —  |  Kích thước —")
        self._meta_label.setWordWrap(True)
        self._meta_label.setStyleSheet("font-size:11px; background:transparent;")
        self.content_layout.addWidget(self._meta_label)

    def _open_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Chọn video",
            "",
            "Video (*.mp4 *.avi *.mkv *.flv *.wmv *.mov *.webm);;Tất cả tệp (*.*)",
        )
        if not path:
            return

        log = LogService.instance()
        log.info(f"Đang đọc metadata: {os.path.basename(path)}")
        try:
            metadata = probe_video(path)
        except Exception as exc:
            log.error(f"Không thể mở video: {exc}")
            return

        self._state.set_video(path, metadata)
        self._file_label.setText(metadata.filename)
        self._meta_label.setText(
            f"{metadata.duration_str}  •  {metadata.resolution_str}  •  "
            f"{metadata.fps_str} fps\n"
            f"{metadata.codec.upper() or '—'}  •  {metadata.filesize_str}"
        )
        log.success(f"Đã mở video: {metadata.filename}")
        self.video_loaded.emit(path)
