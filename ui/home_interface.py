import os
import copy
import shutil
from pathlib import Path
import cv2
import threading
import multiprocessing
import time
import traceback
from PySide6.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout
from PySide6.QtCore import Slot, QRect, Signal, QTimer, QEvent, QThread, Qt
from PySide6.QtGui import QTextCharFormat, QColor
from PySide6 import QtWidgets
from qfluentwidgets import (
    PushButton,
    CardWidget,
    PlainTextEdit,
    FluentIcon,
    ProgressBar,
)
from ui.setting_interface import SettingInterface
from ui.component.video_display_component import VideoDisplayComponent
from ui.component.task_list_component import TaskListComponent, TaskStatus, TaskOptions
from ui.icon.my_fluent_icon import MyFluentIcon
from ui.enterprise_theme import enterprise_tokens
from backend.config import APP_ROOT, config, tr
from backend.tools.subtitle_extractor_remote_call import SubtitleExtractorRemoteCall
from backend.tools.process_manager import ProcessManager
from backend.bean.subtitle_area import SubtitleArea
from backend.services.gemini_translation_service import GeminiTranslationWorker
from backend.services.gemini_media_service import (
    GeminiLanguageDetectionWorker,
    GeminiVideoSubtitleWorker,
    OCR_LANGUAGE_CODES,
)
from backend.services.subtitle_service import normalize_srt_content
from ui.dialogs.subtitle_editor_dialog import SubtitleEditorDialog
from backend.services.translation_modes import (
    TRANSLATION_MODES,
    translation_mode_description,
)

POPULAR_LANGUAGES = [
    ("Tiếng Việt", "Vietnamese"),
    ("English", "English"),
    ("中文（简体）", "Simplified Chinese"),
    ("中文（繁體）", "Traditional Chinese"),
    ("日本語", "Japanese"),
    ("한국어", "Korean"),
    ("Español", "Spanish"),
    ("Français", "French"),
    ("Deutsch", "German"),
    ("Português", "Portuguese"),
    ("Italiano", "Italian"),
    ("Русский", "Russian"),
    ("العربية", "Arabic"),
    ("हिन्दी", "Hindi"),
    ("ไทย", "Thai"),
    ("Bahasa Indonesia", "Indonesian"),
    ("Bahasa Melayu", "Malay"),
    ("Türkçe", "Turkish"),
    ("Polski", "Polish"),
    ("Nederlands", "Dutch"),
    ("Українська", "Ukrainian"),
    ("Čeština", "Czech"),
    ("Svenska", "Swedish"),
    ("Dansk", "Danish"),
    ("Norsk", "Norwegian"),
    ("Suomi", "Finnish"),
    ("Ελληνικά", "Greek"),
    ("עברית", "Hebrew"),
    ("Filipino", "Filipino"),
]

TRANSLATION_STYLES = [mode["label"] for mode in TRANSLATION_MODES]

class HomeInterface(QWidget):
    progress_signal = Signal(int, int, int, bool, int) 
    append_log_signal = Signal(list)
    task_error_signal = Signal(object)
    processing_state_signal = Signal(bool)
    subtitle_result_signal = Signal(str)
    subtitle_ready = Signal(str)
    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.setObjectName("HomeInterface")
        # 初始化一些变量
        self.video_path = None
        self.video_cap = None
        self.fps = None
        self.frame_count = None
        self.frame_width = None
        self.frame_height = None
        self.se = None  # 后台字幕提取器

        # 添加自动滚动控制标志
        self.auto_scroll = True
        self.running_task = False
        self.running_process = None
        self.running_sub_process_pids = []
        self._preview_playing = False
        self._last_preview_frame = None
        self._resize_refresh_pending = False
        self._preview_timer = QTimer(self)
        self._preview_timer.timeout.connect(self._play_next_frame)
        self._current_subtitle_path = ""
        self._translation_thread = None
        self._translation_worker = None
        self._language_thread = None
        self._language_worker = None
        self._detected_source_code = ""
        self._run_after_language_detection = False
        
        # 当前正在处理的任务索引
        self.current_processing_task_index = -1

        self.__init_widgets()
        self.progress_signal.connect(self.update_progress)
        self.append_log_signal.connect(self.append_log)
        self.task_error_signal.connect(self.on_task_error)
        self.processing_state_signal.connect(self._on_processing_state_changed)
        self.subtitle_result_signal.connect(self._handle_subtitle_result)
        try:
            print(tr['Main']['AcceleratorWarning'])
        except UnicodeEncodeError:
            pass

    def __init_widgets(self):
        """创建主页面"""
        root_layout = QVBoxLayout(self)
        root_layout.setSpacing(8)
        root_layout.setContentsMargins(14, 10, 14, 10)

        self._page_header = QWidget(self)
        self._page_header.setObjectName("ocrPageHeader")
        header_layout = QVBoxLayout(self._page_header)
        header_layout.setContentsMargins(14, 8, 14, 8)
        header_layout.setSpacing(2)
        self._page_title = QtWidgets.QLabel("VIDEO OCR  /  TRÍCH XUẤT PHỤ ĐỀ")
        self._page_title.setObjectName("ocrPageTitle")
        self._page_hint = QtWidgets.QLabel(
            "Trích xuất phụ đề trực tiếp từ hình ảnh video · chọn vùng, cấu hình OCR và xử lý theo hàng đợi"
        )
        self._page_hint.setObjectName("ocrPageHint")
        header_layout.addWidget(self._page_title)
        header_layout.addWidget(self._page_hint)
        root_layout.addWidget(self._page_header)


        main_layout = QHBoxLayout()
        main_layout.setSpacing(8)
        root_layout.addLayout(main_layout, 1)

        # 左侧视频区域
        left_layout = QVBoxLayout()
        left_layout.setSpacing(7)

        preview_title = QtWidgets.QLabel("KHUNG HÌNH & VÙNG NHẬN DIỆN")
        preview_title.setObjectName("ocrSectionTitle")
        left_layout.addWidget(preview_title)
        
        # 创建视频显示组件
        self.video_display_component = VideoDisplayComponent(self)
        self.video_display_component.setObjectName("ocrVideoPreview")
        self.video_display_component.setMinimumHeight(260)
        self.video_display_component.ab_sections_changed.connect(self.ab_sections_changed)
        self.video_display_component.selections_changed.connect(self.selections_changed)
        left_layout.addWidget(self.video_display_component, 5)
        
        # 获取视频显示和滑块的引用
        self.video_display = self.video_display_component.video_display
        self.video_display.installEventFilter(self)
        self.video_slider = self.video_display_component.video_slider
        self.video_slider.valueChanged.connect(self.slider_changed)
        self.video_slider.sliderPressed.connect(self._pause_preview)

        playback_row = QHBoxLayout()
        playback_row.setContentsMargins(0, 0, 0, 0)
        playback_row.setSpacing(7)
        playback_row.addStretch()
        self.preview_back_button = PushButton("−5 giây")
        self.preview_back_button.clicked.connect(
            lambda: self._seek_preview_seconds(-5)
        )
        self.preview_play_button = PushButton("Phát")
        self.preview_play_button.setIcon(FluentIcon.PLAY)
        self.preview_play_button.clicked.connect(self._toggle_preview_playback)
        self.preview_forward_button = PushButton("+5 giây")
        self.preview_forward_button.clicked.connect(
            lambda: self._seek_preview_seconds(5)
        )
        self.preview_time_label = QtWidgets.QLabel("00:00 / 00:00")
        self.preview_time_label.setMinimumWidth(105)
        playback_row.addWidget(self.preview_back_button)
        playback_row.addWidget(self.preview_play_button)
        playback_row.addWidget(self.preview_forward_button)
        playback_row.addWidget(self.preview_time_label)
        playback_row.addStretch()
        left_layout.addLayout(playback_row)
        
        # 输出文本区域
        self.output_text = PlainTextEdit()
        self.output_text.setMinimumHeight(150)
        self.output_text.setReadOnly(True)
        self.output_text.document().setDocumentMargin(10)
        # 连接滚动条值变化信号
        self.output_text.verticalScrollBar().valueChanged.connect(self.on_scroll_change)
        
        output_container = CardWidget(self)
        output_container.setObjectName("ocrOutputCard")
        output_layout = QVBoxLayout()
        output_layout.setContentsMargins(10, 8, 10, 10)
        output_splitter = QtWidgets.QSplitter(Qt.Vertical)
        result_panel = QWidget()
        result_layout = QVBoxLayout(result_panel)
        result_layout.setContentsMargins(0, 0, 5, 0)
        result_layout.setSpacing(5)
        result_title = QtWidgets.QLabel("PHỤ ĐỀ ĐÃ TẠO")
        result_title.setObjectName("ocrSectionTitle")
        self.result_text = PlainTextEdit()
        self.result_text.setReadOnly(True)
        self.result_text.setPlaceholderText(
            "SRT sau khi nhận diện hoặc dịch sẽ xuất hiện ở đây."
        )
        result_actions = QHBoxLayout()
        self.edit_result_button = PushButton("Xem / sửa")
        self.edit_result_button.setIcon(FluentIcon.EDIT)
        self.edit_result_button.clicked.connect(self._edit_subtitle_result)
        self.save_result_button = PushButton("Lưu SRT")
        self.save_result_button.clicked.connect(self._save_subtitle_result)
        self.apply_result_button = PushButton("Áp dụng vào Menu")
        self.apply_result_button.setIcon(FluentIcon.ACCEPT)
        self.apply_result_button.clicked.connect(self._apply_subtitle_to_menu)
        result_actions.addWidget(self.edit_result_button)
        result_actions.addWidget(self.save_result_button)
        result_actions.addWidget(self.apply_result_button)
        result_layout.addWidget(result_title)
        result_layout.addWidget(self.result_text, 1)
        result_layout.addLayout(result_actions)

        log_panel = QWidget()
        log_layout = QVBoxLayout(log_panel)
        log_layout.setContentsMargins(5, 0, 0, 0)
        log_layout.setSpacing(5)
        output_title = QtWidgets.QLabel("NHẬT KÝ OCR")
        output_title.setObjectName("ocrSectionTitle")
        log_layout.addWidget(output_title)
        log_layout.addWidget(self.output_text, 1)
        output_splitter.addWidget(result_panel)
        output_splitter.addWidget(log_panel)
        output_splitter.setSizes([430, 300])
        output_layout.addWidget(output_splitter, 1)
        output_container.setLayout(output_layout)
        result_column = QVBoxLayout()
        result_column.setSpacing(8)
        result_column.addWidget(output_container, 1)

        # 右侧设置区域
        right_layout = QVBoxLayout()
        right_layout.setSpacing(8)

        # 设置容器
        settings_container = CardWidget(self)
        self._settings_container = settings_container
        settings_container.setObjectName("ocrSettingsCard")
        settings_outer = QVBoxLayout(settings_container)
        self._settings_outer = settings_outer
        settings_outer.setContentsMargins(10, 8, 10, 10)
        settings_outer.setSpacing(5)
        settings_title = QtWidgets.QLabel("THIẾT LẬP NHẬN DIỆN")
        self._settings_title = settings_title
        settings_title.setObjectName("ocrSectionTitle")
        settings_outer.addWidget(settings_title)

        source_row = QWidget()
        source_layout = QHBoxLayout(source_row)
        source_layout.setContentsMargins(8, 4, 8, 4)
        source_layout.addWidget(QtWidgets.QLabel("Ngôn ngữ video gốc"))
        self.source_language_combo = QtWidgets.QComboBox()
        self.source_language_combo.addItem("Tự động · Gemini", "auto")
        for label, language in POPULAR_LANGUAGES:
            if language in OCR_LANGUAGE_CODES:
                self.source_language_combo.addItem(label, language)
        self.source_language_combo.currentIndexChanged.connect(
            self._source_language_changed
        )
        source_layout.addWidget(self.source_language_combo, 1)
        self.detect_language_button = PushButton("Nhận diện")
        self.detect_language_button.clicked.connect(
            self._start_language_detection
        )
        source_layout.addWidget(self.detect_language_button)
        settings_outer.addWidget(source_row)

        target_row = QWidget()
        target_layout = QHBoxLayout(target_row)
        target_layout.setContentsMargins(8, 4, 8, 4)
        target_layout.addWidget(QtWidgets.QLabel("Ngôn ngữ đầu ra"))
        self.target_language_combo = QtWidgets.QComboBox()
        self.target_language_combo.addItem("Giữ ngôn ngữ gốc", "")
        for label, language in POPULAR_LANGUAGES:
            self.target_language_combo.addItem(label, language)
        self.target_language_combo.currentIndexChanged.connect(
            self._toggle_translation_style
        )
        target_layout.addWidget(self.target_language_combo, 1)
        settings_outer.addWidget(target_row)

        self.translation_style_panel = QWidget()
        style_layout = QHBoxLayout(self.translation_style_panel)
        style_layout.setContentsMargins(8, 4, 8, 4)
        style_layout.addWidget(QtWidgets.QLabel("Phong cách dịch"))
        self.translation_style_combo = QtWidgets.QComboBox()
        self.translation_style_combo.addItems(TRANSLATION_STYLES)
        self.translation_style_combo.setCurrentIndex(12)
        self.translation_style_combo.currentTextChanged.connect(
            self._translation_mode_changed
        )
        style_layout.addWidget(self.translation_style_combo, 1)
        settings_outer.addWidget(self.translation_style_panel)
        self.translation_mode_hint = QtWidgets.QLabel()
        self.translation_mode_hint.setObjectName("ocrHelperText")
        self.translation_mode_hint.setWordWrap(True)
        settings_outer.addWidget(self.translation_mode_hint)
        self._translation_mode_changed(
            self.translation_style_combo.currentText()
        )
        self.translation_style_panel.hide()
        self.translation_mode_hint.hide()

        self.language_status = QtWidgets.QLabel(
            "Tự động sẽ dùng Gemini để nhận diện ngôn ngữ sub cứng trước khi OCR."
        )
        self.language_status.setWordWrap(True)
        self.language_status.setObjectName("ocrHelperText")
        settings_outer.addWidget(self.language_status)

        settings_content = QWidget(settings_container)
        self._legacy_settings = SettingInterface(settings_content)
        settings_content.setLayout(self._legacy_settings)
        self._legacy_settings.interface_combo.hide()
        self._legacy_settings.language_combo.hide()
        settings_outer.addWidget(settings_content)
        right_layout.addWidget(settings_container)
        
        # 添加任务列表容器
        task_list_container = CardWidget(self)
        self._task_list_container = task_list_container
        task_list_container.setObjectName("ocrTaskCard")
        task_list_layout = QHBoxLayout()
        task_list_layout.setContentsMargins(10, 8, 10, 8)
        task_list_layout.setSpacing(0)
        task_column = QVBoxLayout()
        task_column.setSpacing(5)
        task_title = QtWidgets.QLabel("HÀNG ĐỢI XỬ LÝ")
        task_title.setObjectName("ocrSectionTitle")
        task_column.addWidget(task_title)
        self.task_list_component = TaskListComponent(self)
        self.task_list_component.task_selected.connect(self.on_task_selected)
        self.task_list_component.task_deleted.connect(self.on_task_deleted)
        task_column.addWidget(self.task_list_component, 1)
        task_list_layout.addLayout(task_column)
        task_list_container.setLayout(task_list_layout)
        left_layout.addWidget(task_list_container, 2)
        
        # 操作按钮容器
        button_container = QtWidgets.QWidget(self)
        self._button_container = button_container
        button_container.setObjectName("ocrActionCard")
        button_container.setMinimumHeight(58)
        button_container.setMaximumHeight(68)
        button_layout = QHBoxLayout()
        button_layout.setContentsMargins(10, 8, 10, 8)
        button_layout.setSpacing(6)
        
        self.file_button = PushButton("Thêm video", self)
        self.file_button.setIcon(FluentIcon.FOLDER)
        self.file_button.clicked.connect(self.open_file)
        button_layout.addWidget(self.file_button)

        self.edit_area_button = PushButton("Sửa vùng OCR", self)
        self.edit_area_button.setIcon(FluentIcon.EDIT)
        self.edit_area_button.clicked.connect(self._edit_selected_region)
        button_layout.addWidget(self.edit_area_button)

        self.delete_task_button = PushButton("Xóa", self)
        self.delete_task_button.setIcon(FluentIcon.DELETE)
        self.delete_task_button.clicked.connect(self._delete_selected_task)
        button_layout.addWidget(self.delete_task_button)

        self.refresh_queue_button = PushButton("Làm mới", self)
        self.refresh_queue_button.setIcon(FluentIcon.SYNC)
        self.refresh_queue_button.setToolTip(
            "Đưa tác vụ đã dừng, lỗi hoặc hoàn tất về Chờ xử lý; "
            "giữ nguyên video và vùng OCR."
        )
        self.refresh_queue_button.clicked.connect(
            self._refresh_queue_tasks
        )
        button_layout.addWidget(self.refresh_queue_button)
        
        self.run_button = PushButton("Chạy hàng đợi", self)
        self.run_button.setIcon(FluentIcon.PLAY)
        self.run_button.clicked.connect(self.run_button_clicked)
        button_layout.addWidget(self.run_button)
        
        self.stop_button = PushButton(tr['SubtitleExtractorGUI']['Stop'], self)
        self.stop_button.setIcon(MyFluentIcon.Stop)
        self.stop_button.setVisible(False)
        self.stop_button.clicked.connect(self.stop_button_clicked)
        
        button_layout.addWidget(self.stop_button)
        button_layout.addStretch()
        self.task_list_component.table.itemSelectionChanged.connect(
            self._refresh_action_state
        )
        self._refresh_action_state()
        self._set_result_actions(False)
        
        button_container.setLayout(button_layout)
        settings_outer.insertWidget(max(0, settings_outer.count() - 1), button_container)

        main_layout.addLayout(right_layout, 1)
        main_layout.addLayout(left_layout, 2)
        main_layout.addLayout(result_column, 1)
        self._surface_widgets = (
            output_container,
            settings_container,
            task_list_container,
        )
        self._ocr_section_labels = (
            preview_title,
            output_title,
            result_title,
            settings_title,
            task_title,
        )

    def apply_theme(self, dark: bool):
        t = enterprise_tokens(dark)
        background = t["bg"]
        surface = t["surface"]
        elevated = t["surface_strong"]
        border = t["border"]
        text = t["text"]
        muted = t["muted"]
        self.setStyleSheet(
            f"#HomeInterface, #GeminiSubtitleInterface {{ background:{background}; }}"
            f"#ocrPageHeader {{ background:{surface}; border:1px solid {border};"
            "border-left:4px solid #28bfd2; border-radius:14px; }}"
            f"QLabel#ocrPageTitle {{ color:{text}; background:transparent;"
            "font-size:20px; font-weight:800; }}"
            f"QLabel#ocrPageHint {{ color:{muted}; background:transparent;"
            "font-size:12px; }}"
            f"QLabel#ocrSectionTitle {{ color:{text}; background:{elevated};"
            "border-left:3px solid #28bfd2; border-radius:4px;"
            "padding:5px 8px; font-size:11px; font-weight:800; }}"
            f"QWidget#ocrVideoPreview CardWidget#videoContainer {{ background:{surface}; border:1px solid {border}; border-radius:14px; }}"
            f"QWidget#ocrVideoPreview QWidget#blackContainer, QWidget#ocrVideoPreview QLabel#videoDisplay {{ background:{t['preview']}; border-radius:12px; color:{muted}; }}"
            f"QPushButton {{ border-radius:9px; font-weight:700; min-height:31px; padding:6px 11px; }}"
            f"QPushButton:hover {{ background:{t['accent_soft']}; border-color:{t['accent']}; }}"
        )
        self._page_header.setStyleSheet(
            f"background:{surface}; border:1px solid {border};"
            "border-left:4px solid #28bfd2; border-radius:8px;"
        )
        self._page_title.setStyleSheet(
            f"color:{text}; background:transparent;"
            "font-size:20px; font-weight:800;"
        )
        self._page_hint.setStyleSheet(
            f"color:{muted}; background:transparent; font-size:12px;"
        )
        if hasattr(self, "preview_time_label"):
            self.preview_time_label.setStyleSheet(
                f"color:{text}; background:transparent; font:11px Consolas;"
            )
        for label in getattr(self, "_ocr_section_labels", ()):
            label.setStyleSheet(
                f"color:{text}; background:{elevated};"
                "border-left:3px solid #28bfd2; border-radius:4px;"
                "padding:5px 8px; font-size:11px; font-weight:800;"
            )
        surface_style = (
            f"background:{surface}; border:1px solid {border}; border-radius:14px;"
        )
        for widget in getattr(self, "_surface_widgets", ()):
            widget.setStyleSheet(
                f"#{widget.objectName()} {{ {surface_style} }}"
            )
        self.output_text.setStyleSheet(
            f"QPlainTextEdit {{ background:{'#080d14' if dark else '#f8fbfd'};"
            f"color:{text}; border:1px solid {border}; border-radius:10px;"
            "font:12px Consolas; padding:8px; }}"
        )
        self.result_text.setStyleSheet(
            f"QPlainTextEdit {{ background:{'#080d14' if dark else '#f8fbfd'};"
            f"color:{text}; border:1px solid {border}; border-radius:10px;"
            "font:12px Consolas; padding:8px; }}"
        )
        if hasattr(self, "task_list_component"):
            self.task_list_component.setStyleSheet(
                f"QWidget {{ color:{text}; }}"
                f"QTableView {{ background:{surface}; color:{text};"
                f"alternate-background-color:{elevated}; gridline-color:{border};"
                f"border:1px solid {border}; }}"
                f"QHeaderView::section {{ background:{elevated}; color:{text};"
                f"border:0; border-right:1px solid {border}; padding:5px; }}"
            )
        if hasattr(self, "_settings_container"):
            self._settings_container.setStyleSheet(
                f"#ocrSettingsCard {{ {surface_style} }}"
                + f" QLabel {{ color:{text}; background:transparent; }}"
            )
        if hasattr(self, "_button_container"):
            self._button_container.setStyleSheet(
                "QWidget#ocrActionCard { background:transparent; border:none; }"
            )
    
    def _toggle_translation_style(self):
        visible = bool(self.target_language_combo.currentData())
        self.translation_style_panel.setVisible(visible)
        self.translation_mode_hint.setVisible(visible)

    def _translation_mode_changed(self, value):
        self.translation_mode_hint.setText(
            translation_mode_description(value)
        )

    def _source_language_changed(self):
        language = self.source_language_combo.currentData()
        self._detected_source_code = ""
        self.detect_language_button.setVisible(language == "auto")
        if language != "auto":
            code = OCR_LANGUAGE_CODES.get(language)
            if code:
                config.set(config.language, code)
                self.language_status.setText(
                    f"OCR sẽ nhận diện sub cứng bằng {language}."
                )
        else:
            self.language_status.setText(
                "Tự động sẽ dùng Gemini để nhận diện ngôn ngữ sub cứng trước khi OCR."
            )

    def _start_language_detection(
        self, _checked=False, *, run_after=False
    ):
        if self._language_thread is not None:
            return False
        if self._last_preview_frame is None:
            self.append_output("Hãy chọn video trước khi nhận diện ngôn ngữ.")
            return False
        index = self.task_list_component.get_current_task_index()
        areas = self.task_list_component.get_task_option(
            index, TaskOptions.SUB_AREAS, []
        )
        converted = self._convert_preview_areas(self.video_path, areas)
        crop = None
        if converted:
            area = converted[0]
            crop = (
                int(area.xmin),
                int(area.ymin),
                max(2, int(area.width)),
                max(2, int(area.height)),
            )
        sample_frame = self._build_language_contact_sheet(crop)
        worker_crop = None if sample_frame is not self._last_preview_frame else crop
        self._run_after_language_detection = run_after
        self.detect_language_button.setEnabled(False)
        self.language_status.setText(
            "Gemini đang nhận diện ngôn ngữ từ vùng subtitle…"
        )
        self._language_thread = QThread(self)
        self._language_worker = GeminiLanguageDetectionWorker(
            sample_frame, worker_crop
        )
        self._language_worker.moveToThread(self._language_thread)
        self._language_thread.started.connect(self._language_worker.run)
        self._language_worker.finished.connect(self._language_detected)
        self._language_worker.failed.connect(self._language_detection_failed)
        self._language_worker.finished.connect(self._language_thread.quit)
        self._language_worker.failed.connect(self._language_thread.quit)
        self._language_thread.finished.connect(
            self._language_worker.deleteLater
        )
        self._language_thread.finished.connect(
            self._language_thread.deleteLater
        )
        self._language_thread.finished.connect(
            self._language_detection_thread_finished
        )
        self._language_thread.start()
        return True

    def _build_language_contact_sheet(self, crop):
        """Build a text-rich multi-frame sheet for reliable script detection."""
        if not self.video_path or not os.path.isfile(self.video_path):
            return self._last_preview_frame
        capture = cv2.VideoCapture(self.video_path)
        try:
            frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            samples = []
            for ratio in (
                0.04, 0.12, 0.20, 0.28, 0.36, 0.44, 0.52,
                0.60, 0.68, 0.76, 0.84, 0.92,
            ):
                capture.set(cv2.CAP_PROP_POS_FRAMES, int(frame_count * ratio))
                ok, frame = capture.read()
                if not ok:
                    continue
                if crop:
                    x, y, width, height = crop
                    # OCR boxes are often drawn tightly around one caption.
                    # Language detection benefits from a little context and
                    # must not receive glyphs cut at the left/right edges.
                    pad_x = round(width * 0.18)
                    pad_y = round(height * 0.30)
                    x = max(0, x - pad_x)
                    y = max(0, y - pad_y)
                    width = min(
                        frame.shape[1] - x, width + pad_x * 2
                    )
                    height = min(
                        frame.shape[0] - y, height + pad_y * 2
                    )
                    frame = frame[y : y + height, x : x + width]
                if frame.size == 0:
                    continue
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                edge_density = (
                    cv2.countNonZero(cv2.Canny(gray, 80, 180))
                    / max(1, gray.size)
                )
                sharpness = cv2.Laplacian(
                    gray, cv2.CV_64F
                ).var()
                score = edge_density * 1000 + min(500, sharpness / 10)
                target_width = min(720, frame.shape[1])
                scale = target_width / max(1, frame.shape[1])
                samples.append(
                    (
                        score,
                        ratio,
                        cv2.resize(
                        frame,
                        (
                            target_width,
                            max(24, round(frame.shape[0] * scale)),
                        ),
                        interpolation=cv2.INTER_AREA,
                        ),
                    )
                )
            if not samples:
                return self._last_preview_frame
            # Keep the six crops most likely to contain crisp subtitle glyphs,
            # then restore chronological order for easier model inspection.
            samples = sorted(samples, key=lambda item: item[0], reverse=True)[:6]
            samples = [
                image
                for _, _, image in sorted(
                    samples, key=lambda item: item[1]
                )
            ]
            common_width = min(image.shape[1] for image in samples)
            samples = [
                cv2.resize(
                    image,
                    (
                        common_width,
                        round(image.shape[0] * common_width / image.shape[1]),
                    ),
                    interpolation=cv2.INTER_AREA,
                )
                for image in samples
            ]
            return cv2.vconcat(samples)
        finally:
            capture.release()

    def _language_detected(self, language, code):
        self._detected_source_code = code
        config.set(config.language, code)
        self.language_status.setText(
            f"Đã nhận diện: {language} · OCR code: {code}"
        )

    def _language_detection_failed(self, message):
        was_run_after = self._run_after_language_detection
        self.language_status.setText(f"Không thể nhận diện: {message}")
        self.append_output(f"Gemini: {message}")
        self._run_after_language_detection = False
        if was_run_after:
            self._on_processing_state_changed(False)

    def _language_detection_thread_finished(self):
        should_run = (
            self._run_after_language_detection
            and bool(self._detected_source_code)
        )
        self._run_after_language_detection = False
        self._language_thread = None
        self._language_worker = None
        self.detect_language_button.setEnabled(True)
        if should_run:
            QTimer.singleShot(0, self.run_button_clicked)
        elif self.running_task:
            self._on_processing_state_changed(False)

    def _set_result_actions(self, enabled):
        self.edit_result_button.setEnabled(enabled)
        self.save_result_button.setEnabled(enabled)
        self.apply_result_button.setEnabled(enabled)

    @Slot(str)
    def _handle_subtitle_result(self, path):
        if not path or not os.path.isfile(path):
            self.append_output("Không tìm thấy file phụ đề đầu ra.")
            return
        target_language = self.target_language_combo.currentData()
        if target_language:
            self._translate_result(path, target_language)
            return
        self._show_subtitle_result(path)

    def _show_subtitle_result(self, path):
        self._current_subtitle_path = path
        self.result_text.setPlainText(
            Path(path).read_text(encoding="utf-8-sig", errors="replace")
        )
        self._set_result_actions(True)
        self.append_output(f"Phụ đề sẵn sàng: {path}")

    def _translate_result(self, path, target_language):
        if self._translation_thread is not None:
            return
        source = Path(path).read_text(
            encoding="utf-8-sig", errors="replace"
        )
        self.language_status.setText(
            f"Đang dịch sang {target_language} bằng Gemini…"
        )
        self._translation_thread = QThread(self)
        self._translation_worker = GeminiTranslationWorker(
            source,
            target_language,
            self.translation_style_combo.currentText(),
        )
        self._translation_worker.moveToThread(self._translation_thread)
        self._translation_thread.started.connect(self._translation_worker.run)
        self._translation_worker.progress.connect(
            lambda value: self.language_status.setText(
                f"Đang dịch bằng Gemini… {value}%"
            )
        )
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
        self._translation_thread.start()

    def _translation_finished(self, content):
        folder = os.path.join(APP_ROOT, ".runtime", "subtitles")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(
            folder, f"ocr_translated_{int(time.time())}.srt"
        )
        duration = (
            self.frame_count / self.fps
            if self.frame_count and self.fps
            else 0.0
        )
        try:
            content = normalize_srt_content(content, duration)
        except ValueError as exc:
            self._translation_failed(str(exc))
            return
        Path(path).write_text(content, encoding="utf-8")
        self.language_status.setText("Dịch hoàn tất.")
        self._show_subtitle_result(path)

    def _translation_failed(self, message):
        self.language_status.setText(f"Dịch thất bại: {message}")
        self.append_output(f"Gemini: {message}")

    def _translation_thread_finished(self):
        self._translation_thread = None
        self._translation_worker = None

    def _edit_subtitle_result(self):
        if not self._current_subtitle_path:
            return
        duration = (
            self.frame_count / self.fps
            if self.frame_count and self.fps
            else 0.0
        )
        dialog = SubtitleEditorDialog(
            self._current_subtitle_path, duration, self
        )
        dialog.applied.connect(self._show_subtitle_result)
        dialog.exec()

    def _save_subtitle_result(self):
        if not self._current_subtitle_path:
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self,
            "Lưu phụ đề",
            Path(self._current_subtitle_path).name,
            "SRT (*.srt);;TXT (*.txt)",
        )
        if path:
            shutil.copyfile(self._current_subtitle_path, path)
            self.append_output(f"Đã lưu phụ đề: {path}")

    def _apply_subtitle_to_menu(self):
        if not self._current_subtitle_path:
            return
        self.subtitle_ready.emit(self._current_subtitle_path)
        self.append_output("Đã chuyển phụ đề sang tab Menu.")

    def on_scroll_change(self, value):
        """监控滚动条位置变化"""
        scrollbar = self.output_text.verticalScrollBar()
        # 如果滚动到底部，启用自动滚动
        if value == scrollbar.maximum():
            self.auto_scroll = True
        # 如果用户向上滚动，禁用自动滚动
        elif self.auto_scroll and value < scrollbar.maximum():
            self.auto_scroll = False

    
    @staticmethod
    def _format_preview_time(seconds):
        seconds = max(0, int(seconds or 0))
        minutes, seconds = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        return (
            f"{hours:02d}:{minutes:02d}:{seconds:02d}"
            if hours
            else f"{minutes:02d}:{seconds:02d}"
        )

    def _update_preview_time(self):
        fps = self.fps or 30
        current = self.video_slider.value() / fps
        total = (self.frame_count or 0) / fps
        self.preview_time_label.setText(
            f"{self._format_preview_time(current)} / "
            f"{self._format_preview_time(total)}"
        )

    def _pause_preview(self):
        self._preview_timer.stop()
        self._preview_playing = False
        if hasattr(self, "preview_play_button"):
            self.preview_play_button.setText("Phát")
            self.preview_play_button.setIcon(FluentIcon.PLAY)

    def _toggle_preview_playback(self):
        if not self.video_cap or not self.video_cap.isOpened():
            self.append_output("Hãy chọn một video trước khi phát preview.")
            return
        if self._preview_playing:
            self._pause_preview()
            return
        if self.video_slider.value() >= max(0, (self.frame_count or 1) - 1):
            self.video_slider.setValue(0)
        self._preview_playing = True
        self.preview_play_button.setText("Tạm dừng")
        self.preview_play_button.setIcon(FluentIcon.PAUSE)
        self._preview_timer.start(
            max(10, round(1000 / max(self.fps or 30, 1)))
        )

    def _play_next_frame(self):
        if not self.video_cap or not self.video_cap.isOpened():
            self._pause_preview()
            return
        next_frame = self.video_slider.value() + 1
        if next_frame >= (self.frame_count or 0):
            self._pause_preview()
            return
        ret, frame = self.video_cap.read()
        if not ret:
            self._pause_preview()
            return
        self.video_slider.blockSignals(True)
        self.video_slider.setValue(next_frame)
        self.video_slider.blockSignals(False)
        self.update_preview(frame)
        self._update_preview_time()

    def _seek_preview_seconds(self, seconds):
        if not self.video_cap or not self.video_cap.isOpened():
            return
        offset = round(seconds * (self.fps or 30))
        target = max(
            0,
            min(
                max(0, (self.frame_count or 1) - 1),
                self.video_slider.value() + offset,
            ),
        )
        self.video_slider.setValue(target)

    def _edit_selected_region(self):
        index = self.task_list_component.get_current_task_index()
        task = self.task_list_component.get_task(index)
        if not task:
            self.append_output("Chọn một video trong hàng đợi để sửa vùng OCR.")
            return
        self.task_list_component.select_task(index)
        self.video_display_component.set_dragger_enabled(True)
        self.append_output(
            "Đang sửa vùng OCR. Kéo khung xanh trên preview; thay đổi sẽ tự lưu cho tác vụ."
        )

    def _delete_selected_task(self):
        index = self.task_list_component.get_current_task_index()
        if index < 0:
            return
        task = self.task_list_component.get_task(index)
        if self.running_task and index == self.current_processing_task_index:
            self.append_output(
                "Không thể xóa tác vụ đang xử lý. Hãy bấm Dừng trước."
            )
            return
        if task:
            answer = QtWidgets.QMessageBox.question(
                self,
                "Xóa tác vụ?",
                f"Xóa “{task.name}” khỏi hàng đợi?",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                QtWidgets.QMessageBox.No,
            )
            if answer != QtWidgets.QMessageBox.Yes:
                return
        self.task_list_component.delete_task(index)
        self._refresh_action_state()

    def _refresh_queue_tasks(self):
        if self.running_task:
            return
        index = self.task_list_component.get_current_task_index()
        if index >= 0:
            targets = [index]
        else:
            targets = [
                task_index
                for task_index, task
                in enumerate(self.task_list_component.get_all_tasks())
                if task.status != TaskStatus.PENDING
            ]
        refreshed = 0
        for task_index in targets:
            task = self.task_list_component.get_task(task_index)
            if not task or task.status == TaskStatus.PROCESSING:
                continue
            task.output_path = None
            self.task_list_component.update_task_progress(task_index, 0)
            self.task_list_component.update_task_status(
                task_index, TaskStatus.PENDING
            )
            refreshed += 1
        if refreshed:
            self.append_output(
                f"Đã làm mới {refreshed} tác vụ; có thể chạy lại "
                "mà không cần tải video lần nữa."
            )
        self._refresh_action_state()

    def _refresh_action_state(self):
        if not hasattr(self, "run_button"):
            return
        index = self.task_list_component.get_current_task_index()
        task = self.task_list_component.get_task(index)
        has_selection = task is not None
        self.edit_area_button.setEnabled(
            has_selection and not self.running_task
        )
        self.delete_task_button.setEnabled(
            has_selection and not self.running_task
        )
        self.refresh_queue_button.setEnabled(
            not self.running_task
            and bool(self.task_list_component.get_all_tasks())
        )
        self.run_button.setEnabled(
            not self.running_task
            and bool(self.task_list_component.get_pending_tasks())
        )
        self.run_button.setVisible(not self.running_task)
        self.stop_button.setVisible(self.running_task)

    @Slot(bool)
    def _on_processing_state_changed(self, running):
        self.running_task = running
        # Processing uses a snapshot of all settings. Mutating task/options
        # while a worker is active creates mismatched regions, languages and
        # output paths. Playback and log scrolling remain available because
        # they are read-only and useful for monitoring.
        if hasattr(self, "_settings_container"):
            self._settings_container.setEnabled(not running)
        if hasattr(self, "task_list_component"):
            self.task_list_component.table.setEnabled(not running)
        for widget_name in (
            "file_button",
            "edit_area_button",
            "delete_task_button",
            "refresh_queue_button",
            "run_button",
        ):
            widget = getattr(self, widget_name, None)
            if widget is not None:
                widget.setEnabled(not running)
        self.video_display_component.set_dragger_enabled(not running)
        if running:
            self._set_result_actions(False)
        self._refresh_action_state()

    def _convert_preview_areas(self, video_path, areas):
        capture = cv2.VideoCapture(video_path)
        try:
            width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        finally:
            capture.release()
        if width <= 0 or height <= 0:
            return []

        display = self.video_display_component.video_display
        preview_ratio = max(1, display.width()) / max(1, display.height())
        video_ratio = width / height
        if video_ratio > preview_ratio:
            scaled_width = 1.0
            scaled_height = preview_ratio / video_ratio
            border_left, border_top = 0.0, (1.0 - scaled_height) / 2
        else:
            scaled_height = 1.0
            scaled_width = video_ratio / preview_ratio
            border_left, border_top = (1.0 - scaled_width) / 2, 0.0

        converted = []
        for rect in areas:
            x_adjusted = max(0.0, rect.xmin - border_left)
            y_adjusted = max(0.0, rect.ymin - border_top)
            area_width = max(
                0.0, min(rect.width, scaled_width - x_adjusted)
            )
            area_height = max(
                0.0, min(rect.height, scaled_height - y_adjusted)
            )
            result = SubtitleArea(
                round(y_adjusted / scaled_height * height),
                round((y_adjusted + area_height) / scaled_height * height),
                round(x_adjusted / scaled_width * width),
                round((x_adjusted + area_width) / scaled_width * width),
                rect.ab_section,
            )
            result.normalized()
            converted.append(result)
        return converted

    def slider_changed(self, value):
        if self.video_cap is not None and self.video_cap.isOpened():
            frame_no = self.video_slider.value()
            self.video_cap.set(cv2.CAP_PROP_POS_FRAMES, frame_no)
            ret, frame = self.video_cap.read()
            if ret:
                self.update_preview(frame)
        if hasattr(self, "preview_time_label"):
            self._update_preview_time()

    def ab_sections_changed(self, ab_sections):
        get_current_task_index = self.task_list_component.get_current_task_index()
        if get_current_task_index == -1:
            return
        self.task_list_component.update_task_option(get_current_task_index, TaskOptions.AB_SECTIONS, ab_sections)

    def selections_changed(self, selections):
        get_current_task_index = self.task_list_component.get_current_task_index()
        if get_current_task_index == -1:
            return
        self.task_list_component.update_task_option(get_current_task_index, TaskOptions.SUB_AREAS, selections)

    def on_task_selected(self, index, file_path):
        """处理任务被选中事件
        
        Args:
            index: 任务索引
            file_path: 文件路径
        """
        # 加载选中的视频进行预览
        self.load_video(file_path)
        ab_sections = self.task_list_component.get_task_option(index, TaskOptions.AB_SECTIONS, [])
        self.video_display_component.set_ab_sections(ab_sections)
        self.apply_task_selection(index)
        self._refresh_action_state()

    def apply_task_selection(self, index):
        """Load this task's OCR region or create a safe subtitle default."""
        selections = (
            self.task_list_component.get_task_option(
                index, TaskOptions.SUB_AREAS, []
            )
            or []
        )
        if not selections:
            selections = [self._default_ocr_area()]
        self.video_display_component.set_selection_rects(selections)
        self.task_list_component.update_task_option(index, TaskOptions.SUB_AREAS, selections)
        return selections

    def _default_ocr_area(self):
        """A narrow, editable subtitle strip near the bottom of the video."""
        left = getattr(self, "border_left", 0.0)
        top = getattr(self, "border_top", 0.0)
        width = getattr(self, "scaled_width", 1.0) or 1.0
        height = getattr(self, "scaled_height", 1.0) or 1.0
        # Let the box overhang the video slightly, like the reference UI. This
        # makes subtitles close to either edge easier to include while keeping
        # the default vertically tight enough to avoid faces and watermarks.
        return SubtitleArea(
            max(0.0, top + height * 0.78),
            min(1.0, top + height * 0.98),
            max(0.0, left - width * 0.06),
            min(1.0, left + width * 1.06),
        )

    
    def on_task_deleted(self, index):
        """处理任务被删除事件
        
        Args:
            index: 任务索引
        """
        # 如果删除的是正在处理的任务，则需要更新状态
        if index == self.current_processing_task_index:
            self.current_processing_task_index = -1
        
        task = self.task_list_component.get_task(0)
        if task:
            # 如果还有任务，选中第一个
            self.task_list_component.select_task(0)
        self._refresh_action_state()

    def eventFilter(self, watched, event):
        if (
            watched is getattr(self, "video_display", None)
            and event.type() == QEvent.Resize
            and self._last_preview_frame is not None
            and not self._resize_refresh_pending
        ):
            self._resize_refresh_pending = True
            QTimer.singleShot(0, self._refresh_preview_after_resize)
        return super().eventFilter(watched, event)

    def _refresh_preview_after_resize(self):
        self._resize_refresh_pending = False
        if self._last_preview_frame is not None:
            old_left = getattr(self, "border_left", 0.0)
            old_top = getattr(self, "border_top", 0.0)
            old_width = getattr(self, "scaled_width", 1.0) or 1.0
            old_height = getattr(self, "scaled_height", 1.0) or 1.0
            old_areas = copy.deepcopy(
                self.video_display_component.selection_rects
            )
            self.update_preview(self._last_preview_frame)
            if old_areas:
                remapped = []
                for rect in old_areas:
                    relative_left = (rect.xmin - old_left) / old_width
                    relative_right = (rect.xmax - old_left) / old_width
                    relative_top = (rect.ymin - old_top) / old_height
                    relative_bottom = (rect.ymax - old_top) / old_height
                    mapped = SubtitleArea(
                        self.border_top + relative_top * self.scaled_height,
                        self.border_top + relative_bottom * self.scaled_height,
                        self.border_left + relative_left * self.scaled_width,
                        self.border_left + relative_right * self.scaled_width,
                        rect.ab_section,
                    )
                    mapped.normalized()
                    remapped.append(mapped)
                self.video_display_component.set_selection_rects(remapped)
                self.selections_changed(remapped)

    def update_preview(self, frame):
        self._last_preview_frame = frame.copy()
        # 先缩放图像
        resized_frame = self._img_resize(frame)

        # 设置视频参数
        self.video_display_component.set_video_parameters(
            self.frame_width, self.frame_height, 
            self.scaled_width if hasattr(self, 'scaled_width') else None,
            self.scaled_height if hasattr(self, 'scaled_height') else None,
            self.border_left if hasattr(self, 'border_left') else 0,
            self.border_top if hasattr(self, 'border_top') else 0,
            self.fps if self.fps is not None else 30,
        )
        
        # 更新视频显示（这会同时保存current_pixmap）
        self.video_display_component.update_video_display(resized_frame)

    def _img_resize(self, image):
        height, width = image.shape[:2]
        
        display = self.video_display_component.video_display
        video_preview_width = max(
            1,
            display.width()
            or self.video_display_component.video_preview_width,
        )
        video_preview_height = max(
            1,
            display.height()
            or self.video_display_component.video_preview_height,
        )
        # 计算等比缩放后的尺寸
        target_ratio = video_preview_width / video_preview_height
        image_ratio = width / height
        
        if image_ratio > target_ratio:
            # 宽度适配，高度按比例缩放
            new_width = video_preview_width
            new_height = int(new_width / image_ratio)
            top_border = (video_preview_height - new_height) // 2
            bottom_border = video_preview_height - new_height - top_border
            left_border = 0
            right_border = 0
        else:
            # 高度适配，宽度按比例缩放
            new_height = video_preview_height
            new_width = int(new_height * image_ratio)
            left_border = (video_preview_width - new_width) // 2
            right_border = video_preview_width - new_width - left_border
            top_border = 0
            bottom_border = 0
        
        # 先缩放图像
        resized = cv2.resize(image, (new_width, new_height))
        
        # 添加黑边以填充到目标尺寸
        padded = cv2.copyMakeBorder(
            resized, 
            top_border, bottom_border, 
            left_border, right_border, 
            cv2.BORDER_CONSTANT, 
            value=[0, 0, 0]
        )
        
        # 保存边框信息，用于坐标转换
        self.border_left = left_border / video_preview_width
        self.border_right = right_border / video_preview_width
        self.border_top = top_border / video_preview_height
        self.border_bottom = bottom_border / video_preview_height
        self.original_width = width
        self.original_height = height
        self.is_vertical = width < height
        self.scaled_width = new_width / video_preview_width
        self.scaled_height = new_height / video_preview_height
        
        return padded

    def stop_button_clicked(self):
        try:
            self.running_task = False
            self._run_after_language_detection = False
            for pid in self.running_sub_process_pids:
                ProcessManager.instance().terminate_by_pid(pid)
            running_process = self.running_process
            if running_process:
                ProcessManager.instance().terminate_by_process(running_process)
            # 更新任务状态为待处理
            if self.current_processing_task_index >= 0:
                self.task_list_component.update_task_status(self.current_processing_task_index, TaskStatus.PENDING)
        finally:    
            self.running_sub_process_pids = []
            self.running_process = None
            self._on_processing_state_changed(False)

    def run_button_clicked(self):
        if not self.task_list_component.get_pending_tasks():
            self.append_output(tr['SubtitleExtractorGUI']['OpenVideoFirst'])
            return
        if config.mode.value == "accurate":
            self.append_output(
                "Chế độ chính xác quét từng frame nên chậm hơn nhiều; "
                "tiến độ quét sẽ chạy từ 0–45% trước khi tổng hợp OCR."
            )
        if (
            self.source_language_combo.currentData() == "auto"
            and not self._detected_source_code
        ):
            self._on_processing_state_changed(True)
            if not self._start_language_detection(run_after=True):
                self._on_processing_state_changed(False)
            return
            
        try:
            # 获取所有待执行的任务
            pending_tasks = self.task_list_component.get_pending_tasks()
            if not pending_tasks:
                return

            # Snapshot the editable OCR region before the worker starts. The
            # preview then remains completely independent from OCR progress.
            default_areas = list(
                getattr(self.video_display_component, "selection_rects", [])
            )
            prepared_options = {}
            if default_areas:
                self.video_display_component.save_selections_to_config()
            for task_index, queued_task in pending_tasks:
                options = copy.deepcopy(queued_task.options)
                areas = options.get(TaskOptions.SUB_AREAS.value) or default_areas
                converted = self._convert_preview_areas(
                    queued_task.path, copy.deepcopy(areas)
                )
                options[TaskOptions.SUB_AREAS.value] = (
                    converted[0] if converted else None
                )
                prepared_options[task_index] = options
            
            self._on_processing_state_changed(True)
            # 开启后台线程处理视频
            def task():
                try:
                    while self.running_task:
                        try:
                            pending_tasks = self.task_list_component.get_pending_tasks()
                            if not pending_tasks:
                                print("No pending tasks. Exiting.")
                                break
                            pending_task = pending_tasks[0]
                            # 更新当前处理的任务索引
                            self.current_processing_task_index, task = pending_task
                            if not os.path.isfile(task.path):
                                self.append_output(tr['SubtitleExtractorGUI']['OpenVideoFailed'].format(task.path))
                                self.task_list_component.update_task_status(self.current_processing_task_index, TaskStatus.FAILED)
                                continue
                            
                            # 获取字幕区域坐标
                            options = prepared_options.get(
                                self.current_processing_task_index, {}
                            )
                            subtitle_area = options.get(
                                TaskOptions.SUB_AREAS.value
                            )
                            if subtitle_area is None:
                                self.append_output(tr['SubtitleExtractorGUI']['SelectSubtitleArea'].format(task.path))
                                self.task_list_component.update_task_status(self.current_processing_task_index, TaskStatus.FAILED)
                                continue

                            # 更新任务状态为运行中
                            self.task_list_component.update_task_progress(self.current_processing_task_index, 0)
                            
                            self.task_list_component.update_task_status(self.current_processing_task_index, TaskStatus.PROCESSING)
                            # 清理缓存, 使用动态路径
                            task.output_path = None
                            
                            from datetime import datetime
                            base_dir = (
                                config.saveDirectory.value
                                or os.path.join(APP_ROOT, "output")
                            )
                            now_str = datetime.now().strftime("%d.%m.%Y_%H.%M")
                            save_directory = os.path.abspath(os.path.join(base_dir, now_str))
                            if not os.path.exists(save_directory):
                                os.makedirs(save_directory)
                                
                            output_path = os.path.abspath(os.path.join(save_directory, f'{Path(task.path).stem}.srt'))
                            task.output_path = output_path
                            
                            process = self.run_subtitle_extractor_process(task.path, output_path, options)
                            
                            # 更新任务状态为已完成
                            task = self.task_list_component.get_task(self.current_processing_task_index)
                            if process.exitcode == 0 and task and task.status == TaskStatus.PROCESSING:
                                self.progress_signal.emit(100, 100, 100, True, 100)
                                # 任务完成, 更新输出路径为只读
                                task.output_path = output_path
                                self.task_list_component.update_task_status(self.current_processing_task_index, TaskStatus.COMPLETED)
                                self.subtitle_result_signal.emit(output_path)
                            elif task and task.status == TaskStatus.PROCESSING:
                                self.task_list_component.update_task_status(self.current_processing_task_index, TaskStatus.FAILED)
                            
                        except Exception as e:
                            print(e)
                            self.append_output(f"Error: {e}")
                            # 更新任务状态为失败
                            if self.running_task and self.current_processing_task_index >= 0:
                                self.task_list_component.update_task_status(self.current_processing_task_index, TaskStatus.FAILED)
                            break
                        finally:
                            pass
                finally:
                    self.processing_state_signal.emit(False)

            threading.Thread(target=task, daemon=True).start()
        except Exception as e:
            print(traceback.format_exc())
            self.append_output(f"Error: {e}")
            # 没有待执行的任务，恢复按钮状态
            self._on_processing_state_changed(False)

    @staticmethod
    def extractor_process(queue, video_path, output_path, options):
        """
        在子进程中执行字幕提取的函数
        
        Args:
            video_path: 视频文件路径
            output_path: 输出文件路径
            options: 选项
        """
        sr = None
        try:
            from backend.main import SubtitleExtractor
            sr = SubtitleExtractor(video_path)
            sr.subtitle_output_path = output_path
            for key in options:
                setattr(sr, key, options[key])
            sr.add_progress_listener(lambda progress_ocr, progress_frame_extract, progress_total, isFinished, progress_post=0: SubtitleExtractorRemoteCall.remote_call_update_progress(queue, progress_ocr, progress_frame_extract, progress_total, isFinished, progress_post))
            sr.append_output = lambda *args: SubtitleExtractorRemoteCall.remote_call_append_log(queue, args)
            sr.manage_process = lambda pid: SubtitleExtractorRemoteCall.remote_call_manage_process(queue, pid)
            sr.run()
        except Exception as e:
            traceback.print_exc()
            SubtitleExtractorRemoteCall.remote_call_catch_error(queue, e)
        finally:
            if sr:
                sr.isFinished = True
                sr.vsf_running = False
            SubtitleExtractorRemoteCall.remote_call_finish(queue)
            ProcessManager.instance().terminate_all()
            

    # 修改run_subtitle_extractor_process方法
    def run_subtitle_extractor_process(self, video_path, output_path, options):
        """
        使用多进程执行字幕提取，并等待进程完成
        
        Args:
            video_path: 视频文件路径
            output_path: 输出文件路径
            options: 任务选项
        """

        subtitle_extractor_remote_caller = SubtitleExtractorRemoteCall()
        subtitle_extractor_remote_caller.register_update_progress_callback(self.progress_signal.emit)
        subtitle_extractor_remote_caller.register_log_callback(self.append_log_signal.emit)
        subtitle_extractor_remote_caller.register_manage_process_callback(lambda pid: (
                ProcessManager.instance().add_pid(pid),
                self.running_sub_process_pids.append(pid),
            )
        )
        subtitle_extractor_remote_caller.register_error_callback(self.task_error_signal.emit)
        process = multiprocessing.Process(
            target=HomeInterface.extractor_process,
            args=(subtitle_extractor_remote_caller.queue, video_path, output_path, options)
        )
        process_key = None
        try:
            if not self.running_task:
                return process
            process.start()
            process_key = ProcessManager.instance().add_process(process)
            self.running_process = process
            process.join()
            print(f"Process exited with code {process.exitcode}")
        finally:
            subtitle_extractor_remote_caller.stop()
            if process_key:
                ProcessManager.instance().remove_process(process_key)
        return process

    @Slot()
    def processing_finished(self):
        pending_tasks = self.task_list_component.get_pending_tasks()
        if pending_tasks:
            # 还有待执行任务, 忽略
            return
        self.se = None
        # 重置当前处理任务索引
        self.current_processing_task_index = -1
        self._refresh_action_state()

    @Slot(int, bool)
    def update_progress(self, progress_remover, progress_finder, progress_total, isFinished, progress_post=0):
        try:
            # 更新任务进度（加权：帧提取5% + OCR 90% + 后处理5%）
            if self.current_processing_task_index >= 0:
                if config.mode.value == "accurate":
                    displayed = min(
                        100,
                        int(
                            progress_finder * 0.45
                            + progress_remover * 0.50
                            + progress_post * 0.05
                        ),
                    )
                else:
                    displayed = min(100, int(progress_remover * 0.9 + progress_finder * 0.05 + progress_post * 0.05))
                # 确保进度不会回退
                if not hasattr(self, '_last_task_progress'):
                    self._last_task_progress = {}
                task_idx = self.current_processing_task_index
                last_progress = self._last_task_progress.get(task_idx, -1)
                if displayed >= last_progress or isFinished:
                    self._last_task_progress[task_idx] = displayed
                    self.task_list_component.update_task_progress(
                        task_idx,
                        displayed,
                    )
            
            # 检查是否完成
            if isFinished:
                self.processing_finished()
        except Exception as e:
            # 捕获任何异常，防止崩溃
            print(f"更新进度时出错: {str(e)}")

    @Slot(list)
    def append_log(self, log):
        self.append_output(*log)

    def append_output(self, *args):
        """添加文本到输出区域并控制滚动
        Args:
            *args: 要输出的内容，多个参数将用空格连接
        """
        text = ' '.join(str(arg) for arg in args).rstrip()

        # 根据消息类型选择颜色
        fmt = QTextCharFormat()
        if '【完成】' in text or '【结束】' in text:
            fmt.setForeground(QColor('#10b981'))
        elif '【处理中】' in text:
            fmt.setForeground(QColor('#3b82f6'))
        elif '【警告】' in text or '【重要提示】' in text:
            fmt.setForeground(QColor('#f59e0b'))
        elif text.startswith('---'):
            fmt.setForeground(QColor('#d1d5db'))
        elif '成功打开视频' in text:
            fmt.setForeground(QColor('#10b981'))
        elif '无法打开视频' in text or '请先打开视频' in text or '错误' in text or 'Error' in text:
            fmt.setForeground(QColor('#ef4444'))
        elif text.startswith('  '):
            fmt.setForeground(QColor('#6b7280'))

        cursor = self.output_text.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(text + '\n', fmt)
        print(*args)  # 保持原始的 print 行为
        # 如果启用了自动滚动，则滚动到底部
        if self.auto_scroll:
            scrollbar = self.output_text.verticalScrollBar()
            scrollbar.setValue(scrollbar.maximum())

    @Slot(object)
    def on_task_error(self, e):
        self.append_output(tr['SubtitleExtractorGUI']['ErrorDuringProcessing'].format(str(e)))
        if self.current_processing_task_index >= 0:
            self.task_list_component.update_task_status(self.current_processing_task_index, TaskStatus.FAILED)

    def load_video(self, video_path):
        self._pause_preview()
        self.video_path = video_path
        self._detected_source_code = ""
        if hasattr(self, "source_language_combo") and (
            self.source_language_combo.currentData() == "auto"
        ):
            self.language_status.setText(
                "Tự động sẽ nhận diện lại ngôn ngữ sub cứng cho video này."
            )
        if self.video_cap:
            self.video_cap.release()
            self.video_cap = None
        self.video_cap = cv2.VideoCapture(self.video_path)
        if not self.video_cap.isOpened():
            return False
        ret, frame = self.video_cap.read()
        if not ret:
            return False
        self.frame_count = int(self.video_cap.get(cv2.CAP_PROP_FRAME_COUNT))
        self.frame_height = int(self.video_cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.frame_width = int(self.video_cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.fps = self.video_cap.get(cv2.CAP_PROP_FPS)
        
        self.update_preview(frame)
        self.video_slider.setMaximum(max(0, self.frame_count - 1))
        self.video_slider.setValue(0)
        self.video_display_component.set_dragger_enabled(True)
        self._update_preview_time()
        return True


    def open_file(self):
        files, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self,
            tr['SubtitleExtractorGUI']['Open'],
            "",
            "All Files (*.*);;MP4 Files (*.mp4);;FLV Files (*.flv);;WMV Files (*.wmv);;AVI Files (*.avi)"
        )
        if files:
            files_loaded = []
            # 倒序打开, 确保第一个视频截图显示在屏幕上
            for path in reversed(files):
                if self.load_video(path):
                    self.append_output(f"{tr['SubtitleExtractorGUI']['OpenVideoSuccess']}: {path}")
                    files_loaded.append(path)
                else:
                    self.append_output(f"{tr['SubtitleExtractorGUI']['OpenVideoFailed']}: {path}")
            # 正序添加, 确保任务列表顺序一致
            for path in reversed(files_loaded):
                # 添加到任务列表
                self.task_list_component.add_task(path)
            index = max(0, self.task_list_component.find_task_index_by_path(path))
            self.task_list_component.select_task(index)

    def closeEvent(self, event):
        """窗口关闭时断开信号连接"""
        try:
            self._pause_preview()
            # 断开信号连接
            self.progress_signal.disconnect(self.update_progress)
            self.append_log_signal.disconnect(self.append_log)
            self.task_error_signal.disconnect(self.on_task_error)
            self.video_display_component.video_slider.valueChanged.disconnect(self.slider_changed)
            self.video_display_component.ab_sections_changed.disconnect(self.ab_sections_changed)
            self.video_display_component.selections_changed.disconnect(self.selections_changed)
            # 释放视频资源
            if self.video_cap:
                self.video_cap.release()
                self.video_cap = None
                
            # 确保所有子进程都已终止
            ProcessManager.instance().terminate_all()
        except Exception as e:
            print(f"Error during close window:", e)
        super().closeEvent(event)
