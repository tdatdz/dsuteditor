"""SRT/TXT styling, translation and editable text overlays."""

import os
from datetime import datetime
from pathlib import Path

from PySide6.QtGui import QColor, QFontDatabase, QPalette
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QSlider,
    QSpinBox,
)
from PySide6.QtCore import QThread, Qt
from qfluentwidgets import FluentIcon, ProgressBar, PushButton

from backend.config import APP_ROOT
from backend.services.gemini_translation_service import GeminiTranslationWorker
from backend.services.log_service import LogService
from backend.services.subtitle_service import import_as_srt
from backend.services.video_project_state import TextOverlay, VideoProjectState
from ui.cards.tool_card_base import ToolCard
from ui.dialogs.subtitle_editor_dialog import SubtitleEditorDialog


FAVORITE_FONTS = [
    "Segoe UI",
    "Arial",
    "Tahoma",
    "Times New Roman",
    "Verdana",
    "Roboto",
    "Inter",
    "Montserrat",
    "Poppins",
    "Noto Sans",
    "Noto Sans CJK SC",
    "Noto Sans CJK JP",
    "Be Vietnam Pro",
]


class TextOverlayCard(ToolCard):
    def __init__(self, state: VideoProjectState, parent=None):
        super().__init__("2. Chữ & phụ đề", parent, start_expanded=False)
        self._state = state
        self._loading = False
        self._translation_thread = None
        self._translation_worker = None
        self._state.selection_changed.connect(self._sync_external_selection)
        self._state.state_changed.connect(self._refresh_selected_values)

        self.add_section_title(
            "PHỤ ĐỀ SRT/TXT",
            "Nhập phụ đề trước; các nút xem, dịch và chỉnh trên preview sẽ tự bật.",
        )
        import_row = QHBoxLayout()
        self._import_button = PushButton("Nhập SRT/TXT")
        self._import_button.setIcon(FluentIcon.DOCUMENT)
        self._import_button.clicked.connect(self._import_subtitle)
        self._view_button = PushButton("Xem / sửa")
        self._view_button.clicked.connect(self._view_subtitle)
        import_row.addWidget(self._import_button)
        import_row.addWidget(self._view_button)
        self.content_layout.addLayout(import_row)

        self._srt_name = QLineEdit()
        self._srt_name.setReadOnly(True)
        self._srt_name.setPlaceholderText("Chưa chọn phụ đề")
        self.content_layout.addWidget(self._srt_name)

        subtitle_actions = QHBoxLayout()
        self._translate_button = PushButton("Dịch thông minh")
        self._translate_button.clicked.connect(self._translate_subtitle)
        self._edit_on_canvas = PushButton("Chỉnh trên preview")
        self._edit_on_canvas.setCheckable(True)
        self._edit_on_canvas.toggled.connect(self._toggle_subtitle_edit)
        subtitle_actions.addWidget(self._translate_button)
        subtitle_actions.addWidget(self._edit_on_canvas)
        self.content_layout.addLayout(subtitle_actions)

        self._translation_language = QComboBox()
        self._translation_language.addItems(
            ["Tiếng Việt", "English", "中文", "日本語", "한국어", "Español", "Français"]
        )
        self.add_row("Dịch sang", self._translation_language)
        self._translation_progress = ProgressBar()
        self._translation_progress.setRange(0, 100)
        self._translation_progress.setValue(0)
        self._translation_progress.hide()
        self._translation_status = QLabel("")
        self._translation_status.setStyleSheet("font-size:11px; color:#7f91a6;")
        self._translation_status.hide()
        self.content_layout.addWidget(self._translation_progress)
        self.content_layout.addWidget(self._translation_status)

        self.add_section_title(
            "ĐỊNH DẠNG PHỤ ĐỀ",
            "Các thiết lập dưới đây áp dụng cho toàn bộ phụ đề đã nhập.",
        )

        self._subtitle_font = QComboBox()
        self._subtitle_font.addItems(self._available_fonts())
        self._subtitle_font.setCurrentText(state.subtitle_style.font)
        self._subtitle_font.currentTextChanged.connect(self._save_subtitle_style)
        self.add_row("Font", self._subtitle_font)

        self._subtitle_size = QSpinBox()
        self._subtitle_size.setRange(10, 200)
        self._subtitle_size.setValue(state.subtitle_style.size)
        self._subtitle_size.valueChanged.connect(self._save_subtitle_style)
        self.add_row("Cỡ chữ", self._subtitle_size)

        self._subtitle_style = QComboBox()
        for label, value in (
            ("Viền dễ đọc", "outline"),
            ("Thường", "normal"),
            ("Đậm", "bold"),
            ("Nghiêng", "italic"),
            ("Đổ bóng", "shadow"),
        ):
            self._subtitle_style.addItem(label, value)
        self._subtitle_style.currentIndexChanged.connect(self._save_subtitle_style)
        self.add_row("Phong cách", self._subtitle_style)

        self._subtitle_color = self._color_button(
            state.subtitle_style.color, self._save_subtitle_style
        )
        self.add_row("Màu chữ", self._subtitle_color)

        self._subtitle_background = QCheckBox("Bật nền chữ")
        self._subtitle_background.setChecked(state.subtitle_style.background_enabled)
        self._subtitle_background.toggled.connect(self._save_subtitle_style)
        self.content_layout.addWidget(self._subtitle_background)

        self._subtitle_bg_color = self._color_button(
            state.subtitle_style.background_color, self._save_subtitle_style
        )
        self.add_row("Màu nền", self._subtitle_bg_color)
        self._subtitle_opacity = QSlider(Qt.Horizontal)
        self._subtitle_opacity.setRange(0, 100)
        self._subtitle_opacity.setValue(state.subtitle_style.background_opacity)
        self._subtitle_opacity.valueChanged.connect(self._save_subtitle_style)
        self.add_row("Độ mờ nền", self._subtitle_opacity)

        self._subtitle_editor_widgets = (
            self._subtitle_font,
            self._subtitle_size,
            self._subtitle_style,
            self._subtitle_color,
            self._subtitle_background,
            self._subtitle_bg_color,
            self._subtitle_opacity,
        )

        self.add_section_title(
            "CHỮ THÊM THỦ CÔNG",
            "Mỗi dòng là một lớp riêng; chọn lớp để sửa nội dung và hình thức.",
        )
        actions = QHBoxLayout()
        self._add_button = QPushButton("+ Thêm chữ")
        self._delete_button = QPushButton("Xóa lớp")
        self._add_button.clicked.connect(self._add_overlay)
        self._delete_button.clicked.connect(self._delete_overlay)
        actions.addWidget(self._add_button)
        actions.addWidget(self._delete_button)
        self.content_layout.addLayout(actions)

        self._list = QListWidget()
        self._list.setMinimumHeight(48)
        self._list.setMaximumHeight(80)
        self._list.currentRowChanged.connect(self._load_selected)
        self.content_layout.addWidget(self._list)
        self._manual_status = QLabel("")
        self._manual_status.setObjectName("toolSectionHelper")
        self._manual_status.setWordWrap(True)
        self.content_layout.addWidget(self._manual_status)

        self._text = QLineEdit()
        self._text.setPlaceholderText("Nội dung chữ...")
        self._text.textChanged.connect(self._save_selected)
        self.add_row("Nội dung", self._text)

        self._font = QComboBox()
        self._font.addItems(self._available_fonts())
        self._font.currentTextChanged.connect(self._save_selected)
        self.add_row("Font", self._font)

        self._size = QSpinBox()
        self._size.setRange(8, 200)
        self._size.setValue(36)
        self._size.valueChanged.connect(self._save_selected)
        self.add_row("Cỡ chữ", self._size)

        self._scale = QSpinBox()
        self._scale.setRange(20, 500)
        self._scale.setValue(100)
        self._scale.setSuffix("%")
        self._scale.valueChanged.connect(self._save_selected)
        self.add_row("Tỉ lệ", self._scale)

        self._rotation = QDoubleSpinBox()
        self._rotation.setRange(-180, 180)
        self._rotation.setDecimals(1)
        self._rotation.setSuffix("°")
        self._rotation.valueChanged.connect(self._save_selected)
        self.add_row("Góc xoay", self._rotation)

        self._overlay_style = QComboBox()
        for label, value in (
            ("Thường", "normal"),
            ("Viền", "outline"),
            ("Đậm", "bold"),
            ("Đổ bóng", "shadow"),
        ):
            self._overlay_style.addItem(label, value)
        self._overlay_style.currentIndexChanged.connect(self._save_selected)
        self.add_row("Phong cách", self._overlay_style)

        self._overlay_color = self._color_button("#FFFFFF", self._save_selected)
        self.add_row("Màu chữ", self._overlay_color)
        self._overlay_background = QCheckBox("Bật nền chữ thủ công")
        self._overlay_background.toggled.connect(self._save_selected)
        self.content_layout.addWidget(self._overlay_background)
        self._overlay_bg_color = self._color_button("#000000", self._save_selected)
        self.add_row("Màu nền", self._overlay_bg_color)
        self._overlay_opacity = QSlider(Qt.Horizontal)
        self._overlay_opacity.setRange(0, 100)
        self._overlay_opacity.setValue(65)
        self._overlay_opacity.valueChanged.connect(self._save_selected)
        self.add_row("Độ mờ nền", self._overlay_opacity)

        self._x = self._spin(0, 9999, self._save_selected)
        self.add_row("Vị trí X", self._x)
        self._y = self._spin(0, 9999, self._save_selected)
        self.add_row("Vị trí Y", self._y)
        self._start = self._double_spin(self._save_selected)
        self._start.setSuffix(" s")
        self.add_row("Bắt đầu", self._start)
        self._duration = self._double_spin(self._save_selected)
        self._duration.setSuffix(" s")
        self._duration.setSpecialValueText("Đến hết")
        self.add_row("Thời lượng", self._duration)
        self._set_editor_enabled(False)
        self._sync_subtitle_availability()
        self._update_manual_state()

    @staticmethod
    def _available_fonts() -> list[str]:
        installed = set(QFontDatabase.families())
        preferred = [font for font in FAVORITE_FONTS if font in installed]
        extras = sorted(installed - set(preferred))
        return preferred + extras

    @staticmethod
    def _spin(minimum, maximum, callback):
        widget = QSpinBox()
        widget.setRange(minimum, maximum)
        widget.valueChanged.connect(callback)
        return widget

    @staticmethod
    def _double_spin(callback):
        widget = QDoubleSpinBox()
        widget.setRange(0, 99999)
        widget.valueChanged.connect(callback)
        return widget

    def _color_button(self, color: str, callback) -> QPushButton:
        button = QPushButton(color.upper())
        button.setProperty("selectedColor", color.upper())
        self._style_color_button(button)

        def choose():
            chosen = QColorDialog.getColor(QColor(button.property("selectedColor")), self)
            if chosen.isValid():
                button.setProperty("selectedColor", chosen.name().upper())
                button.setText(chosen.name().upper())
                self._style_color_button(button)
                callback()

        button.clicked.connect(choose)
        return button

    def _style_color_button(self, button: QPushButton) -> None:
        color = button.property("selectedColor")
        dark = getattr(self, "_dark_theme", True)
        button.setStyleSheet(
            "QPushButton {"
            f"background:{color}; color:{'#111' if QColor(color).lightness() > 150 else '#fff'};"
            "border:1px solid #52657a; padding:4px;"
            "}"
            "QPushButton:disabled {"
            f"background:{'#111a25' if dark else '#dce5ed'};"
            f"color:{'#8495a8' if dark else '#566b7f'};"
            f"border-color:{'#293748' if dark else '#bcc8d3'};"
            "}"
        )

    def _set_editor_enabled(self, enabled: bool) -> None:
        for widget in (
            self._text,
            self._font,
            self._size,
            self._scale,
            self._rotation,
            self._overlay_style,
            self._overlay_color,
            self._overlay_background,
            self._overlay_bg_color,
            self._overlay_opacity,
            self._x,
            self._y,
            self._start,
            self._duration,
        ):
            widget.setEnabled(enabled)

    def _sync_subtitle_availability(self) -> None:
        available = bool(
            self._state.srt_path and os.path.isfile(self._state.srt_path)
        )
        self._view_button.setEnabled(available)
        self._translate_button.setEnabled(
            available and self._translation_thread is None
        )
        self._edit_on_canvas.setEnabled(available)
        self._translation_language.setEnabled(available)

    def _update_manual_state(self) -> None:
        row = self._list.currentRow()
        selected = 0 <= row < len(self._state.text_overlays)
        has_items = bool(self._state.text_overlays)
        self._delete_button.setEnabled(selected)
        self._list.setEnabled(has_items)
        if selected:
            self._manual_status.setText(
                "Đang chỉnh lớp đã chọn. Có thể kéo, xoay hoặc resize trực tiếp trên preview."
            )
        elif has_items:
            self._manual_status.setText(
                "Chọn một lớp chữ trong danh sách để bật các tùy chỉnh bên dưới."
            )
        else:
            self._manual_status.setText(
                "Chưa có lớp chữ. Bấm “+ Thêm chữ” để bắt đầu."
            )

    def apply_theme(self, dark: bool) -> None:
        super().apply_theme(dark)
        if not hasattr(self, "_text"):
            return
        disabled_text = QColor("#77879a" if dark else "#566b7f")
        disabled_base = QColor("#101721" if dark else "#e2e9f0")
        for widget in (
            self._text,
            self._font,
            self._size,
            self._scale,
            self._rotation,
            self._overlay_style,
            self._x,
            self._y,
            self._start,
            self._duration,
        ):
            palette = widget.palette()
            palette.setColor(QPalette.Disabled, QPalette.Text, disabled_text)
            palette.setColor(QPalette.Disabled, QPalette.ButtonText, disabled_text)
            palette.setColor(QPalette.Disabled, QPalette.WindowText, disabled_text)
            palette.setColor(QPalette.Disabled, QPalette.Base, disabled_base)
            palette.setColor(QPalette.Disabled, QPalette.Button, disabled_base)
            widget.setPalette(palette)
        for button in (
            self._subtitle_color,
            self._subtitle_bg_color,
            self._overlay_color,
            self._overlay_bg_color,
        ):
            self._style_color_button(button)

    def _import_subtitle(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn phụ đề", "", "Phụ đề (*.srt *.txt);;SRT (*.srt);;TXT (*.txt)"
        )
        if not path:
            return
        duration = self._state.metadata.duration if self._state.metadata else 0.0
        self._state.subtitle_source_path = path
        self._state.srt_path = import_as_srt(path, duration)
        self._srt_name.setText(os.path.basename(path))
        self._initialize_subtitle_position()
        self._sync_subtitle_availability()
        self._state.state_changed.emit()
        LogService.instance().success(f"Đã nhập phụ đề: {os.path.basename(path)}")

    def _initialize_subtitle_position(self) -> None:
        if not self._state.metadata:
            return
        style = self._state.subtitle_style
        if style.x < 0:
            style.x = self._state.metadata.width / 2
        if style.y < 0:
            style.y = self._state.metadata.height * 0.9

    def _view_subtitle(self) -> None:
        path = self._state.srt_path or self._state.subtitle_source_path
        if not path:
            LogService.instance().warning("Hãy nhập SRT hoặc TXT trước.")
            return
        duration = self._state.metadata.duration if self._state.metadata else 0.0
        dialog = SubtitleEditorDialog(path, duration, self)
        dialog.applied.connect(self._apply_subtitle_path)
        dialog.exec()

    def _translate_subtitle(self) -> None:
        if self._translation_thread is not None:
            return
        if not self._state.srt_path or not os.path.isfile(self._state.srt_path):
            LogService.instance().warning("Hãy nhập SRT hoặc TXT trước khi dịch.")
            return
        source = Path(self._state.srt_path).read_text(
            encoding="utf-8-sig", errors="replace"
        )
        self._translation_thread = QThread(self)
        self._translation_worker = GeminiTranslationWorker(
            source,
            self._translation_language.currentText(),
        )
        self._translation_worker.moveToThread(self._translation_thread)
        self._translation_thread.started.connect(self._translation_worker.run)
        self._translation_worker.progress.connect(self._set_translation_progress)
        self._translation_worker.finished.connect(self._translation_finished)
        self._translation_worker.failed.connect(self._translation_failed)
        self._translation_worker.finished.connect(self._translation_thread.quit)
        self._translation_worker.failed.connect(self._translation_thread.quit)
        self._translation_thread.finished.connect(
            self._translation_worker.deleteLater
        )
        self._translation_thread.finished.connect(
            self._translation_thread.deleteLater
        )
        self._translation_thread.finished.connect(
            self._translation_thread_finished
        )
        self._translate_button.setEnabled(False)
        self._translation_progress.setValue(0)
        self._translation_progress.show()
        self._translation_status.setText("Đang dịch… 0%")
        self._translation_status.setStyleSheet("font-size:11px; color:#56d7e8;")
        self._translation_status.show()
        self._translation_thread.start()

    def _set_translation_progress(self, value: int) -> None:
        self._translation_progress.setValue(value)
        self._translation_status.setText(f"Đang dịch… {value}%")

    def _translation_finished(self, text: str) -> None:
        folder = os.path.join(APP_ROOT, ".runtime", "subtitles")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(
            folder,
            f"translated_{datetime.now().strftime('%Y%m%d_%H%M%S')}.srt",
        )
        Path(path).write_text(text.strip() + "\n", encoding="utf-8")
        self._translation_progress.setValue(100)
        self._translation_status.setText("Hoàn tất · 100% · đã áp dụng vào video")
        self._translation_status.setStyleSheet("font-size:11px; color:#55d6a7;")
        self._apply_subtitle_path(path)

    def _translation_failed(self, message: str) -> None:
        self._translation_status.setText(f"Không thể dịch: {message}")
        self._translation_status.setStyleSheet("font-size:11px; color:#ff6677;")
        LogService.instance().error(f"Dịch phụ đề thất bại: {message}")

    def _translation_thread_finished(self) -> None:
        self._translation_thread = None
        self._translation_worker = None
        self._sync_subtitle_availability()

    def shutdown(self) -> None:
        if self._translation_thread and self._translation_thread.isRunning():
            self._translation_thread.quit()
            self._translation_thread.wait(1000)

    def _apply_subtitle_path(self, path: str) -> None:
        self._state.srt_path = path
        self._state.subtitle_source_path = path
        self._srt_name.setText(os.path.basename(path))
        self._initialize_subtitle_position()
        self._sync_subtitle_availability()
        self._state.state_changed.emit()
        LogService.instance().success("Đã áp dụng phụ đề vào video.")

    def _save_subtitle_style(self, *_args) -> None:
        if self._loading:
            return
        style = self._state.subtitle_style
        style.font = self._subtitle_font.currentText()
        style.size = self._subtitle_size.value()
        style.style = self._subtitle_style.currentData()
        style.color = self._subtitle_color.property("selectedColor")
        style.background_enabled = self._subtitle_background.isChecked()
        style.background_color = self._subtitle_bg_color.property("selectedColor")
        style.background_opacity = self._subtitle_opacity.value()
        self._state.state_changed.emit()

    def _toggle_subtitle_edit(self, checked: bool) -> None:
        if checked:
            if not self._state.srt_path:
                self._edit_on_canvas.blockSignals(True)
                self._edit_on_canvas.setChecked(False)
                self._edit_on_canvas.blockSignals(False)
                LogService.instance().warning("Hãy nhập SRT hoặc TXT trước.")
                return
            self._edit_on_canvas.setText("Dừng chỉnh preview")
            self._state.select_item("subtitle", 0)
        else:
            self._edit_on_canvas.setText("Chỉnh trên preview")
            if self._state.selected_item_type == "subtitle":
                self._state.select_item()

    def _add_overlay(self) -> None:
        overlay = TextOverlay()
        self._state.text_overlays.append(overlay)
        self._list.addItem(overlay.text)
        self._list.setCurrentRow(len(self._state.text_overlays) - 1)
        self._update_manual_state()
        self._state.state_changed.emit()

    def _delete_overlay(self) -> None:
        row = self._list.currentRow()
        if 0 <= row < len(self._state.text_overlays):
            self._state.text_overlays.pop(row)
            self._list.takeItem(row)
            self._set_editor_enabled(bool(self._state.text_overlays))
            self._state.select_item()
            self._update_manual_state()
            self._state.state_changed.emit()

    def _load_selected(self, row: int) -> None:
        if not 0 <= row < len(self._state.text_overlays):
            self._set_editor_enabled(False)
            self._update_manual_state()
            return
        overlay = self._state.text_overlays[row]
        self._loading = True
        self._set_editor_enabled(True)
        self._text.setText(overlay.text)
        self._font.setCurrentText(overlay.font)
        self._size.setValue(overlay.size)
        self._scale.setValue(round(overlay.scale * 100))
        self._rotation.setValue(overlay.rotation)
        self._overlay_style.setCurrentIndex(
            max(0, self._overlay_style.findData(overlay.style))
        )
        self._set_color(self._overlay_color, overlay.color)
        self._overlay_background.setChecked(overlay.background_enabled)
        self._set_color(self._overlay_bg_color, overlay.background_color)
        self._overlay_opacity.setValue(overlay.background_opacity)
        self._x.setValue(overlay.x)
        self._y.setValue(overlay.y)
        self._start.setValue(overlay.start_time)
        self._duration.setValue(overlay.duration)
        self._loading = False
        self._update_manual_state()
        self._state.select_item("text", row)

    def _set_color(self, button: QPushButton, color: str) -> None:
        button.setProperty("selectedColor", color.upper())
        button.setText(color.upper())
        self._style_color_button(button)

    def _save_selected(self, *_args) -> None:
        row = self._list.currentRow()
        if self._loading or not 0 <= row < len(self._state.text_overlays):
            return
        overlay = self._state.text_overlays[row]
        overlay.text = self._text.text()
        overlay.font = self._font.currentText()
        overlay.size = self._size.value()
        overlay.scale = self._scale.value() / 100
        overlay.rotation = self._rotation.value()
        overlay.style = self._overlay_style.currentData()
        overlay.color = self._overlay_color.property("selectedColor")
        overlay.background_enabled = self._overlay_background.isChecked()
        overlay.background_color = self._overlay_bg_color.property("selectedColor")
        overlay.background_opacity = self._overlay_opacity.value()
        overlay.x = self._x.value()
        overlay.y = self._y.value()
        overlay.start_time = self._start.value()
        overlay.duration = self._duration.value()
        self._list.item(row).setText(overlay.text or "(chữ trống)")
        self._state.state_changed.emit()

    def _sync_external_selection(self, kind: str, index: int) -> None:
        subtitle_selected = kind == "subtitle" and index == 0
        self._edit_on_canvas.blockSignals(True)
        self._edit_on_canvas.setChecked(subtitle_selected)
        self._edit_on_canvas.setText(
            "Dừng chỉnh preview" if subtitle_selected else "Chỉnh trên preview"
        )
        self._edit_on_canvas.blockSignals(False)
        if kind == "subtitle":
            if not self._expanded:
                self.toggle()
            return
        if kind != "text" or not 0 <= index < len(self._state.text_overlays):
            return
        if not self._expanded:
            self.toggle()
        if self._list.currentRow() != index:
            self._list.setCurrentRow(index)

    def _refresh_selected_values(self) -> None:
        if self._list.count() != len(self._state.text_overlays):
            self._list.blockSignals(True)
            self._list.clear()
            for item in self._state.text_overlays:
                self._list.addItem(item.text or "(chữ trống)")
            self._list.blockSignals(False)
            if self._state.selected_item_type == "text":
                self._list.setCurrentRow(self._state.selected_item_index)
            self._update_manual_state()
        if self._state.selected_item_type != "text":
            return
        row = self._state.selected_item_index
        if not 0 <= row < len(self._state.text_overlays):
            return
        overlay = self._state.text_overlays[row]
        self._loading = True
        self._x.setValue(overlay.x)
        self._y.setValue(overlay.y)
        self._size.setValue(overlay.size)
        self._scale.setValue(round(overlay.scale * 100))
        self._rotation.setValue(overlay.rotation)
        self._loading = False
