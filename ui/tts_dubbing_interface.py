"""Enterprise-style TTS dubbing workspace."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QComboBox,
    QFrame,
    QHeaderView,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CardWidget,
    CheckBox,
    DoubleSpinBox,
    FluentIcon,
    InfoBar,
    LineEdit,
    PlainTextEdit,
    PrimaryPushButton,
    ProgressBar,
    PushButton,
    SearchLineEdit,
    SpinBox,
    TitleLabel,
)

from backend.tts.edge_voice_catalog import (
    FALLBACK_EDGE_VOICES,
    list_edge_voices_sync,
    voice_label,
)
from backend.tts.nghitts_voice_catalog import (
    is_nghitts_runtime_available,
    list_nghitts_voices_sync,
    nghitts_voice_label,
)
from backend.tts.srt_parser import parse_srt
from backend.tts.tts_worker import TTSWorker
from backend.tts.vieneu_voice_catalog import (
    is_vieneu_available,
    list_vieneu_voices_sync,
    vieneu_voice_label,
)
from ui.enterprise_theme import enterprise_tokens


def _stabilize_combo_popup(combo: QComboBox, *, visible_items: int = 10, min_width: int = 300) -> None:
    combo.setMaxVisibleItems(visible_items)
    combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(10)
    combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    view = combo.view()
    if view:
        view.setMinimumWidth(min_width)
        view.setMaximumHeight(max(120, visible_items * 34))
        view.setTextElideMode(Qt.ElideRight)
        view.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)


class StableComboBox(QComboBox):
    def __init__(self, parent=None, *, visible_items: int = 10, popup_width: int = 300):
        super().__init__(parent)
        self._popup_width = popup_width
        _stabilize_combo_popup(self, visible_items=visible_items, min_width=popup_width)

    def showPopup(self) -> None:
        view = self.view()
        if view:
            view.setMinimumWidth(max(self.width(), self._popup_width))
        super().showPopup()


class EdgeVoiceCatalogWorker(QThread):
    loaded = Signal(list, bool)

    def run(self):
        voices = list_edge_voices_sync()
        fallback_names = {voice["ShortName"] for voice in FALLBACK_EDGE_VOICES}
        live = bool(voices) and {voice["ShortName"] for voice in voices} != fallback_names
        self.loaded.emit(voices, live)


class TTSDubbingInterface(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.setObjectName("TTSDubbingInterface")
        self.setFont(QFont("Segoe UI", 10))
        self.worker = None
        self._voice_catalog_worker = None
        self._edge_catalog_live = False
        self._edge_voices: list[dict] = []
        self._vieneu_voices: list[dict] = list_vieneu_voices_sync()
        self._vieneu_available = is_vieneu_available()
        self._nghitts_voices: list[dict] = list_nghitts_voices_sync()
        self._nghitts_runtime_available = is_nghitts_runtime_available()
        self._setup_ui()
        self._populate_edge_voices(FALLBACK_EDGE_VOICES, live=False)
        self._load_edge_voices()

    def _setup_ui(self) -> None:
        self._setup_ui_modern()
        return

        self.vBoxLayout = QVBoxLayout(self)
        self.vBoxLayout.setContentsMargins(12, 8, 12, 10)
        self.vBoxLayout.setSpacing(10)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        self.titleLabel = TitleLabel("TTS Lồng tiếng", self)
        self.titleLabel.setFont(QFont("Segoe UI", 20, QFont.Bold))
        self.subtitleLabel = BodyLabel(
            "Tạo giọng đọc theo timeline SRT, ghép vào video và kiểm soát tốc độ đọc.",
            self,
        )
        self.subtitleLabel.setFont(QFont("Segoe UI", 10))
        title_box.addWidget(self.titleLabel)
        title_box.addWidget(self.subtitleLabel)
        header.addLayout(title_box, 1)
        self.openOutBtn = PushButton("Mở thư mục kết quả", self)
        self.openOutBtn.setIcon(FluentIcon.FOLDER)
        self.openOutBtn.setMinimumHeight(34)
        self.openOutBtn.setEnabled(False)
        self.openOutBtn.clicked.connect(self._open_output_folder)
        header.addWidget(self.openOutBtn)
        self.titleLabel.hide()
        self.subtitleLabel.hide()
        self.openOutBtn.hide()

        dashboard = QGridLayout()
        dashboard.setHorizontalSpacing(12)
        dashboard.setVerticalSpacing(12)
        dashboard.setContentsMargins(0, 0, 0, 0)
        dashboard.setColumnStretch(0, 5)
        dashboard.setColumnStretch(1, 7)
        left_column = QVBoxLayout()
        left_column.setSpacing(12)
        center_column = QVBoxLayout()
        center_column.setSpacing(12)
        self.vBoxLayout.addLayout(dashboard, 1)

        self.inputCard, input_layout = self._create_card(
            "1. Dữ liệu đầu vào",
            "Chọn SRT bắt buộc, video tùy chọn và thư mục xuất kết quả.",
        )
        self.srtInput = LineEdit(self)
        self.srtInput.setPlaceholderText("Chọn file SRT bắt buộc…")
        self.srtBtn = PushButton("Chọn SRT")
        self.srtBtn.setIcon(FluentIcon.DOCUMENT)
        self.srtBtn.clicked.connect(self._select_srt)
        self.videoInput = LineEdit(self)
        self.videoInput.setPlaceholderText("Chọn video nếu muốn ghép voice vào video…")
        self.videoBtn = PushButton("Chọn video")
        self.videoBtn.setIcon(FluentIcon.VIDEO)
        self.videoBtn.clicked.connect(self._select_video)
        self.outInput = LineEdit(self)
        self.outInput.setPlaceholderText("Chọn thư mục xuất kết quả…")
        self.outBtn = PushButton("Chọn thư mục")
        self.outBtn.setIcon(FluentIcon.FOLDER)
        self.outBtn.clicked.connect(self._select_out)
        self._add_file_row(input_layout, "SRT", self.srtInput, self.srtBtn)
        self._add_file_row(input_layout, "Video", self.videoInput, self.videoBtn)
        self._add_file_row(input_layout, "Output", self.outInput, self.outBtn)
        left_column.addWidget(self.inputCard)

        self.voiceCard, voice_layout = self._create_card(
            "2. Giọng đọc",
            "Chọn engine, tìm kiếm giọng và lọc theo ngôn ngữ trước khi chạy.",
        )
        voice_grid = QGridLayout()
        voice_grid.setHorizontalSpacing(12)
        voice_grid.setVerticalSpacing(12)
        voice_grid.setColumnStretch(1, 3)
        voice_grid.setColumnStretch(3, 2)
        self.providerCombo = StableComboBox(self, visible_items=4, popup_width=340)
        self.providerCombo.addItem("Edge TTS online")
        self.providerCombo.setItemData(self.providerCombo.count() - 1, "edge")
        if self._vieneu_available:
            self.providerCombo.addItem("VieNeu local")
            self.providerCombo.setItemData(self.providerCombo.count() - 1, "vieneu")
        self.providerCombo.addItem("NghiTTS local")
        self.providerCombo.setItemData(self.providerCombo.count() - 1, "nghitts")
        self.providerCombo.currentIndexChanged.connect(self._provider_changed)
        self.languageFilterCombo = StableComboBox(self, visible_items=10, popup_width=320)
        self.languageFilterCombo.currentIndexChanged.connect(self._filter_voices)
        self.voiceSearchInput = SearchLineEdit(self)
        self.voiceSearchInput.setPlaceholderText("Tìm theo tên, mã ngôn ngữ, giới tính…")
        self.voiceSearchInput.textChanged.connect(self._filter_voices)
        self.voiceCombo = StableComboBox(self, visible_items=12, popup_width=460)
        for combo in (self.providerCombo, self.languageFilterCombo, self.voiceCombo):
            _stabilize_combo_popup(combo, visible_items=max(4, combo.maxVisibleItems()), min_width=300)
        self.refreshVoicesBtn = PushButton("Làm mới giọng")
        self.refreshVoicesBtn.setIcon(FluentIcon.SYNC)
        self.refreshVoicesBtn.clicked.connect(self._reload_voice_catalog)
        self.voiceStatusLabel = BodyLabel("", self)

        voice_grid.addWidget(BodyLabel("Engine"), 0, 0)
        voice_grid.addWidget(self.providerCombo, 0, 1)
        voice_grid.addWidget(BodyLabel("Ngôn ngữ"), 0, 2)
        voice_grid.addWidget(self.languageFilterCombo, 0, 3)
        voice_grid.addWidget(BodyLabel("Tìm kiếm"), 1, 0)
        voice_grid.addWidget(self.voiceSearchInput, 1, 1, 1, 2)
        voice_grid.addWidget(self.refreshVoicesBtn, 1, 3)
        voice_grid.addWidget(BodyLabel("Giọng đọc"), 2, 0)
        voice_grid.addWidget(self.voiceCombo, 2, 1, 1, 3)
        voice_layout.addLayout(voice_grid)
        voice_layout.addWidget(self.voiceStatusLabel)
        left_column.addWidget(self.voiceCard, 1)

        self.previewCard, preview_layout = self._create_card(
            "3. Xem trước & Timeline",
            "Xem nhanh video, câu đang chọn và nhịp timeline lồng tiếng.",
        )
        self.ttsPreviewCanvas = QLabel("🎬\n\nChưa có video preview\nChọn video nếu muốn xem khung hình khi lồng tiếng")
        self.ttsPreviewCanvas.setObjectName("ttsPreviewCanvas")
        self.ttsPreviewCanvas.setAlignment(Qt.AlignCenter)
        self.ttsPreviewCanvas.setMinimumHeight(235)
        self.ttsPreviewCanvas.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.ttsCurrentLine = QLabel("Chưa chọn câu thoại.")
        self.ttsCurrentLine.setObjectName("ttsCurrentLine")
        self.ttsCurrentLine.setAlignment(Qt.AlignCenter)
        self.ttsWaveform = QLabel("00:00:00,000  ━━━━━━━  00:00:00,000")
        self.ttsWaveform.setObjectName("ttsWaveform")
        self.ttsWaveform.setAlignment(Qt.AlignCenter)
        self.ttsWaveform.setMinimumHeight(112)

        media_row = QHBoxLayout()
        media_row.setSpacing(12)
        video_stack = QVBoxLayout()
        video_stack.setSpacing(8)
        video_stack.addWidget(self.ttsPreviewCanvas, 1)
        video_stack.addWidget(self.ttsCurrentLine)
        video_stack.setStretch(0, 1)
        video_stack.setStretch(1, 0)
        waveform_panel = QWidget(self)
        waveform_panel.setObjectName("ttsWaveformPanel")
        waveform_layout = QVBoxLayout(waveform_panel)
        waveform_layout.setContentsMargins(12, 10, 12, 10)
        waveform_layout.setSpacing(8)
        waveform_tabs = QHBoxLayout()
        waveform_tabs.setSpacing(8)
        active_tab = QLabel("Dạng sóng")
        active_tab.setObjectName("ttsMiniTabActive")
        subtitle_tab = QLabel("Phụ đề")
        subtitle_tab.setObjectName("ttsMiniTab")
        waveform_tabs.addWidget(active_tab)
        waveform_tabs.addWidget(subtitle_tab)
        waveform_tabs.addStretch()
        waveform_layout.addLayout(waveform_tabs)
        waveform_layout.addWidget(self.ttsWaveform)
        cue_row = QHBoxLayout()
        cue_row.setSpacing(8)
        for text in ("00:00:00 - 00:00:03", "00:00:03 - 00:00:07", "00:00:07 - 00:00:11"):
            cue = QLabel(text)
            cue.setObjectName("ttsCuePill")
            cue.setAlignment(Qt.AlignCenter)
            cue_row.addWidget(cue)
        waveform_layout.addLayout(cue_row)
        media_row.addLayout(video_stack, 2)
        media_row.addWidget(waveform_panel, 3)
        preview_layout.addLayout(media_row, 1)
        center_column.addWidget(self.previewCard, 1)

        self.srtListCard, srt_list_layout = self._create_card(
            "4. Danh sách câu thoại / đoạn SRT",
            "Hiển thị nhanh các câu sẽ tạo giọng để dễ kiểm tra trước khi chạy.",
        )
        self.srtSearchInput = SearchLineEdit(self)
        self.srtSearchInput.setPlaceholderText("Tìm trong danh sách…")
        self.srtPreviewText = PlainTextEdit(self)
        self.srtPreviewText.setReadOnly(True)
        self.srtPreviewText.setPlaceholderText("Chọn file SRT để xem danh sách câu thoại.")
        self.srtPreviewText.setMinimumHeight(260)
        srt_list_layout.addWidget(self.srtSearchInput)
        srt_list_layout.addWidget(self.srtPreviewText, 1)
        center_column.addWidget(self.srtListCard, 1)

        dashboard.addLayout(left_column, 0, 0)
        dashboard.addLayout(center_column, 0, 1)

        self.timingCard, timing_layout = self._create_card(
            "5. Timeline & âm thanh",
            "Tinh chỉnh tốc độ đọc, khoảng nghỉ, giữ âm gốc và mức âm lượng.",
        )
        timing_grid = QGridLayout()
        timing_grid.setHorizontalSpacing(12)
        timing_grid.setVerticalSpacing(12)
        timing_grid.setColumnStretch(1, 1)
        timing_grid.setColumnStretch(3, 1)
        self.speedRatioBox = DoubleSpinBox(self)
        self.speedRatioBox.setRange(1.0, 1.5)
        self.speedRatioBox.setSingleStep(0.05)
        self.speedRatioBox.setValue(1.15)
        self.speedRatioBox.setSuffix("x")
        self.speechRateBox = SpinBox(self)
        self.speechRateBox.setRange(-30, 30)
        self.speechRateBox.setValue(-6)
        self.speechRateBox.setSuffix("%")
        self.pitchBox = SpinBox(self)
        self.pitchBox.setRange(-50, 50)
        self.pitchBox.setValue(0)
        self.pitchBox.setSuffix(" Hz")
        self.voiceVolumeBox = SpinBox(self)
        self.voiceVolumeBox.setRange(-50, 50)
        self.voiceVolumeBox.setValue(8)
        self.voiceVolumeBox.setSuffix("%")
        self.borrowGapBox = SpinBox(self)
        self.borrowGapBox.setRange(0, 1500)
        self.borrowGapBox.setValue(600)
        self.borrowGapBox.setSuffix(" ms")
        self.keepAudioCheck = CheckBox("Giữ audio gốc của video", self)
        self.keepAudioCheck.stateChanged.connect(self._refresh_audio_mix_state)
        self.originalAudioVolumeBox = SpinBox(self)
        self.originalAudioVolumeBox.setRange(0, 100)
        self.originalAudioVolumeBox.setValue(18)
        self.originalAudioVolumeBox.setSuffix("%")
        self.smartTimingCheck = CheckBox(
            "Tinh chỉnh thông minh khớp timestamp bằng AI",
            self,
        )
        self.smartTimingCheck.setChecked(True)

        timing_grid.addWidget(BodyLabel("Tốc độ tối đa"), 0, 0)
        timing_grid.addWidget(self.speedRatioBox, 0, 1)
        timing_grid.addWidget(BodyLabel("Tốc độ giọng"), 0, 2)
        timing_grid.addWidget(self.speechRateBox, 0, 3)
        timing_grid.addWidget(BodyLabel("Cao độ"), 1, 0)
        timing_grid.addWidget(self.pitchBox, 1, 1)
        timing_grid.addWidget(BodyLabel("Âm lượng voice"), 1, 2)
        timing_grid.addWidget(self.voiceVolumeBox, 1, 3)
        timing_grid.addWidget(BodyLabel("Mượn khoảng nghỉ"), 2, 0)
        timing_grid.addWidget(self.borrowGapBox, 2, 1)
        timing_grid.addWidget(BodyLabel("Âm nền gốc"), 2, 2)
        timing_grid.addWidget(self.originalAudioVolumeBox, 2, 3)
        timing_layout.addLayout(timing_grid)
        timing_layout.addWidget(self.keepAudioCheck)
        timing_layout.addWidget(self.smartTimingCheck)
        self.vBoxLayout.addWidget(self.timingCard)
        self._refresh_audio_mix_state()

        action_row = QHBoxLayout()
        self.startBtn = PrimaryPushButton("Bắt đầu lồng tiếng", self)
        self.startBtn.setObjectName("ttsStartButton")
        self.startBtn.setIcon(FluentIcon.PLAY)
        self.startBtn.clicked.connect(self._start_job)
        self.stopBtn = PushButton("Dừng an toàn", self)
        self.stopBtn.setObjectName("ttsStopButton")
        self.stopBtn.setIcon(FluentIcon.CLOSE)
        self.stopBtn.setEnabled(False)
        self.stopBtn.clicked.connect(self._stop_job)
        action_row.addWidget(self.startBtn, 3)
        action_row.addWidget(self.stopBtn, 1)
        self.vBoxLayout.addLayout(action_row)

        self.progressBar = ProgressBar(self)
        self.progressBar.setValue(0)
        self.vBoxLayout.addWidget(self.progressBar)
        self.resultSummary = BodyLabel(
            "Chưa chạy · chọn SRT, giọng đọc và thư mục xuất để bắt đầu.",
            self,
        )
        self.vBoxLayout.addWidget(self.resultSummary)
        self.logArea = PlainTextEdit(self)
        self.logArea.setReadOnly(True)
        self.logArea.setMinimumHeight(150)
        self.vBoxLayout.addWidget(self.logArea, 1)
        self._normalize_control_metrics()
        self._provider_changed()

    def _setup_ui_modern(self) -> None:
        """TTS workspace cloned from the approved dashboard reference.

        The screen is scroll-safe by design: when the window is not tall enough,
        sections keep their readable proportions and the user scrolls instead of
        seeing controls overlap.
        """

        self.vBoxLayout = QVBoxLayout(self)
        self.vBoxLayout.setContentsMargins(12, 8, 12, 10)
        self.vBoxLayout.setSpacing(0)

        # Compatibility: existing theme/open-output code expects these widgets.
        self.titleLabel = TitleLabel("TTS Lồng tiếng", self)
        self.subtitleLabel = BodyLabel(
            "Tạo giọng đọc theo timeline SRT, ghép vào video và kiểm soát tốc độ đọc.",
            self,
        )
        self.openOutBtn = PushButton("Mở thư mục kết quả", self)
        self.openOutBtn.setIcon(FluentIcon.FOLDER)
        self.openOutBtn.setEnabled(False)
        self.openOutBtn.clicked.connect(self._open_output_folder)
        self.titleLabel.hide()
        self.subtitleLabel.hide()
        self.openOutBtn.hide()

        self.scrollArea = QScrollArea(self)
        self.scrollArea.setObjectName("ttsScrollArea")
        self.scrollArea.setWidgetResizable(True)
        self.scrollArea.setFrameShape(QFrame.NoFrame)
        self.scrollArea.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.vBoxLayout.addWidget(self.scrollArea, 1)

        self.contentWidget = QWidget(self.scrollArea)
        self.contentWidget.setObjectName("ttsContent")
        self.contentLayout = QVBoxLayout(self.contentWidget)
        self.contentLayout.setContentsMargins(0, 0, 0, 0)
        self.contentLayout.setSpacing(12)
        self.contentLayout.setAlignment(Qt.AlignTop)
        self.scrollArea.setWidget(self.contentWidget)

        dashboard = QGridLayout()
        dashboard.setHorizontalSpacing(12)
        dashboard.setVerticalSpacing(12)
        dashboard.setContentsMargins(0, 0, 0, 0)
        dashboard.setColumnStretch(0, 0)
        dashboard.setColumnStretch(1, 1)
        dashboard.setColumnStretch(2, 1)
        self.contentLayout.addLayout(dashboard)

        left_pane = QWidget(self.contentWidget)
        left_pane.setObjectName("ttsLeftPane")
        left_pane.setMinimumWidth(430)
        left_pane.setMaximumWidth(520)
        left_pane.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        left_column = QVBoxLayout(left_pane)
        left_column.setContentsMargins(0, 0, 0, 0)
        left_column.setSpacing(12)
        center_pane = QWidget(self.contentWidget)
        center_pane.setObjectName("ttsCenterPane")
        center_pane.setMinimumWidth(360)
        center_pane.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        center_column = QVBoxLayout(center_pane)
        center_column.setContentsMargins(0, 0, 0, 0)
        center_column.setSpacing(12)
        right_pane = QWidget(self.contentWidget)
        right_pane.setObjectName("ttsRightPane")
        right_pane.setMinimumWidth(360)
        right_pane.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        right_column = QVBoxLayout(right_pane)
        right_column.setContentsMargins(0, 0, 0, 0)
        right_column.setSpacing(12)
        dashboard.addWidget(left_pane, 0, 0)
        dashboard.addWidget(center_pane, 0, 1)
        dashboard.addWidget(right_pane, 0, 2)

        self.inputCard, input_layout = self._create_card(
            "1. Dữ liệu đầu vào",
            "Chọn SRT bắt buộc, video tùy chọn và thư mục xuất kết quả.",
        )
        self.srtInput = LineEdit(self)
        self.srtInput.setPlaceholderText("Chọn file SRT bắt buộc…")
        self.srtInput.editingFinished.connect(self._load_srt_from_input)
        self.srtBtn = PushButton("Chọn SRT")
        self.srtBtn.setIcon(FluentIcon.DOCUMENT)
        self.srtBtn.clicked.connect(self._select_srt)
        self.videoInput = LineEdit(self)
        self.videoInput.setPlaceholderText("Chọn video nếu muốn ghép voice vào video…")
        self.videoInput.editingFinished.connect(self._refresh_video_preview_text)
        self.videoBtn = PushButton("Chọn video")
        self.videoBtn.setIcon(FluentIcon.VIDEO)
        self.videoBtn.clicked.connect(self._select_video)
        self.outInput = LineEdit(self)
        self.outInput.setPlaceholderText("Chọn thư mục xuất kết quả…")
        self.outBtn = PushButton("Chọn thư mục")
        self.outBtn.setIcon(FluentIcon.FOLDER)
        self.outBtn.clicked.connect(self._select_out)
        self._add_file_row(input_layout, "SRT", self.srtInput, self.srtBtn)
        self._add_file_row(input_layout, "Video", self.videoInput, self.videoBtn)
        self._add_file_row(input_layout, "Output", self.outInput, self.outBtn)
        left_column.addWidget(self.inputCard)

        self.voiceCard, voice_layout = self._create_card(
            "2. Giọng đọc",
            "Chọn engine, tìm kiếm giọng và lọc theo ngôn ngữ trước khi chạy.",
        )
        voice_grid = QGridLayout()
        voice_grid.setHorizontalSpacing(12)
        voice_grid.setVerticalSpacing(10)
        voice_grid.setColumnStretch(1, 3)
        voice_grid.setColumnStretch(3, 2)
        self.providerCombo = StableComboBox(self, visible_items=4, popup_width=360)
        self.providerCombo.addItem("Edge TTS online")
        self.providerCombo.setItemData(self.providerCombo.count() - 1, "edge")
        if self._vieneu_available:
            self.providerCombo.addItem("VieNeu local")
            self.providerCombo.setItemData(self.providerCombo.count() - 1, "vieneu")
        self.providerCombo.addItem("NghiTTS local")
        self.providerCombo.setItemData(self.providerCombo.count() - 1, "nghitts")
        self.providerCombo.currentIndexChanged.connect(self._provider_changed)
        self.languageFilterCombo = StableComboBox(self, visible_items=10, popup_width=320)
        self.languageFilterCombo.currentIndexChanged.connect(self._filter_voices)
        self.voiceSearchInput = SearchLineEdit(self)
        self.voiceSearchInput.setPlaceholderText("Tìm theo tên, mã giọng, đặc điểm…")
        self.voiceSearchInput.textChanged.connect(self._filter_voices)
        self.refreshVoicesBtn = PushButton("Làm mới giọng")
        self.refreshVoicesBtn.setIcon(FluentIcon.SYNC)
        self.refreshVoicesBtn.clicked.connect(self._reload_voice_catalog)
        self.voiceCombo = StableComboBox(self, visible_items=8, popup_width=460)
        self.voiceCombo.currentIndexChanged.connect(self._voice_combo_changed)
        for combo in (self.providerCombo, self.languageFilterCombo, self.voiceCombo):
            _stabilize_combo_popup(combo, visible_items=max(4, combo.maxVisibleItems()), min_width=300)

        voice_grid.addWidget(BodyLabel("Engine"), 0, 0)
        voice_grid.addWidget(self.providerCombo, 0, 1)
        voice_grid.addWidget(BodyLabel("Ngôn ngữ"), 0, 2)
        voice_grid.addWidget(self.languageFilterCombo, 0, 3)
        voice_grid.addWidget(BodyLabel("Tìm kiếm"), 1, 0)
        voice_grid.addWidget(self.voiceSearchInput, 1, 1, 1, 2)
        voice_grid.addWidget(self.refreshVoicesBtn, 1, 3)
        voice_grid.addWidget(BodyLabel("Giọng đọc"), 2, 0)
        voice_grid.addWidget(self.voiceCombo, 2, 1, 1, 3)
        voice_layout.addLayout(voice_grid)

        self.voiceList = QListWidget(self)
        self.voiceList.setObjectName("ttsVoiceList")
        self.voiceList.setMinimumHeight(260)
        self.voiceList.setUniformItemSizes(True)
        self.voiceList.setSelectionMode(QAbstractItemView.SingleSelection)
        self.voiceList.itemClicked.connect(self._voice_list_item_clicked)
        voice_layout.addWidget(self.voiceList, 1)
        self.voiceStatusLabel = BodyLabel("", self)
        voice_layout.addWidget(self.voiceStatusLabel)
        left_column.addWidget(self.voiceCard, 1)

        self.previewCard, preview_layout = self._create_card(
            "3. Xem trước & Timeline",
            "Xem nhanh video, câu đang chọn và nhịp timeline lồng tiếng.",
        )
        media_row = QVBoxLayout()
        media_row.setSpacing(10)
        preview_layout.addLayout(media_row, 1)

        video_panel = QWidget(self)
        video_panel.setObjectName("ttsVideoPanel")
        video_layout = QVBoxLayout(video_panel)
        video_layout.setContentsMargins(0, 0, 0, 0)
        video_layout.setSpacing(8)
        self.ttsPreviewCanvas = QLabel("🎬\n\nChưa có video preview\nChọn video nếu muốn xem khung hình khi lồng tiếng")
        self.ttsPreviewCanvas.setObjectName("ttsPreviewCanvas")
        self.ttsPreviewCanvas.setAlignment(Qt.AlignCenter)
        self.ttsPreviewCanvas.setMinimumHeight(210)
        self.ttsPreviewCanvas.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.ttsCurrentLine = QLabel("Chưa chọn câu thoại.")
        self.ttsCurrentLine.setObjectName("ttsCurrentLine")
        self.ttsCurrentLine.setAlignment(Qt.AlignCenter)
        video_controls = QHBoxLayout()
        video_controls.setSpacing(8)
        for text in ("▶", "⏭", "🔊"):
            btn = PushButton(text, self)
            btn.setObjectName("ttsGhostButton")
            btn.setFixedWidth(42)
            video_controls.addWidget(btn)
        self.previewTimeLabel = BodyLabel("00:00 / 00:00", self)
        self.previewTimeLabel.setMinimumWidth(88)
        video_controls.addWidget(self.previewTimeLabel)
        video_controls.addStretch()
        self.previewSpeedCombo = StableComboBox(self, visible_items=4, popup_width=120)
        for text in ("1.0x", "1.25x", "1.5x", "2.0x"):
            self.previewSpeedCombo.addItem(text)
        self.previewSpeedCombo.setFixedWidth(92)
        video_controls.addWidget(self.previewSpeedCombo)
        self.previewFitCombo = StableComboBox(self, visible_items=3, popup_width=120)
        for text in ("Phù hợp", "Lấp đầy", "Gốc"):
            self.previewFitCombo.addItem(text)
        self.previewFitCombo.setFixedWidth(112)
        video_controls.addWidget(self.previewFitCombo)
        video_layout.addWidget(self.ttsPreviewCanvas, 1)
        video_layout.addWidget(self.ttsCurrentLine)
        video_layout.addLayout(video_controls)

        waveform_panel = QWidget(self)
        waveform_panel.setObjectName("ttsWaveformPanel")
        waveform_layout = QVBoxLayout(waveform_panel)
        waveform_layout.setContentsMargins(12, 10, 12, 10)
        waveform_layout.setSpacing(8)
        waveform_tabs = QHBoxLayout()
        active_tab = QLabel("Dạng sóng")
        active_tab.setObjectName("ttsMiniTabActive")
        subtitle_tab = QLabel("Phụ đề")
        subtitle_tab.setObjectName("ttsMiniTab")
        waveform_tabs.addWidget(active_tab)
        waveform_tabs.addWidget(subtitle_tab)
        waveform_tabs.addStretch()
        self.followVideoCheck = CheckBox("Tự cuộn theo video", self)
        self.followVideoCheck.setChecked(True)
        waveform_tabs.addWidget(self.followVideoCheck)
        waveform_layout.addLayout(waveform_tabs)
        self.ttsWaveform = QLabel("00:00:00     ▂▃▄▅▆▇▆▅▄▃▂     00:00:00")
        self.ttsWaveform.setObjectName("ttsWaveform")
        self.ttsWaveform.setAlignment(Qt.AlignCenter)
        self.ttsWaveform.setMinimumHeight(92)
        waveform_layout.addWidget(self.ttsWaveform)
        cue_row = QHBoxLayout()
        cue_row.setSpacing(8)
        self.cueLabels: list[QLabel] = []
        for text in ("00:00:00 - 00:00:03", "00:00:03 - 00:00:07", "00:00:07 - 00:00:11"):
            cue = QLabel(text)
            cue.setObjectName("ttsCuePill")
            cue.setAlignment(Qt.AlignCenter)
            cue_row.addWidget(cue)
            self.cueLabels.append(cue)
        waveform_layout.addLayout(cue_row)
        media_row.addWidget(video_panel, 2)
        media_row.addWidget(waveform_panel, 3)
        center_column.addWidget(self.previewCard)

        self.srtListCard, srt_list_layout = self._create_card(
            "4. Danh sách câu thoại / đoạn SRT",
            "Hiển thị nhanh các câu sẽ tạo giọng để kiểm tra trước khi chạy.",
        )
        srt_toolbar = QHBoxLayout()
        srt_toolbar.setSpacing(8)
        srt_toolbar.addStretch()
        self.assignVoiceAllBtn = PushButton("Gán giọng cho tất cả", self)
        self.assignVoiceAllBtn.setEnabled(False)
        self.assignVoiceAllBtn.setText("Gán tất cả")
        self.sortSrtCombo = StableComboBox(self, visible_items=4, popup_width=160)
        for text in ("Theo thứ tự", "Câu dài trước", "Câu lỗi trước"):
            self.sortSrtCombo.addItem(text)
        self.srtSearchInput = SearchLineEdit(self)
        self.srtSearchInput.setPlaceholderText("Tìm kiếm")
        self.srtSearchInput.textChanged.connect(self._filter_srt_table)
        srt_toolbar.addWidget(self.assignVoiceAllBtn)
        srt_toolbar.addWidget(self.sortSrtCombo)
        srt_toolbar.addWidget(self.srtSearchInput)
        srt_list_layout.addLayout(srt_toolbar)

        quick_action_row = QHBoxLayout()
        quick_action_row.setSpacing(8)
        self.quickStartBtn = PrimaryPushButton("Bắt đầu lồng tiếng", self)
        self.quickStartBtn.setObjectName("ttsStartButton")
        self.quickStartBtn.setIcon(FluentIcon.PLAY)
        self.quickStartBtn.clicked.connect(self._start_job)
        self.quickStopBtn = PushButton("Dừng", self)
        self.quickStopBtn.setObjectName("ttsStopButton")
        self.quickStopBtn.setIcon(FluentIcon.CLOSE)
        self.quickStopBtn.setEnabled(False)
        self.quickStopBtn.clicked.connect(self._stop_job)
        quick_action_row.addWidget(self.quickStartBtn, 4)
        quick_action_row.addWidget(self.quickStopBtn, 1)
        srt_list_layout.addLayout(quick_action_row)

        self.srtTable = QTableWidget(0, 7, self)
        self.srtTable.setObjectName("ttsSrtTable")
        self.srtTable.setHorizontalHeaderLabels(["", "#", "Thời gian", "Nội dung", "Giọng", "Dài", "Thao tác"])
        self.srtTable.setColumnHidden(0, True)
        self.srtTable.setColumnHidden(6, True)
        self.srtTable.verticalHeader().hide()
        self.srtTable.setAlternatingRowColors(False)
        self.srtTable.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.srtTable.setSelectionMode(QAbstractItemView.SingleSelection)
        self.srtTable.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.srtTable.setShowGrid(False)
        self.srtTable.itemSelectionChanged.connect(self._on_srt_row_selected)
        header = self.srtTable.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.Stretch)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        self.srtTable.setMinimumHeight(255)
        srt_list_layout.addWidget(self.srtTable, 1)
        status_row = QHBoxLayout()
        status_row.addWidget(BodyLabel("Trạng thái:  ● Chưa xử lý   ● Đang xử lý   ● Đã xử lý   ● Lỗi"))
        status_row.addStretch()
        self.selectedRowsLabel = BodyLabel("Đã chọn: 0/0", self)
        status_row.addWidget(self.selectedRowsLabel)
        srt_list_layout.addLayout(status_row)
        right_column.addWidget(self.srtListCard, 1)

        self.timingCard, timing_layout = self._create_card(
            "5. Timeline & âm thanh",
            "Tinh chỉnh tốc độ đọc, khoảng nghỉ, giữ âm gốc và mức âm lượng.",
        )
        timing_grid = QGridLayout()
        timing_grid.setHorizontalSpacing(18)
        timing_grid.setVerticalSpacing(12)
        timing_grid.setColumnStretch(1, 2)
        timing_grid.setColumnStretch(3, 2)
        self.speedRatioBox = DoubleSpinBox(self)
        self.speedRatioBox.setRange(1.0, 1.5)
        self.speedRatioBox.setSingleStep(0.05)
        self.speedRatioBox.setValue(1.15)
        self.speedRatioBox.setSuffix("x")
        self.speechRateBox = SpinBox(self)
        self.speechRateBox.setRange(-30, 30)
        self.speechRateBox.setValue(-6)
        self.speechRateBox.setSuffix("%")
        self.pitchBox = SpinBox(self)
        self.pitchBox.setRange(-50, 50)
        self.pitchBox.setValue(0)
        self.pitchBox.setSuffix(" Hz")
        self.borrowGapBox = SpinBox(self)
        self.borrowGapBox.setRange(0, 1500)
        self.borrowGapBox.setValue(600)
        self.borrowGapBox.setSuffix(" ms")
        self.keepAudioCheck = CheckBox("Giữ audio gốc của video", self)
        self.keepAudioCheck.stateChanged.connect(self._refresh_audio_mix_state)
        self.smartTimingCheck = CheckBox("Tinh chỉnh thông minh khớp timestamp bằng AI", self)
        self.smartTimingCheck.setChecked(True)
        self.voiceVolumeBox = SpinBox(self)
        self.voiceVolumeBox.setRange(-50, 50)
        self.voiceVolumeBox.setValue(8)
        self.voiceVolumeBox.setSuffix("%")
        self.originalAudioVolumeBox = SpinBox(self)
        self.originalAudioVolumeBox.setRange(0, 100)
        self.originalAudioVolumeBox.setValue(18)
        self.originalAudioVolumeBox.setSuffix("%")
        self.voiceVolumeSlider = QSlider(Qt.Horizontal, self)
        self.voiceVolumeSlider.setRange(-50, 50)
        self.voiceVolumeSlider.setValue(self.voiceVolumeBox.value())
        self.voiceVolumeSlider.valueChanged.connect(self.voiceVolumeBox.setValue)
        self.voiceVolumeBox.valueChanged.connect(self.voiceVolumeSlider.setValue)
        self.originalAudioVolumeSlider = QSlider(Qt.Horizontal, self)
        self.originalAudioVolumeSlider.setRange(0, 100)
        self.originalAudioVolumeSlider.setValue(self.originalAudioVolumeBox.value())
        self.originalAudioVolumeSlider.valueChanged.connect(self.originalAudioVolumeBox.setValue)
        self.originalAudioVolumeBox.valueChanged.connect(self.originalAudioVolumeSlider.setValue)

        timing_grid.addWidget(BodyLabel("Tốc độ tối đa"), 0, 0)
        timing_grid.addWidget(self.speedRatioBox, 0, 1)
        timing_grid.addWidget(BodyLabel("Tốc độ giọng"), 0, 2)
        timing_grid.addWidget(self.speechRateBox, 0, 3)
        timing_grid.addWidget(BodyLabel("Cao độ"), 1, 0)
        timing_grid.addWidget(self.pitchBox, 1, 1)
        timing_grid.addWidget(BodyLabel("Âm lượng voice"), 1, 2)
        volume_row = QHBoxLayout()
        volume_row.addWidget(self.voiceVolumeSlider, 1)
        volume_row.addWidget(self.voiceVolumeBox)
        timing_grid.addLayout(volume_row, 1, 3)
        timing_grid.addWidget(BodyLabel("Mượn khoảng nghỉ"), 2, 0)
        timing_grid.addWidget(self.borrowGapBox, 2, 1)
        timing_grid.addWidget(BodyLabel("Âm nền gốc"), 2, 2)
        original_volume_row = QHBoxLayout()
        original_volume_row.addWidget(self.originalAudioVolumeSlider, 1)
        original_volume_row.addWidget(self.originalAudioVolumeBox)
        timing_grid.addLayout(original_volume_row, 2, 3)
        timing_layout.addLayout(timing_grid)
        checks = QHBoxLayout()
        checks.addWidget(self.keepAudioCheck)
        checks.addWidget(self.smartTimingCheck)
        checks.addStretch()
        self.resetTimingBtn = PushButton("Đặt lại mặc định", self)
        checks.addWidget(self.resetTimingBtn)
        timing_layout.addLayout(checks)
        self.contentLayout.addWidget(self.timingCard)
        self._refresh_audio_mix_state()

        action_row = QHBoxLayout()
        self.startBtn = PrimaryPushButton("Bắt đầu lồng tiếng", self)
        self.startBtn.setObjectName("ttsStartButton")
        self.startBtn.setIcon(FluentIcon.PLAY)
        self.startBtn.clicked.connect(self._start_job)
        self.stopBtn = PushButton("Dừng an toàn", self)
        self.stopBtn.setObjectName("ttsStopButton")
        self.stopBtn.setIcon(FluentIcon.CLOSE)
        self.stopBtn.setEnabled(False)
        self.stopBtn.clicked.connect(self._stop_job)
        action_row.addWidget(self.startBtn, 5)
        action_row.addWidget(self.stopBtn, 1)
        self.contentLayout.addLayout(action_row)

        self.progressBar = ProgressBar(self)
        self.progressBar.setValue(0)
        self.contentLayout.addWidget(self.progressBar)
        self.resultSummary = BodyLabel(
            "Chưa chạy · chọn SRT, giọng đọc và thư mục xuất để bắt đầu.",
            self,
        )
        self.contentLayout.addWidget(self.resultSummary)
        self.logArea = PlainTextEdit(self)
        self.logArea.setReadOnly(True)
        self.logArea.setMinimumHeight(90)
        self.logArea.setMaximumHeight(120)
        self.contentLayout.addWidget(self.logArea)

        self._srt_items: list[dict] = []
        self._normalize_control_metrics()
        self._provider_changed()

    def _create_card(self, title: str, hint: str) -> tuple[CardWidget, QVBoxLayout]:
        card = CardWidget(self)
        card.setObjectName("ttsCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        title_label = QLabel(title)
        title_label.setObjectName("ttsSectionTitle")
        title_label.setFont(QFont("Segoe UI", 10, QFont.Bold))
        hint_label = QLabel(hint)
        hint_label.setObjectName("ttsSectionHint")
        hint_label.setFont(QFont("Segoe UI", 9))
        hint_label.setWordWrap(True)
        layout.addWidget(title_label)
        layout.addWidget(hint_label)
        return card, layout

    @staticmethod
    def _add_file_row(layout: QVBoxLayout, label: str, field: LineEdit, button: PushButton):
        row = QHBoxLayout()
        row.setSpacing(12)
        label_widget = BodyLabel(label)
        label_widget.setFont(QFont("Segoe UI", 10))
        label_widget.setFixedWidth(72)
        field.setMinimumHeight(34)
        button.setMinimumHeight(34)
        button.setMinimumWidth(128)
        button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        row.addWidget(label_widget)
        row.addWidget(field, 1)
        row.addWidget(button)
        layout.addLayout(row)

    @staticmethod
    def _format_ms(ms: int) -> str:
        ms = max(0, int(ms))
        hours, rem = divmod(ms, 3600000)
        minutes, rem = divmod(rem, 60000)
        seconds, millis = divmod(rem, 1000)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"

    @staticmethod
    def _format_ms_range(start_ms: int, end_ms: int) -> str:
        return f"{TTSDubbingInterface._format_ms(start_ms)} - {TTSDubbingInterface._format_ms(end_ms)}"

    @staticmethod
    def _format_ms_short(ms: int) -> str:
        ms = max(0, int(ms))
        total_seconds = ms // 1000
        minutes, seconds = divmod(total_seconds, 60)
        hours, minutes = divmod(minutes, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"

    def _load_srt_from_input(self) -> None:
        path = self.srtInput.text().strip()
        if path and os.path.exists(path):
            self._load_srt_table(path)

    def _load_srt_table(self, path: str) -> None:
        try:
            items = parse_srt(path)
        except Exception as exc:
            self._srt_items = []
            if hasattr(self, "srtTable"):
                self.srtTable.setRowCount(0)
            if hasattr(self, "selectedRowsLabel"):
                self.selectedRowsLabel.setText("Đã chọn: 0/0")
            if hasattr(self, "ttsCurrentLine"):
                self.ttsCurrentLine.setText("Không đọc được SRT. Kiểm tra lại file.")
            if hasattr(self, "resultSummary"):
                self.resultSummary.setText(f"SRT lỗi · {exc}")
            return

        self._srt_items = items
        self._populate_srt_table(items)
        if hasattr(self, "resultSummary"):
            self.resultSummary.setText(f"Đã nạp {len(items)} câu thoại từ SRT.")
        if items:
            self.srtTable.selectRow(0)

    def _populate_srt_table(self, items: list[dict]) -> None:
        if not hasattr(self, "srtTable"):
            return
        provider, voice = self._current_voice_selection() if hasattr(self, "voiceCombo") else ("edge", "")
        voice_display = self.voiceCombo.currentText() if hasattr(self, "voiceCombo") else voice
        voice_display = voice_display or voice or "Chưa chọn"
        self.srtTable.blockSignals(True)
        self.srtTable.setRowCount(len(items))
        for row, item in enumerate(items):
            values = [
                "☐",
                str(item.get("index", row + 1)),
                self._format_ms_range(item["start_ms"], item["end_ms"]),
                str(item.get("text", "")).replace("\n", " / "),
                voice_display,
                f"{item.get('duration_ms', 0) / 1000:.2f}s",
                "▶  ⋮",
            ]
            for col, value in enumerate(values):
                table_item = QTableWidgetItem(value)
                if col in (0, 1, 5, 6):
                    table_item.setTextAlignment(Qt.AlignCenter)
                self.srtTable.setItem(row, col, table_item)
            self.srtTable.setRowHeight(row, 38)
        self.srtTable.blockSignals(False)
        self._filter_srt_table()
        if hasattr(self, "selectedRowsLabel"):
            self.selectedRowsLabel.setText(f"Đã chọn: 0/{len(items)}")
        self._refresh_cue_labels(items)

    def _filter_srt_table(self) -> None:
        if not hasattr(self, "srtTable"):
            return
        query = self.srtSearchInput.text().strip().lower() if hasattr(self, "srtSearchInput") else ""
        for row, item in enumerate(self._srt_items):
            haystack = " ".join(
                [
                    str(item.get("index", "")),
                    self._format_ms_range(item["start_ms"], item["end_ms"]),
                    str(item.get("text", "")),
                ]
            ).lower()
            self.srtTable.setRowHidden(row, bool(query and query not in haystack))

    def _refresh_cue_labels(self, items: list[dict]) -> None:
        if not hasattr(self, "cueLabels"):
            return
        for index, label in enumerate(self.cueLabels):
            if index < len(items):
                item = items[index]
                text = str(item.get("text", "")).replace("\n", " ")
                if len(text) > 24:
                    text = text[:24] + "…"
                label.setText(
                    f"{text}\n"
                    f"{self._format_ms_short(item['start_ms'])} - {self._format_ms_short(item['end_ms'])}"
                )
            else:
                label.setText("—")

    def _on_srt_row_selected(self) -> None:
        if not hasattr(self, "srtTable") or not self._srt_items:
            return
        rows = sorted({index.row() for index in self.srtTable.selectedIndexes()})
        if not rows:
            return
        row = rows[0]
        if row >= len(self._srt_items):
            return
        item = self._srt_items[row]
        text = str(item.get("text", "")).replace("\n", " ")
        self.ttsCurrentLine.setText(text or "Câu thoại trống.")
        full_range = self._format_ms_range(item["start_ms"], item["end_ms"])
        short_range = (
            f"{self._format_ms_short(item['start_ms'])} / "
            f"{self._format_ms_short(item['end_ms'])}"
        )
        self.previewTimeLabel.setText(short_range)
        self.previewTimeLabel.setToolTip(full_range)
        self.ttsWaveform.setText(
            f"{self._format_ms_short(item['start_ms'])}     ▂▃▄▅▆▇▆▅▄▃▂     {self._format_ms_short(item['end_ms'])}"
        )
        self.ttsWaveform.setToolTip(full_range)
        self.selectedRowsLabel.setText(f"Đã chọn: {len(rows)}/{len(self._srt_items)}")

    def _refresh_video_preview_text(self) -> None:
        if not hasattr(self, "ttsPreviewCanvas"):
            return
        path = self.videoInput.text().strip()
        if path and os.path.exists(path):
            self.ttsPreviewCanvas.setText(f"🎬\n\n{Path(path).name}\nPreview video sẽ hiển thị tại đây")
        else:
            self.ttsPreviewCanvas.setText("🎬\n\nChưa có video preview\nChọn video nếu muốn xem khung hình khi lồng tiếng")

    def _voice_list_item_clicked(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.UserRole)
        if not isinstance(data, dict):
            return
        voice = data.get("voice")
        for index in range(self.voiceCombo.count()):
            combo_data = self.voiceCombo.itemData(index)
            if isinstance(combo_data, dict) and combo_data.get("voice") == voice:
                self.voiceCombo.setCurrentIndex(index)
                break

    def _voice_combo_changed(self) -> None:
        if not hasattr(self, "voiceList"):
            return
        data = self.voiceCombo.currentData()
        voice = data.get("voice") if isinstance(data, dict) else ""
        for row in range(self.voiceList.count()):
            item = self.voiceList.item(row)
            item_data = item.data(Qt.UserRole)
            if isinstance(item_data, dict) and item_data.get("voice") == voice:
                self.voiceList.blockSignals(True)
                self.voiceList.setCurrentRow(row)
                self.voiceList.blockSignals(False)
                break
        if hasattr(self, "srtTable") and getattr(self, "_srt_items", None):
            self._populate_srt_table(self._srt_items)

    def _normalize_control_metrics(self) -> None:
        """Keep all TTS controls readable in both dark/light themes.

        qfluentwidgets controls can render very compactly when embedded in a
        dense grid. A consistent height prevents text from colliding with the
        control border and makes the tab feel like a product screen, not a demo.
        """

        controls = (
            self.srtInput,
            self.videoInput,
            self.outInput,
            self.providerCombo,
            self.languageFilterCombo,
            self.voiceSearchInput,
            self.voiceCombo,
            self.refreshVoicesBtn,
            self.speedRatioBox,
            self.speechRateBox,
            self.pitchBox,
            self.voiceVolumeBox,
            self.borrowGapBox,
            self.originalAudioVolumeBox,
            self.startBtn,
            self.stopBtn,
        )
        for control in controls:
            control.setMinimumHeight(34)
            control.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        for button in (self.srtBtn, self.videoBtn, self.outBtn, self.refreshVoicesBtn):
            button.setMinimumWidth(128)

    def _load_edge_voices(self) -> None:
        if self._voice_catalog_worker is not None:
            return
        self.refreshVoicesBtn.setEnabled(False)
        self.voiceStatusLabel.setText("Đang kiểm tra catalog Edge TTS…")
        self._voice_catalog_worker = EdgeVoiceCatalogWorker(self)
        self._voice_catalog_worker.loaded.connect(self._populate_edge_voices)
        self._voice_catalog_worker.finished.connect(self._voice_catalog_finished)
        self._voice_catalog_worker.start()

    def _reload_voice_catalog(self) -> None:
        provider = self.providerCombo.currentData()
        if provider == "edge":
            self._load_edge_voices()
        elif provider == "nghitts":
            self._nghitts_voices = list_nghitts_voices_sync()
            self._nghitts_runtime_available = is_nghitts_runtime_available()
            self._provider_changed()
        else:
            self._vieneu_voices = list_vieneu_voices_sync()
            self._provider_changed()

    def _voice_catalog_finished(self) -> None:
        self._voice_catalog_worker = None
        self.refreshVoicesBtn.setEnabled(True)

    def _populate_edge_voices(self, voices: list[dict], live: bool = False) -> None:
        seen = set()
        cleaned = []
        for voice in voices:
            short_name = voice.get("ShortName")
            if not short_name or short_name in seen:
                continue
            seen.add(short_name)
            cleaned.append({**voice, "Provider": "edge"})
        self._edge_voices = cleaned
        self._edge_catalog_live = live
        self._provider_changed()

    def _provider_changed(self) -> None:
        self._refresh_language_filter()
        self._filter_voices()
        provider = self.providerCombo.currentData()
        is_edge = provider == "edge"
        is_nghitts = provider == "nghitts"
        self.speechRateBox.setEnabled(is_edge or is_nghitts)
        self.pitchBox.setEnabled(is_edge)
        self.voiceVolumeBox.setEnabled(is_edge or is_nghitts)
        if hasattr(self, "voiceVolumeSlider"):
            self.voiceVolumeSlider.setEnabled(is_edge or is_nghitts)

    def _refresh_language_filter(self) -> None:
        provider = self.providerCombo.currentData()
        current = self.languageFilterCombo.currentData()
        voices = self._active_voices(provider)
        locales = sorted({voice.get("Locale", "") for voice in voices if voice.get("Locale")})
        self.languageFilterCombo.blockSignals(True)
        self.languageFilterCombo.clear()
        self.languageFilterCombo.addItem("Tất cả ngôn ngữ")
        self.languageFilterCombo.setItemData(self.languageFilterCombo.count() - 1, "")
        for locale in locales:
            self.languageFilterCombo.addItem(locale)
            self.languageFilterCombo.setItemData(
                self.languageFilterCombo.count() - 1, locale
            )
        index = self.languageFilterCombo.findData(current)
        self.languageFilterCombo.setCurrentIndex(max(0, index))
        self.languageFilterCombo.blockSignals(False)

    def _active_voices(self, provider: str | None = None) -> list[dict]:
        provider = provider or self.providerCombo.currentData()
        if provider == "vieneu":
            return self._vieneu_voices
        if provider == "nghitts":
            return self._nghitts_voices
        return self._edge_voices

    def _filter_voices(self) -> None:
        provider = self.providerCombo.currentData() or "edge"
        search_text = self.voiceSearchInput.text().strip().lower()
        language = self.languageFilterCombo.currentData() or ""
        current_data = self.voiceCombo.currentData()
        current_voice = current_data.get("voice") if isinstance(current_data, dict) else ""
        matches = []
        for voice in self._active_voices(provider):
            if language and voice.get("Locale") != language:
                continue
            label = self._voice_display_label(provider, voice)
            haystack = " ".join(
                [
                    label,
                    str(voice.get("ShortName", "")),
                    str(voice.get("Locale", "")),
                    str(voice.get("Gender", "")),
                    str(voice.get("FriendlyName", "")),
                ]
            ).lower()
            if search_text and search_text not in haystack:
                continue
            matches.append((label, voice))

        total_matches = len(matches)
        clipped = False
        visible_matches = matches
        if not search_text and not language and total_matches > 80:
            visible_matches = matches[:80]
            clipped = True

        self.voiceCombo.blockSignals(True)
        if hasattr(self, "voiceList"):
            self.voiceList.blockSignals(True)
            self.voiceList.clear()
        self.voiceCombo.clear()
        for label, voice in visible_matches:
            self.voiceCombo.addItem(label)
            self.voiceCombo.setItemData(
                self.voiceCombo.count() - 1,
                {"provider": provider, "voice": voice.get("ShortName", "")},
            )
            if hasattr(self, "voiceList"):
                locale = str(voice.get("Locale", ""))
                gender = str(voice.get("Gender", ""))
                gender_label = "Nữ" if gender.lower().startswith("female") else "Nam" if gender.lower().startswith("male") else gender
                region_label = locale.split("-")[-1] if "-" in locale else locale
                list_item = QListWidgetItem(f"▶  {label}        {gender_label}  {region_label}")
                list_item.setData(
                    Qt.UserRole,
                    {"provider": provider, "voice": voice.get("ShortName", ""), "label": label},
                )
                list_item.setSizeHint(list_item.sizeHint().expandedTo(list_item.sizeHint()))
                self.voiceList.addItem(list_item)
        index = -1
        if current_voice:
            for row in range(self.voiceCombo.count()):
                data = self.voiceCombo.itemData(row)
                if isinstance(data, dict) and data.get("voice") == current_voice:
                    index = row
                    break
        self.voiceCombo.setCurrentIndex(max(0, index))
        self.voiceCombo.blockSignals(False)
        if hasattr(self, "voiceList"):
            self.voiceList.blockSignals(False)
            self._voice_combo_changed()
        self._update_voice_status(provider, len(visible_matches), total_matches, clipped)

    @staticmethod
    def _voice_display_label(provider: str, voice: dict) -> str:
        if provider == "vieneu":
            return vieneu_voice_label(voice)
        if provider == "nghitts":
            return nghitts_voice_label(voice)
        return voice_label(voice)

    def _update_voice_status(
        self, provider: str, visible_count: int, match_count: int | None = None, clipped: bool = False
    ) -> None:
        total = len(self._active_voices(provider))
        match_count = total if match_count is None else match_count
        if provider == "vieneu":
            self.voiceStatusLabel.setText(
                f"VieNeu local: {visible_count}/{total} giọng Việt khả dụng trực tiếp từ voices.json."
            )
            return
        if provider == "nghitts":
            runtime = "runtime sẵn sàng" if self._nghitts_runtime_available else "thiếu piper-tts/onnxruntime"
            self.voiceStatusLabel.setText(
                f"NghiTTS local: {visible_count}/{total} giọng từ models/tts · {runtime}."
            )
            return
        source = "catalog online" if self._edge_catalog_live else "fallback/offline"
        extra = " · đang giới hạn 80 dòng, hãy tìm kiếm hoặc lọc ngôn ngữ để xem chính xác hơn" if clipped else ""
        self.voiceStatusLabel.setText(
            f"Edge TTS: {visible_count}/{match_count} kết quả · tổng {total} giọng · nguồn {source}{extra}."
        )

    def _current_voice_selection(self) -> tuple[str, str]:
        data = self.voiceCombo.currentData()
        if isinstance(data, dict):
            return data.get("provider", "edge"), data.get("voice", "")
        return self.providerCombo.currentData() or "edge", str(data or "")

    def _select_srt(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn file SRT", "", "Subtitle files (*.srt)"
        )
        if path:
            self.srtInput.setText(path)
            self._load_srt_table(path)

    def _select_video(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn file Video", "", "Video files (*.mp4 *.mkv *.avi)"
        )
        if path:
            self.videoInput.setText(path)
            self._refresh_video_preview_text()

    def _select_out(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Chọn thư mục xuất")
        if path:
            self.outInput.setText(path)
            self.openOutBtn.setEnabled(True)

    def _refresh_audio_mix_state(self) -> None:
        if hasattr(self, "originalAudioVolumeBox"):
            self.originalAudioVolumeBox.setEnabled(self.keepAudioCheck.isChecked())
        if hasattr(self, "originalAudioVolumeSlider"):
            self.originalAudioVolumeSlider.setEnabled(self.keepAudioCheck.isChecked())

    def _set_running_state(self, running: bool) -> None:
        controls = (
            self.srtInput,
            self.srtBtn,
            self.videoInput,
            self.videoBtn,
            self.outInput,
            self.outBtn,
            self.providerCombo,
            self.voiceCombo,
            getattr(self, "voiceList", None),
            self.voiceSearchInput,
            self.languageFilterCombo,
            self.refreshVoicesBtn,
            getattr(self, "assignVoiceAllBtn", None),
            getattr(self, "sortSrtCombo", None),
            getattr(self, "srtSearchInput", None),
            getattr(self, "srtTable", None),
            getattr(self, "previewSpeedCombo", None),
            getattr(self, "previewFitCombo", None),
            getattr(self, "followVideoCheck", None),
            self.keepAudioCheck,
            self.speedRatioBox,
            self.speechRateBox,
            self.pitchBox,
            self.voiceVolumeBox,
            getattr(self, "voiceVolumeSlider", None),
            self.borrowGapBox,
            self.originalAudioVolumeBox,
            getattr(self, "originalAudioVolumeSlider", None),
            self.smartTimingCheck,
            getattr(self, "resetTimingBtn", None),
        )
        for widget in controls:
            if widget is not None:
                widget.setEnabled(not running)
        if not running:
            self._provider_changed()
            self._refresh_audio_mix_state()
        self.startBtn.setEnabled(not running)
        self.stopBtn.setEnabled(running)
        if hasattr(self, "quickStartBtn"):
            self.quickStartBtn.setEnabled(not running)
        if hasattr(self, "quickStopBtn"):
            self.quickStopBtn.setEnabled(running)
        self.openOutBtn.setEnabled(
            (not running)
            and bool(self.outInput.text().strip())
            and os.path.isdir(self.outInput.text().strip())
        )

    def _start_job(self) -> None:
        srt = self.srtInput.text().strip()
        out = self.outInput.text().strip()
        if not srt or not os.path.exists(srt):
            InfoBar.error("Thiếu SRT", "Vui lòng chọn file SRT hợp lệ.", parent=self)
            return
        if not out:
            InfoBar.error("Thiếu output", "Vui lòng chọn thư mục xuất.", parent=self)
            return
        if self.voiceCombo.count() == 0:
            InfoBar.error("Thiếu giọng đọc", "Không có giọng đọc khả dụng để chạy.", parent=self)
            return
        Path(out).mkdir(parents=True, exist_ok=True)
        vid = self.videoInput.text().strip()
        if vid and not os.path.exists(vid):
            vid = None

        provider, voice = self._current_voice_selection()
        self._set_running_state(True)
        self.resultSummary.setText("Đang chuẩn bị và căn chỉnh timeline…")
        self.logArea.clear()
        self.progressBar.setValue(0)
        self.worker = TTSWorker(
            srt,
            out,
            vid,
            voice,
            provider,
            self.keepAudioCheck.isChecked(),
            self.speedRatioBox.value(),
            self.smartTimingCheck.isChecked(),
            self.speechRateBox.value(),
            self.borrowGapBox.value(),
            self.pitchBox.value(),
            self.voiceVolumeBox.value(),
            self.originalAudioVolumeBox.value(),
        )
        self.worker.progress_signal.connect(self._on_progress)
        self.worker.finished_signal.connect(self._on_finished)
        self.worker.start()

    def _stop_job(self) -> None:
        if self.worker:
            self.worker.cancel()
            self.stopBtn.setEnabled(False)
            if hasattr(self, "quickStopBtn"):
                self.quickStopBtn.setEnabled(False)
            self.resultSummary.setText(
                "Đã yêu cầu dừng TTS; chờ tác vụ hiện tại kết thúc an toàn…"
            )

    def _on_progress(self, val, msg) -> None:
        self.progressBar.setValue(val)
        self.logArea.appendPlainText(f"[{val}%] {msg}")

    def _on_finished(self, success, msg, result) -> None:
        self._set_running_state(False)
        self.progressBar.setValue(100 if success else 0)
        if success:
            InfoBar.success(
                "Hoàn tất",
                f"Xuất thành công: {result.get('voice_path')}",
                parent=self,
            )
            warnings = result.get("report_data", {}).get("warning_count", 0)
            self.logArea.appendPlainText(f"\nHoàn tất! Cảnh báo: {warnings}")
            self.resultSummary.setText(
                f"Hoàn tất · {warnings} câu cần kiểm tra · audio đã đệm đúng timeline."
            )
            self.openOutBtn.setEnabled(True)
            if result.get("optimized_srt_path"):
                self.logArea.appendPlainText(
                    "SRT đã tinh chỉnh: " + result["optimized_srt_path"]
                )
            if result.get("final_script_path"):
                self.logArea.appendPlainText(
                    "Kịch bản TTS cuối: " + result["final_script_path"]
                )
        else:
            if "Đã dừng" in msg:
                InfoBar.warning("Đã dừng", "TTS đã dừng, có thể chạy lại.", parent=self)
            else:
                InfoBar.error("Lỗi TTS", msg, parent=self)
            self.logArea.appendPlainText(f"\nLỖI: {msg}")
            self.resultSummary.setText(f"Thất bại · {msg}")
        self.worker = None

    def _open_output_folder(self) -> None:
        path = self.outInput.text().strip()
        if path and os.path.isdir(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def apply_theme(self, is_dark: bool) -> None:
        t = enterprise_tokens(is_dark)
        bg = t["bg"]
        surface = t["surface"]
        border = t["border"]
        text = t["text"]
        muted = t["muted"]
        field = t["field"]
        field_alt = t["field_alt"]
        accent = t["accent"]
        self.setStyleSheet(
            f"#TTSDubbingInterface {{ background:{bg}; color:{text}; }}"
            f"QScrollArea#ttsScrollArea, QWidget#ttsContent {{ background:{bg}; border:0px; }}"
            f"CardWidget#ttsCard {{ background:{surface}; border:1px solid {border}; border-radius:12px; }}"
            f"QLabel#ttsSectionTitle {{ color:{text}; font-size:14px; font-weight:800; background:transparent; }}"
            f"QLabel#ttsSectionHint {{ color:{muted}; font-size:12px; background:transparent; }}"
            f"QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit {{"
            f" background:{field}; color:{text}; border:1px solid {border}; border-radius:7px;"
            " selection-background-color:#29c7d8; padding:5px 8px; min-height:28px; }"
            f"QComboBox QAbstractItemView {{ background:{t['field_alt']}; color:{text}; border:1px solid {border};"
            " border-radius:8px; padding:4px; outline:0px; selection-background-color:#1f6f84; }}"
            f"QListWidget#ttsVoiceList, QTableWidget#ttsSrtTable {{"
            f" background:{field_alt}; color:{text}; border:1px solid {border}; border-radius:9px;"
            " outline:0px; selection-background-color:rgba(41,199,216,0.28);"
            " selection-color:#ffffff; alternate-background-color:rgba(41,199,216,0.045); }}"
            f"QListWidget#ttsVoiceList::item {{ min-height:34px; padding:7px 10px; border-bottom:1px solid {border}; }}"
            f"QListWidget#ttsVoiceList::item:selected {{ background:rgba(41,199,216,0.24); color:{text}; }}"
            f"QHeaderView::section {{ background:#071827; color:{text}; border:0px; border-right:1px solid {border};"
            " padding:8px 8px; font-weight:800; }}"
            f"QTableWidget#ttsSrtTable::item {{ padding:7px 8px; border-bottom:1px solid rgba(72,104,132,0.35); }}"
            f"QTableWidget#ttsSrtTable::item:selected {{ background:rgba(41,199,216,0.25); color:{text}; }}"
            f"QPlainTextEdit {{ font:11px Consolas; }}"
            f"QWidget#ttsWaveformPanel {{ background:{t['surface_alt']}; border:1px solid {border}; border-radius:10px; }}"
            f"QWidget#ttsVideoPanel {{ background:transparent; }}"
            f"QLabel#ttsPreviewCanvas {{ background:#050b13; border:1px solid {border}; border-radius:10px; color:{muted}; }}"
            f"QLabel#ttsCurrentLine {{ background:{field_alt}; color:{text}; border:1px solid {border}; border-radius:7px; padding:6px 10px; }}"
            f"QLabel#ttsWaveform {{ color:{accent}; background:rgba(41,199,216,0.08); border-radius:8px; padding:8px; font:12px Consolas; }}"
            f"QLabel#ttsMiniTabActive {{ color:#061018; background:{accent}; border-radius:7px; padding:6px 14px; font-weight:700; }}"
            f"QLabel#ttsMiniTab {{ color:{muted}; background:transparent; padding:6px 14px; font-weight:600; }}"
            f"QLabel#ttsCuePill {{ color:{text}; background:{field}; border:1px solid {border}; border-radius:7px; padding:8px; }}"
            f"QSlider::groove:horizontal {{ height:4px; background:{field_alt}; border-radius:2px; }}"
            f"QSlider::sub-page:horizontal {{ background:{accent}; border-radius:2px; }}"
            f"QSlider::handle:horizontal {{ width:14px; height:14px; margin:-5px 0; border-radius:7px; background:{accent}; }}"
            f"QScrollBar:vertical {{ background:{bg}; width:10px; margin:0px; }}"
            f"QScrollBar::handle:vertical {{ background:rgba(159,184,209,0.38); border-radius:5px; min-height:32px; }}"
            f"QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background:{bg}; }}"
            f"QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height:0px; background:transparent; }}"
            f"QScrollBar:horizontal {{ background:{bg}; height:10px; margin:0px; }}"
            f"QScrollBar::handle:horizontal {{ background:rgba(159,184,209,0.38); border-radius:5px; min-width:32px; }}"
            f"QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background:{bg}; }}"
            f"QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width:0px; background:transparent; }}"
            f"QPushButton {{ border-radius:7px; font-weight:600; min-height:30px; padding:3px 10px; }}"
            f"QPushButton#ttsStartButton {{ background:{t['primary']}; color:#061117; border:1px solid {t['primary']}; font-size:15px; font-weight:900; min-height:42px; }}"
            f"QPushButton#ttsStopButton {{ background:{t['surface_strong']}; color:{muted}; border:1px solid {border}; min-height:42px; }}"
        )
        item_view_style = (
            f"background:{field_alt}; color:{text}; border:1px solid {border}; border-radius:9px;"
            "outline:0px; selection-background-color:rgba(41,199,216,0.28); selection-color:#ffffff;"
        )
        if hasattr(self, "voiceList"):
            self.voiceList.setStyleSheet(
                item_view_style
                + f"QListWidget::item {{ min-height:34px; padding:7px 10px; border-bottom:1px solid {border}; }}"
                + f"QListWidget::item:selected {{ background:rgba(41,199,216,0.24); color:{text}; }}"
            )
            self.voiceList.viewport().setStyleSheet(f"background:{field_alt}; color:{text};")
        if hasattr(self, "srtTable"):
            self.srtTable.setStyleSheet(
                item_view_style
                + f"QHeaderView::section {{ background:#071827; color:{text}; border:0px; border-right:1px solid {border};"
                + " padding:8px 8px; font-weight:800; }"
                + f"QTableWidget::item {{ padding:7px 8px; border-bottom:1px solid rgba(72,104,132,0.35); }}"
                + f"QTableWidget::item:selected {{ background:rgba(41,199,216,0.25); color:{text}; }}"
            )
            self.srtTable.viewport().setStyleSheet(f"background:{field_alt}; color:{text};")
        if hasattr(self, "scrollArea"):
            self.scrollArea.viewport().setStyleSheet(f"background:{bg};")
            self.scrollArea.verticalScrollBar().setStyleSheet(
                f"QScrollBar:vertical {{ background:{bg}; width:10px; margin:0px; }}"
                "QScrollBar::handle:vertical { background:rgba(159,184,209,0.38); border-radius:5px; min-height:32px; }"
                f"QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background:{bg}; }}"
                "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0px; background:transparent; }"
            )
            self.scrollArea.horizontalScrollBar().setStyleSheet(
                f"QScrollBar:horizontal {{ background:{bg}; height:10px; margin:0px; }}"
                "QScrollBar::handle:horizontal { background:rgba(159,184,209,0.38); border-radius:5px; min-width:32px; }"
                f"QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background:{bg}; }}"
                "QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width:0px; background:transparent; }"
            )
        self.subtitleLabel.setStyleSheet(f"color:{muted}; background:transparent;")
        self.voiceStatusLabel.setStyleSheet(
            f"color:{accent if is_dark else '#147d8c'}; background:transparent; font-size:12px;"
        )
        self.resultSummary.setStyleSheet(f"color:{muted}; background:transparent;")

    def closeEvent(self, event) -> None:
        if self.worker:
            self.worker.cancel()
        if self._voice_catalog_worker and self._voice_catalog_worker.isRunning():
            self._voice_catalog_worker.quit()
            self._voice_catalog_worker.wait(3000)
        super().closeEvent(event)
