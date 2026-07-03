"""Gemini hard-subtitle extraction and translation workspace."""

from __future__ import annotations

from PySide6.QtCore import QThread

from backend.services.gemini_media_service import GeminiVideoSubtitleWorker
from ui.component.task_list_component import TaskOptions, TaskStatus
from ui.home_interface import HomeInterface
from qfluentwidgets import ProgressBar


class GeminiSubtitleInterface(HomeInterface):
    def __init__(self, parent=None):
        self._gemini_thread = None
        self._gemini_worker = None
        super().__init__(parent)
        self.setObjectName("GeminiSubtitleInterface")
        self._page_title.setText("LẤY / DỊCH SRT/TXT  ·  GEMINI")
        self._page_hint.setText(
            "AI đọc sub cứng trong vùng đã chọn, tạo timestamp SRT và dịch nếu cần"
        )
        self._settings_title.setText("THIẾT LẬP AI")
        self.run_button.setText("Lấy / dịch bằng Gemini")
        self.edit_area_button.setText("Sửa vùng AI đọc")
        self.language_status.setText(
            "Gemini tự nhận diện ngôn ngữ sub cứng; chọn ngôn ngữ đầu ra nếu muốn dịch."
        )
        self.source_language_combo.setCurrentIndex(0)
        self.source_language_combo.setEnabled(False)
        self.detect_language_button.hide()

        # These options belong to the local OCR pipeline and would mislead in
        # Gemini mode, so only the shared language/output controls remain.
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
        self.gemini_progress.hide()
        self._settings_outer.addWidget(self.gemini_progress)

    def run_button_clicked(self):
        if self._gemini_thread is not None:
            return
        index = self.task_list_component.get_current_task_index()
        task = self.task_list_component.get_task(index)
        if not task:
            self.append_output("Hãy thêm và chọn một video trước.")
            return
        areas = self.task_list_component.get_task_option(
            index, TaskOptions.SUB_AREAS, []
        )
        converted = self._convert_preview_areas(task.path, areas)
        if not converted:
            self.append_output("Hãy tạo vùng subtitle để Gemini đọc.")
            return
        area = converted[0]
        crop = (
            int(area.xmin),
            int(area.ymin),
            max(2, int(area.width)),
            max(2, int(area.height)),
        )
        self.current_processing_task_index = index
        self.task_list_component.update_task_progress(index, 0)
        self.task_list_component.update_task_status(index, TaskStatus.PROCESSING)
        self._on_processing_state_changed(True)
        self.gemini_progress.setValue(0)
        self.gemini_progress.show()
        self.language_status.setText("Đang chuẩn bị video cho Gemini…")

        self._gemini_thread = QThread(self)
        self._gemini_worker = GeminiVideoSubtitleWorker(
            task.path,
            crop,
            self.target_language_combo.currentData(),
            self.translation_style_combo.currentText(),
        )
        self._gemini_worker.moveToThread(self._gemini_thread)
        self._gemini_thread.started.connect(self._gemini_worker.run)
        self._gemini_worker.progress.connect(self._gemini_progress_changed)
        self._gemini_worker.finished.connect(self._gemini_finished)
        self._gemini_worker.failed.connect(self._gemini_failed)
        self._gemini_worker.finished.connect(self._gemini_thread.quit)
        self._gemini_worker.failed.connect(self._gemini_thread.quit)
        self._gemini_thread.finished.connect(
            self._gemini_worker.deleteLater
        )
        self._gemini_thread.finished.connect(
            self._gemini_thread.deleteLater
        )
        self._gemini_thread.finished.connect(self._gemini_thread_finished)
        self._gemini_thread.start()

    def _gemini_progress_changed(self, value, message):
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
        self.subtitle_result_signal.emit(path)

    def _gemini_failed(self, message):
        index = self.current_processing_task_index
        if index >= 0:
            self.task_list_component.update_task_status(
                index, TaskStatus.FAILED
            )
        self.language_status.setText(f"Gemini thất bại: {message}")
        self.append_output(message)

    def _gemini_thread_finished(self):
        self._gemini_thread = None
        self._gemini_worker = None
        self.current_processing_task_index = -1
        self._on_processing_state_changed(False)

    def stop_button_clicked(self):
        if self._gemini_worker:
            self._gemini_worker.cancel()
            self.language_status.setText(
                "Đã yêu cầu dừng; thao tác mạng hiện tại sẽ kết thúc trước."
            )
        else:
            super().stop_button_clicked()

    def closeEvent(self, event):
        if self._gemini_worker:
            self._gemini_worker.cancel()
        super().closeEvent(event)
