"""Gemini hard-subtitle extraction and translation workspace."""

from __future__ import annotations

from PySide6.QtCore import QThread
from PySide6 import QtWidgets
from pathlib import Path

from backend.config import config
from backend.services.gemini_media_service import (
    GeminiAudioSubtitleWorker,
    GeminiVideoSubtitleWorker,
)
from backend.services.env_service import get_env_value
from backend.services.subtitle_service import read_subtitle
from backend.services.video_metadata_service import probe_audio_streams
from ui.component.task_list_component import TaskOptions, TaskStatus
from ui.home_interface import HomeInterface
from qfluentwidgets import ProgressBar


class GeminiSubtitleInterface(HomeInterface):
    def __init__(self, parent=None):
        self._gemini_thread = None
        self._gemini_worker = None
        self._gemini_last_progress = 0
        self._gemini_cancel_requested = False
        super().__init__(parent)
        self.setObjectName("GeminiSubtitleInterface")
        self._page_title.setText("LẤY / DỊCH SRT/TXT  ·  GEMINI")
        self._page_hint.setText(
            "AI-only cho máy yếu · lấy sub cứng từ hình hoặc ghi lời thoại từ audio"
        )
        self._settings_title.setText("THIẾT LẬP AI")
        self.run_button.setText("Lấy / dịch bằng Gemini")
        self.edit_area_button.setText("Sửa vùng AI đọc")
        self.language_status.setText(
            "Hãy chọn cách lấy phụ đề trước khi chạy."
        )
        self.source_language_combo.setCurrentIndex(0)
        self.source_language_combo.setEnabled(True)
        try:
            self.source_language_combo.currentIndexChanged.disconnect(
                self._source_language_changed
            )
        except (TypeError, RuntimeError):
            pass
        self.detect_language_button.hide()

        mode_row = QtWidgets.QWidget(self)
        mode_layout = QtWidgets.QHBoxLayout(mode_row)
        mode_layout.setContentsMargins(8, 4, 8, 4)
        mode_layout.addWidget(QtWidgets.QLabel("Cách lấy phụ đề"))
        self.ai_input_mode_combo = QtWidgets.QComboBox(mode_row)
        self.ai_input_mode_combo.addItem("--Chọn Mode--", "")
        self.ai_input_mode_combo.addItem("Sub cứng", "hard_sub")
        self.ai_input_mode_combo.addItem("Audio", "audio")
        self.ai_input_mode_combo.currentIndexChanged.connect(
            self._ai_mode_changed
        )
        mode_layout.addWidget(self.ai_input_mode_combo, 1)
        self._settings_outer.insertWidget(1, mode_row)
        self._mode_row = mode_row

        self.mode_required_hint = QtWidgets.QLabel(
            "Vui lòng chọn một chế độ xử lý để bắt đầu cấu hình."
        )
        self.mode_required_hint.setWordWrap(True)
        self.mode_required_hint.setObjectName("geminiModeHint")
        self._settings_outer.insertWidget(2, self.mode_required_hint)

        output_row = QtWidgets.QWidget(self)
        output_layout = QtWidgets.QHBoxLayout(output_row)
        output_layout.setContentsMargins(8, 4, 8, 4)
        output_layout.addWidget(QtWidgets.QLabel("Tệp đầu ra"))
        self.ai_output_combo = QtWidgets.QComboBox(output_row)
        self.ai_output_combo.addItem("SRT + TXT", "both")
        self.ai_output_combo.addItem("Chỉ SRT", "srt")
        output_layout.addWidget(self.ai_output_combo, 1)
        self._settings_outer.insertWidget(3, output_row)
        self._output_row = output_row

        self.audio_options_panel = QtWidgets.QWidget(self)
        audio_layout = QtWidgets.QVBoxLayout(self.audio_options_panel)
        audio_layout.setContentsMargins(8, 4, 8, 4)
        stream_row = QtWidgets.QHBoxLayout()
        stream_row.addWidget(QtWidgets.QLabel("Audio track"))
        self.audio_stream_combo = QtWidgets.QComboBox()
        self.audio_stream_combo.addItem("Track mặc định", 0)
        stream_row.addWidget(self.audio_stream_combo, 1)
        self.identify_speakers_check = QtWidgets.QCheckBox(
            "Phân biệt người nói ([Người 1], [Người 2]…)"
        )
        self.identify_speakers_check.setChecked(True)
        self.sound_cues_check = QtWidgets.QCheckBox(
            "Ghi cả âm thanh quan trọng ([tiếng nổ], [nhạc]…)"
        )
        self.audio_safety_hint = QtWidgets.QLabel(
            "AI tự bỏ qua im lặng, nhạc nền và đoạn nhiễu không đủ rõ; "
            "audio được chia đoạn có chồng lấn để hạn chế mất câu."
        )
        self.audio_safety_hint.setWordWrap(True)
        self.audio_safety_hint.setObjectName("ocrHelperText")
        audio_layout.addLayout(stream_row)
        audio_layout.addWidget(self.identify_speakers_check)
        audio_layout.addWidget(self.sound_cues_check)
        audio_layout.addWidget(self.audio_safety_hint)
        self._settings_outer.insertWidget(7, self.audio_options_panel)
        self.audio_options_panel.hide()

        # AI modes never initialize local PaddleOCR controls.
        for name in (
            "mode_combo",
            "hardware_acceleration",
            "generate_txt_switch",
            "word_segmentation",
        ):
            widget = getattr(self._legacy_settings, name, None)
            if widget:
                widget.hide()

        self.gemini_progress = ProgressBar()
        self.gemini_progress.setRange(0, 100)
        self.gemini_progress.setValue(0)
        self._gemini_last_progress = 0
        self.gemini_progress.hide()
        self._settings_outer.addWidget(self.gemini_progress)
        self._gemini_config_widgets = (
            self.ai_output_combo,
            self.source_language_combo,
            self.target_language_combo,
            self.translation_style_combo,
            self.audio_stream_combo,
            self.identify_speakers_check,
            self.sound_cues_check,
        )
        self._update_ui_state()

    def apply_theme(self, dark: bool):
        super().apply_theme(dark)
        if hasattr(self, "mode_required_hint"):
            background = "#142131" if dark else "#eef7fb"
            border = "#2a3a4e" if dark else "#b8d9e6"
            text = "#cfe8f3" if dark else "#26495a"
            self.mode_required_hint.setStyleSheet(
                f"background:{background}; color:{text};"
                f"border:1px dashed {border}; border-radius:8px;"
                "padding:10px 12px; font-size:12px;"
            )

    def _set_user_guidance(self, message: str, *, log: bool = False) -> None:
        self.language_status.setText(message)
        if log:
            self.append_output(message)

    def _has_selected_task(self) -> bool:
        return self.task_list_component.get_current_task_index() >= 0

    def _update_ui_state(self) -> None:
        if not hasattr(self, "ai_input_mode_combo"):
            return
        mode = self.ai_input_mode_combo.currentData()
        has_mode = bool(mode)
        is_audio = mode == "audio"
        is_hard_sub = mode == "hard_sub"
        running = bool(self.running_task or self._gemini_thread)
        has_task = self._has_selected_task()
        has_pending = bool(self.task_list_component.get_pending_tasks())
        has_any_task = bool(self.task_list_component.get_all_tasks())

        self.mode_required_hint.setVisible(not has_mode)
        self._output_row.setVisible(has_mode)
        self._output_row.setEnabled(has_mode and not running)
        self.audio_options_panel.setVisible(has_mode and is_audio)
        self.translation_style_panel.setVisible(
            has_mode and bool(self.target_language_combo.currentData())
        )
        self.translation_mode_hint.setVisible(
            has_mode and bool(self.target_language_combo.currentData())
        )

        self.ai_input_mode_combo.setEnabled(not running)
        for widget in self._gemini_config_widgets:
            widget.setEnabled(has_mode and not running)

        self.task_list_component.table.setEnabled(has_mode and not running)
        self.video_display_component.set_dragger_enabled(
            has_mode and is_hard_sub and not running
        )
        self.file_button.setEnabled(has_mode and not running)
        self.delete_task_button.setEnabled(has_mode and has_task and not running)
        self.refresh_queue_button.setEnabled(
            has_mode and has_any_task and not running
        )
        self.edit_area_button.setVisible(not running)
        self.edit_area_button.setEnabled(
            has_mode and is_hard_sub and has_task and not running
        )
        self.run_button.setVisible(not running)
        self.stop_button.setVisible(running)

        can_run = has_mode and has_pending and not running
        if is_audio and has_task:
            can_run = can_run and self.audio_stream_combo.currentData() != -1
        self.run_button.setEnabled(can_run)

        if not has_mode:
            self.run_button.setText("Chọn mode trước")
            self.edit_area_button.setText("Sửa vùng AI đọc")
            self.file_button.setToolTip("Chọn mode xử lý trước khi thêm video.")
            self.run_button.setToolTip("Vui lòng chọn một chế độ xử lý trước.")
            if not running:
                self.language_status.setText(
                    "Vui lòng chọn một chế độ xử lý để bắt đầu cấu hình."
                )
            return
        self.file_button.setToolTip("Thêm video vào hàng đợi xử lý.")
        if not has_task:
            self.run_button.setToolTip("Hãy thêm và chọn một video trước.")
        elif not has_pending:
            self.run_button.setToolTip(
                "Không có tác vụ đang chờ. Bấm Làm mới để chạy lại tác vụ cũ."
            )
        else:
            self.run_button.setToolTip("")
        if is_hard_sub:
            self.run_button.setText("AI lấy sub cứng")
            self.edit_area_button.setText("Sửa vùng AI đọc")
        elif is_audio:
            self.run_button.setText("AI nghe và tạo phụ đề")
            self.edit_area_button.setText("Không cần vùng OCR")

    def run_button_clicked(self):
        if self._gemini_thread is not None:
            return
        self._gemini_cancel_requested = False
        mode = self.ai_input_mode_combo.currentData()
        if not mode:
            self._set_user_guidance(
                "Vui lòng chọn một chế độ xử lý để bắt đầu cấu hình.",
                log=True,
            )
            return
        if not get_env_value("GEMINI_API_KEY"):
            self._set_user_guidance(
                "Chưa cấu hình GEMINI_API_KEY trong file .env. "
                "Hãy điền API key rồi mở lại app.",
                log=True,
            )
            return
        index = self.task_list_component.get_current_task_index()
        task = self.task_list_component.get_task(index)
        if not task:
            self._set_user_guidance(
                "Hãy thêm video và chọn video trong hàng đợi trước khi chạy.",
                log=True,
            )
            return

        if mode == "hard_sub":
            areas = self.task_list_component.get_task_option(
                index, TaskOptions.SUB_AREAS, []
            )
            converted = self._convert_preview_areas(task.path, areas)
            if not converted:
                self._set_user_guidance(
                    "Hãy tạo hoặc chỉnh vùng chứa sub cứng trong khung preview.",
                    log=True,
                )
                return
            area = converted[0]
            crop = (
                int(area.xmin),
                int(area.ymin),
                max(2, int(area.width)),
                max(2, int(area.height)),
            )
            worker = GeminiVideoSubtitleWorker(
                task.path,
                crop,
                self.target_language_combo.currentData(),
                self.translation_style_combo.currentText(),
                source_language=(
                    self.source_language_combo.currentData() or "auto"
                ),
            )
        else:
            if self.audio_stream_combo.currentData() == -1:
                self._set_user_guidance(
                    "Video hiện tại không có audio track để AI nghe.",
                    log=True,
                )
                return
            source = self.source_language_combo.currentData()
            worker = GeminiAudioSubtitleWorker(
                task.path,
                source_language=source or "auto",
                target_language=self.target_language_combo.currentData(),
                translation_style=self.translation_style_combo.currentText(),
                identify_speakers=self.identify_speakers_check.isChecked(),
                include_sound_cues=self.sound_cues_check.isChecked(),
                audio_stream_index=(
                    self.audio_stream_combo.currentData() or 0
                ),
            )

        self.current_processing_task_index = index
        self.task_list_component.update_task_progress(index, 0)
        self.task_list_component.update_task_status(
            index, TaskStatus.PROCESSING
        )
        self._on_processing_state_changed(True)
        self.gemini_progress.setValue(0)
        self._gemini_last_progress = 0
        self.gemini_progress.show()
        self.language_status.setText(
            "Đang chuẩn bị video cho AI…"
        )
        self._gemini_thread = QThread(self)
        self._gemini_worker = worker
        worker.moveToThread(self._gemini_thread)
        self._gemini_thread.started.connect(worker.run)
        worker.progress.connect(self._gemini_progress_changed)
        worker.finished.connect(self._gemini_finished)
        worker.failed.connect(self._gemini_failed)
        worker.finished.connect(self._gemini_thread.quit)
        worker.failed.connect(self._gemini_thread.quit)
        self._gemini_thread.finished.connect(worker.deleteLater)
        self._gemini_thread.finished.connect(
            self._gemini_thread.deleteLater
        )
        self._gemini_thread.finished.connect(
            self._gemini_thread_finished
        )
        self._gemini_thread.start()

    def _ai_mode_changed(self):
        mode = self.ai_input_mode_combo.currentData()
        is_hard = mode == "hard_sub"
        is_audio = mode == "audio"
        if is_hard:
            self.language_status.setText(
                "AI chỉ đọc chữ xuất hiện trong khung xanh; "
                "không dùng OCR cục bộ."
            )
        elif is_audio:
            self.language_status.setText(
                "AI nghe audio track, tự chia câu và tạo timestamp."
            )
        else:
            self.language_status.setText(
                "Vui lòng chọn một chế độ xử lý để bắt đầu cấu hình."
            )
        self._update_ui_state()

    def on_task_selected(self, index, file_path):
        super().on_task_selected(index, file_path)
        self.audio_stream_combo.clear()
        streams = probe_audio_streams(file_path)
        if not streams:
            self.audio_stream_combo.addItem(
                "Không tìm thấy audio track", -1
            )
            self._update_ui_state()
            return
        for stream in streams:
            title = (
                f"Track {stream['ordinal'] + 1} · "
                f"{stream['language']} · {stream['codec']} · "
                f"{stream['channels']} kênh"
            )
            if stream["title"]:
                title += f" · {stream['title']}"
            self.audio_stream_combo.addItem(
                title, stream["ordinal"]
            )
        self._update_ui_state()

    def _refresh_action_state(self):
        super()._refresh_action_state()
        if not hasattr(self, "ai_input_mode_combo"):
            return
        self._update_ui_state()

    def _toggle_translation_style(self):
        super()._toggle_translation_style()
        self._update_ui_state()

    def _on_processing_state_changed(self, running):
        super()._on_processing_state_changed(running)
        self._update_ui_state()

    def _gemini_progress_changed(self, value, message):
        value = max(self._gemini_last_progress, value)
        self._gemini_last_progress = value
        self.gemini_progress.setValue(value)
        self.language_status.setText(f"{message}  {value}%")
        if self.current_processing_task_index >= 0:
            self.task_list_component.update_task_progress(
                self.current_processing_task_index, value
            )

    def _gemini_finished(self, path):
        index = self.current_processing_task_index
        task = self.task_list_component.get_task(index)
        if task:
            task.output_path = path
            self.task_list_component.update_task_progress(index, 100)
            self.task_list_component.update_task_status(
                index, TaskStatus.COMPLETED
            )
        self.language_status.setText("Gemini đã tạo phụ đề thành công.")
        if self.ai_output_combo.currentData() == "both":
            txt_path = str(Path(path).with_suffix(".txt"))
            entries = read_subtitle(path)
            Path(txt_path).write_text(
                "\n".join(entry.text for entry in entries) + "\n",
                encoding="utf-8",
            )
            self.append_output(f"TXT sẵn sàng: {txt_path}")
        # GeminiVideoSubtitleWorker already translates when an output language
        # is selected. Routing this through subtitle_result_signal would start
        # a second translation and leave the result pane blank in the meantime.
        self._show_subtitle_result(path)

    @staticmethod
    def _friendly_failure_message(message: str) -> str:
        lowered = message.casefold()
        if "timestamp srt" in lowered or "timestamp" in lowered:
            return (
                "AI trả về timestamp phụ đề chưa đúng chuẩn. App đã hỗ trợ các "
                "dạng rút gọn phổ biến; hãy bấm Làm mới rồi chạy lại. Nếu vẫn "
                "lỗi, hãy thử chọn vùng sub gọn hơn hoặc đổi sang mode Audio."
            )
        if "gemini_api_key" in lowered or "api key" in lowered:
            return (
                "Chưa cấu hình GEMINI_API_KEY trong file .env. Hãy điền key rồi "
                "mở lại app."
            )
        if "quota" in lowered or "429" in lowered or "giới hạn" in lowered:
            return (
                "Gemini đang giới hạn lượt xử lý. Hãy chờ một lúc hoặc chạy lại "
                "để app chuyển model phù hợp hơn."
            )
        if "audio" in lowered and ("không" in lowered or "no" in lowered):
            return "Video này không có audio track phù hợp để AI nghe."
        if "sub cứng" in lowered or "hard" in lowered:
            return (
                "AI chưa đọc được phụ đề trong vùng đã chọn. Hãy kéo vùng xanh "
                "ôm sát dòng phụ đề rồi chạy lại."
            )
        return f"Gemini xử lý chưa thành công: {message}"

    def _gemini_failed(self, message):
        friendly = self._friendly_failure_message(message)
        index = self.current_processing_task_index
        if index >= 0:
            if self._gemini_cancel_requested:
                self.task_list_component.update_task_progress(index, 0)
                status = TaskStatus.PENDING
            else:
                status = TaskStatus.FAILED
            self.task_list_component.update_task_status(
                index, status
            )
        if self._gemini_cancel_requested:
            self.language_status.setText(
                "Đã dừng. Tác vụ được giữ lại và có thể chạy lại."
            )
        else:
            self.language_status.setText(friendly)
        self.append_output(friendly)
        if friendly != message:
            self.append_output(f"Chi tiết: {message}")

    def _gemini_thread_finished(self):
        self._gemini_thread = None
        self._gemini_worker = None
        self._gemini_cancel_requested = False
        self.current_processing_task_index = -1
        self._on_processing_state_changed(False)

    def stop_button_clicked(self):
        if self._gemini_worker:
            self._gemini_cancel_requested = True
            self._gemini_worker.cancel()
            self.language_status.setText(
                "Đã yêu cầu dừng; thao tác mạng hiện tại sẽ kết thúc trước."
            )
        else:
            super().stop_button_clicked()

    def closeEvent(self, event):
        if self._gemini_worker:
            self._gemini_cancel_requested = True
            self._gemini_worker.cancel()
        super().closeEvent(event)
