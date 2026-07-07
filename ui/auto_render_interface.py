"""Batch video rendering workspace.

This screen is intentionally state-driven: the user chooses a processing mode,
then only relevant options and actions become available. It reuses existing
Gemini workers for AI hard-subtitle/audio extraction and the existing FFmpeg
export builder for rendering, so Menu edits such as blur/logo/text can be
carried into the final video without duplicating export logic.
"""

from __future__ import annotations

import copy
import json
import os
import re
import cv2
from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QProcess, QRectF, QSize, QSettings, QThread, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDesktopServices,
    QFont,
    QFontDatabase,
    QImage,
    QIcon,
    QLinearGradient,
    QPainter,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QComboBox,
    QCompleter,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QRadioButton,
    QScrollArea,
    QSlider,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CardWidget,
    CheckBox,
    FluentIcon,
    InfoBar,
    LineEdit,
    PrimaryPushButton,
    ProgressBar,
    PushButton,
    TitleLabel,
)

from backend.bean.subtitle_area import SubtitleArea
from backend.config import APP_ROOT, config
from backend.services.env_service import get_env_value
from backend.services.gemini_media_service import (
    GeminiAudioSubtitleWorker,
    GeminiVideoSubtitleWorker,
    OCR_LANGUAGE_CODES,
)
from backend.services.gemini_translation_service import GeminiTranslationWorker
from backend.services.subtitle_service import import_as_srt, normalize_srt_content
from backend.services.translation_modes import TRANSLATION_MODES
from backend.services.video_export_service import build_export_command
from backend.services.video_metadata_service import probe_audio_streams, probe_video
from backend.services.video_project_state import SubtitleStyle, VideoProjectState
from ui.cards.blur_card import BlurCard
from ui.cards.branding_card import BrandingCard
from ui.cards.music_card import MusicCard
from ui.cards.text_overlay_card import FAVORITE_FONTS
from ui.cards.transform_card import TransformCard
from ui.cards.trim_card import TrimCard
from ui.color_picker import ThemedColorPickerDialog
from ui.component.video_display_component import VideoDisplayComponent
from ui.enterprise_theme import enterprise_tokens
from ui.home_interface import POPULAR_LANGUAGES


def _add_combo_item(combo: QComboBox, text: str, data) -> None:
    combo.addItem(text)
    combo.setItemData(combo.count() - 1, data)


def _stabilize_combo_popup(combo: QComboBox, *, visible_items: int = 8, min_width: int = 260) -> None:
    """Keep combo popups predictable inside scroll/card layouts."""
    combo.setMaxVisibleItems(visible_items)
    combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(10)
    combo.setMinimumHeight(38)
    combo.setCursor(Qt.CursorShape.PointingHandCursor)
    combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    view = combo.view()
    if view:
        view.setMinimumWidth(min_width)
        view.setMaximumHeight(max(120, visible_items * 34))
        view.setTextElideMode(Qt.ElideRight)
        view.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)


class StableComboBox(QComboBox):
    """Native Qt combo with bounded popup; safer than embedded menu popups in scroll areas."""

    def __init__(self, parent=None, *, visible_items: int = 8, popup_width: int = 260):
        super().__init__(parent)
        self._popup_width = popup_width
        _stabilize_combo_popup(self, visible_items=visible_items, min_width=popup_width)

    def showPopup(self) -> None:
        view = self.view()
        if view:
            view.setMinimumWidth(max(self.width(), self._popup_width))
        super().showPopup()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.showPopup()
            event.accept()
            return
        super().mousePressEvent(event)


class SearchableComboBox(QComboBox):
    """Search-capable combo styled as a selector, not as a text input."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.NoInsert)
        _stabilize_combo_popup(self, visible_items=12, min_width=320)
        completer = QCompleter(self)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setFilterMode(Qt.MatchContains)
        completer.setCompletionMode(QCompleter.PopupCompletion)
        completer.setModel(self.model())
        self.setCompleter(completer)
        if self.lineEdit():
            self.lineEdit().setPlaceholderText("Gõ để tìm…")
            self.lineEdit().setReadOnly(True)
            self.lineEdit().setCursor(Qt.CursorShape.ArrowCursor)
            self.lineEdit().setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.lineEdit().installEventFilter(self)
            self.lineEdit().selectionChanged.connect(self.lineEdit().deselect)

    def eventFilter(self, obj, event) -> bool:
        if obj is self.lineEdit() and event.type() in (
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseButtonDblClick,
        ):
            self.showPopup()
            return True
        return super().eventFilter(obj, event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.showPopup()
            event.accept()
            return
        super().mousePressEvent(event)


class AutoAccordionSection(QFrame):
    def __init__(self, number: int, title: str, icon: str = "", parent=None, *, collapsible: bool = True):
        super().__init__(parent)
        self.setObjectName("autoAccordionSection")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._collapsible = bool(collapsible)
        self._expanded = False
        self.setProperty("static", not self._collapsible)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.headerButton = PushButton(f"{icon}  {number}. {title}")
        self.headerButton.setObjectName("autoAccordionHeader")
        self.headerButton.setMinimumHeight(40)
        if self._collapsible:
            self.headerButton.clicked.connect(lambda: self.toggled_by_user())
        else:
            self.headerButton.setCursor(Qt.CursorShape.ArrowCursor)
            self.headerButton.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.chevron = QLabel("›")
        self.chevron.setObjectName("autoAccordionChevron")
        self.chevron.setAlignment(Qt.AlignCenter)
        self.chevron.setFixedWidth(26)
        self.chevron.setVisible(self._collapsible)

        header = QWidget(self)
        header.setObjectName("autoAccordionHeaderWrap")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(0)
        header_layout.addWidget(self.headerButton, 1)
        header_layout.addWidget(self.chevron)
        root.addWidget(header)

        self.body = QWidget(self)
        self.body.setObjectName("autoAccordionBody")
        self.bodyLayout = QVBoxLayout(self.body)
        self.bodyLayout.setContentsMargins(12, 10, 12, 12)
        self.bodyLayout.setSpacing(10)
        root.addWidget(self.body)
        self.set_expanded(not self._collapsible)

    def toggled_by_user(self) -> None:
        if not self._collapsible:
            return
        owner = getattr(self, "_owner", None)
        if hasattr(owner, "_set_left_section"):
            owner._set_left_section(self)
        else:
            self.set_expanded(not self._expanded)

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = True if not self._collapsible else bool(expanded)
        self.body.setVisible(self._expanded)
        self.chevron.setText("⌄" if self._expanded else "›")
        self.setProperty("expanded", self._expanded)
        self.setProperty("static", not self._collapsible)
        self.style().unpolish(self)
        self.style().polish(self)


class AutoColorField(QWidget):
    clicked = Signal()

    def __init__(self, color: str = "#FFFFFF", parent=None):
        super().__init__(parent)
        self.setObjectName("autoColorField")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMinimumHeight(36)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 8, 4)
        layout.setSpacing(8)
        self.hexEdit = QLineEdit(self)
        self.hexEdit.setObjectName("autoColorHex")
        self.hexEdit.setReadOnly(True)
        self.hexEdit.setFrame(False)
        self.hexEdit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.swatch = QLabel(self)
        self.swatch.setObjectName("autoColorSwatch")
        self.swatch.setFixedSize(22, 22)
        layout.addWidget(self.hexEdit, 1)
        layout.addWidget(self.swatch)
        self.set_color(color)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def set_color(self, color: str) -> None:
        qcolor = QColor(color if QColor(color).isValid() else "#FFFFFF")
        name = qcolor.name().upper()
        self.setProperty("selectedColor", name)
        self.hexEdit.setText(name)
        self.swatch.setStyleSheet(
            f"background:{name}; border:1px solid rgba(245,250,255,150); border-radius:4px;"
        )


class SubtitlePositionPreview(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("autoPreviewFrame")
        self.setMinimumHeight(220)
        self._x_pct = 50
        self._y_pct = 90
        self._w_pct = 90
        self._h_pct = 18
        self._guide_visible = True
        self._caption = "16:9"

    def set_position(self, x_pct: int, y_pct: int, w_pct: int, h_pct: int) -> None:
        self._x_pct = x_pct
        self._y_pct = y_pct
        self._w_pct = w_pct
        self._h_pct = h_pct
        self.update()

    def set_caption(self, caption: str) -> None:
        self._caption = caption or "16:9"
        self.update()

    def set_guide_visible(self, visible: bool) -> None:
        self._guide_visible = visible
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect().adjusted(12, 12, -12, -12)
        painter.fillRect(self.rect(), QColor("#030913"))

        target_ratio = 16 / 9
        width = rect.width()
        height = round(width / target_ratio)
        if height > rect.height():
            height = rect.height()
            width = round(height * target_ratio)
        video = QRectF(
            rect.center().x() - width / 2,
            rect.center().y() - height / 2,
            width,
            height,
        )
        gradient = QLinearGradient(video.topLeft(), video.bottomRight())
        gradient.setColorAt(0.0, QColor("#203a5f"))
        gradient.setColorAt(0.45, QColor("#0f2740"))
        gradient.setColorAt(1.0, QColor("#04111e"))
        painter.setPen(QPen(QColor("#33516c"), 1))
        painter.setBrush(QBrush(gradient))
        painter.drawRoundedRect(video, 10, 10)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor(0, 0, 0, 95)))
        painter.drawRoundedRect(video.adjusted(0, video.height() * 0.58, 0, 0), 0, 0)

        painter.setPen(QColor("#f4f8fc"))
        painter.setFont(QFont("Segoe UI", 13, QFont.Bold))
        painter.drawText(video, Qt.AlignCenter, self._caption)

        if self._guide_visible:
            guide_w = video.width() * self._w_pct / 100
            guide_h = video.height() * self._h_pct / 100
            guide_x = video.left() + video.width() * self._x_pct / 100 - guide_w / 2
            guide_y = video.top() + video.height() * self._y_pct / 100 - guide_h / 2
            guide = QRectF(guide_x, guide_y, guide_w, guide_h)
            painter.setBrush(QBrush(QColor(120, 120, 120, 92)))
            pen = QPen(QColor("#35f26d"), 2)
            pen.setStyle(Qt.DashLine)
            painter.setPen(pen)
            painter.drawRect(guide)
            painter.setPen(QColor("#ffffff"))
            painter.setFont(QFont("Segoe UI", 12, QFont.Bold))
            painter.drawText(guide, Qt.AlignCenter, "[ VỊ TRÍ PHỤ ĐỀ ]")


class AutoRenderVideoPreview(QWidget):
    """Video-backed preview with the same editable OCR/subtitle region behavior."""

    position_changed = Signal(int, int, int, int)
    ocr_position_changed = Signal(int, int, int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("autoVideoPreview")
        self._x_pct = 50
        self._y_pct = 90
        self._w_pct = 90
        self._h_pct = 18
        self._ocr_x_pct = 50
        self._ocr_y_pct = 84
        self._ocr_w_pct = 90
        self._ocr_h_pct = 14
        self._ocr_edit_enabled = False
        self._subtitle_position_visible = False
        self._guide_visible = True
        self._caption = "16:9"
        self._cap: cv2.VideoCapture | None = None
        self._frame_count = 0
        self._frame_width = 0
        self._frame_height = 0
        self._fps = 30.0
        self._loaded_path = ""
        self._subtitle_sample_style = None
        self._updating_selection = False
        self._playing = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._play_next_frame)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.component = VideoDisplayComponent(self)
        self.component.allow_new_selection = False
        self.component.subtitle_sample_text = "[ VỊ TRÍ PHỤ ĐỀ ]"
        self.component.setMinimumHeight(260)
        self.component.selections_changed.connect(self._selection_changed)
        self.video_display = self.component.video_display
        self.video_display.installEventFilter(self)
        self.sampleSubtitleLabel = QLabel("[ VỊ TRÍ PHỤ ĐỀ ]", self.video_display)
        self.sampleSubtitleLabel.setObjectName("autoSampleSubtitleLabel")
        self.sampleSubtitleLabel.setAlignment(Qt.AlignCenter)
        self.sampleSubtitleLabel.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.sampleSubtitleLabel.setWordWrap(True)
        self.sampleSubtitleLabel.hide()
        self.video_slider = self.component.video_slider
        self.video_slider.valueChanged.connect(self._slider_changed)
        self.video_slider.sliderPressed.connect(self.pause)
        layout.addWidget(self.component, 1)

        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(8)
        controls.addStretch()
        self.backButton = PushButton("−5 giây", self)
        self.playButton = PushButton("Phát", self)
        self.forwardButton = PushButton("+5 giây", self)
        self.timeLabel = QLabel("00:00 / 00:00", self)
        self.timeLabel.setObjectName("autoPreviewTime")
        self.playButton.setIcon(FluentIcon.PLAY)
        self.backButton.clicked.connect(lambda: self.seek_seconds(-5))
        self.playButton.clicked.connect(self.toggle_playback)
        self.forwardButton.clicked.connect(lambda: self.seek_seconds(5))
        controls.addWidget(self.backButton)
        controls.addWidget(self.playButton)
        controls.addWidget(self.forwardButton)
        controls.addWidget(self.timeLabel)
        controls.addStretch()
        layout.addLayout(controls)
        self._set_placeholder("Chọn một video trong hàng để xem preview")

    def close(self) -> bool:
        self.release()
        return super().close()

    def release(self) -> None:
        self.pause()
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    def set_position(self, x_pct: int, y_pct: int, w_pct: int, h_pct: int) -> None:
        self._x_pct = max(0, min(100, int(x_pct)))
        self._y_pct = max(0, min(100, int(y_pct)))
        self._w_pct = max(1, min(100, int(w_pct)))
        self._h_pct = max(1, min(100, int(h_pct)))
        self._sync_selection()

    def set_ocr_region(self, x_pct: int, y_pct: int, w_pct: int, h_pct: int) -> None:
        self._ocr_x_pct = max(0, min(100, int(x_pct)))
        self._ocr_y_pct = max(0, min(100, int(y_pct)))
        self._ocr_w_pct = max(1, min(100, int(w_pct)))
        self._ocr_h_pct = max(1, min(100, int(h_pct)))
        self._sync_selection()

    def set_subtitle_position_visible(self, visible: bool) -> None:
        self._subtitle_position_visible = bool(visible)
        self._guide_visible = self._subtitle_position_visible
        self._sync_selection()

    def set_ocr_edit_enabled(self, enabled: bool) -> None:
        self._ocr_edit_enabled = bool(enabled)
        self._sync_selection()

    def set_subtitle_style(self, style) -> None:
        self._subtitle_sample_style = copy.deepcopy(style)
        self.component.subtitle_sample_style = self._subtitle_sample_style
        if hasattr(self.component, "current_pixmap") and self.component.current_pixmap is not None:
            self.component.update_preview_with_rect(draw_selection=True)
        self._update_sample_subtitle_overlay()

    def set_caption(self, caption: str) -> None:
        self._caption = caption or "16:9"
        if not self._loaded_path:
            self._set_placeholder(self._caption)

    def set_guide_visible(self, visible: bool) -> None:
        self.set_subtitle_position_visible(visible)

    def eventFilter(self, obj, event) -> bool:
        if obj is self.video_display and event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            QTimer.singleShot(0, self._update_sample_subtitle_overlay)
        return super().eventFilter(obj, event)

    def load_video(self, path: str) -> bool:
        if not path or not os.path.isfile(path):
            return False
        if self._loaded_path == path and self._cap is not None and self._cap.isOpened():
            return True
        self.release()
        self._cap = cv2.VideoCapture(path)
        if not self._cap.isOpened():
            self._set_placeholder("Không mở được video preview")
            return False
        ret, frame = self._cap.read()
        if not ret:
            self._set_placeholder("Không đọc được frame preview")
            return False
        self._loaded_path = path
        self._frame_count = int(self._cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
        self._frame_width = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or frame.shape[1]
        self._frame_height = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or frame.shape[0]
        self._fps = float(self._cap.get(cv2.CAP_PROP_FPS) or 30.0)
        self.video_slider.blockSignals(True)
        self.video_slider.setMaximum(max(0, self._frame_count - 1))
        self.video_slider.setValue(0)
        self.video_slider.blockSignals(False)
        self._update_frame(frame)
        self._sync_selection()
        self._update_time_label()
        return True

    def toggle_playback(self) -> None:
        if self._cap is None or not self._cap.isOpened():
            self._set_placeholder("Chọn một video trong hàng để phát preview")
            return
        if self._playing:
            self.pause()
            return
        if self.video_slider.value() >= max(0, self._frame_count - 1):
            self.video_slider.setValue(0)
        self._playing = True
        self.playButton.setText("Tạm dừng")
        self.playButton.setIcon(FluentIcon.PAUSE)
        self._timer.start(max(10, round(1000 / max(self._fps, 1))))

    def pause(self) -> None:
        self._timer.stop()
        self._playing = False
        self.playButton.setText("Phát")
        self.playButton.setIcon(FluentIcon.PLAY)

    def seek_seconds(self, seconds: int) -> None:
        if self._cap is None or not self._cap.isOpened():
            return
        target = max(
            0,
            min(
                max(0, self._frame_count - 1),
                self.video_slider.value() + round(seconds * max(self._fps, 1)),
            ),
        )
        self.video_slider.setValue(target)

    def _slider_changed(self, value: int) -> None:
        if self._cap is None or not self._cap.isOpened():
            return
        self._cap.set(cv2.CAP_PROP_POS_FRAMES, value)
        ret, frame = self._cap.read()
        if ret:
            self._update_frame(frame)
            self._update_time_label()

    def _play_next_frame(self) -> None:
        next_frame = self.video_slider.value() + 1
        if next_frame >= self._frame_count:
            self.pause()
            return
        self.video_slider.setValue(next_frame)

    def _update_frame(self, frame) -> None:
        resized = self._resize_frame(frame)
        self.component.set_video_parameters(
            self._frame_width,
            self._frame_height,
            self._scaled_width,
            self._scaled_height,
            self._border_left,
            self._border_top,
            self._fps,
        )
        self.component.update_video_display(resized, draw_selection=True)

    def _resize_frame(self, frame):
        height, width = frame.shape[:2]
        display = self.component.video_display
        preview_w = max(1, display.width() or self.component.video_preview_width)
        preview_h = max(1, display.height() or self.component.video_preview_height)
        target_ratio = preview_w / preview_h
        frame_ratio = width / height
        if frame_ratio > target_ratio:
            new_w = preview_w
            new_h = max(1, int(new_w / frame_ratio))
            top = (preview_h - new_h) // 2
            bottom = preview_h - new_h - top
            left = right = 0
        else:
            new_h = preview_h
            new_w = max(1, int(new_h * frame_ratio))
            left = (preview_w - new_w) // 2
            right = preview_w - new_w - left
            top = bottom = 0
        resized = cv2.resize(frame, (new_w, new_h))
        padded = cv2.copyMakeBorder(
            resized,
            top,
            bottom,
            left,
            right,
            cv2.BORDER_CONSTANT,
            value=[0, 0, 0],
        )
        self._border_left = left / preview_w
        self._border_top = top / preview_h
        self._scaled_width = new_w / preview_w
        self._scaled_height = new_h / preview_h
        return padded

    def _selection_from_position(self) -> SubtitleArea:
        w = self._w_pct / 100
        h = self._h_pct / 100
        cx = self._x_pct / 100
        cy = self._y_pct / 100
        xmin = max(0.0, cx - w / 2)
        xmax = min(1.0, cx + w / 2)
        ymin = max(0.0, cy - h / 2)
        ymax = min(1.0, cy + h / 2)
        return SubtitleArea(ymin, ymax, xmin, xmax)

    def _ocr_selection_area(self) -> SubtitleArea:
        w = self._ocr_w_pct / 100
        h = self._ocr_h_pct / 100
        cx = self._ocr_x_pct / 100
        cy = self._ocr_y_pct / 100
        xmin = max(0.0, cx - w / 2)
        xmax = min(1.0, cx + w / 2)
        ymin = max(0.0, cy - h / 2)
        ymax = min(1.0, cy + h / 2)
        return SubtitleArea(ymin, ymax, xmin, xmax)

    def _sync_selection(self) -> None:
        if not hasattr(self.component, "current_pixmap"):
            self._update_sample_subtitle_overlay()
            return
        self._updating_selection = True
        try:
            ocr_reference = {
                "rect": self._ocr_selection_area(),
                "label": "OCR",
                "color": "#FFD54F",
            }
            rects = []
            if self._ocr_edit_enabled:
                self.component.set_reference_rects([])
                rects = [self._ocr_selection_area()]
                self.component.selection_labels = ["OCR"]
                self.component.selection_colors = ["#FFD54F"]
                self.component.subtitle_sample_index = -1
            elif self._subtitle_position_visible:
                self.component.set_reference_rects([ocr_reference])
                rects.append(self._selection_from_position())
                self.component.selection_labels = [""]
                self.component.selection_colors = ["#35D7E9"]
                self.component.subtitle_sample_index = 0
            else:
                self.component.set_reference_rects([ocr_reference])
                self.component.selection_labels = []
                self.component.selection_colors = []
                self.component.subtitle_sample_index = -1
            previous_active = self.component.active_selection_index
            self.component.set_selection_rects(rects)
            if 0 <= previous_active < len(rects):
                self.component.active_selection_index = previous_active
            self.component.set_dragger_enabled(bool(rects))
        finally:
            self._updating_selection = False
        self._update_sample_subtitle_overlay()

    def _selection_changed(self, rects: list[SubtitleArea]) -> None:
        if self._updating_selection or not rects:
            return
        active_index = max(0, min(len(rects) - 1, self.component.active_selection_index))
        rect = rects[active_index]
        rect.normalized()
        x_pct = round((rect.xmin + rect.xmax) * 50)
        y_pct = round((rect.ymin + rect.ymax) * 50)
        w_pct = round(rect.width * 100)
        h_pct = round(rect.height * 100)
        if self._ocr_edit_enabled:
            self._ocr_x_pct, self._ocr_y_pct, self._ocr_w_pct, self._ocr_h_pct = x_pct, y_pct, w_pct, h_pct
            self.ocr_position_changed.emit(x_pct, y_pct, w_pct, h_pct)
        elif self._subtitle_position_visible:
            self._x_pct, self._y_pct, self._w_pct, self._h_pct = x_pct, y_pct, w_pct, h_pct
            self._update_sample_subtitle_overlay()
            self.position_changed.emit(x_pct, y_pct, w_pct, h_pct)

    def _update_sample_subtitle_overlay(self) -> None:
        if not hasattr(self, "sampleSubtitleLabel"):
            return
        # When a real frame exists, sample text is painted directly into the
        # pixmap by VideoDisplayComponent. The QLabel overlay is only a fallback
        # for the empty/placeholder state.
        if hasattr(self.component, "current_pixmap") and self.component.current_pixmap is not None:
            self.sampleSubtitleLabel.hide()
            return
        if not self._subtitle_position_visible or self._ocr_edit_enabled:
            self.sampleSubtitleLabel.hide()
            return
        display_w = max(1, self.video_display.width())
        display_h = max(1, self.video_display.height())
        left = getattr(self, "_border_left", 0.0) * display_w
        top = getattr(self, "_border_top", 0.0) * display_h
        video_w = max(1.0, getattr(self, "_scaled_width", 1.0) * display_w)
        video_h = max(1.0, getattr(self, "_scaled_height", 1.0) * display_h)
        box_w = max(70, int(video_w * self._w_pct / 100))
        box_h = max(34, int(video_h * self._h_pct / 100))
        cx = left + video_w * self._x_pct / 100
        cy = top + video_h * self._y_pct / 100
        x = int(max(0, min(display_w - box_w, cx - box_w / 2)))
        y = int(max(0, min(display_h - box_h, cy - box_h / 2)))
        self.sampleSubtitleLabel.setGeometry(x, y, box_w, box_h)
        font_size = max(12, min(28, int(box_h * 0.34)))
        style = self._subtitle_sample_style
        if style:
            font_size = max(10, min(max(10, box_h - 4), int(font_size * max(0.45, min(2.4, getattr(style, "size", 38) / 38)))))
        font = QFont(getattr(style, "font", "Segoe UI") if style else "Segoe UI")
        font.setPixelSize(font_size)
        font.setBold((getattr(style, "style", "outline") if style else "outline") == "bold" or style is None)
        font.setItalic((getattr(style, "style", "") if style else "") == "italic")
        self.sampleSubtitleLabel.setFont(font)
        self.sampleSubtitleLabel.setStyleSheet(self._sample_label_stylesheet())
        self.sampleSubtitleLabel.show()
        self.sampleSubtitleLabel.raise_()

    def _sample_label_stylesheet(self) -> str:
        style = self._subtitle_sample_style
        color = QColor(getattr(style, "color", "#FFFFFF") if style else "#FFFFFF")
        if not color.isValid():
            color = QColor("#FFFFFF")
        if style and getattr(style, "background_enabled", False):
            background = QColor(getattr(style, "background_color", "#000000"))
            if not background.isValid():
                background = QColor("#000000")
            background.setAlphaF(max(0.0, min(1.0, getattr(style, "background_opacity", 60) / 100)))
            padding = max(0, min(20, int(getattr(style, "background_size", 2))))
            background_css = f"rgba({background.red()},{background.green()},{background.blue()},{background.alpha()})"
        elif style:
            padding = 0
            background_css = "transparent"
        else:
            background = QColor(40, 44, 50, 120)
            padding = 2
            background_css = f"rgba({background.red()},{background.green()},{background.blue()},{background.alpha()})"
        return (
            f"color:{color.name().upper()};"
            f"background:{background_css};"
            f"padding:{padding}px;"
            "border:1px dashed rgba(53,215,233,210);"
            "border-radius:2px;"
            "font-weight:900;"
        )

    def _format_time(self, seconds: float) -> str:
        seconds = max(0, int(seconds or 0))
        minutes, seconds = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        if hours:
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return f"{minutes:02d}:{seconds:02d}"

    def _update_time_label(self) -> None:
        current = self.video_slider.value() / max(self._fps, 1)
        total = self._frame_count / max(self._fps, 1)
        self.timeLabel.setText(f"{self._format_time(current)} / {self._format_time(total)}")

    def _set_placeholder(self, text: str) -> None:
        self.video_display.clear()
        self.video_display.setText(text)
        self.video_display.setAlignment(Qt.AlignCenter)
        QTimer.singleShot(0, self._update_sample_subtitle_overlay)


@dataclass
class AutoRenderTask:
    path: str
    config: dict = field(default_factory=dict)
    progress: int = 0
    status: str = "Chờ xử lý"
    srt_path: str = ""
    output_path: str = ""
    error_message: str = ""
    duration_label: str = ""
    resolution_label: str = ""
    thumbnail: QPixmap | None = None


class LocalOCRSubtitleWorker(QObject):
    progress = Signal(int, str)
    finished = Signal(str)
    failed = Signal(str)

    def __init__(
        self,
        video_path: str,
        output_path: str,
        area: tuple[int, int, int, int],
        language_code: str,
        mode: str,
        parent=None,
    ):
        super().__init__(parent)
        self.video_path = video_path
        self.output_path = output_path
        self.area = area
        self.language_code = language_code
        self.mode = mode

    def run(self) -> None:
        old_language = config.language.value
        old_mode = config.mode.value
        try:
            from backend.main import SubtitleExtractor

            config.set(config.language, self.language_code)
            config.set(config.mode, self.mode)
            x, y, w, h = self.area
            extractor = SubtitleExtractor(self.video_path)
            extractor.subtitle_output_path = self.output_path
            extractor.sub_area = SubtitleArea(y, y + h, x, x + w)
            extractor.append_output = lambda *args: self.progress.emit(
                0, " ".join(str(arg) for arg in args)
            )

            def on_progress(_ocr, _frame, total, is_finished, _post=0):
                value = 100 if is_finished else max(1, min(95, int(total)))
                self.progress.emit(value, f"OCR local {value}%")

            extractor.add_progress_listener(on_progress)
            extractor.run()
            if not os.path.isfile(self.output_path) or os.path.getsize(self.output_path) <= 0:
                raise RuntimeError("OCR local không tạo được file SRT.")
            self.finished.emit(self.output_path)
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            try:
                config.set(config.language, old_language)
                config.set(config.mode, old_mode)
            except Exception:
                pass


class AutoRenderInterface(QWidget):
    """Bulk AI subtitle extraction + template render UI."""

    DELTA_GROUP_LABELS = {
        "mode": "Mode, ngôn ngữ & phong cách dịch",
        "subtitle_style": "Kiểu chữ phụ đề",
        "subtitle_position": "Vị trí OCR/phụ đề",
        "template_effects": "Hiệu ứng video / blur / logo / nhạc",
        "render_options": "Tùy chọn render/template",
    }
    MODE_DELTA_KEYS = (
        "mode",
        "mode_label",
        "source_language",
        "source_ocr_code",
        "target_language",
        "translation_style",
        "ocr_mode",
        "ocr_gpu",
        "audio_stream",
        "identify_speakers",
        "include_sound_cues",
    )
    POSITION_DELTA_KEYS = (
        "position_preset",
        "ocr_x_pct",
        "ocr_y_pct",
        "ocr_w_pct",
        "ocr_h_pct",
        "subtitle_x_pct",
        "subtitle_y_pct",
        "subtitle_w_pct",
        "subtitle_h_pct",
        "show_subtitle_position_preview",
    )
    RENDER_DELTA_KEYS = ("use_menu_template", "render_video")
    TEMPLATE_EFFECT_KEYS = (
        "zoom",
        "speed",
        "output_fps",
        "rotation",
        "mute",
        "volume",
        "flip_horizontal",
        "text_overlays",
        "blur_regions",
        "audio_tracks",
        "logo",
        "watermark_text",
        "remove_segments",
        "quality",
        "resolution",
    )

    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.setObjectName("AutoRenderInterface")
        self.setFont(QFont("Segoe UI", 10))
        self._settings = QSettings("ImDsut", "VideoEditor")
        self._tasks: list[AutoRenderTask] = []
        self._menu_state: VideoProjectState | None = None
        self._template_state = VideoProjectState(self)
        self._current_index = -1
        self._current_thread: QThread | None = None
        self._current_worker = None
        self._render_process = QProcess(self)
        self._render_process.setProcessChannelMode(QProcess.MergedChannels)
        self._render_process.readyReadStandardOutput.connect(self._read_render_output)
        self._render_process.finished.connect(self._render_finished)
        self._render_expected_duration = 1.0
        self._session_folder = ""
        self._stop_requested = False
        self._checked_task_paths: set[str] = set()
        self._updating_queue_table = False
        self._subtitle_files: list[str] = []
        self._srt_generation_only = False
        self._ocr_x_pct = 50
        self._ocr_y_pct = 84
        self._ocr_w_pct = 90
        self._ocr_h_pct = 14
        self._ocr_edit_active = False
        self._active_run_rows: set[int] | None = None
        self._translation_rows: list[int] = []
        self._translation_thread: QThread | None = None
        self._translation_worker = None
        self._translation_active_row = -1
        self._autosave_baseline_config: dict = {}
        self._last_delta_groups: dict[str, list[str]] = {}
        self._subtitle_style_mode = "basic"

        self._setup_ui()
        self._connect_ocr_auto_off_controls()
        self._update_mode_state()
        self._reset_autosave_baseline()
        self._save_state_timer = QTimer(self)
        self._save_state_timer.setInterval(650)
        self._save_state_timer.timeout.connect(self._refresh_save_state)
        self._save_state_timer.start()

    def bind_menu_state(self, state: VideoProjectState) -> None:
        self._menu_state = state

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 12)
        root.setSpacing(10)

        self.titleLabel = TitleLabel("Auto Render Video", self)
        self.subtitleLabel = BodyLabel(
            "Dịch và render nhiều video theo cùng một cấu hình: sub, vị trí phụ đề, logo, blur và template Menu.",
            self,
        )
        self.titleLabel.hide()
        self.subtitleLabel.hide()
        self.outputFolderBtn = PushButton("Chọn thư mục lưu")
        self.outputFolderBtn.setObjectName("autoSecondaryButton")
        self.outputFolderBtn.setIcon(FluentIcon.FOLDER)
        self.outputFolderBtn.clicked.connect(self._choose_output_folder)

        dashboard = QGridLayout()
        dashboard.setContentsMargins(0, 0, 0, 0)
        dashboard.setHorizontalSpacing(10)
        dashboard.setVerticalSpacing(10)
        root.addLayout(dashboard, 1)

        self._build_left_config_panel(dashboard)
        self._build_workspace_panel(dashboard)
        dashboard.setColumnStretch(0, 23)
        dashboard.setColumnStretch(1, 44)
        dashboard.setColumnStretch(2, 33)
        dashboard.setColumnMinimumWidth(0, 320)
        dashboard.setColumnMinimumWidth(1, 500)
        dashboard.setColumnMinimumWidth(2, 420)
        dashboard.setRowStretch(0, 66)
        dashboard.setRowStretch(1, 28)

        self._normalize_controls()
        self._update_queue_empty_state()
        self._log("Auto Render sẵn sàng. Có thể thêm video trước, sau đó chọn mode và cấu hình phụ đề.")

    def _build_left_config_panel(self, parent_layout: QGridLayout) -> None:
        left_panel = CardWidget(self)
        left_panel.setObjectName("autoSidePanel")
        left_panel.setMinimumWidth(320)
        left_panel.setMaximumWidth(390)
        left_panel_layout = QVBoxLayout(left_panel)
        left_panel_layout.setContentsMargins(14, 12, 14, 12)
        left_panel_layout.setSpacing(10)
        side_header = QHBoxLayout()
        side_header.setSpacing(8)
        self.leftPanelTitle = QLabel("CẤU HÌNH")
        self.leftPanelTitle.setObjectName("autoSideTitle")
        self.leftPanelChevron = QLabel("⌄")
        self.leftPanelChevron.setObjectName("autoSideChevron")
        self.leftPanelChevron.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        side_header.addWidget(self.leftPanelTitle)
        side_header.addStretch()
        side_header.addWidget(self.leftPanelChevron)
        left_panel_layout.addLayout(side_header)

        left_scroll = QScrollArea(self)
        self.leftScroll = left_scroll
        left_scroll.setWidgetResizable(True)
        left_scroll.setFrameShape(QFrame.NoFrame)
        left_scroll.setObjectName("autoLeftScroll")
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        left = QWidget(self)
        left.setObjectName("autoLeftContent")
        left.setMinimumWidth(0)
        left_scroll.viewport().setObjectName("autoLeftViewport")
        left_scroll.setWidget(left)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(8)

        self._left_sections: list[AutoAccordionSection] = []
        self.dataCard = self._make_left_section(1, "Thiết lập nhận diện", "◎", collapsible=False)
        data_layout = self.dataCard.bodyLayout
        self.modeCombo = StableComboBox(self, visible_items=4, popup_width=280)
        _add_combo_item(self.modeCombo, "--Chọn Mode--", "")
        _add_combo_item(self.modeCombo, "Video OCR (subtitle cứng)", "ocr_local")
        _add_combo_item(self.modeCombo, "AI nhận dạng subtitle cứng", "ai_hardsub")
        _add_combo_item(self.modeCombo, "Audio", "audio")
        self.modeCombo.currentIndexChanged.connect(self._update_mode_state)
        self._add_form_row(data_layout, "Cách lấy sub", self.modeCombo)

        self.sourceLanguageCombo = SearchableComboBox(self)
        self._populate_source_languages()
        self._add_form_row(data_layout, "Ngôn ngữ gốc", self.sourceLanguageCombo)

        self.targetLanguageCombo = SearchableComboBox(self)
        self._populate_target_languages()
        self._add_form_row(data_layout, "Dịch sang", self.targetLanguageCombo)

        self.translationStyleCombo = StableComboBox(self, visible_items=8, popup_width=420)
        for mode in TRANSLATION_MODES:
            self.translationStyleCombo.addItem(mode["label"])
        self._add_form_row(data_layout, "Phong cách dịch", self.translationStyleCombo)

        self.modeStack = QStackedWidget(self)
        self.modeStack.setObjectName("autoInlineModePanel")
        self.modeStack.setMinimumWidth(0)
        self.modeStack.setMinimumHeight(136)
        self.modeStack.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.MinimumExpanding)
        self.lockedPanel = self._panel_message("Vui lòng chọn một chế độ xử lý để bắt đầu cấu hình.")
        self.ocrPanel = self._build_ocr_panel()
        self.aiPanel = self._build_ai_panel()
        self.audioPanel = self._build_audio_panel()
        self.modeStack.addWidget(self.lockedPanel)
        self.modeStack.addWidget(self.ocrPanel)
        self.modeStack.addWidget(self.aiPanel)
        self.modeStack.addWidget(self.audioPanel)
        data_layout.addWidget(self.modeStack)

        self.modeHint = QLabel("")
        self.modeHint.setWordWrap(True)
        self.modeHint.setObjectName("autoHelper")
        data_layout.addWidget(self.modeHint)
        left_layout.addWidget(self.dataCard)
        self._build_subtitle_batch_panel(left_layout)
        self._build_image_speed_section(left_layout)
        self._build_simple_left_section(left_layout, 4, "Che mờ (blur)", "◇")
        self._build_simple_left_section(left_layout, 5, "Nhạc nền", "▤")
        self._template_cards = []
        self._set_left_section(self.subtitleBatchCard)

        left_panel_layout.addWidget(left_scroll, 1)
        self._build_pinned_save_panel(left_panel_layout)
        parent_layout.addWidget(left_panel, 0, 0, 2, 1)

    def _build_workspace_panel(self, parent_layout: QGridLayout) -> None:
        self._build_queue_panel(parent_layout)
        self._build_log_panel(parent_layout)
        self._build_preview_panel(parent_layout)
        self._build_control_panel(parent_layout)

    def _build_pinned_save_panel(self, parent_layout: QVBoxLayout) -> None:
        self.stickySaveCard = CardWidget(self)
        self.stickySaveCard.setObjectName("autoStickySaveCard")
        self.stickySaveCard.setMinimumHeight(142)
        self.stickySaveCard.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        layout = QVBoxLayout(self.stickySaveCard)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        self.deltaStatusLabel = QLabel("Chọn mode trước khi lưu cấu hình.")
        self.deltaStatusLabel.setObjectName("autoHelper")
        self.deltaStatusLabel.setWordWrap(True)
        layout.addWidget(self.deltaStatusLabel)

        apply_row = QGridLayout()
        apply_row.setHorizontalSpacing(8)
        apply_row.setVerticalSpacing(8)
        self.applyCurrentBtn = PushButton("Áp dụng hiện tại")
        self.applySelectedBtn = PushButton("Áp dụng video đã chọn")
        self.applyAllBtn = PrimaryPushButton("Áp dụng tất cả")
        self.applyCurrentBtn.clicked.connect(self._save_current_changes)
        self.applySelectedBtn.clicked.connect(self._open_save_selected_dialog)
        self.applyAllBtn.clicked.connect(self._apply_to_all)
        apply_row.addWidget(self.applyCurrentBtn, 0, 0)
        apply_row.addWidget(self.applySelectedBtn, 0, 1)
        apply_row.addWidget(self.applyAllBtn, 1, 0, 1, 2)
        layout.addLayout(apply_row)
        parent_layout.addWidget(self.stickySaveCard, 0)

    def _make_left_section(
        self,
        number: int,
        title: str,
        icon: str,
        *,
        collapsible: bool = True,
    ) -> AutoAccordionSection:
        section = AutoAccordionSection(number, title, icon, self, collapsible=collapsible)
        section._owner = self
        self._left_sections.append(section)
        return section

    def _set_left_section(self, section_or_key) -> None:
        if isinstance(section_or_key, str):
            target = getattr(self, f"{section_or_key}Section", None)
        else:
            target = section_or_key
        if target not in getattr(self, "_left_sections", []):
            return
        should_expand = not getattr(target, "_expanded", False)
        for section in self._left_sections:
            if not getattr(section, "_collapsible", True):
                section.set_expanded(True)
            elif section is target:
                section.set_expanded(should_expand)
            else:
                section.set_expanded(False)
        self.leftPanelChevron.setText("⌄")

    def _build_simple_left_section(
        self,
        parent_layout: QVBoxLayout,
        number: int,
        title: str,
        icon: str,
    ) -> None:
        section = self._make_left_section(number, title, icon)
        hint = QLabel("Thiết lập chi tiết nằm trong tab Menu và sẽ được kế thừa khi bật template.")
        hint.setObjectName("autoHelper")
        hint.setWordWrap(True)
        section.bodyLayout.addWidget(hint)
        parent_layout.addWidget(section)

    def _make_slider_row(
        self,
        layout: QVBoxLayout,
        title: str,
        minimum: int,
        maximum: int,
        value: int,
        value_text: str,
        callback,
    ) -> QSlider:
        label_row = QHBoxLayout()
        label_row.setSpacing(8)
        label = QLabel(title)
        label.setObjectName("autoMiniTitle")
        value_label = QLabel(value_text)
        value_label.setObjectName("autoSliderValue")
        value_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        label_row.addWidget(label, 1)
        label_row.addWidget(value_label)
        layout.addLayout(label_row)
        slider = QSlider(Qt.Horizontal, self)
        slider.setRange(minimum, maximum)
        slider.setValue(value)

        def changed(new_value: int) -> None:
            text = callback(new_value)
            if text:
                value_label.setText(text)

        slider.valueChanged.connect(changed)
        layout.addWidget(slider)
        return slider

    def _build_image_speed_section(self, parent_layout: QVBoxLayout) -> None:
        self.imageSpeedSection = self._make_left_section(3, "Hình ảnh & tốc độ", "◎")
        body = self.imageSpeedSection.bodyLayout

        group_title = QLabel("Thu phóng")
        group_title.setObjectName("autoMiniTitle")
        body.addWidget(group_title)
        self.zoomModeCombo = StableComboBox(self, visible_items=4, popup_width=220)
        _add_combo_item(self.zoomModeCombo, "Lấp đầy (giữ tỉ lệ)", "cover")
        _add_combo_item(self.zoomModeCombo, "Vừa khung", "contain")
        _add_combo_item(self.zoomModeCombo, "Tùy chỉnh", "custom")
        self._add_form_row(body, "Chế độ", self.zoomModeCombo)
        self.zoomSlider = self._make_slider_row(
            body,
            "Tỉ lệ thu phóng",
            50,
            300,
            100,
            "100%",
            self._set_template_zoom_from_slider,
        )

        self.speedSlider = self._make_slider_row(
            body,
            "Tốc độ phát",
            25,
            300,
            100,
            "1.00x",
            self._set_template_speed_from_slider,
        )

        self.rotationSlider = self._make_slider_row(
            body,
            "Góc xoay",
            -180,
            180,
            0,
            "0°",
            self._set_template_rotation_from_slider,
        )

        self.previewFpsCombo = StableComboBox(self, visible_items=4, popup_width=240)
        _add_combo_item(self.previewFpsCombo, "Giữ FPS gốc (tự động)", 0.0)
        for value in (24, 30, 50, 60):
            _add_combo_item(self.previewFpsCombo, f"{value} FPS", float(value))
        self.previewFpsCombo.currentIndexChanged.connect(
            lambda: self._set_template_preview_fps(self.previewFpsCombo.currentData())
        )
        self._add_form_row(body, "FPS phát", self.previewFpsCombo)

        self.outputFpsCombo = StableComboBox(self, visible_items=5, popup_width=220)
        _add_combo_item(self.outputFpsCombo, "Giữ FPS gốc", 0.0)
        for value in (24, 25, 30, 50, 60):
            _add_combo_item(self.outputFpsCombo, f"{value} FPS", float(value))
        self.outputFpsCombo.currentIndexChanged.connect(
            lambda: self._set_template_output_fps(self.outputFpsCombo.currentData())
        )
        self._add_form_row(body, "FPS xuất", self.outputFpsCombo)

        self.volumeSlider = self._make_slider_row(
            body,
            "Âm lượng",
            0,
            150,
            100,
            "100%",
            self._set_template_volume_from_slider,
        )
        self.muteCheck = CheckBox("Tắt tiếng", self)
        self.muteCheck.toggled.connect(self._set_template_mute)
        body.addWidget(self.muteCheck)
        parent_layout.addWidget(self.imageSpeedSection)

    def _set_template_zoom_from_slider(self, value: int) -> str:
        self._template_state.zoom = value / 100.0
        self._template_state.state_changed.emit()
        self._refresh_save_state()
        return f"{value}%"

    def _set_template_speed_from_slider(self, value: int) -> str:
        speed = value / 100.0
        self._template_state.speed = speed
        self._template_state.state_changed.emit()
        self._refresh_save_state()
        return f"{speed:.2f}x"

    def _set_template_rotation_from_slider(self, value: int) -> str:
        self._template_state.rotation = int(value)
        self._template_state.state_changed.emit()
        self._refresh_save_state()
        return f"{value}°"

    def _set_template_preview_fps(self, value: float) -> None:
        self._template_state.preview_fps = float(value or 0.0)
        self._template_state.state_changed.emit()
        self._refresh_save_state()

    def _set_template_output_fps(self, value: float) -> None:
        self._template_state.output_fps = float(value or 0.0)
        self._template_state.state_changed.emit()
        self._refresh_save_state()

    def _set_template_volume_from_slider(self, value: int) -> str:
        self._template_state.volume = value / 100.0
        self._template_state.state_changed.emit()
        self._refresh_save_state()
        return f"{value}%"

    def _set_template_mute(self, checked: bool) -> None:
        self._template_state.mute = bool(checked)
        self._template_state.state_changed.emit()
        self._refresh_save_state()

    def _build_visible_subtitle_control(self, config_layout: QVBoxLayout) -> None:
        card = QFrame(self)
        card.setObjectName("autoSubtitleControlCard")
        card.setAttribute(Qt.WA_StyledBackground, True)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        style_label = QLabel("Kiểu subtitle")
        style_label.setObjectName("autoMiniTitle")
        layout.addWidget(style_label)
        style_row = QHBoxLayout()
        style_row.setSpacing(8)
        self.basicSubtitleStyleBtn = PushButton("Kiểu cơ bản", self)
        self.basicSubtitleStyleBtn.setObjectName("autoTinyActiveButton")
        self.advancedSubtitleStyleBtn = PushButton("Kiểu nâng cao", self)
        self.advancedSubtitleStyleBtn.setObjectName("autoTinyButton")
        self.basicSubtitleStyleBtn.clicked.connect(lambda: self._set_subtitle_style_mode("basic"))
        self.advancedSubtitleStyleBtn.clicked.connect(lambda: self._set_subtitle_style_mode("advanced"))
        style_row.addWidget(self.basicSubtitleStyleBtn)
        style_row.addWidget(self.advancedSubtitleStyleBtn)
        layout.addLayout(style_row)

        self.subtitlePositionPreviewCheck = CheckBox("Hiển thị vị trí phụ đề render", self)
        self.subtitlePositionPreviewCheck.setChecked(False)
        self.subtitlePositionPreviewCheck.toggled.connect(self._subtitle_position_preview_changed)
        layout.addWidget(self.subtitlePositionPreviewCheck)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        self.batchSubtitlePositionBtn = PushButton("Vị trí phụ đề")
        self.batchSubtitlePositionBtn.setObjectName("autoSubtitleControlButton")
        self.batchSubtitlePositionBtn.setIcon(FluentIcon.EDIT)
        self.batchSubtitlePositionBtn.clicked.connect(self._open_batch_subtitle_dialog)
        title_row.addWidget(self.batchSubtitlePositionBtn, 1)
        layout.addLayout(title_row)

        hint = QLabel("Chỉnh vị trí/style phụ đề render sau khi đã có SRT. Không phải vùng OCR.")
        hint.setObjectName("autoHelper")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        config_layout.addWidget(card)

    def _build_subtitle_batch_panel(self, config_layout: QVBoxLayout) -> None:
        self.subtitleBatchCard = self._make_left_section(2, "Chữ & phụ đề", "T")
        subtitle_layout = self.subtitleBatchCard.bodyLayout
        self.subtitleBatchStatus = QLabel(
            "Chưa nhập phụ đề. Có thể nhập SRT/TXT hoặc để OCR/AI tạo SRT khi chạy."
        )
        self.subtitleBatchStatus.setObjectName("autoHelper")
        self.subtitleBatchStatus.setWordWrap(True)
        subtitle_layout.addWidget(self.subtitleBatchStatus)

        self.subtitleDropZone = QFrame(self)
        self.subtitleDropZone.setObjectName("autoSubtitleImportBox")
        self.subtitleDropZone.setMinimumHeight(76)
        self.subtitleDropZone.setMaximumHeight(112)
        drop_layout = QVBoxLayout(self.subtitleDropZone)
        drop_layout.setContentsMargins(10, 8, 10, 8)
        drop_layout.setSpacing(6)
        drop_title = QLabel("Kéo thả file SRT/TXT vào đây")
        drop_title.setObjectName("autoDropTitle")
        drop_title.setAlignment(Qt.AlignCenter)
        drop_sub = QLabel("hoặc nhập thủ công bằng nút bên dưới")
        drop_sub.setObjectName("autoHelper")
        drop_sub.setAlignment(Qt.AlignCenter)
        drop_title.hide()
        drop_sub.hide()
        drop_buttons = QHBoxLayout()
        drop_buttons.setSpacing(8)
        self.importSubtitleBtn = PushButton("Nhập SRT/TXT")
        self.importSubtitleBtn.setIcon(FluentIcon.FOLDER)
        self.importSubtitleFolderBtn = PushButton("Chọn thư mục")
        self.importSubtitleFolderBtn.setIcon(FluentIcon.FOLDER)
        self.importSubtitleBtn.clicked.connect(self._import_subtitle_files)
        self.importSubtitleFolderBtn.clicked.connect(self._import_subtitle_folder)
        drop_buttons.addWidget(self.importSubtitleBtn)
        drop_buttons.addWidget(self.importSubtitleFolderBtn)
        drop_buttons.setStretch(0, 1)
        drop_buttons.setStretch(1, 1)
        drop_layout.addLayout(drop_buttons)
        subtitle_layout.addWidget(self.subtitleDropZone)

        self._build_visible_subtitle_control(subtitle_layout)

        self.subtitleStateHolder = QWidget(self.subtitleBatchCard)
        self.subtitleStateHolder.setObjectName("autoSubtitleState")
        self.subtitleStateHolder.setVisible(True)
        state_layout = QVBoxLayout(self.subtitleStateHolder)
        state_layout.setContentsMargins(0, 0, 0, 0)
        state_layout.setSpacing(8)
        subtitle_layout.addWidget(self.subtitleStateHolder)

        inline_style_title = QLabel("Kiểu phụ đề (áp dụng cho tất cả)")
        inline_style_title.setObjectName("autoSectionTitle")
        state_layout.addWidget(inline_style_title)
        self.inlineFontCombo = StableComboBox(self, visible_items=10, popup_width=260)
        installed_fonts = set(QFontDatabase.families())
        inline_fonts = [font for font in FAVORITE_FONTS if font in installed_fonts] or FAVORITE_FONTS[:8]
        self.inlineFontCombo.addItems(inline_fonts)
        self.inlineFontCombo.setCurrentText(self._template_state.subtitle_style.font)
        self.inlineFontCombo.currentTextChanged.connect(self._sync_inline_subtitle_style)
        self._add_form_row(state_layout, "Font", self.inlineFontCombo)
        inline_size_row = QHBoxLayout()
        inline_size_row.setSpacing(8)
        inline_size_row.addWidget(QLabel("Cỡ chữ"))
        self.inlineSizeSpin = QSpinBox(self)
        self.inlineSizeSpin.setRange(8, 160)
        self.inlineSizeSpin.setValue(self._template_state.subtitle_style.size)
        self.inlineSizeSpin.valueChanged.connect(self._sync_inline_subtitle_style)
        self.inlineSizeSpin.setFixedWidth(112)
        inline_size_row.addWidget(self.inlineSizeSpin, 1)
        self.inlineTextColorBtn = AutoColorField("#FFFFFF", self)
        self.inlineTextColorBtn.setMinimumWidth(126)
        self._set_color_button(self.inlineTextColorBtn, self._template_state.subtitle_style.color)
        self.inlineTextColorBtn.clicked.connect(
            lambda: (self._choose_button_color(self.inlineTextColorBtn), self._sync_inline_subtitle_style())
        )
        inline_size_row.addWidget(self.inlineTextColorBtn, 1)
        state_layout.addLayout(inline_size_row)
        self.inlineStyleCombo = StableComboBox(self, visible_items=5, popup_width=240)
        for label, value in (
            ("Viền + Nền", "outline"),
            ("Thường", "normal"),
            ("Đậm", "bold"),
            ("Đổ bóng", "shadow"),
        ):
            self.inlineStyleCombo.addItem(label, value)
        style_index = self.inlineStyleCombo.findData(self._template_state.subtitle_style.style)
        self.inlineStyleCombo.setCurrentIndex(max(0, style_index))
        self.inlineStyleCombo.currentIndexChanged.connect(self._sync_inline_subtitle_style)
        self._add_form_row(state_layout, "Hiển thị", self.inlineStyleCombo)
        bg_row = QHBoxLayout()
        bg_row.setSpacing(8)
        self.inlineBackgroundCheck = CheckBox("Bật nền chữ", self)
        self.inlineBackgroundCheck.setChecked(self._template_state.subtitle_style.background_enabled)
        self.inlineBackgroundCheck.toggled.connect(self._sync_inline_subtitle_style)
        self.inlineBgColorBtn = AutoColorField("#000000", self)
        self.inlineBgColorBtn.setMinimumWidth(126)
        self._set_color_button(self.inlineBgColorBtn, self._template_state.subtitle_style.background_color)
        self.inlineBgColorBtn.clicked.connect(
            lambda: (self._choose_button_color(self.inlineBgColorBtn), self._sync_inline_subtitle_style())
        )
        bg_row.addWidget(self.inlineBackgroundCheck)
        bg_row.addWidget(self.inlineBgColorBtn, 1)
        state_layout.addLayout(bg_row)
        opacity_row = QHBoxLayout()
        opacity_row.setSpacing(8)
        opacity_row.addWidget(QLabel("Độ mờ nền"))
        self.inlineOpacityValue = QLabel(f"{self._template_state.subtitle_style.background_opacity}%")
        self.inlineOpacityValue.setObjectName("autoSliderValue")
        self.inlineOpacityValue.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.inlineOpacitySlider = QSlider(Qt.Horizontal, self)
        self.inlineOpacitySlider.setRange(0, 100)
        self.inlineOpacitySlider.setValue(self._template_state.subtitle_style.background_opacity)
        self.inlineOpacitySlider.valueChanged.connect(self._background_opacity_changed)
        opacity_row.addWidget(self.inlineOpacitySlider, 1)
        opacity_row.addWidget(self.inlineOpacityValue)
        state_layout.addLayout(opacity_row)
        
        size_row = QHBoxLayout()
        size_row.setSpacing(8)
        size_row.addWidget(QLabel("Đệm nền"))
        bg_size_value = max(0, min(20, int(getattr(self._template_state.subtitle_style, "background_size", 2))))
        self.inlineBgSizeValue = QLabel(f"{bg_size_value}px")
        self.inlineBgSizeValue.setObjectName("autoSliderValue")
        self.inlineBgSizeValue.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.inlineBgSizeSlider = QSlider(Qt.Horizontal, self)
        self.inlineBgSizeSlider.setRange(0, 20)
        self.inlineBgSizeSlider.setValue(bg_size_value)
        self.inlineBgSizeSlider.valueChanged.connect(self._background_size_changed)
        size_row.addWidget(self.inlineBgSizeSlider, 1)
        size_row.addWidget(self.inlineBgSizeValue)
        state_layout.addLayout(size_row)

        self.positionPresetCombo = StableComboBox(self, visible_items=4, popup_width=260)
        _add_combo_item(self.positionPresetCombo, "Dưới cùng an toàn", "bottom")
        _add_combo_item(self.positionPresetCombo, "Giữa màn hình", "center")
        _add_combo_item(self.positionPresetCombo, "Trên cùng", "top")
        _add_combo_item(self.positionPresetCombo, "Tùy chỉnh", "custom")
        self.positionPresetCombo.currentIndexChanged.connect(self._position_preset_changed)
        self.subtitleGeometryHolder = QWidget(self.subtitleBatchCard)
        self.subtitleGeometryHolder.setVisible(False)
        geometry_layout = QVBoxLayout(self.subtitleGeometryHolder)
        geometry_layout.setContentsMargins(0, 0, 0, 0)
        geometry_layout.setSpacing(0)
        self._add_form_row(geometry_layout, "Preset", self.positionPresetCombo)
        self.subtitleX = QSpinBox(self)
        self.subtitleX.setRange(0, 100)
        self.subtitleX.setSuffix("%")
        self.subtitleX.setValue(50)
        self.subtitleY = QSpinBox(self)
        self.subtitleY.setRange(0, 100)
        self.subtitleY.setSuffix("%")
        self.subtitleY.setValue(90)
        self.subtitleW = QSpinBox(self)
        self.subtitleW.setRange(10, 100)
        self.subtitleW.setSuffix("%")
        self.subtitleW.setValue(90)
        self.subtitleH = QSpinBox(self)
        self.subtitleH.setRange(5, 60)
        self.subtitleH.setSuffix("%")
        self.subtitleH.setValue(18)
        for spin in (self.subtitleX, self.subtitleY, self.subtitleW, self.subtitleH):
            spin.valueChanged.connect(self._position_values_changed)
        pos_grid = QGridLayout()
        pos_grid.setHorizontalSpacing(8)
        pos_grid.setVerticalSpacing(8)
        pos_grid.addWidget(QLabel("X"), 0, 0)
        pos_grid.addWidget(self.subtitleX, 0, 1)
        pos_grid.addWidget(QLabel("Y"), 0, 2)
        pos_grid.addWidget(self.subtitleY, 0, 3)
        pos_grid.addWidget(QLabel("W"), 1, 0)
        pos_grid.addWidget(self.subtitleW, 1, 1)
        pos_grid.addWidget(QLabel("H"), 1, 2)
        pos_grid.addWidget(self.subtitleH, 1, 3)
        pos_grid.setColumnStretch(1, 1)
        pos_grid.setColumnStretch(3, 1)
        geometry_layout.addLayout(pos_grid)
        state_layout.addWidget(self.subtitleGeometryHolder)

        outline_row = QHBoxLayout()
        outline_row.setSpacing(8)
        self.inlineOutlineLabel = QLabel("Viền")
        outline_row.addWidget(self.inlineOutlineLabel)
        self.inlineOutlineCheck = CheckBox("", self)
        self.inlineOutlineCheck.setChecked(True)
        self.inlineOutlineCheck.toggled.connect(self._sync_inline_subtitle_style)
        self.inlineOutlineSize = StableComboBox(self, visible_items=4, popup_width=110)
        for label in ("1 px", "2 px", "3 px", "4 px"):
            self.inlineOutlineSize.addItem(label)
        self.inlineOutlineSize.setCurrentText("2 px")
        self.inlineOutlineSize.currentIndexChanged.connect(self._sync_inline_subtitle_style)
        self.inlineOutlineColor = AutoColorField("#000000", self)
        self.inlineOutlineColor.clicked.connect(
            lambda: (self._choose_button_color(self.inlineOutlineColor), self._sync_inline_subtitle_style())
        )
        self.inlineOutlineSize.setFixedWidth(88)
        self.inlineOutlineColor.setMinimumWidth(112)
        outline_row.addWidget(self.inlineOutlineCheck)
        outline_row.addWidget(self.inlineOutlineSize)
        outline_row.addWidget(self.inlineOutlineColor)
        state_layout.addLayout(outline_row)

        shadow_row = QHBoxLayout()
        shadow_row.setSpacing(8)
        self.inlineShadowLabel = QLabel("Đổ bóng")
        shadow_row.addWidget(self.inlineShadowLabel)
        self.inlineShadowCheck = CheckBox("", self)
        self.inlineShadowCheck.toggled.connect(self._sync_inline_subtitle_style)
        self.inlineShadowSize = StableComboBox(self, visible_items=4, popup_width=110)
        for label in ("2 px", "4 px", "6 px", "8 px"):
            self.inlineShadowSize.addItem(label)
        self.inlineShadowSize.setCurrentText("4 px")
        self.inlineShadowSize.currentIndexChanged.connect(self._sync_inline_subtitle_style)
        self.inlineShadowColor = AutoColorField("#000000", self)
        self.inlineShadowColor.clicked.connect(
            lambda: (self._choose_button_color(self.inlineShadowColor), self._sync_inline_subtitle_style())
        )
        self.inlineShadowSize.setFixedWidth(88)
        self.inlineShadowColor.setMinimumWidth(112)
        shadow_row.addWidget(self.inlineShadowCheck)
        shadow_row.addWidget(self.inlineShadowSize)
        shadow_row.addWidget(self.inlineShadowColor)
        state_layout.addLayout(shadow_row)

        self._set_subtitle_style_mode("basic", update_style=False)
        config_layout.addWidget(self.subtitleBatchCard)
        self.subtitleBatchCard.setVisible(True)

    def _build_queue_panel(self, parent_layout: QGridLayout) -> None:
        queue_card, queue_layout = self._create_card(
            "4. Hàng video",
            "Mỗi dòng giữ cấu hình riêng. Nút mở file chỉ bật khi có output thật.",
        )
        queue_card.setMinimumWidth(0)
        queue_actions = QHBoxLayout()
        queue_actions.setSpacing(8)
        self.addVideosBtn = PushButton("Thêm video")
        self.addVideosBtn.setObjectName("autoAddButton")
        self.addVideosBtn.setIcon(QIcon())
        self.addVideosBtn.setText("+  Thêm video")
        self.addFolderBtn = PushButton("Thêm thư mục")
        self.addFolderBtn.setObjectName("autoSecondaryButton")
        self.addFolderBtn.setIcon(QIcon())
        self.addFolderBtn.setText("+  Thêm thư mục")
        self.removeSelectedBtn = PushButton("Xóa")
        self.removeSelectedBtn.setObjectName("autoDangerButton")
        self.removeSelectedBtn.setIcon(QIcon())
        self.removeSelectedBtn.setText("Xóa")
        self.clearSelectedBtn = PushButton("Xóa đã chọn")
        self.clearSelectedBtn.setObjectName("autoDangerButton")
        self.clearSelectedBtn.setIcon(QIcon())
        self.clearSelectedBtn.setText("Xóa đã chọn")
        self.refreshQueueBtn = PushButton("Làm mới")
        self.refreshQueueBtn.setObjectName("autoSecondaryButton")
        self.refreshQueueBtn.setIcon(QIcon())
        self.refreshQueueBtn.setText("Làm mới")
        self.addVideosBtn.clicked.connect(self._add_videos)
        self.addFolderBtn.clicked.connect(self._add_folder)
        self.removeSelectedBtn.clicked.connect(self._remove_selected)
        self.clearSelectedBtn.clicked.connect(self._remove_selected)
        self.refreshQueueBtn.clicked.connect(self._refresh_failed_rows)
        self.bulkActionCombo = StableComboBox(self, visible_items=8, popup_width=260)
        self.bulkActionCombo.setObjectName("autoBulkActionCombo")
        for label, value in (
            ("Hành động hàng loạt", ""),
            ("Gán SRT theo tên", "assign_by_name"),
            ("Gán SRT theo thứ tự", "assign_by_order"),
            ("Gán SRT dòng hiện tại", "assign_current"),
            ("Dịch dòng hiện tại", "translate_current"),
            ("Dịch dòng chọn", "translate_selected"),
            ("Dịch tất cả", "translate_all"),
            ("Tạo SRT thiếu", "generate_missing"),
            ("Áp dụng template", "apply_template"),
        ):
            self.bulkActionCombo.addItem(label, value)
        self.bulkActionCombo.currentIndexChanged.connect(self._bulk_action_changed)
        for button, width in (
            (self.addVideosBtn, 104),
            (self.addFolderBtn, 112),
            (self.removeSelectedBtn, 58),
            (self.clearSelectedBtn, 102),
            (self.refreshQueueBtn, 86),
        ):
            button.setMinimumWidth(width)
            button.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            button.setToolTip(button.text())
        self.bulkActionCombo.setMinimumWidth(150)
        self.bulkActionCombo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        queue_actions.addWidget(self.addVideosBtn)
        queue_actions.addWidget(self.addFolderBtn)
        queue_actions.addWidget(self.removeSelectedBtn)
        queue_actions.addWidget(self.clearSelectedBtn)
        queue_actions.addWidget(self.refreshQueueBtn)
        queue_actions.addWidget(self.bulkActionCombo)
        queue_actions.addStretch()
        queue_layout.addLayout(queue_actions)
        self.queueMetaLabel = QLabel("Tổng: 0 video        Thời lượng: 00:00:00")
        self.queueMetaLabel.setObjectName("autoHelper")
        self.queueMetaLabel.setWordWrap(True)
        queue_layout.addWidget(self.queueMetaLabel)
        self.queueTable = QTableWidget(0, 9, self)
        self.queueTable.setObjectName("autoQueueTable")
        self.queueTable.setHorizontalHeaderLabels(
            ["", "#", "Video", "SRT/TXT", "Chế độ", "Ghép phụ đề", "Output", "Tiến độ", "Thao tác"]
        )
        self.selectAllHeaderItem = QTableWidgetItem("")
        self.selectAllHeaderItem.setTextAlignment(Qt.AlignCenter)
        self.queueTable.setHorizontalHeaderItem(0, self.selectAllHeaderItem)
        queue_header = self.queueTable.horizontalHeader()
        queue_header.setMinimumSectionSize(34)
        queue_header.setStretchLastSection(False)
        queue_header.sectionClicked.connect(self._queue_header_clicked)
        queue_header.sectionResized.connect(lambda *_: self._position_select_all_header_checkbox())
        queue_header.setSectionResizeMode(2, QHeaderView.Stretch)
        for col, width in (
            (0, 32),
            (1, 32),
            (3, 94),
            (4, 88),
            (5, 94),
            (6, 96),
            (7, 122),
            (8, 66),
        ):
            queue_header.setSectionResizeMode(col, QHeaderView.Fixed)
            self.queueTable.setColumnWidth(col, width)
        self.queueTable.setAlternatingRowColors(False)
        self.queueTable.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.queueTable.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.queueTable.setWordWrap(True)
        self.queueTable.verticalHeader().setDefaultSectionSize(84)
        self.queueTable.verticalHeader().setVisible(False)
        self.queueTable.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.queueTable.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.queueTable.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.queueTable.itemSelectionChanged.connect(self._queue_selection_changed)
        self.queueTable.itemChanged.connect(self._queue_item_changed)
        self._syncing_select_all_header = False
        self.selectAllHeaderCheck = CheckBox("", queue_header)
        self.selectAllHeaderCheck.setObjectName("autoHeaderSelectAll")
        self.selectAllHeaderCheck.setToolTip("Chọn / bỏ chọn tất cả video trong hàng")
        self.selectAllHeaderCheck.setTristate(True)
        self.selectAllHeaderCheck.setFixedSize(22, 22)
        self.selectAllHeaderCheck.setEnabled(False)
        self.selectAllHeaderCheck.stateChanged.connect(self._select_all_header_changed)
        self._position_select_all_header_checkbox()
        queue_layout.addWidget(self.queueTable, 1)
        self.queueEmptyLabel = QLabel(
            "Chưa có video trong hàng đợi.\nThêm video hoặc thư mục, sau đó chọn mode và áp dụng cấu hình.",
            self.queueTable.viewport(),
        )
        self.queueEmptyLabel.setObjectName("autoQueueEmpty")
        self.queueEmptyLabel.setAlignment(Qt.AlignCenter)
        self.queueEmptyLabel.setWordWrap(True)
        self.queueEmptyLabel.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.queueTable.viewport().installEventFilter(self)
        self.queueEmptyLabel.hide()
        self.summaryRow = QHBoxLayout()
        self.summaryRow.setSpacing(8)
        self.summaryRow.setContentsMargins(8, 6, 8, 2)
        self.totalPill = self._make_summary_pill("Tổng", "0", "muted")
        self.donePill = self._make_summary_pill("Hoàn thành", "0", "success")
        self.runningPill = self._make_summary_pill("Đang chạy", "0", "accent")
        self.pausedPill = self._make_summary_pill("Dừng", "0", "warning")
        self.failedPill = self._make_summary_pill("Lỗi", "0", "danger")
        for pill in (self.totalPill, self.donePill, self.runningPill, self.pausedPill, self.failedPill):
            self.summaryRow.addWidget(pill, 1)
        queue_layout.addLayout(self.summaryRow)
        parent_layout.addWidget(queue_card, 0, 1)

    def _build_preview_panel(self, parent_layout: QGridLayout) -> None:
        preview_card, preview_layout = self._create_card(
            "5. Preview template",
            "Khung 16:9 để kiểm tra vị trí phụ đề và cấu hình trước khi chạy hàng loạt.",
        )
        preview_card.setMinimumWidth(480)
        preview_controls = QHBoxLayout()
        self.templateCheck = CheckBox("Kế thừa template từ tab Menu", self)
        self.templateCheck.setChecked(False)
        self.renderVideoCheck = CheckBox("Render video sau khi tạo SRT", self)
        self.renderVideoCheck.setChecked(True)
        self.ocrEditBtn = PushButton("OCR", self)
        self.ocrEditBtn.setObjectName("autoTinyButton")
        self.ocrEditBtn.setCheckable(True)
        self.ocrEditBtn.setFixedWidth(58)
        self.ocrEditBtn.clicked.connect(lambda checked=False: self._set_ocr_edit_mode(bool(checked)))
        preview_controls.addWidget(self.templateCheck)
        preview_controls.addWidget(self.renderVideoCheck)
        preview_controls.addStretch()
        preview_controls.addWidget(self.ocrEditBtn)
        preview_layout.addLayout(preview_controls)
        self.previewFrame = AutoRenderVideoPreview(self)
        self.previewFrame.setMinimumHeight(360)
        ocr_region = self._default_ocr_region()
        self.previewFrame.set_ocr_region(
            ocr_region["ocr_x_pct"],
            ocr_region["ocr_y_pct"],
            ocr_region["ocr_w_pct"],
            ocr_region["ocr_h_pct"],
        )
        self.previewFrame.set_subtitle_position_visible(False)
        self.previewFrame.set_subtitle_style(self._template_state.subtitle_style)
        self.previewFrame.position_changed.connect(self._preview_position_changed)
        self.previewFrame.ocr_position_changed.connect(self._ocr_position_changed)
        preview_layout.addWidget(self.previewFrame, 1)
        parent_layout.addWidget(preview_card, 0, 2)

    def _build_log_panel(self, parent_layout: QGridLayout) -> None:
        log_card = CardWidget(self)
        log_card.setObjectName("autoCard")
        log_card.setMinimumWidth(0)
        log_layout = QVBoxLayout(log_card)
        log_layout.setContentsMargins(14, 12, 14, 12)
        log_layout.setSpacing(8)
        title_row = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title = QLabel("Nhật ký")
        title.setObjectName("autoSectionTitle")
        title.setFont(QFont("Segoe UI", 10, QFont.Bold))
        hint = QLabel("Log thân thiện, chỉ giữ thông tin cần thiết.")
        hint.setObjectName("autoSectionHint")
        title_box.addWidget(title)
        title_box.addWidget(hint)
        self.clearLogBtn = PushButton("Xóa log", self)
        self.clearLogBtn.setIcon(FluentIcon.DELETE)
        self.clearLogBtn.setObjectName("autoSecondaryButton")
        self.clearLogBtn.clicked.connect(self._clear_log)
        title_row.addLayout(title_box, 1)
        title_row.addWidget(self.clearLogBtn)
        log_layout.addLayout(title_row)
        self.logArea = QPlainTextEdit(self)
        self.logArea.setObjectName("autoLogArea")
        self.logArea.setReadOnly(True)
        self.logArea.setPlaceholderText(
            "Chưa có nhật ký. Khi chạy hàng đợi, các bước quan trọng sẽ xuất hiện ở đây."
        )
        self.logArea.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.logArea.setMinimumHeight(145)
        log_layout.addWidget(self.logArea, 1)
        parent_layout.addWidget(log_card, 1, 1)

    def _build_control_panel(self, parent_layout: QGridLayout) -> None:
        actions_card, actions_layout = self._create_card(
            "Điều khiển",
            "Chạy tuần tự để tránh quá quota/API và tránh khóa UI.",
        )
        actions_body = QHBoxLayout()
        actions_body.setSpacing(14)
        actions_left = QVBoxLayout()
        actions_left.setSpacing(8)
        actions_right = QVBoxLayout()
        actions_right.setSpacing(7)
        self.progressBar = ProgressBar(self)
        self.progressBar.setValue(0)
        actions_left.addWidget(self.progressBar)
        self.startBtn = PrimaryPushButton("Chạy hàng đợi")
        self.startBtn.setObjectName("autoRunButton")
        self.startBtn.setIcon(FluentIcon.PLAY)
        self.stopBtn = PushButton("Dừng an toàn")
        self.stopBtn.setObjectName("autoStopButton")
        self.stopBtn.setIcon(FluentIcon.CLOSE)
        self.stopBtn.setEnabled(False)
        self.startBtn.clicked.connect(self._start_queue)
        self.stopBtn.clicked.connect(self._stop_queue)
        actions_left.addWidget(self.startBtn)
        actions_left.addWidget(self.stopBtn)
        self.openFolderBtn = PushButton("Mở thư mục batch")
        self.openFolderBtn.setObjectName("autoSecondaryButton")
        self.openFolderBtn.setIcon(FluentIcon.FOLDER)
        self.openFolderBtn.clicked.connect(self._open_session_folder)
        actions_left.addWidget(self.outputFolderBtn)
        actions_left.addWidget(self.openFolderBtn)
        scope_title = QLabel("Phạm vi áp dụng")
        scope_title.setObjectName("autoSectionTitle")
        scope_title.setWordWrap(True)
        actions_right.addWidget(scope_title)
        self.scopeGroup = QButtonGroup(self)
        self.scopeGroup.setExclusive(True)
        self.scopeCurrentCheck = QRadioButton("Hiện tại", self)
        self.scopeSelectedCheck = QRadioButton("Đã chọn", self)
        self.scopeAllCheck = QRadioButton("Tất cả", self)
        for button in (self.scopeCurrentCheck, self.scopeSelectedCheck, self.scopeAllCheck):
            self.scopeGroup.addButton(button)
        self.scopeCurrentCheck.setToolTip("Chỉ chạy hoặc áp dụng cho video đang chọn.")
        self.scopeSelectedCheck.setToolTip("Chỉ chạy hoặc áp dụng cho các video đã tick/chọn.")
        self.scopeAllCheck.setToolTip("Chạy hoặc áp dụng cho toàn bộ hàng video.")
        self.scopeSelectedCheck.setChecked(True)
        self.scopeCurrentCheck.clicked.connect(lambda checked: self._set_scope_mode("current" if checked else "selected"))
        self.scopeSelectedCheck.clicked.connect(lambda checked: self._set_scope_mode("selected" if checked else "all"))
        self.scopeAllCheck.clicked.connect(lambda checked: self._set_scope_mode("all" if checked else "selected"))
        for widget in (self.scopeCurrentCheck, self.scopeSelectedCheck, self.scopeAllCheck):
            actions_right.addWidget(widget)
        after_title = QLabel("Sau khi hoàn tất")
        after_title.setObjectName("autoSectionTitle")
        after_title.setWordWrap(True)
        actions_right.addWidget(after_title)
        self.afterOpenFolderCheck = CheckBox("Mở output", self)
        self.afterNotifyCheck = CheckBox("Nhắc xong", self)
        self.afterOpenFolderCheck.setToolTip("Tự mở thư mục output khi hoàn tất.")
        self.afterNotifyCheck.setToolTip("Hiển thị thông báo khi hoàn tất.")
        self.afterOpenFolderCheck.setChecked(True)
        self.afterNotifyCheck.setChecked(True)
        actions_right.addWidget(self.afterOpenFolderCheck)
        actions_right.addWidget(self.afterNotifyCheck)
        actions_right.addStretch()
        actions_body.addLayout(actions_left, 6)
        actions_body.addLayout(actions_right, 5)
        actions_layout.addLayout(actions_body, 1)
        parent_layout.addWidget(actions_card, 1, 2)

    def _create_card(self, title: str, hint: str) -> tuple[CardWidget, QVBoxLayout]:
        card = CardWidget(self)
        card.setObjectName("autoCard")
        card.setMinimumWidth(0)
        card.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(9)
        title_label = QLabel(title)
        title_label.setObjectName("autoSectionTitle")
        title_label.setFont(QFont("Segoe UI", 10, QFont.Bold))
        title_label.setWordWrap(True)
        title_label.setMinimumWidth(0)
        title_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        hint_label = QLabel(hint)
        hint_label.setObjectName("autoSectionHint")
        hint_label.setWordWrap(True)
        hint_label.setMinimumWidth(0)
        hint_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addWidget(title_label)
        layout.addWidget(hint_label)
        return card, layout

    def _make_summary_pill(self, label: str, value: str, tone: str) -> QLabel:
        pill = QLabel(f"{label}\n{value}")
        pill.setObjectName(f"autoSummaryPill_{tone}")
        pill.setAttribute(Qt.WA_StyledBackground, True)
        pill.setAlignment(Qt.AlignCenter)
        pill.setMinimumHeight(44)
        pill.setMinimumWidth(0)
        pill.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        pill.setToolTip(label)
        return pill

    @staticmethod
    def _set_summary_pill(pill: QLabel, label: str, value: int) -> None:
        pill.setText(f"{label}\n{value}")

    def _update_summary(self) -> None:
        if not hasattr(self, "totalPill"):
            return
        total = len(self._tasks)
        done = sum(1 for task in self._tasks if task.status == "Hoàn thành")
        failed = sum(1 for task in self._tasks if task.status == "Thất bại")
        paused = sum(1 for task in self._tasks if task.status == "Đã dừng")
        running = sum(
            1
            for task in self._tasks
            if task.status in {"Đang xử lý", "Đang render"}
        )
        self._set_summary_pill(self.totalPill, "Tổng", total)
        self._set_summary_pill(self.donePill, "Hoàn thành", done)
        self._set_summary_pill(self.runningPill, "Đang chạy", running)
        self._set_summary_pill(self.pausedPill, "Dừng", paused)
        self._set_summary_pill(self.failedPill, "Lỗi", failed)

    @staticmethod
    def _status_tone(status: str) -> str:
        if status in {"Hoàn thành", "Đã có SRT"}:
            return "success"
        if status in {"Thất bại"}:
            return "danger"
        if status in {"Đang xử lý", "Đang render", "Đang dịch"}:
            return "accent"
        if status in {"Đã dừng", "Chưa cấu hình", "Chưa chọn mode", "Chờ SRT"}:
            return "warning"
        return "muted"

    def _make_status_widget(self, status: str) -> QLabel:
        label = QLabel(f"●  {status}")
        label.setObjectName(f"autoStatusPill_{self._status_tone(status)}")
        label.setAlignment(Qt.AlignCenter)
        label.setMinimumHeight(28)
        return label

    def _make_progress_widget(self, progress: int) -> QWidget:
        holder = QWidget(self)
        holder.setObjectName("autoProgressCell")
        layout = QHBoxLayout(holder)
        layout.setContentsMargins(4, 0, 4, 0)
        layout.setSpacing(8)
        bar = ProgressBar(holder)
        bar.setRange(0, 100)
        bar.setValue(max(0, min(100, int(progress))))
        label = QLabel(f"{int(progress)}%")
        label.setObjectName("autoProgressText")
        label.setFixedWidth(38)
        layout.addWidget(bar, 1)
        layout.addWidget(label)
        return holder

    def _make_status_progress_widget(
        self,
        task: AutoRenderTask,
        display_status: str | None = None,
    ) -> QWidget:
        holder = QWidget(self)
        holder.setObjectName("autoStateProgressCell")
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(6, 5, 6, 5)
        layout.setSpacing(4)
        status = display_status or task.status
        progress = int(task.progress)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)
        status_label = QLabel(status)
        status_label.setObjectName(f"autoStatusText_{self._status_tone(status)}")
        status_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        status_label.setMinimumWidth(0)
        status_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        percent_label = QLabel(f"{int(progress)}%")
        percent_label.setObjectName("autoProgressText")
        percent_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        top.addWidget(status_label, 1)
        top.addWidget(percent_label)

        bar = ProgressBar(holder)
        bar.setRange(0, 100)
        bar.setValue(max(0, min(100, int(progress))))
        bar.setFixedHeight(5)
        layout.addLayout(top)
        layout.addWidget(bar)
        if task.error_message:
            holder.setToolTip(task.error_message)
            status_label.setToolTip(task.error_message)
        elif status in {"Chưa cấu hình", "Chưa chọn mode"}:
            holder.setToolTip("Chưa đủ điều kiện chạy: hãy chọn mode xử lý trước.")
        return holder

    def _make_video_cell(self, task: AutoRenderTask) -> QWidget:
        holder = QWidget(self)
        holder.setObjectName("autoVideoCell")
        layout = QHBoxLayout(holder)
        layout.setContentsMargins(8, 5, 8, 5)
        layout.setSpacing(9)

        thumb = QLabel(holder)
        thumb.setObjectName("autoVideoThumb")
        thumb.setFixedSize(42, 42)
        thumb.setAlignment(Qt.AlignCenter)
        if task.thumbnail and not task.thumbnail.isNull():
            thumb.setPixmap(
                task.thumbnail.scaled(
                    thumb.size(),
                    Qt.KeepAspectRatioByExpanding,
                    Qt.SmoothTransformation,
                )
            )
        else:
            thumb.setText("🎞")
        layout.addWidget(thumb)

        text_box = QVBoxLayout()
        text_box.setSpacing(2)
        name = QLabel(Path(task.path).name)
        name.setObjectName("autoVideoName")
        name.setToolTip(task.path)
        name.setMinimumWidth(0)
        name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        meta = QLabel(" · ".join(part for part in (task.duration_label, task.resolution_label) if part))
        meta.setObjectName("autoVideoMeta")
        meta.setMinimumWidth(0)
        meta.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        text_box.addWidget(name)
        text_box.addWidget(meta)
        layout.addLayout(text_box, 1)
        return holder

    def _bulk_action_changed(self) -> None:
        if not hasattr(self, "bulkActionCombo"):
            return
        action = self.bulkActionCombo.currentData()
        self.bulkActionCombo.blockSignals(True)
        self.bulkActionCombo.setCurrentIndex(0)
        self.bulkActionCombo.blockSignals(False)
        if not action:
            return
        if action == "assign_by_name":
            self._assign_subtitles_by_name()
        elif action == "assign_by_order":
            self._assign_subtitles_by_order()
        elif action == "assign_current":
            self._assign_subtitle_to_current()
        elif action == "translate_current":
            self._translate_current()
        elif action == "translate_selected":
            self._translate_selected()
        elif action == "translate_all":
            self._translate_all()
        elif action == "generate_missing":
            self._generate_missing_subtitles()
        elif action == "apply_template":
            self._open_save_selected_dialog()

    @staticmethod
    def _format_duration(seconds: float) -> str:
        seconds = max(0, int(round(seconds)))
        return f"{seconds // 60:02d}:{seconds % 60:02d}"

    def _video_meta_labels(self, path: str) -> tuple[str, str]:
        try:
            metadata = probe_video(path)
            return self._format_duration(metadata.duration), f"{metadata.width}×{metadata.height}"
        except Exception:
            return "", ""

    @staticmethod
    def _make_thumbnail(path: str) -> QPixmap | None:
        capture = cv2.VideoCapture(path)
        try:
            ok, frame = capture.read()
            if not ok or frame is None:
                return None
            frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            height, width, channels = frame.shape
            image = QImage(frame.data, width, height, channels * width, QImage.Format_RGB888)
            return QPixmap.fromImage(image.copy())
        finally:
            capture.release()

    def _add_form_row(self, layout: QVBoxLayout, label: str, widget: QWidget) -> None:
        row = QHBoxLayout()
        row.setSpacing(8)
        label_widget = QLabel(label)
        label_widget.setFixedWidth(106)
        widget.setMinimumWidth(0)
        widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        if isinstance(widget, QComboBox):
            _stabilize_combo_popup(widget, visible_items=max(4, widget.maxVisibleItems()), min_width=260)
        row.addWidget(label_widget)
        row.addWidget(widget, 1)
        layout.addLayout(row)

    def _populate_source_languages(self) -> None:
        self.sourceLanguageCombo.clear()
        self.sourceLanguageCombo.addItem(
            "Tự động",
            {"language": "auto", "ocr_code": "auto"},
        )
        for label, language in POPULAR_LANGUAGES:
            ocr_code = OCR_LANGUAGE_CODES.get(language)
            if not ocr_code:
                continue
            self.sourceLanguageCombo.addItem(
                f"{label} · {ocr_code}",
                {"language": language, "ocr_code": ocr_code},
            )
        index = self.sourceLanguageCombo.findText("Tiếng Trung", Qt.MatchContains)
        self.sourceLanguageCombo.setCurrentIndex(0 if index < 0 else index)

    def _populate_target_languages(self) -> None:
        self.targetLanguageCombo.clear()
        self.targetLanguageCombo.addItem("Giữ nguyên", "")
        for label, language in POPULAR_LANGUAGES:
            self.targetLanguageCombo.addItem(label, language)
        index = self.targetLanguageCombo.findData("Vietnamese")
        self.targetLanguageCombo.setCurrentIndex(max(0, index))

    @staticmethod
    def _combo_language_data(combo: QComboBox) -> dict:
        data = combo.currentData()
        if isinstance(data, dict):
            return data
        if data in ("", None):
            return {"language": "", "ocr_code": ""}
        return {"language": str(data), "ocr_code": str(data)}

    def _panel_message(self, text: str) -> QWidget:
        panel = QWidget(self)
        layout = QVBoxLayout(panel)
        label = QLabel(text)
        label.setWordWrap(True)
        label.setMinimumWidth(0)
        label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        label.setObjectName("autoHelper")
        layout.addWidget(label)
        layout.addStretch()
        return panel

    def _mode_helper_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("autoHelper")
        label.setWordWrap(True)
        label.setMinimumWidth(0)
        label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        return label

    def _build_ocr_panel(self) -> QWidget:
        panel = QWidget(self)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        self.ocrModeCombo = StableComboBox(self, visible_items=4, popup_width=220)
        _add_combo_item(self.ocrModeCombo, "Chính xác", "accurate")
        _add_combo_item(self.ocrModeCombo, "Nhanh", "fast")
        self.ocrGpuCheck = CheckBox("GPU nếu khả dụng", self)
        self.ocrGpuCheck.setChecked(True)
        self.ocrGpuCheck.setMinimumWidth(0)
        self.ocrGpuCheck.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        layout.addWidget(self._mode_helper_label("OCR local dùng model trong app để trích xuất subtitle cứng. Chạy chậm hơn AI mode nhưng không cần Gemini."))
        layout.addWidget(self.ocrModeCombo)
        layout.addWidget(self.ocrGpuCheck)
        layout.addStretch()
        return panel

    def _build_ai_panel(self) -> QWidget:
        panel = QWidget(self)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._mode_helper_label("AI đọc subtitle cứng trực tiếp từ video. Phù hợp máy yếu, không cần OCR local."))
        layout.addWidget(self._mode_helper_label("Mẹo: vùng W/H nên ôm sát subtitle để AI không đọc nhầm logo hoặc chữ cảnh."))
        layout.addStretch()
        return panel

    def _build_audio_panel(self) -> QWidget:
        panel = QWidget(self)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        self.audioStreamCombo = StableComboBox(self, visible_items=6, popup_width=220)
        _add_combo_item(self.audioStreamCombo, "Track mặc định", 0)
        self.identifySpeakersCheck = CheckBox("Nhận diện người nói", self)
        self.soundCuesCheck = CheckBox("Bỏ mô tả âm thanh", self)
        self.soundCuesCheck.setChecked(True)
        for checkbox in (self.identifySpeakersCheck, self.soundCuesCheck):
            checkbox.setMinimumWidth(0)
            checkbox.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        layout.addWidget(self._mode_helper_label("AI nghe audio và tạo SRT theo timeline. App chia đoạn để giảm lệch timestamp."))
        layout.addWidget(self.audioStreamCombo)
        layout.addWidget(self.identifySpeakersCheck)
        layout.addWidget(self.soundCuesCheck)
        layout.addStretch()
        return panel

    def _normalize_controls(self) -> None:
        for widget in (
            self.modeCombo,
            self.sourceLanguageCombo,
            self.targetLanguageCombo,
            self.translationStyleCombo,
            self.inlineFontCombo,
            self.inlineSizeSpin,
            self.inlineTextColorBtn,
            self.inlineStyleCombo,
            self.inlineBackgroundCheck,
            self.inlineBgColorBtn,
            self.inlineOpacitySlider,
            self.inlineBgSizeSlider,
            self.basicSubtitleStyleBtn,
            self.advancedSubtitleStyleBtn,
            self.subtitlePositionPreviewCheck,
            self.inlineOutlineCheck,
            self.inlineOutlineSize,
            self.inlineOutlineColor,
            self.inlineShadowCheck,
            self.inlineShadowSize,
            self.inlineShadowColor,
            self.positionPresetCombo,
            self.subtitleX,
            self.subtitleY,
            self.subtitleW,
            self.subtitleH,
            self.zoomModeCombo,
            self.zoomSlider,
            self.speedSlider,
            self.rotationSlider,
            self.previewFpsCombo,
            self.outputFpsCombo,
            self.volumeSlider,
            self.muteCheck,
            self.importSubtitleBtn,
            self.importSubtitleFolderBtn,
            self.batchSubtitlePositionBtn,
            self.removeSelectedBtn,
            self.clearSelectedBtn,
            self.refreshQueueBtn,
            self.bulkActionCombo,
            self.clearLogBtn,
            self.startBtn,
            self.stopBtn,
            self.openFolderBtn,
            self.outputFolderBtn,
            self.scopeCurrentCheck,
            self.scopeSelectedCheck,
            self.scopeAllCheck,
            self.afterOpenFolderCheck,
            self.afterNotifyCheck,
        ):
            widget.setMinimumWidth(0)
            widget.setMinimumHeight(32)
            widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            if isinstance(widget, QComboBox):
                _stabilize_combo_popup(widget, visible_items=max(4, widget.maxVisibleItems()), min_width=260)

    @staticmethod
    def _default_ocr_region() -> dict[str, int]:
        """Internal crop used for hard-sub extraction; not the rendered subtitle position."""
        return {
            "ocr_x_pct": 50,
            "ocr_y_pct": 84,
            "ocr_w_pct": 90,
            "ocr_h_pct": 14,
        }

    def _current_ocr_region(self) -> dict[str, int]:
        return {
            "ocr_x_pct": int(self._ocr_x_pct),
            "ocr_y_pct": int(self._ocr_y_pct),
            "ocr_w_pct": int(self._ocr_w_pct),
            "ocr_h_pct": int(self._ocr_h_pct),
        }

    def _collect_config(self) -> dict:
        source = self._combo_language_data(self.sourceLanguageCombo)
        ocr_region = self._current_ocr_region()
        template_source = (
            self._menu_state
            if self.templateCheck.isChecked() and self._menu_state is not None
            else self._template_state
        )
        return {
            "mode": self.modeCombo.currentData() or "",
            "mode_label": self.modeCombo.currentText(),
            "source_language": source.get("language") or "auto",
            "source_ocr_code": source.get("ocr_code") or "auto",
            "target_language": self.targetLanguageCombo.currentData() or "",
            "translation_style": self.translationStyleCombo.currentText(),
            **ocr_region,
            "position_preset": self.positionPresetCombo.currentData(),
            "show_subtitle_position_preview": self.subtitlePositionPreviewCheck.isChecked(),
            "subtitle_x_pct": self.subtitleX.value(),
            "subtitle_y_pct": self.subtitleY.value(),
            "subtitle_w_pct": self.subtitleW.value(),
            "subtitle_h_pct": self.subtitleH.value(),
            # Legacy aliases kept for old queue/config snapshots.
            "x_pct": self.subtitleX.value(),
            "y_pct": self.subtitleY.value(),
            "w_pct": self.subtitleW.value(),
            "h_pct": self.subtitleH.value(),
            "use_menu_template": self.templateCheck.isChecked(),
            "render_video": self.renderVideoCheck.isChecked(),
            "ocr_mode": self.ocrModeCombo.currentData(),
            "ocr_gpu": self.ocrGpuCheck.isChecked(),
            "audio_stream": self.audioStreamCombo.currentData() or 0,
            "identify_speakers": self.identifySpeakersCheck.isChecked(),
            "include_sound_cues": not self.soundCuesCheck.isChecked(),
            "template_snapshot": self._snapshot_template_state(template_source),
            "batch_subtitle_style": copy.deepcopy(self._template_state.subtitle_style),
        }

    @staticmethod
    def _normalize_config_value(value):
        if is_dataclass(value):
            return AutoRenderInterface._normalize_config_value(asdict(value))
        if isinstance(value, dict):
            return {
                str(key): AutoRenderInterface._normalize_config_value(value[key])
                for key in sorted(value.keys(), key=str)
            }
        if isinstance(value, (list, tuple)):
            return [AutoRenderInterface._normalize_config_value(item) for item in value]
        return value

    @classmethod
    def _same_config_value(cls, left, right) -> bool:
        return cls._normalize_config_value(left) == cls._normalize_config_value(right)

    def _reset_autosave_baseline(self, config_snapshot: dict | None = None) -> None:
        try:
            self._autosave_baseline_config = copy.deepcopy(config_snapshot or self._collect_config())
        except Exception:
            self._autosave_baseline_config = {}
        self._last_delta_groups = {}
        QTimer.singleShot(0, self._refresh_save_state)

    def _pending_delta_groups(self) -> dict[str, list[str]]:
        if not self._autosave_baseline_config:
            return {}
        current = self._collect_config()
        base = self._autosave_baseline_config
        delta: dict[str, list[str]] = {}

        changed = [
            key
            for key in self.MODE_DELTA_KEYS
            if not self._same_config_value(current.get(key), base.get(key))
        ]
        if changed:
            delta["mode"] = changed

        if not self._same_config_value(
            current.get("batch_subtitle_style"),
            base.get("batch_subtitle_style"),
        ):
            delta["subtitle_style"] = ["batch_subtitle_style"]

        changed = [
            key
            for key in self.POSITION_DELTA_KEYS
            if not self._same_config_value(current.get(key), base.get(key))
        ]
        if changed:
            delta["subtitle_position"] = changed

        changed = [
            key
            for key in self.RENDER_DELTA_KEYS
            if not self._same_config_value(current.get(key), base.get(key))
        ]
        if changed:
            delta["render_options"] = changed

        current_snapshot = current.get("template_snapshot") or {}
        base_snapshot = base.get("template_snapshot") or {}
        changed = [
            key
            for key in self.TEMPLATE_EFFECT_KEYS
            if not self._same_config_value(current_snapshot.get(key), base_snapshot.get(key))
        ]
        if changed:
            delta["template_effects"] = changed
        return delta

    def _delta_summary(self, delta: dict[str, list[str]] | None = None) -> str:
        delta = delta if delta is not None else self._last_delta_groups
        if not delta:
            return "Chưa có thay đổi mới."
        labels = [self.DELTA_GROUP_LABELS.get(group, group) for group in delta]
        return "Thay đổi chưa save: " + ", ".join(labels)

    def _refresh_save_state(self) -> None:
        if not hasattr(self, "applyCurrentBtn"):
            return
        try:
            delta = self._pending_delta_groups()
        except Exception:
            delta = {}
        self._last_delta_groups = delta
        has_mode = bool(self.modeCombo.currentData()) if hasattr(self, "modeCombo") else False
        running = self._is_running() if hasattr(self, "_render_process") else False
        dirty = bool(delta)
        self.applyCurrentBtn.setEnabled(has_mode and dirty and not running)
        self.applySelectedBtn.setEnabled(has_mode and dirty and bool(self._tasks) and not running)
        if hasattr(self, "deltaStatusLabel"):
            self.deltaStatusLabel.setText(
                self._delta_summary(delta)
                if has_mode
                else "Chọn mode trước khi lưu cấu hình."
            )

    def _merge_config_delta(
        self,
        base_config: dict,
        source_config: dict,
        delta: dict[str, list[str]],
    ) -> dict:
        merged = copy.deepcopy(base_config or {})
        if "mode" in delta:
            for key in self.MODE_DELTA_KEYS:
                if key in source_config:
                    merged[key] = copy.deepcopy(source_config[key])
        if "subtitle_style" in delta:
            if "batch_subtitle_style" in source_config:
                merged["batch_subtitle_style"] = copy.deepcopy(source_config["batch_subtitle_style"])
            source_snapshot = source_config.get("template_snapshot") or {}
            if "subtitle_style" in source_snapshot:
                target_snapshot = copy.deepcopy(merged.get("template_snapshot") or {})
                target_snapshot["subtitle_style"] = copy.deepcopy(source_snapshot["subtitle_style"])
                merged["template_snapshot"] = target_snapshot
        if "subtitle_position" in delta:
            for key in self.POSITION_DELTA_KEYS:
                if key in source_config:
                    merged[key] = copy.deepcopy(source_config[key])
        if "render_options" in delta:
            for key in self.RENDER_DELTA_KEYS:
                if key in source_config:
                    merged[key] = copy.deepcopy(source_config[key])
        if "template_effects" in delta:
            source_snapshot = source_config.get("template_snapshot") or {}
            target_snapshot = copy.deepcopy(merged.get("template_snapshot") or {})
            for key in delta.get("template_effects", []):
                if key in source_snapshot:
                    target_snapshot[key] = copy.deepcopy(source_snapshot[key])
            merged["template_snapshot"] = target_snapshot
        return merged

    def _rows_for_save_scope(self, scope: str) -> list[int]:
        if scope == "current":
            row = self._current_row()
            return [row] if row >= 0 else []
        if scope == "selected":
            return self._selected_rows()
        if scope == "all":
            return list(range(len(self._tasks)))
        return []

    def _set_scope_mode(self, scope: str) -> None:
        """Keep the scope checkboxes mutually exclusive while preserving the current UI style."""
        if not all(hasattr(self, name) for name in ("scopeCurrentCheck", "scopeSelectedCheck", "scopeAllCheck")):
            return
        if scope not in {"current", "selected", "all"}:
            scope = "selected"
        mapping = {
            "current": self.scopeCurrentCheck,
            "selected": self.scopeSelectedCheck,
            "all": self.scopeAllCheck,
        }
        for key, widget in mapping.items():
            widget.blockSignals(True)
            widget.setChecked(key == scope)
            widget.blockSignals(False)

    def _scope_mode(self) -> str:
        if hasattr(self, "scopeAllCheck") and self.scopeAllCheck.isChecked():
            return "all"
        if hasattr(self, "scopeCurrentCheck") and self.scopeCurrentCheck.isChecked():
            return "current"
        return "selected"

    def _rows_for_run_scope(self) -> list[int]:
        return self._rows_for_save_scope(self._scope_mode())

    def _apply_delta_to_rows(
        self,
        rows: list[int],
        delta: dict[str, list[str]],
        source_config: dict,
        label: str,
    ) -> int:
        applied = 0
        for row in rows:
            if 0 <= row < len(self._tasks):
                task = self._tasks[row]
                task.config = self._merge_config_delta(task.config, source_config, delta)
                applied += 1
        self._refresh_table()
        if applied:
            self._log(f"Đã save {self._delta_summary(delta).replace('Thay đổi chưa save: ', '')} cho {label}.")
        return applied

    def _save_current_changes(self) -> None:
        if not self.modeCombo.currentData():
            InfoBar.warning("Chưa chọn mode", "Hãy chọn mode trước khi save thay đổi.", parent=self)
            return
        delta = self._pending_delta_groups()
        if not delta:
            InfoBar.info("Không có thay đổi", "Chưa có thay đổi mới kể từ lần save gần nhất.", parent=self)
            return
        source_config = self._collect_config()
        row = self._current_row()
        if row >= 0:
            self._apply_delta_to_rows([row], delta, source_config, "video hiện tại")
        else:
            self._log("Đã save baseline cấu hình chung.")
        self._reset_autosave_baseline(source_config)

    def _open_save_selected_dialog(self) -> None:
        if not self.modeCombo.currentData():
            InfoBar.warning("Chưa chọn mode", "Hãy chọn mode trước khi save hàng loạt.", parent=self)
            return
        delta = self._pending_delta_groups()
        if not delta:
            InfoBar.info("Không có thay đổi", "Chưa có thay đổi mới để áp dụng hàng loạt.", parent=self)
            return
        if not self._tasks:
            InfoBar.warning("Chưa có video", "Hãy thêm video vào queue trước.", parent=self)
            return

        dialog = QDialog(self)
        dialog.setWindowTitle("Save thay đổi cho mục chọn")
        dialog.setObjectName("autoSaveDeltaDialog")
        dialog.resize(520, 430)
        t = enterprise_tokens(True)
        dialog.setStyleSheet(
            self.styleSheet()
            + f"QDialog#autoSaveDeltaDialog {{ background:{t['surface']}; color:{t['text']}; }}"
        )
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        title = QLabel("Chỉ áp dụng những thay đổi mới kể từ lần Save gần nhất")
        title.setObjectName("autoSectionTitle")
        title.setWordWrap(True)
        layout.addWidget(title)
        hint = QLabel(
            "Ví dụ: nếu lần trước đã save font/ngôn ngữ, lần này chỉ chỉnh blur thì dialog này chỉ áp dụng blur."
        )
        hint.setObjectName("autoHelper")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        scope_combo = StableComboBox(dialog, visible_items=3, popup_width=260)
        current_row = self._current_row()
        selected_rows = self._selected_rows()
        _add_combo_item(scope_combo, f"Video hiện tại ({current_row + 1 if current_row >= 0 else 'chưa chọn'})", "current")
        _add_combo_item(scope_combo, f"Video đã chọn ({len(selected_rows)})", "selected")
        _add_combo_item(scope_combo, f"Tất cả video ({len(self._tasks)})", "all")
        if selected_rows:
            scope_combo.setCurrentIndex(1)
        self._add_form_row(layout, "Phạm vi", scope_combo)

        group_box = QFrame(dialog)
        group_box.setObjectName("autoInlineCard")
        group_layout = QVBoxLayout(group_box)
        group_layout.setContentsMargins(12, 10, 12, 10)
        group_layout.setSpacing(8)
        group_title = QLabel("Nhóm thay đổi sẽ áp dụng")
        group_title.setObjectName("autoMiniTitle")
        group_layout.addWidget(group_title)
        group_checks: dict[str, CheckBox] = {}
        for group, fields in delta.items():
            checkbox = CheckBox(
                f"{self.DELTA_GROUP_LABELS.get(group, group)}  ·  {len(fields)} thay đổi",
                dialog,
            )
            checkbox.setChecked(True)
            group_checks[group] = checkbox
            group_layout.addWidget(checkbox)
        layout.addWidget(group_box)
        layout.addStretch()

        actions = QHBoxLayout()
        cancel_btn = PushButton("Hủy", dialog)
        save_btn = PrimaryPushButton("Save cho phạm vi đã chọn", dialog)
        cancel_btn.clicked.connect(dialog.reject)

        def apply_dialog() -> None:
            selected_delta = {
                group: fields
                for group, fields in delta.items()
                if group_checks[group].isChecked()
            }
            if not selected_delta:
                InfoBar.warning("Chưa chọn nhóm", "Hãy chọn ít nhất một nhóm thay đổi để save.", parent=dialog)
                return
            rows = self._rows_for_save_scope(scope_combo.currentData())
            if not rows:
                InfoBar.warning("Không có dòng hợp lệ", "Phạm vi này chưa có video để áp dụng.", parent=dialog)
                return
            source_config = self._collect_config()
            label_map = {
                "current": "video hiện tại",
                "selected": "video đã chọn",
                "all": "tất cả video",
            }
            self._apply_delta_to_rows(rows, selected_delta, source_config, label_map.get(scope_combo.currentData(), "queue"))
            self._reset_autosave_baseline(source_config)
            dialog.accept()

        save_btn.clicked.connect(apply_dialog)
        actions.addWidget(cancel_btn)
        actions.addWidget(save_btn)
        layout.addLayout(actions)
        dialog.exec()

    @staticmethod
    def _snapshot_template_state(state: VideoProjectState | None) -> dict:
        if state is None:
            return {}
        return {
            "zoom": state.zoom,
            "speed": state.speed,
            "output_fps": state.output_fps,
            "rotation": state.rotation,
            "mute": state.mute,
            "volume": state.volume,
            "flip_horizontal": state.flip_horizontal,
            "text_overlays": copy.deepcopy(state.text_overlays),
            "blur_regions": copy.deepcopy(state.blur_regions),
            "audio_tracks": copy.deepcopy(state.audio_tracks),
            "logo": copy.deepcopy(state.logo),
            "watermark_text": state.watermark_text,
            "remove_segments": copy.deepcopy(state.remove_segments),
            "quality": state.quality,
            "resolution": state.resolution,
            "subtitle_style": copy.deepcopy(state.subtitle_style),
        }

    @staticmethod
    def _coerce_subtitle_style(value) -> SubtitleStyle:
        if isinstance(value, SubtitleStyle):
            return AutoRenderInterface._normalize_subtitle_style_limits(copy.deepcopy(value))
        style = SubtitleStyle()
        if isinstance(value, dict):
            for key, item in value.items():
                if hasattr(style, key):
                    setattr(style, key, copy.deepcopy(item))
            return AutoRenderInterface._normalize_subtitle_style_limits(style)
        return copy.deepcopy(value)

    @staticmethod
    def _normalize_subtitle_style_limits(style: SubtitleStyle) -> SubtitleStyle:
        style.background_opacity = max(0, min(100, int(getattr(style, "background_opacity", 60))))
        style.background_size = max(0, min(20, int(getattr(style, "background_size", 2))))
        style.outline_width = max(0, min(12, int(getattr(style, "outline_width", 2))))
        style.shadow_depth = max(0, min(16, int(getattr(style, "shadow_depth", 4))))
        return style

    @staticmethod
    def _apply_template_snapshot(state: VideoProjectState, snapshot: dict) -> None:
        if not snapshot:
            return
        state.zoom = snapshot.get("zoom", state.zoom)
        state.speed = snapshot.get("speed", state.speed)
        state.output_fps = snapshot.get("output_fps", state.output_fps)
        state.rotation = snapshot.get("rotation", state.rotation)
        state.mute = snapshot.get("mute", state.mute)
        state.volume = snapshot.get("volume", state.volume)
        state.flip_horizontal = snapshot.get("flip_horizontal", state.flip_horizontal)
        state.text_overlays = copy.deepcopy(snapshot.get("text_overlays", []))
        state.blur_regions = copy.deepcopy(snapshot.get("blur_regions", []))
        state.audio_tracks = copy.deepcopy(snapshot.get("audio_tracks", []))
        state.logo = copy.deepcopy(snapshot.get("logo"))
        state.watermark_text = snapshot.get("watermark_text", "")
        state.remove_segments = copy.deepcopy(snapshot.get("remove_segments", []))
        state.quality = snapshot.get("quality", state.quality)
        state.resolution = snapshot.get("resolution", state.resolution)
        subtitle_style = snapshot.get("subtitle_style")
        if subtitle_style is not None:
            state.subtitle_style = AutoRenderInterface._coerce_subtitle_style(subtitle_style)

    def _connect_ocr_auto_off_controls(self) -> None:
        controls = (
            self.modeCombo,
            self.sourceLanguageCombo,
            self.targetLanguageCombo,
            self.translationStyleCombo,
            self.inlineFontCombo,
            self.inlineSizeSpin,
            self.inlineTextColorBtn,
            self.inlineStyleCombo,
            self.inlineBackgroundCheck,
            self.inlineBgColorBtn,
            self.inlineOpacitySlider,
            self.inlineBgSizeSlider,
            self.basicSubtitleStyleBtn,
            self.advancedSubtitleStyleBtn,
            self.subtitlePositionPreviewCheck,
            self.inlineOutlineCheck,
            self.inlineOutlineSize,
            self.inlineOutlineColor,
            self.inlineShadowCheck,
            self.inlineShadowSize,
            self.inlineShadowColor,
            self.positionPresetCombo,
            self.subtitleX,
            self.subtitleY,
            self.subtitleW,
            self.subtitleH,
            self.zoomModeCombo,
            self.zoomSlider,
            self.speedSlider,
            self.rotationSlider,
            self.previewFpsCombo,
            self.outputFpsCombo,
            self.volumeSlider,
            self.muteCheck,
            self.templateCheck,
            self.renderVideoCheck,
        )
        for control in controls:
            signal = None
            if hasattr(control, "currentIndexChanged"):
                signal = control.currentIndexChanged
            elif hasattr(control, "valueChanged"):
                signal = control.valueChanged
            elif hasattr(control, "toggled"):
                signal = control.toggled
            elif hasattr(control, "clicked"):
                signal = control.clicked
            if signal is not None:
                signal.connect(lambda *_args: self._disable_ocr_edit_due_to_config())

    def _disable_ocr_edit_due_to_config(self) -> None:
        if self._ocr_edit_active:
            self._set_ocr_edit_mode(False)

    def _set_ocr_edit_mode(self, enabled: bool) -> None:
        enabled = bool(enabled)
        self._ocr_edit_active = enabled
        if hasattr(self, "ocrEditBtn"):
            self.ocrEditBtn.blockSignals(True)
            self.ocrEditBtn.setChecked(enabled)
            self.ocrEditBtn.setObjectName("autoTinyActiveButton" if enabled else "autoTinyButton")
            self.ocrEditBtn.style().unpolish(self.ocrEditBtn)
            self.ocrEditBtn.style().polish(self.ocrEditBtn)
            self.ocrEditBtn.blockSignals(False)
        if hasattr(self, "previewFrame"):
            self.previewFrame.set_ocr_edit_enabled(enabled)
            if not enabled:
                self.previewFrame.set_subtitle_position_visible(
                    bool(self.modeCombo.currentData()) and self.subtitlePositionPreviewCheck.isChecked()
                )

    def _autosave_ocr_region_to_current_row(self) -> None:
        region = self._current_ocr_region()
        row = self._current_row()
        if row < 0 and len(self._tasks) == 1:
            row = 0
        if 0 <= row < len(self._tasks):
            self._tasks[row].config.update(copy.deepcopy(region))
            self._refresh_table()
        if isinstance(self._autosave_baseline_config, dict):
            self._autosave_baseline_config.update(copy.deepcopy(region))
        self._refresh_save_state()

    def _update_mode_state(self) -> None:
        mode = self.modeCombo.currentData() or ""
        has_mode = bool(mode)
        self.modeStack.setCurrentIndex({"ocr_local": 1, "ai_hardsub": 2, "audio": 3}.get(mode, 0))
        self.modeStack.setVisible(True)
        for widget in (
            self.sourceLanguageCombo,
            self.targetLanguageCombo,
            self.translationStyleCombo,
            self.inlineFontCombo,
            self.inlineSizeSpin,
            self.inlineTextColorBtn,
            self.inlineStyleCombo,
            self.inlineBackgroundCheck,
            self.inlineBgColorBtn,
            self.inlineOpacitySlider,
            self.inlineBgSizeSlider,
            self.basicSubtitleStyleBtn,
            self.advancedSubtitleStyleBtn,
            self.subtitlePositionPreviewCheck,
            self.ocrEditBtn,
            self.inlineOutlineCheck,
            self.inlineOutlineSize,
            self.inlineOutlineColor,
            self.inlineShadowCheck,
            self.inlineShadowSize,
            self.inlineShadowColor,
            self.positionPresetCombo,
            self.subtitleX,
            self.subtitleY,
            self.subtitleW,
            self.subtitleH,
            self.zoomModeCombo,
            self.zoomSlider,
            self.speedSlider,
            self.rotationSlider,
            self.previewFpsCombo,
            self.outputFpsCombo,
            self.volumeSlider,
            self.muteCheck,
            self.importSubtitleBtn,
            self.importSubtitleFolderBtn,
            self.batchSubtitlePositionBtn,
            self.applyCurrentBtn,
            self.applySelectedBtn,
            self.applyAllBtn,
        ):
            widget.setEnabled(has_mode)
        for card in getattr(self, "_template_cards", []):
            card.setEnabled(has_mode)
        self.addVideosBtn.setEnabled(not self._is_running())
        if hasattr(self, "addFolderBtn"):
            self.addFolderBtn.setEnabled(not self._is_running())
        self.startBtn.setEnabled(has_mode and bool(self._tasks) and not self._is_running())
        if hasattr(self, "previewFrame"):
            self.previewFrame.set_subtitle_position_visible(
                has_mode and self.subtitlePositionPreviewCheck.isChecked()
            )
        if hasattr(self, "batchSubtitlePositionBtn"):
            self.batchSubtitlePositionBtn.setEnabled(
                has_mode and self.subtitlePositionPreviewCheck.isChecked() and not self._is_running()
            )
        self._sync_background_control_state()
        if not has_mode:
            self.modeHint.setText("Vui lòng chọn một chế độ xử lý để bắt đầu cấu hình.")
        elif mode == "ocr_local":
            self.modeHint.setText("OCR local: dùng model OCR trong app; phù hợp khi muốn xử lý offline/local.")
        elif mode == "ai_hardsub":
            self.modeHint.setText("AI nhận dạng subtitle cứng: cần GEMINI_API_KEY trong .env; phù hợp máy yếu.")
        else:
            self.modeHint.setText("Audio: AI nghe lời thoại, tạo SRT theo timeline rồi render nếu bật.")
        if hasattr(self, "queueTable"):
            self._refresh_table()
        self._refresh_save_state()

    def _position_preset_changed(self) -> None:
        preset = self.positionPresetCombo.currentData()
        values = {
            "bottom": (50, 90, 90, 18),
            "center": (50, 52, 90, 18),
            "top": (50, 14, 90, 18),
        }
        if preset in values:
            x, y, w, h = values[preset]
            self.subtitleX.setValue(x)
            self.subtitleY.setValue(y)
            self.subtitleW.setValue(w)
            self.subtitleH.setValue(h)
        self._position_values_changed()

    def _subtitle_position_preview_changed(self, checked: bool) -> None:
        visible = bool(checked)
        if hasattr(self, "subtitleGeometryHolder"):
            self.subtitleGeometryHolder.setVisible(visible)
        if hasattr(self, "previewFrame"):
            self.previewFrame.set_subtitle_position_visible(visible)
            self.previewFrame.set_position(
                self.subtitleX.value(),
                self.subtitleY.value(),
                self.subtitleW.value(),
                self.subtitleH.value(),
            )
            self.previewFrame.set_subtitle_style(self._template_state.subtitle_style)
        if hasattr(self, "batchSubtitlePositionBtn"):
            enabled = visible and bool(self.modeCombo.currentData()) and not self._is_running()
            self.batchSubtitlePositionBtn.setEnabled(enabled)
        self._refresh_save_state()

    def _position_values_changed(self, *_args) -> None:
        if hasattr(self, "previewFrame"):
            self.previewFrame.set_position(
                self.subtitleX.value(),
                self.subtitleY.value(),
                self.subtitleW.value(),
                self.subtitleH.value(),
            )
            self.previewFrame.set_subtitle_style(self._template_state.subtitle_style)
        self._template_state.subtitle_style.x = -1.0
        self._template_state.subtitle_style.y = -1.0
        self._refresh_save_state()

    def _background_opacity_changed(self, value: int) -> None:
        if hasattr(self, "inlineOpacityValue"):
            self.inlineOpacityValue.setText(f"{max(0, min(100, int(value)))}%")
        self._sync_inline_subtitle_style()

    def _background_size_changed(self, value: int) -> None:
        if hasattr(self, "inlineBgSizeValue"):
            self.inlineBgSizeValue.setText(f"{max(0, min(20, int(value)))}px")
        self._sync_inline_subtitle_style()

    def _update_inline_background_value_labels(self) -> None:
        if hasattr(self, "inlineOpacityValue"):
            self.inlineOpacityValue.setText(f"{self.inlineOpacitySlider.value()}%")
        if hasattr(self, "inlineBgSizeValue"):
            self.inlineBgSizeValue.setText(f"{self.inlineBgSizeSlider.value()}px")

    def _sync_background_control_state(self) -> None:
        if not hasattr(self, "inlineBackgroundCheck"):
            return
        enabled = bool(self.modeCombo.currentData()) and not self._is_running()
        background_enabled = enabled and self.inlineBackgroundCheck.isChecked()
        for widget in (
            self.inlineBgColorBtn,
            self.inlineOpacitySlider,
            self.inlineBgSizeSlider,
        ):
            widget.setEnabled(background_enabled)
        for label in (
            getattr(self, "inlineOpacityValue", None),
            getattr(self, "inlineBgSizeValue", None),
        ):
            if label is not None:
                label.setEnabled(background_enabled)

    def _sync_inline_subtitle_style(self, *_args) -> None:
        if not hasattr(self, "inlineFontCombo"):
            return
        style = self._template_state.subtitle_style
        style.font = self.inlineFontCombo.currentText().strip() or "Segoe UI"
        style.size = self.inlineSizeSpin.value()
        style.style = self.inlineStyleCombo.currentData() or "outline"
        style.color = self.inlineTextColorBtn.property("selectedColor") or "#FFFFFF"
        style.background_enabled = self.inlineBackgroundCheck.isChecked()
        style.background_color = self.inlineBgColorBtn.property("selectedColor") or "#000000"
        style.background_opacity = max(0, min(100, self.inlineOpacitySlider.value()))
        if hasattr(self, "inlineBgSizeSlider"):
            style.background_size = max(0, min(20, self.inlineBgSizeSlider.value()))
        advanced = getattr(self, "_subtitle_style_mode", "basic") == "advanced"
        style.outline_width = self._combo_px_value(self.inlineOutlineSize, 2)
        style.outline_color = self.inlineOutlineColor.property("selectedColor") or "#000000"
        style.shadow_depth = self._combo_px_value(self.inlineShadowSize, 4)
        style.shadow_color = self.inlineShadowColor.property("selectedColor") or "#000000"
        if advanced:
            style.outline_enabled = self.inlineOutlineCheck.isChecked()
            style.shadow_enabled = self.inlineShadowCheck.isChecked()
        else:
            style.outline_enabled = style.style in ("outline", "bold")
            style.shadow_enabled = style.style == "shadow"
        if hasattr(self, "previewFrame"):
            self.previewFrame.set_subtitle_style(style)
        self._update_inline_background_value_labels()
        self._sync_background_control_state()
        self._refresh_save_state()

    def _sync_inline_controls_from_state(self) -> None:
        if not hasattr(self, "inlineFontCombo"):
            return
        self._template_state.subtitle_style = self._coerce_subtitle_style(self._template_state.subtitle_style)
        style = self._template_state.subtitle_style
        widgets = (
            self.inlineFontCombo,
            self.inlineSizeSpin,
            self.inlineStyleCombo,
            self.inlineBackgroundCheck,
            self.inlineOpacitySlider,
            self.inlineBgSizeSlider,
            self.inlineOutlineCheck,
            self.inlineOutlineSize,
            self.inlineShadowCheck,
            self.inlineShadowSize,
        )
        for widget in widgets:
            widget.blockSignals(True)
        self.inlineFontCombo.setCurrentText(style.font)
        self.inlineSizeSpin.setValue(style.size)
        index = self.inlineStyleCombo.findData(style.style)
        self.inlineStyleCombo.setCurrentIndex(max(0, index))
        self.inlineBackgroundCheck.setChecked(style.background_enabled)
        style.background_size = max(0, min(20, int(getattr(style, "background_size", 2))))
        self.inlineOpacitySlider.setValue(style.background_opacity)
        if hasattr(self, "inlineBgSizeSlider"):
            self.inlineBgSizeSlider.setValue(style.background_size)
        self.inlineOutlineCheck.setChecked(bool(getattr(style, "outline_enabled", style.style in ("outline", "bold"))))
        self._set_px_combo(self.inlineOutlineSize, getattr(style, "outline_width", 2))
        self.inlineShadowCheck.setChecked(bool(getattr(style, "shadow_enabled", style.style == "shadow")))
        self._set_px_combo(self.inlineShadowSize, getattr(style, "shadow_depth", 4))
        for widget in widgets:
            widget.blockSignals(False)
        self._set_color_button(self.inlineTextColorBtn, style.color)
        self._set_color_button(self.inlineBgColorBtn, style.background_color)
        self._set_color_button(self.inlineOutlineColor, getattr(style, "outline_color", "#000000"))
        self._set_color_button(self.inlineShadowColor, getattr(style, "shadow_color", "#000000"))
        if hasattr(self, "previewFrame"):
            self.previewFrame.set_subtitle_style(style)
        self._update_inline_background_value_labels()
        self._sync_background_control_state()
        advanced = bool(
            getattr(style, "shadow_enabled", False)
            or getattr(style, "outline_width", 2) != 2
            or str(getattr(style, "outline_color", "#000000")).upper() != "#000000"
            or getattr(style, "shadow_depth", 4) != 4
        )
        self._set_subtitle_style_mode("advanced" if advanced else "basic", update_style=False)

    @staticmethod
    def _combo_px_value(combo: QComboBox, default: int) -> int:
        text = combo.currentText() if combo else ""
        match = re.search(r"\d+", text or "")
        return int(match.group(0)) if match else default

    @staticmethod
    def _set_px_combo(combo: QComboBox, value: int) -> None:
        text = f"{int(value)} px"
        index = combo.findText(text)
        if index >= 0:
            combo.setCurrentIndex(index)

    def _set_subtitle_style_mode(self, mode: str, *, update_style: bool = True) -> None:
        mode = "advanced" if mode == "advanced" else "basic"
        self._subtitle_style_mode = mode
        if not all(hasattr(self, name) for name in ("basicSubtitleStyleBtn", "advancedSubtitleStyleBtn")):
            return
        for button, active in (
            (self.basicSubtitleStyleBtn, mode == "basic"),
            (self.advancedSubtitleStyleBtn, mode == "advanced"),
        ):
            button.setObjectName("autoTinyActiveButton" if active else "autoTinyButton")
            button.style().unpolish(button)
            button.style().polish(button)
        advanced = mode == "advanced"
        for widget in (
            getattr(self, "inlineOutlineCheck", None),
            getattr(self, "inlineOutlineLabel", None),
            getattr(self, "inlineOutlineSize", None),
            getattr(self, "inlineOutlineColor", None),
            getattr(self, "inlineShadowCheck", None),
            getattr(self, "inlineShadowLabel", None),
            getattr(self, "inlineShadowSize", None),
            getattr(self, "inlineShadowColor", None),
        ):
            if widget is not None:
                widget.setVisible(advanced)
        if update_style:
            self._sync_inline_subtitle_style()

    def _preview_position_changed(self, x_pct: int, y_pct: int, w_pct: int, h_pct: int) -> None:
        for spin, value in (
            (self.subtitleX, x_pct),
            (self.subtitleY, y_pct),
            (self.subtitleW, w_pct),
            (self.subtitleH, h_pct),
        ):
            spin.blockSignals(True)
            spin.setValue(max(spin.minimum(), min(spin.maximum(), int(value))))
            spin.blockSignals(False)
        self.positionPresetCombo.blockSignals(True)
        custom_index = self.positionPresetCombo.findData("custom")
        if custom_index >= 0:
            self.positionPresetCombo.setCurrentIndex(custom_index)
        self.positionPresetCombo.blockSignals(False)
        self._template_state.subtitle_style.x = -1.0
        self._template_state.subtitle_style.y = -1.0
        self._refresh_save_state()

    def _ocr_position_changed(self, x_pct: int, y_pct: int, w_pct: int, h_pct: int) -> None:
        self._ocr_x_pct = max(0, min(100, int(x_pct)))
        self._ocr_y_pct = max(0, min(100, int(y_pct)))
        self._ocr_w_pct = max(1, min(100, int(w_pct)))
        self._ocr_h_pct = max(1, min(100, int(h_pct)))
        if self._ocr_edit_active:
            self._autosave_ocr_region_to_current_row()
        else:
            self._refresh_save_state()

    def _open_batch_subtitle_dialog(self) -> None:
        if not self.modeCombo.currentData():
            InfoBar.warning("Chưa chọn mode", "Hãy chọn cách lấy sub trước khi chỉnh phụ đề hàng loạt.", parent=self)
            return

        dialog = QDialog(self)
        dialog.setObjectName("autoSubtitleDialog")
        dialog.setWindowTitle("Vị trí phụ đề")
        dialog.resize(1400, 760)
        t = enterprise_tokens(True)
        dialog.setAttribute(Qt.WA_StyledBackground, True)
        dialog.setAutoFillBackground(True)
        palette = dialog.palette()
        palette.setColor(QPalette.Window, QColor(t["bg"]))
        dialog.setPalette(palette)
        dialog.setStyleSheet(
            self.styleSheet()
            + f"QDialog#autoSubtitleDialog {{ background:{t['bg']}; }}"
            + f"QDialog#autoSubtitleDialog QWidget {{ color:{t['text']}; }}"
        )
        root = QHBoxLayout(dialog)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        preview = AutoRenderVideoPreview(dialog)
        preview.setMinimumWidth(820)
        preview.set_position(
            self.subtitleX.value(),
            self.subtitleY.value(),
            self.subtitleW.value(),
            self.subtitleH.value(),
        )
        ocr_region = self._default_ocr_region()
        preview.set_ocr_region(
            ocr_region["ocr_x_pct"],
            ocr_region["ocr_y_pct"],
            ocr_region["ocr_w_pct"],
            ocr_region["ocr_h_pct"],
        )
        preview.set_subtitle_style(self._template_state.subtitle_style)
        preview.set_subtitle_position_visible(True)
        current = self._current_row()
        if 0 <= current < len(self._tasks):
            task = self._tasks[current]
            preview.set_caption(f"16:9\n{Path(task.path).name}\nMode: {task.config.get('mode_label', self.modeCombo.currentText())}")
            preview.set_ocr_region(
                int(task.config.get("ocr_x_pct", ocr_region["ocr_x_pct"])),
                int(task.config.get("ocr_y_pct", ocr_region["ocr_y_pct"])),
                int(task.config.get("ocr_w_pct", ocr_region["ocr_w_pct"])),
                int(task.config.get("ocr_h_pct", ocr_region["ocr_h_pct"])),
            )
            preview.load_video(task.path)

        controls = CardWidget(dialog)
        controls.setObjectName("autoCard")
        controls.setFixedWidth(380)
        controls_layout = QVBoxLayout(controls)
        controls_layout.setContentsMargins(18, 16, 18, 16)
        controls_layout.setSpacing(12)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title = QLabel("Thiết lập vị trí phụ đề")
        title.setObjectName("autoSectionTitle")
        title.setFont(QFont("Segoe UI", 13, QFont.Bold))
        close_btn = PushButton("×", dialog)
        close_btn.setObjectName("autoIconButton")
        close_btn.setFixedWidth(34)
        close_btn.clicked.connect(dialog.reject)
        title_row.addWidget(title, 1)
        title_row.addWidget(close_btn)
        controls_layout.addLayout(title_row)
        note = QLabel("Vị trí được lưu theo tỷ lệ (%) nên sẽ hiển thị đồng nhất trên mọi độ phân giải.")
        note.setObjectName("autoHelper")
        note.setWordWrap(True)
        controls_layout.addWidget(note)

        pos_grid = QGridLayout()
        pos_grid.setHorizontalSpacing(8)
        pos_grid.setVerticalSpacing(8)
        dialog_x = QSpinBox(dialog)
        dialog_y = QSpinBox(dialog)
        dialog_w = QSpinBox(dialog)
        dialog_h = QSpinBox(dialog)
        for spin, value, minimum, maximum in (
            (dialog_x, self.subtitleX.value(), 0, 100),
            (dialog_y, self.subtitleY.value(), 0, 100),
            (dialog_w, self.subtitleW.value(), 10, 100),
            (dialog_h, self.subtitleH.value(), 5, 60),
        ):
            spin.setRange(minimum, maximum)
            spin.setSuffix("%")
            spin.setValue(value)
            spin.valueChanged.connect(
                lambda _=0: preview.set_position(dialog_x.value(), dialog_y.value(), dialog_w.value(), dialog_h.value())
            )
        pos_grid.addWidget(QLabel("X"), 0, 0)
        pos_grid.addWidget(dialog_x, 0, 1)
        pos_grid.addWidget(QLabel("Y"), 0, 2)
        pos_grid.addWidget(dialog_y, 0, 3)
        pos_grid.addWidget(QLabel("W"), 1, 0)
        pos_grid.addWidget(dialog_w, 1, 1)
        pos_grid.addWidget(QLabel("H"), 1, 2)
        pos_grid.addWidget(dialog_h, 1, 3)
        controls_layout.addLayout(pos_grid)

        align_title = QLabel("Căn chỉnh nhanh")
        align_title.setObjectName("autoSectionTitle")
        controls_layout.addWidget(align_title)
        align_row = QGridLayout()
        align_row.setHorizontalSpacing(8)
        align_row.setVerticalSpacing(8)
        align_actions = [
            ("Trái", lambda: dialog_x.setValue(18)),
            ("Giữa", lambda: dialog_x.setValue(50)),
            ("Phải", lambda: dialog_x.setValue(82)),
            ("Trên", lambda: dialog_y.setValue(18)),
            ("Dưới", lambda: dialog_y.setValue(82)),
        ]
        for index, (label, callback) in enumerate(align_actions):
            button = PushButton(label, dialog)
            button.clicked.connect(callback)
            align_row.addWidget(button, index // 3, index % 3)
        controls_layout.addLayout(align_row)

        safe_title = QLabel("Vùng an toàn")
        safe_title.setObjectName("autoSectionTitle")
        controls_layout.addWidget(safe_title)
        safe_row = QHBoxLayout()
        for label, y_value, h_value in (("Không", 90, 18), ("Nhỏ 5%", 82, 10), ("Trung bình", 78, 14), ("Lớn", 74, 18)):
            button = PushButton(label, dialog)
            button.clicked.connect(lambda _=False, y=y_value, h=h_value: (dialog_y.setValue(y), dialog_h.setValue(h)))
            safe_row.addWidget(button)
        controls_layout.addLayout(safe_row)

        preview_sync_title = QLabel("Đồng bộ preview")
        preview_sync_title.setObjectName("autoSectionTitle")
        controls_layout.addWidget(preview_sync_title)
        preview_sync_row = QHBoxLayout()
        preview_sync_row.setSpacing(8)
        aspect_combo = StableComboBox(dialog, visible_items=4, popup_width=220)
        for label in ("16:9 (1920x1080)", "9:16 (1080x1920)", "1:1 (1080x1080)"):
            aspect_combo.addItem(label)
        aspect_combo.setCurrentIndex(0)
        show_safe_check = CheckBox("Hiển thị vị trí phụ đề render", dialog)
        show_safe_check.setChecked(True)
        show_safe_check.toggled.connect(preview.set_subtitle_position_visible)
        preview_sync_row.addWidget(aspect_combo, 1)
        preview_sync_row.addWidget(show_safe_check)
        controls_layout.addLayout(preview_sync_row)

        def sync_spins(x_pct: int, y_pct: int, w_pct: int, h_pct: int) -> None:
            for spin, value in (
                (dialog_x, x_pct),
                (dialog_y, y_pct),
                (dialog_w, w_pct),
                (dialog_h, h_pct),
            ):
                spin.blockSignals(True)
                spin.setValue(max(spin.minimum(), min(spin.maximum(), int(value))))
                spin.blockSignals(False)

        preview.position_changed.connect(sync_spins)

        style = self._template_state.subtitle_style
        font_combo = StableComboBox(dialog, visible_items=10, popup_width=300)
        installed = set(QFontDatabase.families())
        fonts = [font for font in FAVORITE_FONTS if font in installed]
        if style.font and style.font not in fonts:
            fonts.insert(0, style.font)
        if not fonts:
            fonts = [style.font or "Segoe UI"]
        for font in fonts:
            font_combo.addItem(font)
            font_combo.setItemData(font_combo.count() - 1, QFont(font), Qt.FontRole)
        font_combo.setCurrentText(style.font or fonts[0])
        self._add_form_row(controls_layout, "Font", font_combo)

        size_spin = QSpinBox(dialog)
        size_spin.setRange(8, 160)
        size_spin.setValue(int(style.size))
        self._add_form_row(controls_layout, "Cỡ chữ", size_spin)

        style_combo = StableComboBox(dialog, visible_items=6, popup_width=260)
        for label, value in (
            ("Viền dễ đọc", "outline"),
            ("Thường", "normal"),
            ("Đậm", "bold"),
            ("Nghiêng", "italic"),
            ("Đổ bóng", "shadow"),
        ):
            style_combo.addItem(label, value)
        idx = style_combo.findData(style.style)
        style_combo.setCurrentIndex(max(0, idx))
        self._add_form_row(controls_layout, "Phong cách", style_combo)

        color_btn = PushButton(style.color or "#FFFFFF", dialog)
        bg_color_btn = PushButton(style.background_color or "#000000", dialog)
        self._set_color_button(color_btn, style.color or "#FFFFFF")
        self._set_color_button(bg_color_btn, style.background_color or "#000000")
        color_btn.clicked.connect(lambda: self._choose_button_color(color_btn))
        bg_color_btn.clicked.connect(lambda: self._choose_button_color(bg_color_btn))
        self._add_form_row(controls_layout, "Màu chữ", color_btn)
        bg_check = CheckBox("Bật nền chữ", dialog)
        bg_check.setChecked(bool(style.background_enabled))
        controls_layout.addWidget(bg_check)
        self._add_form_row(controls_layout, "Màu nền", bg_color_btn)
        opacity_slider = QSlider(Qt.Horizontal, dialog)
        opacity_slider.setRange(0, 100)
        opacity_slider.setValue(int(style.background_opacity))
        self._add_form_row(controls_layout, "Opacity", opacity_slider)
        
        bg_size_slider = QSlider(Qt.Horizontal, dialog)
        bg_size_slider.setRange(0, 20)
        bg_size_slider.setValue(max(0, min(20, int(getattr(style, "background_size", 2)))))
        self._add_form_row(controls_layout, "Đệm nền", bg_size_slider)

        def sync_to_state() -> None:
            self._sync_batch_position_dialog_to_state(
                dialog_x,
                dialog_y,
                dialog_w,
                dialog_h,
                font_combo,
                size_spin,
                style_combo,
                color_btn,
                bg_check,
                bg_color_btn,
                opacity_slider,
                bg_size_slider,
            )

        action_grid = QGridLayout()
        action_grid.setHorizontalSpacing(8)
        action_grid.setVerticalSpacing(8)
        save_common = PushButton("Lưu cấu hình chung", dialog)
        apply_current = PushButton("Áp dụng hiện tại", dialog)
        apply_selected = PushButton("Áp dụng dòng chọn", dialog)
        apply_all = PushButton("Áp dụng tất cả", dialog)
        save_common.clicked.connect(sync_to_state)
        apply_current.clicked.connect(lambda: (sync_to_state(), self._apply_to_current()))
        apply_selected.clicked.connect(lambda: (sync_to_state(), self._apply_to_selected()))
        apply_all.clicked.connect(lambda: (sync_to_state(), self._apply_to_all()))
        action_grid.addWidget(save_common, 0, 0, 1, 2)
        action_grid.addWidget(apply_current, 1, 0)
        action_grid.addWidget(apply_selected, 1, 1)
        action_grid.addWidget(apply_all, 2, 0, 1, 2)
        controls_layout.addLayout(action_grid)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, dialog)
        buttons.accepted.connect(lambda: (sync_to_state(), dialog.accept()))
        buttons.rejected.connect(dialog.reject)
        controls_layout.addStretch()
        controls_layout.addWidget(buttons)
        root.addWidget(controls, 0)
        root.addWidget(preview, 1)
        dialog.finished.connect(lambda _=0: preview.release())
        dialog.exec()

    def _sync_batch_position_dialog_to_state(
        self,
        dialog_x: QSpinBox,
        dialog_y: QSpinBox,
        dialog_w: QSpinBox,
        dialog_h: QSpinBox,
        font_combo: QComboBox,
        size_spin: QSpinBox,
        style_combo: QComboBox,
        color_btn: PushButton,
        bg_check: CheckBox,
        bg_color_btn: PushButton,
        opacity_slider: QSlider,
        bg_size_slider: QSlider = None,
    ) -> None:
        """Commit batch subtitle dialog values into the shared template state."""
        self.subtitleX.setValue(dialog_x.value())
        self.subtitleY.setValue(dialog_y.value())
        self.subtitleW.setValue(dialog_w.value())
        self.subtitleH.setValue(dialog_h.value())
        style = self._template_state.subtitle_style
        style.font = font_combo.currentText().strip() or "Segoe UI"
        style.size = size_spin.value()
        style.style = style_combo.currentData() or "outline"
        style.color = color_btn.property("selectedColor") or "#FFFFFF"
        style.background_enabled = bg_check.isChecked()
        style.background_color = bg_color_btn.property("selectedColor") or "#000000"
        style.background_opacity = max(0, min(100, opacity_slider.value()))
        if bg_size_slider is not None:
            style.background_size = max(0, min(20, bg_size_slider.value()))
        style.outline_enabled = style.style in ("outline", "bold")
        style.shadow_enabled = style.style == "shadow"
        self._position_values_changed()
        self._sync_inline_controls_from_state()

    @staticmethod
    def _set_color_button(button: QWidget, color: str) -> None:
        color = color if QColor(color).isValid() else "#FFFFFF"
        color = color.upper()
        if isinstance(button, AutoColorField):
            button.set_color(color)
            return
        swatch = QPixmap(18, 18)
        swatch.fill(Qt.transparent)
        painter = QPainter(swatch)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(255, 255, 255, 70), 1))
        painter.setBrush(QBrush(QColor(color)))
        painter.drawRoundedRect(QRectF(1, 1, 16, 16), 4, 4)
        painter.end()
        button.setIcon(QIcon(swatch))
        button.setIconSize(QSize(18, 18))
        button.setText(color)
        button.setProperty("selectedColor", color.upper())
        button.setStyleSheet(
            "QPushButton {"
            "background: rgba(8, 19, 31, 0.96);"
            "color: #F5FAFF;"
            "border: 1px solid rgba(85, 230, 255, 0.28);"
            "border-radius: 8px;"
            "padding: 6px 10px;"
            "text-align: left;"
            "}"
            "QPushButton:hover {"
            "border: 1px solid rgba(85, 230, 255, 0.60);"
            "background: rgba(17, 37, 55, 0.98);"
            "}"
        )

    def _choose_button_color(self, button: PushButton) -> None:
        current = QColor(button.property("selectedColor") or "#FFFFFF")
        dialog = ThemedColorPickerDialog(current.name().upper(), self)
        if dialog.exec() == QDialog.Accepted:
            chosen = dialog.selected_color()
            if chosen.isValid():
                self._set_color_button(button, chosen.name().upper())

    def _add_videos(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Chọn video để Auto Render",
            "",
            "Video files (*.mp4 *.mkv *.mov *.avi *.webm)",
        )
        if not paths:
            return
        config = self._collect_config()
        for path in paths:
            if not os.path.isfile(path):
                continue
            duration_label, resolution_label = self._video_meta_labels(path)
            self._tasks.append(
                AutoRenderTask(
                    path=path,
                    config=copy.deepcopy(config),
                    duration_label=duration_label,
                    resolution_label=resolution_label,
                    thumbnail=self._make_thumbnail(path),
                )
            )
            self._checked_task_paths.add(path)
        self._refresh_table()
        self._update_mode_state()
        self._reset_autosave_baseline(config)
        self._log(f"Đã thêm {len(paths)} video vào hàng đợi.")

    def _add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Chọn thư mục video", "")
        if not folder:
            return
        exts = {".mp4", ".mkv", ".mov", ".avi", ".webm"}
        paths = [
            str(path)
            for path in sorted(Path(folder).iterdir())
            if path.is_file() and path.suffix.lower() in exts
        ]
        if not paths:
            InfoBar.warning("Không có video", "Thư mục này chưa có file video hỗ trợ.", parent=self)
            return
        config = self._collect_config()
        existing = {task.path for task in self._tasks}
        added = 0
        for path in paths:
            if path in existing:
                continue
            duration_label, resolution_label = self._video_meta_labels(path)
            self._tasks.append(
                AutoRenderTask(
                    path=path,
                    config=copy.deepcopy(config),
                    duration_label=duration_label,
                    resolution_label=resolution_label,
                    thumbnail=self._make_thumbnail(path),
                )
            )
            self._checked_task_paths.add(path)
            added += 1
        self._refresh_table()
        self._update_mode_state()
        self._reset_autosave_baseline(config)
        self._log(f"Đã thêm {added} video từ thư mục.")

    def _import_subtitle_files(self) -> None:
        if not self.modeCombo.currentData():
            InfoBar.warning("Chưa chọn mode", "Hãy chọn cách lấy sub trước khi nhập phụ đề.", parent=self)
            return
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Chọn SRT/TXT để gán cho hàng video",
            "",
            "Subtitle files (*.srt *.txt);;All files (*.*)",
        )
        if not paths:
            return
        imported: list[str] = []
        for path in paths:
            if not os.path.isfile(path):
                continue
            try:
                imported.append(import_as_srt(path))
            except Exception as exc:
                self._log(f"Không nhập được phụ đề {Path(path).name}: {exc}")
        existing = set(self._subtitle_files)
        self._subtitle_files.extend(path for path in imported if path not in existing)
        self._update_subtitle_batch_status()
        self._log(f"Đã nhập {len(imported)} file phụ đề.")

    def _import_subtitle_folder(self) -> None:
        if not self.modeCombo.currentData():
            InfoBar.warning("Chưa chọn mode", "Hãy chọn cách lấy sub trước khi nhập phụ đề.", parent=self)
            return
        folder = QFileDialog.getExistingDirectory(self, "Chọn thư mục SRT/TXT", "")
        if not folder:
            return
        paths = [
            str(path)
            for path in sorted(Path(folder).iterdir())
            if path.is_file() and path.suffix.lower() in {".srt", ".txt"}
        ]
        if not paths:
            InfoBar.warning("Không có phụ đề", "Thư mục này chưa có file SRT/TXT.", parent=self)
            return
        imported: list[str] = []
        for path in paths:
            try:
                imported.append(import_as_srt(path))
            except Exception as exc:
                self._log(f"Không nhập được phụ đề {Path(path).name}: {exc}")
        existing = set(self._subtitle_files)
        self._subtitle_files.extend(path for path in imported if path not in existing)
        self._update_subtitle_batch_status()
        self._log(f"Đã nhập {len(imported)} file phụ đề từ thư mục.")

    def _update_subtitle_batch_status(self) -> None:
        if not hasattr(self, "subtitleBatchStatus"):
            return
        assigned = sum(1 for task in self._tasks if task.srt_path and os.path.isfile(task.srt_path))
        pool = len(self._subtitle_files)
        self.subtitleBatchStatus.setText(
            f"Pool SRT/TXT: {pool} file · Đã gán cho queue: {assigned}/{len(self._tasks)} video. "
            "Row đã có SRT sẽ render thẳng, không chạy OCR lại."
        )

    @staticmethod
    def _stem_key(path: str) -> str:
        return re.sub(r"[^a-z0-9]+", "", Path(path).stem.lower())

    def _mark_task_has_srt(self, task: AutoRenderTask, srt_path: str) -> None:
        task.srt_path = srt_path
        task.status = "Đã có SRT"
        task.progress = 0
        task.error_message = ""

    def _assign_subtitles_by_name(self) -> None:
        if not self._tasks:
            InfoBar.warning("Chưa có video", "Hãy thêm video vào queue trước.", parent=self)
            return
        if not self._subtitle_files:
            self._import_subtitle_files()
            if not self._subtitle_files:
                return
        subtitles = [(self._stem_key(path), path) for path in self._subtitle_files]
        matched = 0
        for task in self._tasks:
            video_key = self._stem_key(task.path)
            hit = next(
                (
                    path
                    for key, path in subtitles
                    if key == video_key or key.startswith(video_key) or video_key.startswith(key)
                ),
                "",
            )
            if hit:
                self._mark_task_has_srt(task, hit)
                matched += 1
        self._refresh_table()
        self._update_subtitle_batch_status()
        self._log(f"Đã gán phụ đề theo tên cho {matched}/{len(self._tasks)} video.")

    def _assign_subtitles_by_order(self) -> None:
        if not self._tasks:
            InfoBar.warning("Chưa có video", "Hãy thêm video vào queue trước.", parent=self)
            return
        if not self._subtitle_files:
            self._import_subtitle_files()
            if not self._subtitle_files:
                return
        count = min(len(self._tasks), len(self._subtitle_files))
        for index in range(count):
            self._mark_task_has_srt(self._tasks[index], self._subtitle_files[index])
        self._refresh_table()
        self._update_subtitle_batch_status()
        self._log(f"Đã gán phụ đề theo thứ tự cho {count} video.")

    def _assign_subtitle_to_current(self) -> None:
        row = self._current_row()
        if row < 0:
            InfoBar.warning("Chưa chọn dòng", "Hãy chọn một video cần gán phụ đề.", parent=self)
            return
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Chọn một SRT/TXT cho dòng hiện tại",
            "",
            "Subtitle files (*.srt *.txt);;All files (*.*)",
        )
        if not paths:
            return
        try:
            srt_path = import_as_srt(paths[0])
        except Exception as exc:
            InfoBar.error("Không nhập được phụ đề", str(exc), parent=self)
            return
        if srt_path not in self._subtitle_files:
            self._subtitle_files.append(srt_path)
        self._mark_task_has_srt(self._tasks[row], srt_path)
        self._refresh_table()
        self._update_subtitle_batch_status()
        self._log(f"Đã gán {Path(srt_path).name} cho {Path(self._tasks[row].path).name}.")

    def _translate_current(self) -> None:
        row = self._current_row()
        if row < 0:
            InfoBar.warning("Chưa chọn dòng", "Hãy chọn một video cần dịch phụ đề.", parent=self)
            return
        self._start_translation_rows([row])

    def _translate_selected(self) -> None:
        rows = self._selected_rows()
        if not rows:
            InfoBar.warning("Chưa chọn dòng", "Hãy tick hoặc chọn các video cần dịch.", parent=self)
            return
        self._start_translation_rows(rows)

    def _translate_all(self) -> None:
        self._start_translation_rows(list(range(len(self._tasks))))

    def _start_translation_rows(self, rows: list[int]) -> None:
        if self._is_running():
            InfoBar.warning("Đang xử lý", "Hãy chờ tác vụ hiện tại xong hoặc bấm dừng an toàn.", parent=self)
            return
        if not get_env_value("GEMINI_API_KEY"):
            InfoBar.error("Thiếu Gemini API key", "Hãy điền GEMINI_API_KEY trong file .env rồi mở lại app.", parent=self)
            return
        valid = [
            row
            for row in rows
            if 0 <= row < len(self._tasks)
            and self._tasks[row].srt_path
            and os.path.isfile(self._tasks[row].srt_path)
        ]
        missing = len(rows) - len(valid)
        if not valid:
            InfoBar.warning("Chưa có SRT", "Các dòng đã chọn chưa có SRT/TXT. Hãy nhập/gán SRT hoặc chạy OCR tạo SRT trước.", parent=self)
            return
        if missing:
            self._log(f"Bỏ qua {missing} dòng chưa có SRT.")
        self._translation_rows = valid[:]
        self._session_folder = ""
        self._set_running(True)
        self._start_next_translation()

    def _start_next_translation(self) -> None:
        if not self._translation_rows:
            self._translation_active_row = -1
            self._set_running(False)
            self._refresh_table()
            self._update_subtitle_batch_status()
            self._log("Dịch phụ đề hàng loạt hoàn tất.")
            return
        row = self._translation_rows.pop(0)
        if not (0 <= row < len(self._tasks)):
            QTimer.singleShot(0, self._start_next_translation)
            return
        task = self._tasks[row]
        self._translation_active_row = row
        task.status = "Đang dịch"
        task.progress = 5
        task.error_message = ""
        self._refresh_table()
        source = Path(task.srt_path).read_text(encoding="utf-8-sig", errors="replace")
        target_label = self.targetLanguageCombo.currentText() or "Tiếng Việt"
        worker = GeminiTranslationWorker(
            source,
            target_label,
            self.translationStyleCombo.currentText(),
        )
        thread = QThread(self)
        self._translation_thread = thread
        self._translation_worker = worker
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress.connect(self._translation_progress)
        worker.finished.connect(self._translation_finished)
        worker.failed.connect(self._translation_failed)
        worker.finished.connect(thread.quit)
        worker.failed.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(lambda: self._translation_thread_finished(thread))
        thread.start()

    def _translation_progress(self, value: int) -> None:
        row = self._translation_active_row
        if not (0 <= row < len(self._tasks)):
            return
        self._tasks[row].progress = max(5, min(95, int(value)))
        self.progressBar.setValue(self._tasks[row].progress)
        self._refresh_table()

    def _translation_finished(self, translated: str) -> None:
        row = self._translation_active_row
        if not (0 <= row < len(self._tasks)):
            return
        task = self._tasks[row]
        try:
            duration = probe_video(task.path).duration
        except Exception:
            duration = 0.0
        try:
            normalized = normalize_srt_content(translated, duration)
        except Exception:
            normalized = translated.strip() + "\n"
        folder = self._ensure_session_folder()
        output = self._unique_subtitle_path(
            folder,
            self._safe_stem(Path(task.path).stem + "_translated"),
        )
        Path(output).write_text(normalized, encoding="utf-8-sig")
        self._mark_task_has_srt(task, output)
        task.status = "Đã có SRT"
        task.progress = 0
        self._log(f"Đã dịch và gán SRT: {Path(output).name}")
        self._refresh_table()
        QTimer.singleShot(0, self._start_next_translation)

    def _translation_failed(self, message: str) -> None:
        row = self._translation_active_row
        if 0 <= row < len(self._tasks):
            self._mark_task_failed(self._tasks[row], f"Dịch phụ đề thất bại: {message}")
        self._log(f"Dịch phụ đề thất bại: {message}")
        self._refresh_table()
        QTimer.singleShot(0, self._start_next_translation)

    def _translation_thread_finished(self, thread: QThread | None = None) -> None:
        if thread is None or thread is self._translation_thread:
            self._translation_thread = None
            self._translation_worker = None

    def _generate_missing_subtitles(self) -> None:
        if self._is_running():
            return
        mode = self.modeCombo.currentData() or ""
        if not mode:
            InfoBar.warning("Chưa chọn mode", "Hãy chọn cách lấy sub trước.", parent=self)
            return
        missing = [task for task in self._tasks if not (task.srt_path and os.path.isfile(task.srt_path))]
        if not missing:
            InfoBar.success("Đủ SRT", "Tất cả video trong queue đã có SRT.", parent=self)
            return
        config = self._collect_config()
        config["render_video"] = False
        for task in missing:
            task.config = copy.deepcopy(config)
            task.status = "Chờ xử lý"
            task.progress = 0
            task.error_message = ""
        self._log(f"Sẽ tạo SRT cho {len(missing)} video còn thiếu.")
        self._start_queue(srt_only=True)

    def _ensure_session_folder(self) -> str:
        if not self._session_folder:
            base = self._base_output_folder()
            self._session_folder = os.path.join(base, datetime.now().strftime("%d.%m.%Y_%H.%M"))
        os.makedirs(self._session_folder, exist_ok=True)
        return self._session_folder

    def _remove_selected(self) -> None:
        rows = sorted(self._selected_rows(), reverse=True)
        if not rows:
            return
        for row in rows:
            if 0 <= row < len(self._tasks):
                del self._tasks[row]
        self._checked_task_paths.intersection_update({task.path for task in self._tasks})
        self._refresh_table()
        self._update_mode_state()

    def _refresh_failed_rows(self) -> None:
        for task in self._tasks:
            if task.status in {"Thất bại", "Đã dừng"}:
                task.status = "Chờ xử lý"
                task.progress = 0
                task.error_message = ""
        self._refresh_table()
        self._log("Đã làm mới các dòng lỗi/dừng.")

    def _selected_rows(self) -> list[int]:
        checked_rows = [
            index
            for index, task in enumerate(self._tasks)
            if task.path in self._checked_task_paths
        ]
        if checked_rows:
            return checked_rows
        return sorted({index.row() for index in self.queueTable.selectedIndexes()})

    def _current_row(self) -> int:
        row = self.queueTable.currentRow()
        if 0 <= row < len(self._tasks):
            return row
        rows = sorted({index.row() for index in self.queueTable.selectedIndexes()})
        return rows[0] if rows else -1

    def _queue_item_changed(self, item: QTableWidgetItem) -> None:
        if self._updating_queue_table or item.column() != 0:
            return
        path = item.data(Qt.UserRole)
        if not path:
            return
        if item.checkState() == Qt.CheckState.Checked:
            self._checked_task_paths.add(path)
            self._activate_queue_row(item.row())
        else:
            self._checked_task_paths.discard(path)
        self._sync_queue_header_checkbox()

    def _queue_header_clicked(self, section: int) -> None:
        if section != 0 or self._updating_queue_table:
            return
        if not self._tasks:
            return
        self._toggle_all_queue_rows()

    def _select_all_header_changed(self, state: int) -> None:
        if getattr(self, "_syncing_select_all_header", False) or self._updating_queue_table:
            return
        if not self._tasks:
            return
        check_state = Qt.CheckState(state)
        if check_state in (Qt.CheckState.Checked, Qt.CheckState.PartiallyChecked):
            self._checked_task_paths = {task.path for task in self._tasks}
        else:
            self._checked_task_paths.clear()
        self._refresh_table()

    def _toggle_all_queue_rows(self) -> None:
        all_checked = all(task.path in self._checked_task_paths for task in self._tasks)
        if all_checked:
            self._checked_task_paths.clear()
        else:
            self._checked_task_paths = {task.path for task in self._tasks}
        self._refresh_table()

    def _position_select_all_header_checkbox(self) -> None:
        if not hasattr(self, "selectAllHeaderCheck"):
            return
        header = self.queueTable.horizontalHeader()
        x = header.sectionViewportPosition(0) + max(0, (header.sectionSize(0) - self.selectAllHeaderCheck.width()) // 2)
        y = max(0, (header.height() - self.selectAllHeaderCheck.height()) // 2)
        self.selectAllHeaderCheck.move(x, y)
        self.selectAllHeaderCheck.raise_()
        self.selectAllHeaderCheck.show()

    def _position_queue_empty_label(self) -> None:
        if not hasattr(self, "queueEmptyLabel"):
            return
        rect = self.queueTable.viewport().rect().adjusted(18, 18, -18, -18)
        self.queueEmptyLabel.setGeometry(rect)
        self.queueEmptyLabel.raise_()

    def _update_queue_empty_state(self) -> None:
        if not hasattr(self, "queueEmptyLabel"):
            return
        self.queueEmptyLabel.setVisible(not self._tasks)
        self._position_queue_empty_label()

    def eventFilter(self, obj, event) -> bool:
        if hasattr(self, "queueTable") and obj is self.queueTable.viewport():
            if event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
                QTimer.singleShot(0, self._position_queue_empty_label)
        return super().eventFilter(obj, event)

    def _sync_queue_header_checkbox(self) -> None:
        if not hasattr(self, "selectAllHeaderCheck"):
            return
        total = len(self._tasks)
        checked = sum(1 for task in self._tasks if task.path in self._checked_task_paths)
        if total == 0 or checked == 0:
            state = Qt.CheckState.Unchecked
        elif checked == total:
            state = Qt.CheckState.Checked
        else:
            state = Qt.CheckState.PartiallyChecked
        self._syncing_select_all_header = True
        self.selectAllHeaderCheck.setCheckState(state)
        self.selectAllHeaderCheck.setEnabled(total > 0 and not self._is_running())
        self._syncing_select_all_header = False
        self._position_select_all_header_checkbox()

    def _queue_selection_changed(self) -> None:
        rows = sorted({index.row() for index in self.queueTable.selectedIndexes()})
        if not rows:
            return
        self._activate_queue_row(rows[0])

    def _activate_queue_row(self, row: int) -> None:
        if 0 <= row < len(self._tasks):
            task = self._tasks[row]
            if task.config.get("batch_subtitle_style") is not None:
                self._template_state.subtitle_style = self._coerce_subtitle_style(task.config["batch_subtitle_style"])
                self._sync_inline_controls_from_state()
            self.subtitlePositionPreviewCheck.blockSignals(True)
            self.subtitlePositionPreviewCheck.setChecked(bool(task.config.get("show_subtitle_position_preview", False)))
            self.subtitlePositionPreviewCheck.blockSignals(False)
            self._subtitle_position_preview_changed(self.subtitlePositionPreviewCheck.isChecked())
            for spin, key, legacy_key in (
                (self.subtitleX, "subtitle_x_pct", "x_pct"),
                (self.subtitleY, "subtitle_y_pct", "y_pct"),
                (self.subtitleW, "subtitle_w_pct", "w_pct"),
                (self.subtitleH, "subtitle_h_pct", "h_pct"),
            ):
                if key in task.config or legacy_key in task.config:
                    spin.blockSignals(True)
                    spin.setValue(int(task.config.get(key, task.config.get(legacy_key))))
                    spin.blockSignals(False)
            self.previewFrame.set_caption(
                f"16:9\n{Path(task.path).name}\nMode: {task.config.get('mode_label', '—')}"
            )
            self.previewFrame.set_position(
                self.subtitleX.value(),
                self.subtitleY.value(),
                self.subtitleW.value(),
                self.subtitleH.value(),
            )
            self._ocr_x_pct = int(task.config.get("ocr_x_pct", 50))
            self._ocr_y_pct = int(task.config.get("ocr_y_pct", 84))
            self._ocr_w_pct = int(task.config.get("ocr_w_pct", 90))
            self._ocr_h_pct = int(task.config.get("ocr_h_pct", 14))
            self.previewFrame.set_ocr_region(
                self._ocr_x_pct,
                self._ocr_y_pct,
                self._ocr_w_pct,
                self._ocr_h_pct,
            )
            self.previewFrame.load_video(task.path)
            self._refresh_audio_streams(task.path)
            self._reset_autosave_baseline()

    def _refresh_audio_streams(self, path: str) -> None:
        self.audioStreamCombo.clear()
        streams = probe_audio_streams(path)
        if not streams:
            _add_combo_item(self.audioStreamCombo, "Không tìm thấy audio track", -1)
            return
        for stream in streams:
            title = f"Track {stream['ordinal'] + 1} · {stream['language']} · {stream['codec']} · {stream['channels']} kênh"
            if stream["title"]:
                title += f" · {stream['title']}"
            _add_combo_item(self.audioStreamCombo, title, stream["ordinal"])

    def _apply_to_current(self) -> None:
        row = self._current_row()
        if row < 0:
            InfoBar.warning("Chưa chọn dòng", "Hãy chọn một video trong hàng đợi.", parent=self)
            return
        self._apply_config_to_rows([row], "dòng hiện tại")

    def _apply_to_selected(self) -> None:
        rows = self._selected_rows()
        if not rows:
            InfoBar.warning("Chưa chọn dòng", "Hãy chọn các video cần áp dụng.", parent=self)
            return
        self._apply_config_to_rows(rows, "các dòng đã chọn")

    def _apply_to_all(self) -> None:
        self._apply_config_to_rows(list(range(len(self._tasks))), "toàn bộ hàng đợi")

    def _apply_config_to_rows(self, rows: list[int], label: str) -> None:
        if not self.modeCombo.currentData():
            InfoBar.warning("Chưa chọn mode", "Hãy chọn mode trước khi áp dụng cấu hình.", parent=self)
            return
        config = self._collect_config()
        for row in rows:
            if 0 <= row < len(self._tasks):
                self._tasks[row].config = copy.deepcopy(config)
        self._refresh_table()
        self._log(f"Đã áp dụng cấu hình cho {label}.")

    def _refresh_table(self) -> None:
        self._checked_task_paths.intersection_update({task.path for task in self._tasks})
        self._updating_queue_table = True
        try:
            self.queueTable.setRowCount(len(self._tasks))
            for row, task in enumerate(self._tasks):
                self.queueTable.setRowHeight(row, 84)

                check_item = QTableWidgetItem("")
                check_item.setData(Qt.UserRole, task.path)
                check_item.setTextAlignment(Qt.AlignCenter)
                check_item.setFlags(
                    Qt.ItemFlag.ItemIsUserCheckable
                    | Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsSelectable
                )
                check_item.setCheckState(
                    Qt.CheckState.Checked
                    if task.path in self._checked_task_paths
                    else Qt.CheckState.Unchecked
                )
                self.queueTable.setItem(row, 0, check_item)

                index_item = QTableWidgetItem(str(row + 1))
                index_item.setTextAlignment(Qt.AlignCenter)
                self.queueTable.setItem(row, 1, index_item)
                self.queueTable.setCellWidget(row, 2, self._make_video_cell(task))

                subtitle_name = Path(task.srt_path).name if task.srt_path else "Chưa có"
                subtitle_status = "Đã dịch" if task.srt_path and "translated" in Path(task.srt_path).stem.lower() else ("Đã có SRT" if task.srt_path else "Chưa có")
                subtitle_item = QTableWidgetItem(f"{subtitle_name}\n{subtitle_status}")
                subtitle_item.setToolTip(task.srt_path or "Chưa gán phụ đề")
                if task.srt_path:
                    subtitle_item.setForeground(QBrush(QColor("#4dde80")))
                else:
                    subtitle_item.setForeground(QBrush(QColor("#ffce48")))
                self.queueTable.setItem(row, 3, subtitle_item)

                has_effective_mode = bool(task.config.get("mode") or self.modeCombo.currentData())
                mode_source = task.config.get("mode_label")
                if not mode_source and self.modeCombo.currentData():
                    mode_source = f"{self.modeCombo.currentText()} (hiện tại)"
                mode_text = (mode_source or "Chưa chọn mode").replace("Video ", "")
                mode_item = QTableWidgetItem(mode_text)
                mode_item.setToolTip(mode_item.text())
                if not has_effective_mode:
                    mode_item.setForeground(QBrush(QColor("#ffce48")))
                self.queueTable.setItem(row, 4, mode_item)

                match_text = "Tự động\nKhớp" if task.srt_path else ("—\nChờ mode" if not has_effective_mode else "—\nChờ SRT")
                match_item = QTableWidgetItem(match_text)
                match_item.setForeground(QBrush(QColor("#4dde80" if task.srt_path else ("#ffce48" if not has_effective_mode else "#9db2c7"))))
                self.queueTable.setItem(row, 5, match_item)

                output_value = task.output_path or ""
                if task.error_message:
                    output_text = "Lỗi\nXem chi tiết"
                    output_tip = task.error_message
                elif not has_effective_mode:
                    output_text = "Chưa\ncấu hình"
                    output_tip = "Chưa đủ điều kiện chạy: hãy chọn mode xử lý trước."
                else:
                    output_text = "MP4\nH264 1080p" if task.output_path else "—"
                    output_tip = output_value or "Chưa render"
                output_item = QTableWidgetItem(output_text)
                output_item.setToolTip(output_tip)
                self.queueTable.setItem(row, 6, output_item)

                display_status = "Chưa chọn mode" if not has_effective_mode else task.status
                self.queueTable.setCellWidget(row, 7, self._make_status_progress_widget(task, display_status))

                btn = PushButton("⋮")
                btn.setObjectName("autoIconButton")
                btn.setToolTip("Thao tác dòng")
                btn.setFixedSize(38, 34)
                btn.setEnabled(not self._is_running())
                btn.clicked.connect(lambda _checked=False, r=row, anchor=btn: self._show_row_actions(r, anchor))
                self.queueTable.setCellWidget(row, 8, btn)
        finally:
            self._updating_queue_table = False
        self._sync_queue_header_checkbox()
        self._update_queue_empty_state()
        self._update_summary()
        self._update_queue_meta()
        self._update_subtitle_batch_status()
        self.startBtn.setEnabled(bool(self._tasks) and bool(self.modeCombo.currentData()) and not self._is_running())

    def _show_row_actions(self, row: int, anchor: QWidget) -> None:
        if not (0 <= row < len(self._tasks)):
            return
        task = self._tasks[row]
        menu = QMenu(self)
        menu.setObjectName("autoRowActionMenu")
        menu.setStyleSheet(
            "QMenu#autoRowActionMenu { background:#101d2a; color:#f4f8ff; border:1px solid #27445d; border-radius:8px; padding:6px; }"
            "QMenu#autoRowActionMenu::item { padding:8px 28px 8px 12px; border-radius:6px; }"
            "QMenu#autoRowActionMenu::item:selected { background:#123a4b; color:#4bdff2; }"
            "QMenu#autoRowActionMenu::item:disabled { color:#6f8192; }"
            "QMenu#autoRowActionMenu::separator { height:1px; background:#27445d; margin:5px 8px; }"
        )

        edit_action = menu.addAction("Sửa / nạp cấu hình dòng này")
        edit_action.triggered.connect(lambda: self._edit_row_config(row))

        copy_clip_action = menu.addAction("Copy cấu hình dòng")
        copy_clip_action.triggered.connect(lambda: self._copy_row_config_to_clipboard(row))

        copy_selected_action = menu.addAction("Copy config → dòng đã chọn")
        copy_selected_action.setEnabled(any(r != row for r in self._selected_rows()))
        copy_selected_action.triggered.connect(lambda: self._copy_row_config_to_selected(row))

        copy_all_action = menu.addAction("Copy config → tất cả video")
        copy_all_action.setEnabled(len(self._tasks) > 1)
        copy_all_action.triggered.connect(lambda: self._copy_row_config_to_all(row))

        duplicate_action = menu.addAction("Nhân bản dòng")
        duplicate_action.triggered.connect(lambda: self._duplicate_row(row))

        menu.addSeparator()

        open_action = menu.addAction("Mở output / SRT")
        open_action.setEnabled(bool(task.output_path or task.srt_path) and os.path.exists(task.output_path or task.srt_path))
        open_action.triggered.connect(lambda: self._open_row_output(row))

        delete_action = menu.addAction("Xóa dòng")
        delete_action.triggered.connect(lambda: self._delete_row(row))

        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def _edit_row_config(self, row: int) -> None:
        if not (0 <= row < len(self._tasks)):
            return
        self.queueTable.selectRow(row)
        self._activate_queue_row(row)
        self._log(f"Đã nạp cấu hình dòng {row + 1} để chỉnh sửa.")

    def _row_config_snapshot(self, row: int) -> dict:
        task = self._tasks[row]
        config_snapshot = task.config or self._collect_config()
        return copy.deepcopy(config_snapshot)

    def _copy_row_config_to_clipboard(self, row: int) -> None:
        if not (0 <= row < len(self._tasks)):
            return
        payload = {
            "video": self._tasks[row].path,
            "config": self._normalize_config_value(self._row_config_snapshot(row)),
        }
        QApplication.clipboard().setText(json.dumps(payload, ensure_ascii=False, indent=2))
        self._log(f"Đã copy cấu hình dòng {row + 1} vào clipboard.")

    def _copy_row_config_to_selected(self, row: int) -> None:
        targets = [r for r in self._selected_rows() if r != row]
        self._copy_row_config_to_rows(row, targets, "các dòng đã chọn")

    def _copy_row_config_to_all(self, row: int) -> None:
        targets = [index for index in range(len(self._tasks)) if index != row]
        self._copy_row_config_to_rows(row, targets, "tất cả video")

    def _copy_row_config_to_rows(self, source_row: int, target_rows: list[int], label: str) -> None:
        if not (0 <= source_row < len(self._tasks)) or not target_rows:
            return
        config_snapshot = self._row_config_snapshot(source_row)
        for target_row in target_rows:
            if 0 <= target_row < len(self._tasks):
                keep_srt = self._tasks[target_row].srt_path
                keep_output = self._tasks[target_row].output_path
                self._tasks[target_row].config = copy.deepcopy(config_snapshot)
                self._tasks[target_row].srt_path = keep_srt
                self._tasks[target_row].output_path = keep_output
        self._refresh_table()
        self._log(f"Đã copy config dòng {source_row + 1} cho {label}.")

    def _duplicate_row(self, row: int) -> None:
        if self._is_running() or not (0 <= row < len(self._tasks)):
            return
        clone = copy.deepcopy(self._tasks[row])
        clone.status = "Chờ xử lý"
        clone.progress = 0
        clone.error_message = ""
        clone.output_path = ""
        self._tasks.insert(row + 1, clone)
        self._refresh_table()
        self._update_mode_state()
        self._log(f"Đã nhân bản dòng {row + 1}.")

    def _delete_row(self, row: int) -> None:
        if self._is_running() or not (0 <= row < len(self._tasks)):
            return
        removed = self._tasks.pop(row)
        self._checked_task_paths.discard(removed.path)
        self._refresh_table()
        self._update_mode_state()
        self._log(f"Đã xóa dòng {row + 1}.")

    def _update_queue_meta(self) -> None:
        if not hasattr(self, "queueMetaLabel"):
            return
        total_seconds = 0
        for task in self._tasks:
            if not task.duration_label or ":" not in task.duration_label:
                continue
            try:
                minutes, seconds = task.duration_label.split(":")[-2:]
                total_seconds += int(minutes) * 60 + int(seconds)
            except Exception:
                pass
        hours, rem = divmod(total_seconds, 3600)
        minutes, seconds = divmod(rem, 60)
        self.queueMetaLabel.setText(f"Tổng: {len(self._tasks)} video        Thời lượng: {hours:02d}:{minutes:02d}:{seconds:02d}")

    def _open_row_output(self, row: int) -> None:
        if not (0 <= row < len(self._tasks)):
            return
        path = self._tasks[row].output_path or self._tasks[row].srt_path
        if path and os.path.exists(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _choose_output_folder(self) -> None:
        current = str(self._settings.value("auto_render/base_folder", os.path.join(APP_ROOT, "output")))
        folder = QFileDialog.getExistingDirectory(self, "Chọn thư mục lưu batch", current)
        if folder:
            self._settings.setValue("auto_render/base_folder", folder)
            self._log(f"Thư mục lưu batch: {folder}")

    def _base_output_folder(self) -> str:
        return str(self._settings.value("auto_render/base_folder", os.path.join(APP_ROOT, "output")))

    @staticmethod
    def _mark_task_failed(task: AutoRenderTask, message: str) -> None:
        task.status = "Thất bại"
        task.progress = 0
        task.error_message = message

    def _start_queue(self, srt_only: bool = False) -> None:
        if self._is_running():
            return
        if not self.modeCombo.currentData():
            InfoBar.warning("Chưa chọn mode", "Hãy chọn mode xử lý trước.", parent=self)
            return
        if not self._tasks:
            InfoBar.warning("Chưa có video", "Hãy thêm ít nhất một video vào hàng đợi.", parent=self)
            return
        run_rows = self._rows_for_run_scope()
        if not run_rows:
            InfoBar.warning(
                "Chưa có video trong phạm vi",
                "Hãy chọn video hoặc đổi phạm vi sang Tất cả video.",
                parent=self,
            )
            return
        scoped_tasks = [self._tasks[row] for row in run_rows if 0 <= row < len(self._tasks)]
        ai_modes = {"ai_hardsub", "audio"}
        if any(
            not (task.srt_path and os.path.isfile(task.srt_path))
            and (task.config.get("mode") or self.modeCombo.currentData()) in ai_modes
            for task in scoped_tasks
        ):
            if not get_env_value("GEMINI_API_KEY"):
                InfoBar.error("Thiếu Gemini API key", "Hãy điền GEMINI_API_KEY trong file .env rồi mở lại app.", parent=self)
                return
        if not srt_only:
            self._session_folder = ""
        self._ensure_session_folder()
        self._stop_requested = False
        self._srt_generation_only = bool(srt_only)
        self._active_run_rows = set(run_rows)
        self._set_running(True)
        self._log(f"Bắt đầu Auto Render ({self._scope_mode()}). Output: {self._session_folder}")
        self._run_next_task()

    def _run_next_task(self) -> None:
        if self._stop_requested:
            self._srt_generation_only = False
            self._active_run_rows = None
            self._set_running(False)
            return
        self._current_index = -1
        eligible_status = {"Chờ xử lý", "Đã dừng"} if self._srt_generation_only else {"Chờ xử lý", "Đã dừng", "Đã có SRT"}
        for index, task in enumerate(self._tasks):
            if self._active_run_rows is not None and index not in self._active_run_rows:
                continue
            if self._srt_generation_only and task.srt_path and os.path.isfile(task.srt_path):
                continue
            if task.status in eligible_status:
                self._current_index = index
                break
        if self._current_index < 0:
            self._srt_generation_only = False
            self._active_run_rows = None
            self._set_running(False)
            self.progressBar.setValue(100)
            self._log("Hoàn tất hàng đợi.")
            return

        task = self._tasks[self._current_index]
        task.status = "Đang xử lý"
        task.progress = 0
        task.error_message = ""
        self._refresh_table()
        config = task.config or self._collect_config()
        mode = config.get("mode") or ""
        self._log(f"Đang xử lý: {Path(task.path).name} · {config.get('mode_label')}")

        try:
            metadata = probe_video(task.path)
        except Exception as exc:
            message = f"Không đọc được video: {exc}"
            self._mark_task_failed(task, message)
            self._log(message)
            self._refresh_table()
            QTimer.singleShot(0, self._run_next_task)
            return

        if task.srt_path and os.path.isfile(task.srt_path):
            if config.get("render_video", True):
                task.progress = 82
                self._log(f"Đã có SRT, bỏ qua bước tạo sub: {Path(task.srt_path).name}")
                self._start_render(task)
            else:
                task.status = "Hoàn thành"
                task.progress = 100
                self._refresh_table()
                QTimer.singleShot(0, self._run_next_task)
            return

        if mode == "ocr_local":
            crop = self._ocr_crop(metadata, config)
            output_path = self._unique_subtitle_path(
                self._session_folder,
                self._safe_stem(Path(task.path).stem + "_ocr"),
            )
            language_code = config.get("source_ocr_code") or "auto"
            if language_code == "auto":
                message = (
                    "OCR local cần chọn ngôn ngữ gốc cụ thể. Nếu muốn tự động nhận diện, hãy dùng mode AI nhận dạng subtitle cứng."
                )
                self._mark_task_failed(task, message)
                self._log(message)
                self._refresh_table()
                QTimer.singleShot(0, self._run_next_task)
                return
            worker = LocalOCRSubtitleWorker(
                task.path,
                output_path,
                crop,
                language_code,
                config.get("ocr_mode") or "accurate",
            )
        elif mode == "ai_hardsub":
            crop = self._ocr_crop(metadata, config)
            worker = GeminiVideoSubtitleWorker(
                task.path,
                crop,
                config.get("target_language") or "",
                config.get("translation_style") or "",
                source_language=config.get("source_language") or "auto",
            )
        elif mode == "audio":
            if config.get("audio_stream", 0) == -1:
                message = "Video không có audio track phù hợp."
                self._mark_task_failed(task, message)
                self._log(message)
                self._refresh_table()
                QTimer.singleShot(0, self._run_next_task)
                return
            worker = GeminiAudioSubtitleWorker(
                task.path,
                source_language=config.get("source_language") or "auto",
                target_language=config.get("target_language") or "",
                translation_style=config.get("translation_style") or "",
                identify_speakers=bool(config.get("identify_speakers")),
                include_sound_cues=bool(config.get("include_sound_cues")),
                audio_stream_index=int(config.get("audio_stream") or 0),
            )
        else:
            message = "Mode chưa hợp lệ."
            self._mark_task_failed(task, message)
            self._log(message)
            self._refresh_table()
            QTimer.singleShot(0, self._run_next_task)
            return

        self._current_thread = QThread(self)
        self._current_worker = worker
        worker.moveToThread(self._current_thread)
        self._current_thread.started.connect(worker.run)
        worker.progress.connect(self._ai_progress)
        worker.finished.connect(self._ai_finished)
        worker.failed.connect(self._ai_failed)
        worker.finished.connect(self._current_thread.quit)
        worker.failed.connect(self._current_thread.quit)
        self._current_thread.finished.connect(worker.deleteLater)
        self._current_thread.finished.connect(self._thread_finished)
        self._current_thread.start()

    def _ocr_crop(self, metadata, config: dict) -> tuple[int, int, int, int]:
        width = max(1, metadata.width)
        height = max(1, metadata.height)
        # OCR crop is not the same thing as final subtitle render position.
        # New configs use ocr_*; x/y/w/h are only legacy fallback for old queue rows.
        w_pct = config.get("ocr_w_pct", config.get("w_pct", 90))
        h_pct = config.get("ocr_h_pct", config.get("h_pct", 14))
        x_pct = config.get("ocr_x_pct", config.get("x_pct", 50))
        y_pct = config.get("ocr_y_pct", config.get("y_pct", 84))
        w = max(2, round(width * w_pct / 100))
        h = max(2, round(height * h_pct / 100))
        x = round(width * x_pct / 100 - w / 2)
        y = round(height * y_pct / 100 - h / 2)
        x = max(0, min(width - w, x))
        y = max(0, min(height - h, y))
        return (x, y, w, h)

    def _ai_progress(self, value: int, message: str) -> None:
        if not (0 <= self._current_index < len(self._tasks)):
            return
        task = self._tasks[self._current_index]
        task.progress = max(task.progress, min(80, int(value * 0.8)))
        self.progressBar.setValue(task.progress)
        self._refresh_table()
        self._log(message)

    def _ai_finished(self, path: str) -> None:
        if not (0 <= self._current_index < len(self._tasks)):
            return
        task = self._tasks[self._current_index]
        task.srt_path = path
        task.progress = 82
        self._log(f"SRT đã tạo: {path}")
        if task.config.get("render_video", True):
            self._start_render(task)
        else:
            task.status = "Đã có SRT"
            task.progress = 0
            self._refresh_table()
            QTimer.singleShot(0, self._run_next_task)

    def _ai_failed(self, message: str) -> None:
        if 0 <= self._current_index < len(self._tasks):
            task = self._tasks[self._current_index]
            self._mark_task_failed(task, f"AI thất bại: {message}")
        self._log(f"AI thất bại: {message}")
        self._refresh_table()
        QTimer.singleShot(0, self._run_next_task)

    def _thread_finished(self) -> None:
        self._current_thread = None
        self._current_worker = None

    def _start_render(self, task: AutoRenderTask) -> None:
        try:
            state = self._build_render_state(task)
            output_path = self._unique_output_path(
                self._session_folder,
                self._safe_stem(Path(task.path).stem + "_auto_render"),
            )
            command = build_export_command(state, output_path)
        except Exception as exc:
            message = f"Không tạo được lệnh render: {exc}"
            self._mark_task_failed(task, message)
            self._log(message)
            self._refresh_table()
            QTimer.singleShot(0, self._run_next_task)
            return
        self._render_expected_duration = command.expected_duration
        task.output_path = output_path
        task.status = "Đang render"
        task.progress = 85
        task.error_message = ""
        self._refresh_table()
        self._render_process.start(command.program, command.arguments)
        if not self._render_process.waitForStarted(3000):
            message = "Không khởi động được FFmpeg."
            self._mark_task_failed(task, message)
            self._log(message)
            self._refresh_table()
            QTimer.singleShot(0, self._run_next_task)

    def _build_render_state(self, task: AutoRenderTask) -> VideoProjectState:
        metadata = probe_video(task.path)
        state = VideoProjectState()
        state.set_video(task.path, metadata)
        snapshot = task.config.get("template_snapshot") or {}
        if not snapshot:
            template = (
                self._menu_state
                if task.config.get("use_menu_template") and self._menu_state is not None
                else self._template_state
            )
            snapshot = self._snapshot_template_state(template)
        self._apply_template_snapshot(state, snapshot)
        batch_style = task.config.get("batch_subtitle_style")
        if batch_style is not None:
            state.subtitle_style = self._coerce_subtitle_style(batch_style)
        state.srt_path = task.srt_path
        state.subtitle_source_path = task.srt_path
        width, height = state.output_dimensions()
        x_pct = task.config.get("subtitle_x_pct", task.config.get("x_pct", 50))
        y_pct = task.config.get("subtitle_y_pct", task.config.get("y_pct", 90))
        w_pct = task.config.get("subtitle_w_pct", task.config.get("w_pct", 90))
        h_pct = task.config.get("subtitle_h_pct", task.config.get("h_pct", 18))
        state.subtitle_style.x = width * x_pct / 100
        state.subtitle_style.y = height * y_pct / 100
        state.subtitle_style.scale_x = max(0.25, min(5.0, state.subtitle_style.scale_x * (w_pct / 90)))
        state.subtitle_style.scale_y = max(0.25, min(5.0, state.subtitle_style.scale_y * (h_pct / 18)))
        return state

    def _read_render_output(self) -> None:
        text = bytes(self._render_process.readAllStandardOutput()).decode(errors="replace")
        match = re.findall(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)", text)
        if not match or not (0 <= self._current_index < len(self._tasks)):
            return
        hours, minutes, seconds = match[-1]
        elapsed = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
        progress = min(99, 85 + round(elapsed / max(self._render_expected_duration, 0.1) * 14))
        self._tasks[self._current_index].progress = progress
        self.progressBar.setValue(progress)
        self._refresh_table()

    def _render_finished(self, exit_code: int, _status) -> None:
        if not (0 <= self._current_index < len(self._tasks)):
            return
        task = self._tasks[self._current_index]
        if exit_code == 0 and task.output_path and os.path.exists(task.output_path):
            task.status = "Hoàn thành"
            task.progress = 100
            task.error_message = ""
            self._log(f"Render xong: {task.output_path}")
        else:
            message = f"FFmpeg dừng với mã lỗi {exit_code}."
            self._mark_task_failed(task, message)
            self._log(message)
        self._refresh_table()
        QTimer.singleShot(0, self._run_next_task)

    def _stop_queue(self) -> None:
        self._stop_requested = True
        self._srt_generation_only = False
        self._active_run_rows = None
        if self._current_worker and hasattr(self._current_worker, "cancel"):
            self._current_worker.cancel()
        if self._render_process.state() != QProcess.NotRunning:
            self._render_process.kill()
            self._render_process.waitForFinished(2000)
        if 0 <= self._current_index < len(self._tasks):
            self._tasks[self._current_index].status = "Đã dừng"
        self._refresh_table()
        self._set_running(False)
        self._log("Đã yêu cầu dừng an toàn.")

    def _set_running(self, running: bool) -> None:
        has_mode = bool(self.modeCombo.currentData())
        self.modeCombo.setEnabled(not running)
        for widget in (
            self.sourceLanguageCombo,
            self.targetLanguageCombo,
            self.translationStyleCombo,
            self.inlineFontCombo,
            self.inlineSizeSpin,
            self.inlineTextColorBtn,
            self.inlineStyleCombo,
            self.inlineBackgroundCheck,
            self.inlineBgColorBtn,
            self.inlineOpacitySlider,
            self.inlineBgSizeSlider,
            self.basicSubtitleStyleBtn,
            self.advancedSubtitleStyleBtn,
            self.subtitlePositionPreviewCheck,
            self.ocrEditBtn,
            self.inlineOutlineCheck,
            self.inlineOutlineSize,
            self.inlineOutlineColor,
            self.inlineShadowCheck,
            self.inlineShadowSize,
            self.inlineShadowColor,
            self.positionPresetCombo,
            self.subtitleX,
            self.subtitleY,
            self.subtitleW,
            self.subtitleH,
            self.zoomModeCombo,
            self.zoomSlider,
            self.speedSlider,
            self.rotationSlider,
            self.previewFpsCombo,
            self.outputFpsCombo,
            self.volumeSlider,
            self.muteCheck,
            self.importSubtitleBtn,
            self.importSubtitleFolderBtn,
            self.batchSubtitlePositionBtn,
            self.removeSelectedBtn,
            self.clearSelectedBtn,
            self.refreshQueueBtn,
            self.bulkActionCombo,
            self.applyCurrentBtn,
            self.applySelectedBtn,
            self.applyAllBtn,
            self.templateCheck,
            self.renderVideoCheck,
            self.scopeCurrentCheck,
            self.scopeSelectedCheck,
            self.scopeAllCheck,
            self.afterOpenFolderCheck,
            self.afterNotifyCheck,
        ):
            widget.setEnabled(not running and has_mode)
        for card in getattr(self, "_template_cards", []):
            card.setEnabled(not running and has_mode)
        self.addVideosBtn.setEnabled(not running)
        self.addFolderBtn.setEnabled(not running)
        self.startBtn.setEnabled(not running and bool(self._tasks) and has_mode)
        self.stopBtn.setEnabled(running)
        if hasattr(self, "batchSubtitlePositionBtn"):
            self.batchSubtitlePositionBtn.setEnabled(
                not running and has_mode and self.subtitlePositionPreviewCheck.isChecked()
            )
        self._sync_background_control_state()
        self._sync_queue_header_checkbox()
        self._refresh_save_state()

    def _is_running(self) -> bool:
        return (
            self._render_process.state() != QProcess.NotRunning
            or self._current_thread is not None
            or self._translation_thread is not None
        )

    def _open_session_folder(self) -> None:
        path = self._session_folder or self._base_output_folder()
        if path and os.path.isdir(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _log(self, message: str) -> None:
        now = datetime.now().strftime("%H:%M:%S")
        self.logArea.appendPlainText(f"●  {now}  {message}")
        scrollbar = self.logArea.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _clear_log(self) -> None:
        self.logArea.clear()

    @staticmethod
    def _safe_stem(stem: str) -> str:
        stem = re.sub(r'[<>:"/\\|?*]+', "_", stem).strip(" .")
        return stem or "auto_render"

    @staticmethod
    def _unique_output_path(folder: str, stem: str) -> str:
        path = os.path.join(folder, f"{stem}.mp4")
        number = 2
        while os.path.exists(path):
            path = os.path.join(folder, f"{stem}_{number}.mp4")
            number += 1
        return path

    @staticmethod
    def _unique_subtitle_path(folder: str, stem: str) -> str:
        path = os.path.join(folder, f"{stem}.srt")
        number = 2
        while os.path.exists(path):
            path = os.path.join(folder, f"{stem}_{number}.srt")
            number += 1
        return path

    def apply_theme(self, is_dark: bool) -> None:
        t = enterprise_tokens(is_dark)
        bg = t["bg"]
        surface = t["surface"]
        border = t["border"]
        text = t["text"]
        muted = t["muted"]
        field = t["field"]
        field_alt = t["field_alt"]
        preview = t["preview"]
        static_surface = "#e7f1f8"
        accordion_surface = "#f3f8fc"
        if is_dark:
            surface = "#0f1e2f"
            border = "#2a415a"
            muted = "#a7b9ce"
            field = "#071725"
            field_alt = "#0d2033"
            static_surface = "#10233a"
            accordion_surface = "rgba(18,34,54,180)"
        self.setStyleSheet(
            f"#AutoRenderInterface {{ background:{bg}; color:{text}; }}"
            f"CardWidget#autoCard {{ background:{surface}; border:1px solid {border}; border-radius:8px; }}"
            f"CardWidget#autoSidePanel {{ background:{surface}; border:1px solid {border}; border-radius:8px; }}"
            f"CardWidget#autoStickySaveCard {{ background:{surface}; border:1px solid {border}; border-radius:8px; }}"
            f"CardWidget#autoInlineCard {{ background:{t['surface_alt']}; border:1px solid {border}; border-radius:8px; }}"
            f"QLabel#autoSideTitle {{ color:{text}; font-size:13px; font-weight:900; letter-spacing:0px; background:transparent; }}"
            f"QLabel#autoSideChevron {{ color:{muted}; font-size:18px; font-weight:900; background:transparent; }}"
            f"QScrollArea#autoLeftScroll {{ background:transparent; border:none; }}"
            f"QScrollArea#autoLeftScroll QWidget#autoLeftViewport, QWidget#autoLeftContent {{ background:transparent; }}"
            f"QFrame#autoAccordionSection {{ background:{accordion_surface}; border:1px solid {border}; border-radius:8px; }}"
            f"QFrame#autoAccordionSection[expanded='true'] {{ background:{t['surface_alt']}; border-color:{border}; }}"
            f"QFrame#autoAccordionSection[static='true'] {{ background:{static_surface}; border-color:{border}; }}"
            f"QWidget#autoAccordionHeaderWrap {{ background:transparent; }}"
            f"QPushButton#autoAccordionHeader {{ background:transparent; border:0px; color:{text}; text-align:left; padding:8px 11px; font-weight:900; min-height:36px; }}"
            f"QPushButton#autoAccordionHeader:hover {{ background:{t['accent_soft']}; color:{text}; }}"
            f"QLabel#autoAccordionChevron {{ color:{muted}; font-size:18px; font-weight:900; background:transparent; }}"
            f"QWidget#autoAccordionBody {{ background:transparent; }}"
            f"QScrollBar:vertical {{ background:transparent; width:8px; margin:2px; }}"
            f"QScrollBar::handle:vertical {{ background:{t['border']}; border-radius:4px; min-height:36px; }}"
            f"QScrollBar::handle:vertical:hover {{ background:{t['accent']}; }}"
            f"QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background:transparent; }}"
            f"QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height:0px; border:none; background:transparent; }}"
            f"QScrollBar:horizontal {{ background:transparent; height:8px; margin:2px; }}"
            f"QScrollBar::handle:horizontal {{ background:{t['border']}; border-radius:4px; min-width:36px; }}"
            f"QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background:transparent; }}"
            f"QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width:0px; border:none; background:transparent; }}"
            f"QSplitter#autoMainSplitter::handle {{ background:{t['border_soft']}; border-left:1px solid {border}; border-right:1px solid {border}; margin:8px 2px; border-radius:4px; }}"
            f"QSplitter#autoMainSplitter::handle:hover {{ background:{t['accent']}; border-color:{t['accent']}; }}"
            f"QLabel#autoSectionTitle {{ color:{text}; font-size:14px; font-weight:900; background:transparent; }}"
            f"QLabel#autoSectionHint, QLabel#autoHelper {{ color:{muted}; font-size:12px; background:transparent; }}"
            f"QLabel#autoMiniTitle {{ color:{text}; font-size:12px; font-weight:900; background:transparent; margin-top:4px; }}"
            f"QLabel#autoQueueEmpty {{ color:{muted}; background:{preview}; border:1px dashed {t['border_soft']}; border-radius:8px; padding:18px; font-size:13px; }}"
            f"QLabel#autoDropTitle {{ color:{t['text_soft']}; font-size:13px; font-weight:800; background:transparent; }}"
            f"QFrame#autoDropZone {{ background:{preview}; border:1px dashed {border}; border-radius:8px; }}"
            f"QFrame#autoSubtitleImportBox {{ background:{field_alt}; border:1px dashed {border}; border-radius:8px; }}"
            f"QFrame#autoSubtitleControlCard {{ background:transparent; border:0px; }}"
            f"QLabel#autoSubtitleMiniPreview {{ background:rgba(255,255,255,22); color:{text}; border:1px dashed {t['accent']}; border-radius:7px; font-size:15px; font-weight:900; letter-spacing:0px; }}"
            f"QPushButton#autoSubtitleControlButton {{ background:{t['accent_soft']}; color:{t['primary']}; border:1px solid {t['accent']}; }}"
            f"QPushButton#autoTinyButton {{ min-height:30px; padding:5px 10px; border-radius:7px; }}"
            f"QPushButton#autoTinyActiveButton {{ min-height:30px; padding:5px 10px; border-radius:7px; background:{t['accent_soft']}; color:{t['primary']}; border:1px solid {t['accent']}; }}"
            f"QWidget#autoColorField {{ background:{field}; border:1px solid {border}; border-radius:7px; }}"
            f"QWidget#autoColorField:hover {{ border-color:{t['accent']}; background:{field_alt}; }}"
            f"QLineEdit#autoColorHex {{ background:transparent; border:0px; color:{text}; padding:0px; min-height:24px; }}"
            f"QLabel#autoColorSwatch {{ border-radius:4px; }}"
            f"QLabel#autoSliderValue {{ color:{text}; font-size:12px; font-weight:800; background:transparent; }}"
            f"QStackedWidget#autoInlineModePanel {{ background:{field_alt}; border:1px solid {border}; border-radius:8px; padding:8px; }}"
            f"QLineEdit, QComboBox, QSpinBox, QTableWidget, QPlainTextEdit {{"
            f" background:{field}; color:{text}; border:1px solid {border}; border-radius:7px;"
            " selection-background-color:#29c7d8; padding:7px 10px; min-height:36px; }"
            f"QComboBox {{ padding-right:34px; }}"
            f"QComboBox:hover, QLineEdit:hover, QSpinBox:hover {{ border-color:{t['accent']}; background:{field_alt}; }}"
            f"QComboBox:disabled {{ background:{t['disabled_bg']}; color:{t['disabled_text']}; border-color:{t['border_soft']}; }}"
            f"QComboBox QAbstractItemView {{ background:{field_alt}; color:{text}; border:1px solid {border};"
            " border-radius:8px; padding:4px; outline:0px; selection-background-color:#1f6f84; }}"
            f"QComboBox::drop-down {{ border:0px; border-left:1px solid {border}; width:34px; background:{t['surface_strong']}; border-top-right-radius:7px; border-bottom-right-radius:7px; }}"
            f"QTableWidget#autoQueueTable {{ background:{preview}; border:1px solid {border}; border-radius:8px; gridline-color:{t['border_soft']}; }}"
            f"QTableWidget#autoQueueTable::item {{ border-bottom:1px solid {t['border_soft']}; }}"
            f"QTableWidget#autoQueueTable::item:selected {{ background:{t['accent_soft']}; color:{text}; }}"
            f"QTableWidget#autoQueueTable::indicator {{ width:16px; height:16px; border:1px solid {border}; border-radius:4px; background:{field}; }}"
            f"QTableWidget#autoQueueTable::indicator:checked {{ background:{t['primary']}; border-color:{t['primary']}; }}"
            f"QCheckBox#autoHeaderSelectAll {{ background:transparent; spacing:0px; }}"
            f"QCheckBox#autoHeaderSelectAll::indicator {{ width:18px; height:18px; border:1px solid {t['accent']}; border-radius:5px; background:{field}; }}"
            f"QCheckBox#autoHeaderSelectAll::indicator:checked {{ background:{t['primary']}; border-color:{t['primary']}; }}"
            f"QCheckBox#autoHeaderSelectAll::indicator:indeterminate {{ background:{t['warning']}; border-color:{t['warning']}; }}"
            f"QHeaderView::section, QTableWidget#autoQueueTable QHeaderView::section {{ background:{'#091727' if is_dark else '#e8f0f7'}; color:{text}; padding:8px; border:0; border-right:1px solid {border}; font-weight:800; min-height:38px; }}"
            f"QFrame#autoPreviewFrame {{ background:{preview}; border:1px solid {border}; border-radius:8px; }}"
            f"QWidget#autoVideoPreview {{ background:{preview}; border:1px solid {border}; border-radius:8px; }}"
            f"QWidget#autoVideoPreview CardWidget#videoContainer {{ background:{preview}; border:1px solid {border}; border-radius:8px; }}"
            f"QWidget#autoVideoPreview QWidget#blackContainer, QWidget#autoVideoPreview QLabel#videoDisplay {{ background:#000000; border-radius:6px; color:{muted}; }}"
            f"QLabel#autoPreviewTime {{ color:{muted}; font-family:Consolas; font-size:12px; background:transparent; }}"
            f"QLabel#autoPreviewLabel {{ color:{muted}; font-size:14px; background:transparent; }}"
            f"QLabel#autoSampleSubtitleLabel {{ color:#ffffff; background:rgba(40,44,50,165); border:1px dashed rgba(245,250,255,190); border-radius:2px; font-weight:900; letter-spacing:0px; }}"
            f"QPushButton {{ background:{t['surface_strong']}; color:{text}; border:1px solid {border}; border-radius:7px; font-weight:700; min-height:32px; padding:6px 12px; }}"
            f"QPushButton:hover {{ background:{t['accent_soft']}; border-color:{t['accent']}; }}"
            f"QPushButton:disabled {{ background:{t['disabled_bg']}; color:{t['disabled_text']}; border-color:{t['border_soft']}; }}"
            f"QPushButton#autoSecondaryButton {{ background:{t['surface_strong']}; color:{t['text_soft']}; border:1px solid {border}; }}"
            f"QPushButton#autoAddButton {{ background:{field_alt}; color:{t['primary']}; border:1px solid {t['accent']}; }}"
            f"QPushButton#autoDangerButton {{ background:rgba(255,83,100,34); color:{t['danger']}; border:1px solid rgba(255,83,100,135); }}"
            f"QPushButton#autoRunButton {{ background:{t['primary']}; color:#061117; border:1px solid {t['primary']}; border-radius:7px; font-size:15px; font-weight:900; min-height:42px; }}"
            f"QPushButton#autoStopButton {{ background:{t['disabled_bg']}; color:{t['muted']}; border-color:{t['border_soft']}; }}"
            f"QPushButton#autoIconButton {{ min-width:34px; max-width:40px; padding:4px; }}"
            f"QSlider::groove:horizontal {{ height:4px; background:{t['border_soft']}; border-radius:2px; }}"
            f"QSlider::sub-page:horizontal {{ background:{t['primary']}; border-radius:2px; }}"
            f"QSlider::add-page:horizontal {{ background:{t['border_soft']}; border-radius:2px; }}"
            f"QSlider::handle:horizontal {{ width:14px; height:14px; margin:-5px 0; border-radius:7px; background:#f4f8fc; border:1px solid {t['accent']}; }}"
            f"QWidget#autoVideoCell, QWidget#autoProgressCell, QWidget#autoStateProgressCell {{ background:transparent; }}"
            f"QLabel#autoVideoThumb {{ background:{field_alt}; border:1px solid {border}; border-radius:7px; color:{muted}; }}"
            f"QLabel#autoVideoName {{ color:{text}; font-weight:800; background:transparent; }}"
            f"QLabel#autoVideoMeta {{ color:{muted}; font-size:11px; background:transparent; }}"
            f"QLabel#autoProgressText {{ color:{text}; font-weight:800; background:transparent; }}"
            f"QLabel#autoStatusText_muted {{ color:{muted}; font-weight:800; background:transparent; }}"
            f"QLabel#autoStatusText_success {{ color:{t['success']}; font-weight:900; background:transparent; }}"
            f"QLabel#autoStatusText_accent {{ color:{t['accent']}; font-weight:900; background:transparent; }}"
            f"QLabel#autoStatusText_warning {{ color:{t['warning']}; font-weight:900; background:transparent; }}"
            f"QLabel#autoStatusText_danger {{ color:{t['danger']}; font-weight:900; background:transparent; }}"
            f"QLabel#autoSummaryPill_muted {{ background:{field_alt}; color:{muted}; border:1px solid {border}; border-radius:8px; padding:5px 8px; font-weight:800; }}"
            f"QLabel#autoSummaryPill_success {{ background:rgba(77,222,128,24); color:{t['success']}; border:1px solid rgba(77,222,128,96); border-radius:8px; padding:5px 8px; font-weight:800; }}"
            f"QLabel#autoSummaryPill_accent {{ background:rgba(53,215,233,26); color:{t['accent']}; border:1px solid rgba(53,215,233,96); border-radius:8px; padding:5px 8px; font-weight:800; }}"
            f"QLabel#autoSummaryPill_warning {{ background:rgba(255,206,72,24); color:{t['warning']}; border:1px solid rgba(255,206,72,96); border-radius:8px; padding:5px 8px; font-weight:800; }}"
            f"QLabel#autoSummaryPill_danger {{ background:rgba(255,83,100,24); color:{t['danger']}; border:1px solid rgba(255,83,100,96); border-radius:8px; padding:5px 8px; font-weight:800; }}"
            f"QLabel#autoStatusPill_muted {{ color:{muted}; background:{field_alt}; border:1px solid {border}; border-radius:8px; padding:4px 10px; font-weight:800; }}"
            f"QLabel#autoStatusPill_success {{ color:{t['success']}; background:rgba(77,222,128,24); border:1px solid rgba(77,222,128,96); border-radius:8px; padding:4px 10px; font-weight:800; }}"
            f"QLabel#autoStatusPill_accent {{ color:{t['accent']}; background:rgba(53,215,233,26); border:1px solid rgba(53,215,233,96); border-radius:8px; padding:4px 10px; font-weight:800; }}"
            f"QLabel#autoStatusPill_warning {{ color:{t['warning']}; background:rgba(255,206,72,24); border:1px solid rgba(255,206,72,96); border-radius:8px; padding:4px 10px; font-weight:800; }}"
            f"QLabel#autoStatusPill_danger {{ color:{t['danger']}; background:rgba(255,83,100,24); border:1px solid rgba(255,83,100,96); border-radius:8px; padding:4px 10px; font-weight:800; }}"
            f"QPlainTextEdit#autoLogArea {{ background:{preview}; color:{t['text_soft']}; border:1px solid {border}; border-radius:8px; padding:10px; font:12px Consolas; }}"
        )
        self.subtitleLabel.setStyleSheet(f"color:{muted}; background:transparent;")
        if hasattr(self, "queueTable"):
            self.queueTable.viewport().setStyleSheet(f"background:{preview}; color:{text};")
            self.queueTable.horizontalHeader().setStyleSheet(
                "QHeaderView::section {"
                f"background:{'#091727' if is_dark else '#e8f0f7'};"
                f"color:{text};"
                f"border:0px; border-right:1px solid {border};"
                "padding:9px; font-weight:800;"
                "}"
            )
        if hasattr(self, "leftScroll"):
            self.leftScroll.viewport().setStyleSheet("background:transparent;")
            self.leftScroll.verticalScrollBar().setStyleSheet(
                "QScrollBar:vertical { background:transparent; width:8px; margin:2px; }"
                f"QScrollBar::handle:vertical {{ background:{border}; border-radius:4px; min-height:36px; }}"
                f"QScrollBar::handle:vertical:hover {{ background:{t['accent']}; }}"
                "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background:transparent; }"
                "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0px; background:transparent; }"
            )
        for card in getattr(self, "_template_cards", []):
            if hasattr(card, "apply_theme"):
                card.apply_theme(is_dark)

    def on_activated(self) -> None:
        if hasattr(self, "leftScroll"):
            self.leftScroll.verticalScrollBar().setValue(0)

    def closeEvent(self, event) -> None:
        self._stop_queue()
        if hasattr(self, "previewFrame"):
            self.previewFrame.release()
        super().closeEvent(event)

    def shutdown(self) -> None:
        self._stop_queue()
        if hasattr(self, "previewFrame"):
            self.previewFrame.release()
