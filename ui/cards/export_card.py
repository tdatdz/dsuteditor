"""Non-blocking FFmpeg export controls."""

import os
import re
from datetime import datetime

from PySide6.QtCore import QProcess, QSettings, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit
from qfluentwidgets import FluentIcon, PrimaryPushButton, ProgressBar, PushButton

from backend.config import APP_ROOT
from backend.services.log_service import LogService
from backend.services.video_export_service import build_export_command
from backend.services.video_project_state import VideoProjectState
from ui.cards.tool_card_base import ToolCard


class ExportCard(ToolCard):
    def __init__(self, state: VideoProjectState, parent=None):
        super().__init__("7. Xuất video", parent, start_expanded=False)
        self._state = state
        self._process = QProcess(self)
        self._process.setProcessChannelMode(QProcess.MergedChannels)
        self._process.readyReadStandardOutput.connect(self._read_output)
        self._process.finished.connect(self._finished)
        self._expected_duration = 1.0
        self._settings = QSettings("ImDsut", "VideoEditor")
        self._last_output_path = ""

        self._quality = QComboBox()
        self._quality.addItem("Mặc định (gần bản gốc)", "source")
        self._quality.addItem("Chất lượng cao", "high")
        self._quality.addItem("Cân bằng", "balanced")
        self._quality.addItem("Nhanh", "fast")
        self._quality.currentIndexChanged.connect(self._save_options)
        self.add_row("Chất lượng", self._quality)

        self._resolution = QComboBox()
        self._resolution.addItem("Mặc định (kích thước gốc)", "original")
        self._resolution.addItem("1080p", "1080p")
        self._resolution.addItem("720p", "720p")
        self._resolution.currentIndexChanged.connect(self._save_options)
        self.add_row("Kích thước", self._resolution)

        self._filename = QLineEdit()
        self._filename.setPlaceholderText("Tên video đầu ra")
        self.add_row("Tên file", self._filename)

        self._base_folder = str(
            self._settings.value(
                "export/base_folder",
                os.path.join(APP_ROOT, "output"),
            )
        )
        self._path = QLabel()
        self._path.setWordWrap(True)
        self._path.setStyleSheet("font-size:11px; background:transparent;")
        self.content_layout.addWidget(self._path)

        folder_actions = QHBoxLayout()
        self._choose_folder_button = PushButton("Chọn thư mục")
        self._choose_folder_button.setIcon(FluentIcon.FOLDER)
        self._choose_folder_button.clicked.connect(self._choose_folder)
        self._default_folder_button = PushButton("Đặt mặc định")
        self._default_folder_button.clicked.connect(self._set_default_folder)
        folder_actions.addWidget(self._choose_folder_button)
        folder_actions.addWidget(self._default_folder_button)
        self.content_layout.addLayout(folder_actions)

        self._export = PrimaryPushButton("Xuất video")
        self._export.setIcon(FluentIcon.SEND)
        self._export.clicked.connect(self._start_export)
        self.content_layout.addWidget(self._export)

        self._cancel = PushButton("Hủy export")
        self._cancel.setVisible(False)
        self._cancel.clicked.connect(self._cancel_export)
        self.content_layout.addWidget(self._cancel)

        self._progress = ProgressBar()
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self.content_layout.addWidget(self._progress)
        self._restore_saved_options()
        self._refresh_path_label()
        self._state.video_changed.connect(self._suggest_filename)

    def _save_options(self) -> None:
        self._state.quality = self._quality.currentData()
        self._state.resolution = self._resolution.currentData()
        self._state.output_folder = self._base_folder
        self._settings.setValue("export/quality", self._state.quality)
        self._settings.setValue("export/resolution", self._state.resolution)
        self._settings.setValue("export/base_folder", self._base_folder)
        self._state.state_changed.emit()

    def _restore_saved_options(self) -> None:
        quality = str(self._settings.value("export/quality", "source"))
        resolution = str(self._settings.value("export/resolution", "original"))
        quality_index = self._quality.findData(quality)
        resolution_index = self._resolution.findData(resolution)
        self._quality.setCurrentIndex(max(0, quality_index))
        self._resolution.setCurrentIndex(max(0, resolution_index))
        self._save_options()

    def _refresh_path_label(self) -> None:
        self._path.setText(
            f"Thư mục gốc: {self._base_folder}\n"
            "Mỗi lần xuất sẽ tạo thư mục dd.MM.yyyy_HH.mm"
        )

    def _suggest_filename(self) -> None:
        if self._state.video_path:
            stem = os.path.splitext(os.path.basename(self._state.video_path))[0]
            self._filename.setText(f"{stem}_edited")

    def _choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Chọn thư mục lưu video", self._base_folder
        )
        if folder:
            self.set_base_folder(folder)

    def set_base_folder(self, folder: str) -> None:
        if not folder:
            return
        self._base_folder = os.path.normpath(folder)
        self._save_options()
        self._refresh_path_label()

    def _set_default_folder(self) -> None:
        self._base_folder = os.path.join(APP_ROOT, "output")
        self._save_options()
        self._refresh_path_label()
        LogService.instance().success("Đã đặt nơi lưu mặc định: output/")

    def start_export(self) -> None:
        self._start_export()

    def _start_export(self) -> None:
        if not self._state.has_video() or not self._state.video_path:
            LogService.instance().warning("Hãy chọn video trước khi export.")
            return
        stem = self._filename.text().strip()
        if not stem:
            stem = os.path.splitext(os.path.basename(self._state.video_path))[0] + "_edited"
        stem = re.sub(r'[<>:"/\\|?*]+', "_", stem).strip(" .")
        if stem.lower().endswith(".mp4"):
            stem = stem[:-4]
        stem = stem or "edited_video"
        session_folder = os.path.join(
            self._base_folder,
            datetime.now().strftime("%d.%m.%Y_%H.%M"),
        )
        try:
            os.makedirs(session_folder, exist_ok=True)
        except OSError as exc:
            LogService.instance().error(f"Không tạo được thư mục đầu ra: {exc}")
            return
        output_path = self._unique_output_path(session_folder, stem)

        self._save_options()
        try:
            command = build_export_command(self._state, output_path)
        except Exception as exc:
            LogService.instance().error(str(exc))
            return

        self._expected_duration = command.expected_duration
        self._last_output_path = output_path
        self._path.setText(output_path)
        self._progress.setValue(0)
        self._set_exporting(True)
        LogService.instance().info("Bắt đầu export H.264...")
        self._process.start(command.program, command.arguments)
        if not self._process.waitForStarted(3000):
            self._restore_buttons()
            LogService.instance().error("Không khởi động được FFmpeg.")

    def _read_output(self) -> None:
        text = bytes(self._process.readAllStandardOutput()).decode(errors="replace")
        match = re.findall(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)", text)
        if match:
            hours, minutes, seconds = match[-1]
            elapsed = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
            self._progress.setValue(min(99, round(elapsed / self._expected_duration * 100)))

    def _finished(self, exit_code: int, _status) -> None:
        if exit_code == 0:
            self._progress.setValue(100)
            LogService.instance().success(f"Export hoàn tất: {self._path.text()}")
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(self._last_output_path)))
        else:
            LogService.instance().error(f"FFmpeg dừng với mã lỗi {exit_code}.")
        self._restore_buttons()

    def _cancel_export(self) -> None:
        if self._process.state() != QProcess.NotRunning:
            self._process.kill()
            self._process.waitForFinished(2000)
            LogService.instance().warning("Đã hủy export.")

    def shutdown(self) -> None:
        if self._process.state() != QProcess.NotRunning:
            self._process.kill()
            self._process.waitForFinished(2000)

    def _restore_buttons(self) -> None:
        self._set_exporting(False)

    def _set_exporting(self, exporting: bool) -> None:
        self._quality.setEnabled(not exporting)
        self._resolution.setEnabled(not exporting)
        self._filename.setEnabled(not exporting)
        self._choose_folder_button.setEnabled(not exporting)
        self._default_folder_button.setEnabled(not exporting)
        self._export.setEnabled(not exporting)
        self._cancel.setVisible(exporting)

    @staticmethod
    def _unique_output_path(folder: str, stem: str) -> str:
        path = os.path.join(folder, f"{stem}.mp4")
        number = 2
        while os.path.exists(path):
            path = os.path.join(folder, f"{stem}_{number}.mp4")
            number += 1
        return path
