"""Interactive video canvas with playback and live editor overlays."""

import copy
import math
import os
import re

import cv2
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPainter,
    QPen,
    QPolygonF,
    QPixmap,
)
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from qfluentwidgets import FluentIcon, PushButton

from backend.services.log_service import LogService
from backend.services.video_project_state import VideoProjectState
from ui.enterprise_theme import enterprise_tokens


class FullscreenPreviewDialog(QDialog):
    """Windowed player for the live edited preview.

    It drives the same preview pipeline as the editor, so transforms and
    overlays stay identical instead of opening the unedited source video.
    """

    def __init__(self, source_panel, parent=None):
        super().__init__(parent)
        self._source_panel = source_panel
        self.setWindowTitle("I’m Dsut · Xem trước video")
        self.resize(1100, 760)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        self.setStyleSheet(
            "QDialog { background:#05080d; }"
            "QLabel { color:#dce7f1; background:transparent; }"
            "QSlider::groove:horizontal { height:4px; background:#334154; }"
            "QSlider::sub-page:horizontal { background:#39c4d7; }"
            "QSlider::handle:horizontal { width:14px; margin:-5px 0; "
            "border-radius:7px; background:#eaf7fa; }"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        self._label = QLabel("Nhấn Esc hoặc nút X để đóng")
        self._label.setAlignment(Qt.AlignCenter)
        self._label.setMinimumSize(640, 360)
        self._label.setStyleSheet(
            "color:#8190a3; background:#000; border:1px solid #283547;"
            "border-radius:8px;"
        )
        layout.addWidget(self._label, 1)

        seek_row = QHBoxLayout()
        self._current_time = QLabel("00:00")
        self._seek = QSlider(Qt.Horizontal)
        self._seek.setRange(0, max(0, source_panel._total_frames - 1))
        self._seek.sliderMoved.connect(self._seek_to)
        self._total_time = QLabel(
            self._format_time(source_panel._total_frames / max(source_panel._fps, 1))
        )
        seek_row.addWidget(self._current_time)
        seek_row.addWidget(self._seek, 1)
        seek_row.addWidget(self._total_time)
        layout.addLayout(seek_row)

        controls = QHBoxLayout()
        controls.addStretch()
        back = PushButton("−5 giây")
        back.clicked.connect(lambda: self._skip(-5))
        self._play = PushButton("Phát")
        self._play.setIcon(FluentIcon.PLAY)
        self._play.clicked.connect(self._toggle_play)
        forward = PushButton("+5 giây")
        forward.clicked.connect(lambda: self._skip(5))
        close_button = PushButton("Đóng")
        close_button.clicked.connect(self.close)
        controls.addWidget(back)
        controls.addWidget(self._play)
        controls.addWidget(forward)
        controls.addSpacing(18)
        controls.addWidget(close_button)
        controls.addStretch()
        layout.addLayout(controls)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh)
        self._timer.start(33)
        self._refresh()
        if not source_panel._state.is_playing:
            QTimer.singleShot(0, self._toggle_play)

    def _refresh(self) -> None:
        image = self._source_panel._last_image
        if image is None:
            return
        self._label.setPixmap(
            QPixmap.fromImage(image).scaled(
                self._label.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
        )
        frame = self._source_panel._state.current_frame
        self._seek.blockSignals(True)
        self._seek.setValue(frame)
        self._seek.blockSignals(False)
        self._current_time.setText(
            self._format_time(frame / max(self._source_panel._fps, 1))
        )
        playing = self._source_panel._state.is_playing
        self._play.setText("Tạm dừng" if playing else "Phát")
        self._play.setIcon(FluentIcon.PAUSE if playing else FluentIcon.PLAY)

    def _toggle_play(self) -> None:
        if (
            not self._source_panel._state.is_playing
            and self._source_panel._state.current_frame
            >= self._source_panel._total_frames - 1
        ):
            self._source_panel._set_frame(0, sync_audio=True)
        self._source_panel._toggle_play()
        self._refresh()

    def _seek_to(self, frame: int) -> None:
        self._source_panel._set_frame(frame, sync_audio=True)
        self._refresh()

    def _skip(self, seconds: int) -> None:
        target = self._source_panel._state.current_frame + round(
            seconds * self._source_panel._fps
        )
        target = max(0, min(self._source_panel._total_frames - 1, target))
        self._source_panel._set_frame(target, sync_audio=True)
        self._refresh()

    @staticmethod
    def _format_time(seconds: float) -> str:
        seconds = max(0, int(seconds))
        minutes, seconds = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        return (
            f"{hours:02d}:{minutes:02d}:{seconds:02d}"
            if hours
            else f"{minutes:02d}:{seconds:02d}"
        )

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Space:
            self._toggle_play()
            return
        if event.key() in (Qt.Key_Escape, Qt.Key_F11):
            self.close()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:
        self._source_panel.stop()
        super().closeEvent(event)


class InteractiveCanvas(QLabel):
    pressed = Signal(QPointF)
    moved = Signal(QPointF)
    released = Signal(QPointF)
    key_action = Signal(int, int)

    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.setFocus()
            self.pressed.emit(event.position())
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        self.moved.emit(event.position())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.released.emit(event.position())
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:
        self.key_action.emit(event.key(), int(event.modifiers().value))
        super().keyPressEvent(event)


class PreviewPanel(QWidget):
    HANDLE_SIZE = 18

    def __init__(self, state: VideoProjectState, parent=None):
        super().__init__(parent)
        self.setObjectName("PreviewPanel")
        self.setMinimumHeight(420)
        self._state = state
        self._capture = None
        self._total_frames = 0
        self._fps = 30.0
        self._playhead = 0.0
        self._raw_frame = None
        self._raw_frame_index = -1
        self._last_image = None
        self._display_rect = QRectF()
        self._logo_cache = (None, None)
        self._logo_qimage_cache = (None, QImage())
        self._srt_cache = (None, [])
        self._drag = None
        self._guide_lines = []
        self._show_safe_area = False
        self._has_audio = False

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._next_frame)
        self._audio_output = QAudioOutput(self)
        self._media_player = QMediaPlayer(self)
        self._media_player.setAudioOutput(self._audio_output)
        self._media_player.errorOccurred.connect(self._on_media_error)
        self._media_player.mediaStatusChanged.connect(self._on_media_status)
        self._state.state_changed.connect(self.refresh)
        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(9)

        info_row = QHBoxLayout()
        info_row.setSpacing(12)
        file_info = QVBoxLayout()
        file_info.setSpacing(2)
        self._file_name = QLabel("Xem trước")
        self._file_name.setStyleSheet("font-size:12px; font-weight:700;")
        self._video_details = QLabel("FPS —  •  Chất lượng —")
        self._resolution = QLabel("16:9")
        file_info.addWidget(self._file_name)
        file_info.addWidget(self._video_details)
        info_row.addLayout(file_info)
        info_row.addStretch()
        info_row.addWidget(self._resolution, 0, Qt.AlignTop)

        self._canvas = InteractiveCanvas("🎬\n\nChọn một video để bắt đầu\nKéo thả video hoặc nhấn “Chọn video”")
        self._canvas.setAlignment(Qt.AlignCenter)
        self._canvas.setMinimumSize(480, 270)
        self._canvas.setMaximumHeight(500)
        self._canvas.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._canvas.setStyleSheet(
            "background: #070b12; color: #607086; border: 1px solid #263244;"
            "border-radius: 10px; font-size: 14px;"
        )
        self._canvas.pressed.connect(self._canvas_pressed)
        self._canvas.moved.connect(self._canvas_moved)
        self._canvas.released.connect(self._canvas_released)
        self._canvas.key_action.connect(self._canvas_key_action)

        seek_row = QHBoxLayout()
        self._current_time = QLabel("00:00")
        self._seek = QSlider(Qt.Horizontal)
        self._seek.setRange(0, 0)
        self._seek.sliderPressed.connect(self._pause_for_seek)
        self._seek.sliderReleased.connect(self._seek_released)
        self._total_time = QLabel("00:00")
        for label in (self._current_time, self._total_time):
            label.setStyleSheet("font:11px Consolas;")
        seek_row.addWidget(self._current_time)
        seek_row.addWidget(self._seek, 1)
        seek_row.addWidget(self._total_time)

        controls = QHBoxLayout()
        controls.addStretch()
        back = PushButton("-5 giây")
        back.setIcon(FluentIcon.LEFT_ARROW)
        back.clicked.connect(lambda: self._skip(-5))
        self._play = PushButton("Phát")
        self._play.setIcon(FluentIcon.PLAY)
        self._play.clicked.connect(self._toggle_play)
        forward = PushButton("+5 giây")
        forward.setIcon(FluentIcon.RIGHT_ARROW)
        forward.clicked.connect(lambda: self._skip(5))
        for button, button_width in (
            (back, 90),
            (self._play, 80),
            (forward, 90),
        ):
            button.setFixedHeight(30)
            button.setFixedWidth(button_width)
            controls.addWidget(button)
        controls.addStretch()

        layout.addLayout(info_row)
        layout.addWidget(self._canvas)
        layout.addLayout(seek_row)
        layout.addLayout(controls)
        self.apply_theme(True)

    def apply_theme(self, dark: bool) -> None:
        t = enterprise_tokens(dark)
        secondary = t["muted"]
        self.setStyleSheet(
            f"#PreviewPanel {{ background:{t['surface']}; border:1px solid {t['border']}; border-radius:14px; }}"
        )
        self._file_name.setStyleSheet(
            f"font-size:13px; font-weight:900; color:{t['text']}; background:transparent;"
        )
        self._resolution.setStyleSheet(
            f"font-size:12px; font-weight:700; color:{secondary};"
        )
        self._video_details.setStyleSheet(
            f"font-size:11px; color:{secondary};"
        )
        for label in (self._current_time, self._total_time):
            label.setStyleSheet(
                "font:11px Consolas;"
                f"color:{t['text_soft']};"
            )
        self._canvas.setStyleSheet(
            f"background:qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 {t['field_alt']}, stop:1 {t['preview']}); color:{t['muted']};"
            f"border:1px solid {t['border']};"
            "border-radius:12px; font-size:14px;"
        )

    def load_video(self, path: str) -> None:
        self.stop()
        if self._capture:
            self._capture.release()
        self._capture = cv2.VideoCapture(path)
        if not self._capture.isOpened():
            self._capture = None
            LogService.instance().error("OpenCV không thể mở video để preview.")
            return

        self._total_frames = max(int(self._capture.get(cv2.CAP_PROP_FRAME_COUNT)), 1)
        self._fps = self._capture.get(cv2.CAP_PROP_FPS) or 30.0
        self._seek.setRange(0, self._total_frames - 1)
        self._seek.setValue(0)
        self._state.current_frame = 0
        self._playhead = 0.0
        self._raw_frame = None
        self._raw_frame_index = -1
        self._has_audio = bool(
            self._state.metadata and self._state.metadata.audio_codec
        )
        if self._has_audio:
            self._media_player.setSource(QUrl.fromLocalFile(path))
            self._sync_audio_settings()
        else:
            self._media_player.setSource(QUrl())
        self._update_video_header()
        self._total_time.setText(self._format_time(self._total_frames / self._fps))
        self.refresh()
        LogService.instance().info(
            "Preview đã sẵn sàng. Có thể kéo chữ, phụ đề, logo và blur trực tiếp."
        )

    def stop(self) -> None:
        self._timer.stop()
        self._media_player.pause()
        self._state.is_playing = False
        if hasattr(self, "_play"):
            self._play.setText("Phát")
            self._play.setIcon(FluentIcon.PLAY)

    def open_fullscreen(self) -> None:
        if self._last_image is None:
            LogService.instance().warning("Hãy chọn video trước khi xem toàn màn hình.")
            return
        dialog = FullscreenPreviewDialog(self, self)
        dialog.exec()

    def close(self) -> bool:
        self.stop()
        if self._capture:
            self._capture.release()
            self._capture = None
        self._media_player.stop()
        return super().close()

    def _toggle_play(self) -> None:
        if not self._capture:
            return
        self._state.is_playing = not self._state.is_playing
        if self._state.is_playing:
            self._play.setText("Tạm dừng")
            self._play.setIcon(FluentIcon.PAUSE)
            if self._has_audio:
                self._sync_audio_settings()
                self._media_player.setPosition(
                    round(self._state.current_frame / self._fps * 1000)
                )
                self._media_player.play()
            self._restart_timer()
        else:
            self.stop()

    def _preview_display_fps(self) -> float:
        requested = self._state.preview_fps
        return max(1.0, requested if requested > 0 else self._fps)

    def _restart_timer(self) -> None:
        self._playhead = float(self._state.current_frame)
        self._timer.start(max(1, round(1000 / self._preview_display_fps())))

    def _next_frame(self) -> None:
        display_fps = self._preview_display_fps()
        if (
            self._has_audio
            and self._media_player.playbackState() == QMediaPlayer.PlayingState
        ):
            target = round(self._media_player.position() / 1000 * self._fps)
            self._playhead = float(target)
        else:
            self._playhead += (
                self._fps * max(self._state.speed, 0.01) / display_fps
            )
            target = round(self._playhead)
        if target >= self._total_frames:
            self.stop()
            return
        if target == self._state.current_frame:
            return
        self._set_frame(target, sync_playhead=False)

    def _pause_for_seek(self) -> None:
        self._timer.stop()
        self._media_player.pause()

    def _seek_released(self) -> None:
        self._set_frame(self._seek.value(), sync_audio=True)
        if self._state.is_playing:
            if self._has_audio:
                self._media_player.play()
            self._restart_timer()

    def _skip(self, seconds: int) -> None:
        if not self._capture:
            return
        target = self._state.current_frame + round(seconds * self._fps)
        self._set_frame(
            max(0, min(target, self._total_frames - 1)),
            sync_audio=True,
        )

    def _set_frame(
        self,
        frame_index: int,
        *,
        sync_playhead: bool = True,
        sync_audio: bool = False,
    ) -> None:
        self._state.current_frame = frame_index
        if sync_playhead:
            self._playhead = float(frame_index)
        if sync_audio and self._has_audio:
            self._media_player.setPosition(round(frame_index / self._fps * 1000))
        self._seek.setValue(frame_index)
        self._current_time.setText(self._format_time(frame_index / self._fps))
        self.refresh()

    def refresh(self) -> None:
        if not self._capture:
            return
        if (
            self._raw_frame is None
            or self._raw_frame_index != self._state.current_frame
        ):
            target = self._state.current_frame
            delta = target - self._raw_frame_index
            if self._raw_frame is not None and 0 < delta <= 12:
                frame = None
                for _ in range(delta):
                    ok, frame = self._capture.read()
                    if not ok:
                        return
            else:
                self._capture.set(cv2.CAP_PROP_POS_FRAMES, target)
                ok, frame = self._capture.read()
                if not ok:
                    return
            self._raw_frame = frame
            self._raw_frame_index = target

        frame = self._apply_pixel_effects(self._raw_frame.copy())
        image = self._to_qimage(frame)
        self._paint_vector_overlays(image)
        self._last_image = image
        self._display_image(image)
        self._update_video_header()
        self._sync_audio_settings()
        if self._state.is_playing:
            expected = max(1, round(1000 / self._preview_display_fps()))
            if expected != self._timer.interval():
                self._timer.setInterval(expected)

    def _apply_pixel_effects(self, frame):
        height, width = frame.shape[:2]
        zoom = max(self._state.zoom, 1.0)
        if zoom > 1.001:
            crop_width = max(1, round(width / zoom))
            crop_height = max(1, round(height / zoom))
            x0, y0 = (width - crop_width) // 2, (height - crop_height) // 2
            frame = cv2.resize(
                frame[y0 : y0 + crop_height, x0 : x0 + crop_width],
                (width, height),
                interpolation=cv2.INTER_LINEAR,
            )
        if self._state.flip_horizontal:
            frame = cv2.flip(frame, 1)
        if self._state.rotation == 90:
            frame = cv2.rotate(frame, cv2.ROTATE_90_CLOCKWISE)
        elif self._state.rotation == 180:
            frame = cv2.rotate(frame, cv2.ROTATE_180)
        elif self._state.rotation == 270:
            frame = cv2.rotate(frame, cv2.ROTATE_90_COUNTERCLOCKWISE)

        height, width = frame.shape[:2]
        current_time = self._state.current_time()
        for region in self._state.blur_regions:
            if not self._is_active(region.start_time, region.duration, current_time):
                continue
            x1 = max(0, min(region.x, width - 1))
            y1 = max(0, min(region.y, height - 1))
            x2 = max(x1 + 1, min(region.x + region.width, width))
            y2 = max(y1 + 1, min(region.y + region.height, height))
            kernel = max(3, region.strength * 2 + 1)
            if kernel % 2 == 0:
                kernel += 1
            if abs(region.rotation) < 0.01:
                roi = frame[y1:y2, x1:x2]
                frame[y1:y2, x1:x2] = cv2.GaussianBlur(
                    roi, (kernel, kernel), 0
                )
            else:
                center = (
                    region.x + region.width / 2,
                    region.y + region.height / 2,
                )
                points = cv2.boxPoints(
                    (center, (region.width, region.height), region.rotation)
                ).astype("int32")
                mask = frame[:, :, 0] * 0
                cv2.fillConvexPoly(mask, points, 255)
                blurred = cv2.GaussianBlur(frame, (kernel, kernel), 0)
                frame[mask > 0] = blurred[mask > 0]

        return frame

    def _logo_image(self, path: str):
        if self._logo_cache[0] != path:
            self._logo_cache = (path, cv2.imread(path, cv2.IMREAD_UNCHANGED))
        return self._logo_cache[1]

    def _logo_qimage(self, path: str) -> QImage:
        if self._logo_qimage_cache[0] != path:
            self._logo_qimage_cache = (path, QImage(path))
        return self._logo_qimage_cache[1]

    def _paint_vector_overlays(self, image: QImage) -> None:
        painter = QPainter(image)
        painter.setRenderHint(QPainter.Antialiasing)
        current_time = self._state.current_time()

        for overlay_index, overlay in enumerate(self._state.text_overlays):
            if not overlay.text or not self._is_active(
                overlay.start_time, overlay.duration, current_time
            ):
                continue
            font = self._text_font(overlay.font, overlay.size)
            metrics = QFontMetricsF(font)
            base_rect = metrics.boundingRect(overlay.text or " ")
            center = self._unrotated_item_rect(
                "text", overlay_index
            ).center()
            painter.save()
            painter.translate(center)
            painter.rotate(overlay.rotation)
            painter.scale(
                overlay.scale * overlay.scale_x,
                overlay.scale * overlay.scale_y,
            )
            font.setBold(overlay.style == "bold")
            font.setItalic(overlay.style == "italic")
            painter.setFont(font)
            draw_rect = QRectF(
                -base_rect.width() / 2,
                -base_rect.height() / 2,
                base_rect.width(),
                base_rect.height(),
            )
            if overlay.background_enabled:
                background = QColor(overlay.background_color)
                background.setAlphaF(overlay.background_opacity / 100)
                painter.setPen(Qt.NoPen)
                painter.setBrush(background)
                painter.drawRoundedRect(draw_rect.adjusted(-8, -5, 8, 5), 5, 5)
            if overlay.style in ("outline", "bold"):
                painter.setPen(QPen(QColor(0, 0, 0, 220), 4))
                painter.drawText(draw_rect, Qt.AlignCenter, overlay.text)
            elif overlay.style == "shadow":
                painter.setPen(QColor(0, 0, 0, 190))
                painter.drawText(
                    draw_rect.translated(3, 3), Qt.AlignCenter, overlay.text
                )
            painter.setPen(QPen(QColor(overlay.color)))
            painter.drawText(draw_rect, Qt.AlignCenter, overlay.text)
            painter.restore()

        logo = self._state.logo
        if (
            logo
            and os.path.isfile(logo.path)
            and self._is_active(logo.start_time, logo.duration, current_time)
        ):
            logo_image = self._logo_qimage(logo.path)
            if not logo_image.isNull():
                rect = self._unrotated_item_rect("logo", 0)
                painter.save()
                painter.translate(rect.center())
                painter.rotate(logo.rotation)
                painter.drawImage(
                    QRectF(
                        -rect.width() / 2,
                        -rect.height() / 2,
                        rect.width(),
                        rect.height(),
                    ),
                    logo_image,
                )
                painter.restore()

        subtitle = self._subtitle_at(current_time)
        if subtitle:
            style = self._state.subtitle_style
            font = QFont(style.font)
            font.setPixelSize(style.size)
            font.setBold(style.style == "bold")
            font.setItalic(style.style == "italic")
            painter.setFont(font)
            text_rect = self._subtitle_rect(subtitle, image.width(), image.height())
            painter.save()
            painter.translate(text_rect.center())
            painter.rotate(style.rotation)
            painter.scale(style.scale_x, style.scale_y)
            local_rect = QRectF(
                -text_rect.width() / max(style.scale_x, 0.01) / 2,
                -text_rect.height() / max(style.scale_y, 0.01) / 2,
                text_rect.width() / max(style.scale_x, 0.01),
                text_rect.height() / max(style.scale_y, 0.01),
            )
            if style.background_enabled:
                background = QColor(style.background_color)
                background.setAlphaF(style.background_opacity / 100)
                painter.setPen(Qt.NoPen)
                painter.setBrush(background)
                painter.drawRoundedRect(local_rect.adjusted(-12, -7, 12, 7), 7, 7)
            outline_enabled = bool(
                getattr(style, "outline_enabled", style.style in ("outline", "bold"))
            )
            shadow_enabled = bool(
                getattr(style, "shadow_enabled", style.style == "shadow")
            )
            if outline_enabled and getattr(style, "outline_width", 2) > 0:
                painter.setPen(
                    QPen(
                        QColor(getattr(style, "outline_color", "#111111")),
                        max(1, int(getattr(style, "outline_width", 2)) * 2),
                    )
                )
                painter.drawText(local_rect, Qt.AlignCenter | Qt.TextWordWrap, subtitle)
            if shadow_enabled and getattr(style, "shadow_depth", 4) > 0:
                shadow_color = QColor(getattr(style, "shadow_color", "#000000"))
                shadow_color.setAlpha(190)
                depth = int(getattr(style, "shadow_depth", 4))
                painter.setPen(shadow_color)
                painter.drawText(
                    local_rect.translated(depth, depth),
                    Qt.AlignCenter | Qt.TextWordWrap,
                    subtitle,
                )
            painter.setPen(QColor(style.color))
            painter.drawText(local_rect, Qt.AlignCenter | Qt.TextWordWrap, subtitle)
            painter.restore()

        if self._state.watermark_text:
            painter.setFont(QFont("Segoe UI", max(12, image.height() // 45)))
            painter.setPen(QColor(255, 255, 255, 150))
            painter.drawText(
                image.rect().adjusted(15, 15, -15, -15),
                Qt.AlignRight | Qt.AlignBottom,
                self._state.watermark_text,
            )

        if self._show_safe_area:
            self._paint_safe_area(painter, image.width(), image.height())
        self._paint_alignment_guides(painter, image.width(), image.height())
        self._paint_selection(painter, image.width(), image.height())
        painter.end()

    @staticmethod
    def _paint_safe_area(painter: QPainter, width: int, height: int) -> None:
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 90), 1, Qt.DashLine))
        painter.drawRect(QRectF(width * 0.05, height * 0.05, width * 0.9, height * 0.9))
        painter.setPen(QPen(QColor(66, 217, 237, 80), 1, Qt.DashLine))
        painter.drawLine(QPointF(width / 2, 0), QPointF(width / 2, height))
        painter.drawLine(QPointF(0, height / 2), QPointF(width, height / 2))

    def _paint_alignment_guides(
        self, painter: QPainter, width: int, height: int
    ) -> None:
        if not self._guide_lines:
            return
        painter.setPen(QPen(QColor("#ff4fd8"), 2, Qt.DashLine))
        for axis, value in self._guide_lines:
            if axis == "x":
                painter.drawLine(QPointF(value, 0), QPointF(value, height))
            else:
                painter.drawLine(QPointF(0, value), QPointF(width, value))

    @staticmethod
    def _selection_handles(polygon: QPolygonF) -> dict[str, QPointF]:
        return {
            "top_left": polygon[0],
            "top": QPointF(
                (polygon[0].x() + polygon[1].x()) / 2,
                (polygon[0].y() + polygon[1].y()) / 2,
            ),
            "top_right": polygon[1],
            "right": QPointF(
                (polygon[1].x() + polygon[2].x()) / 2,
                (polygon[1].y() + polygon[2].y()) / 2,
            ),
            "bottom_right": polygon[2],
            "bottom": QPointF(
                (polygon[2].x() + polygon[3].x()) / 2,
                (polygon[2].y() + polygon[3].y()) / 2,
            ),
            "bottom_left": polygon[3],
            "left": QPointF(
                (polygon[3].x() + polygon[0].x()) / 2,
                (polygon[3].y() + polygon[0].y()) / 2,
            ),
        }

    def _subtitle_rect(self, text: str, width: int, height: int) -> QRectF:
        style = self._state.subtitle_style
        font = QFont(style.font)
        font.setPixelSize(style.size)
        font.setBold(style.style == "bold")
        font.setItalic(style.style == "italic")
        metrics = QFontMetricsF(font)
        max_width = width * 0.86 / max(style.scale_x, 0.01)
        measured = metrics.boundingRect(
            QRectF(0, 0, max_width, height),
            Qt.AlignCenter | Qt.TextWordWrap,
            text,
        )
        rect_width = max(40.0, measured.width() * style.scale_x + 24)
        rect_height = max(24.0, measured.height() * style.scale_y + 14)
        x = style.x if style.x >= 0 else width / 2
        y = style.y if style.y >= 0 else height * 0.9
        return QRectF(x - rect_width / 2, y - rect_height / 2, rect_width, rect_height)

    def _paint_selection(self, painter: QPainter, width: int, height: int) -> None:
        kind = self._state.selected_item_type
        index = self._state.selected_item_index
        polygon = self._item_polygon(kind, index)
        if not polygon:
            return
        painter.setPen(QPen(QColor("#42d9ed"), 2, Qt.DashLine))
        painter.setBrush(Qt.NoBrush)
        painter.drawPolygon(polygon)

        center = self._unrotated_item_rect(kind, index).center()
        rotate_point = self._rotation_handle_point(polygon, center, width, height)
        top_center = QPointF(
            (polygon[0].x() + polygon[1].x()) / 2,
            (polygon[0].y() + polygon[1].y()) / 2,
        )
        painter.setPen(QPen(QColor("#42d9ed"), 2))
        painter.drawLine(top_center, rotate_point)

        handle_size = self._source_handle_size(width, height)
        painter.setPen(QPen(QColor("#061018"), 1))
        painter.setBrush(QColor("#42d9ed"))
        for _name, point in self._selection_handles(polygon).items():
            painter.drawRect(self._handle_rect_at(point, handle_size * 0.72))
        painter.setBrush(QColor("#ffcc57"))
        painter.drawEllipse(rotate_point, handle_size / 2, handle_size / 2)

    def _item_bounds(self, kind: str, index: int) -> QRectF | None:
        polygon = self._item_polygon(kind, index)
        return polygon.boundingRect() if polygon else None

    def _unrotated_item_rect(self, kind: str, index: int) -> QRectF | None:
        current_time = self._state.current_time()
        if kind == "text" and 0 <= index < len(self._state.text_overlays):
            item = self._state.text_overlays[index]
            if not self._is_active(item.start_time, item.duration, current_time):
                return None
            metrics = QFontMetricsF(self._text_font(item.font, item.size))
            base = metrics.boundingRect(item.text or " ")
            width = max(12.0, base.width() * item.scale * item.scale_x)
            height = max(12.0, base.height() * item.scale * item.scale_y)
            return QRectF(item.x, item.y - height, width, height)
        if kind == "subtitle" and index == 0:
            text = self._subtitle_at(current_time) or (
                "Phụ đề" if self._state.srt_path else ""
            )
            if not text or self._last_image is None:
                return None
            return self._subtitle_rect(
                text, self._last_image.width(), self._last_image.height()
            )
        if kind == "blur" and 0 <= index < len(self._state.blur_regions):
            item = self._state.blur_regions[index]
            if not self._is_active(item.start_time, item.duration, current_time):
                return None
            return QRectF(item.x, item.y, item.width, item.height)
        if kind == "logo" and index == 0 and self._state.logo:
            item = self._state.logo
            if not self._is_active(item.start_time, item.duration, current_time):
                return None
            logo = self._logo_image(item.path)
            if logo is None:
                return None
            height = item.height or item.width * logo.shape[0] / max(logo.shape[1], 1)
            return QRectF(item.x, item.y, item.width, height)
        return None

    def _item_polygon(self, kind: str, index: int) -> QPolygonF | None:
        rect = self._unrotated_item_rect(kind, index)
        if not rect:
            return None
        angle = self._item_rotation(kind, index)
        center = rect.center()
        points = [
            rect.topLeft(),
            rect.topRight(),
            rect.bottomRight(),
            rect.bottomLeft(),
        ]
        return QPolygonF([self._rotate_point(point, center, angle) for point in points])

    def _item_rotation(self, kind: str, index: int) -> float:
        if kind == "text":
            return self._state.text_overlays[index].rotation
        if kind == "subtitle":
            return self._state.subtitle_style.rotation
        if kind == "blur":
            return self._state.blur_regions[index].rotation
        if kind == "logo" and self._state.logo:
            return self._state.logo.rotation
        return 0.0

    @staticmethod
    def _rotate_point(point: QPointF, center: QPointF, degrees: float) -> QPointF:
        radians = math.radians(degrees)
        cosine, sine = math.cos(radians), math.sin(radians)
        dx, dy = point.x() - center.x(), point.y() - center.y()
        return QPointF(
            center.x() + dx * cosine - dy * sine,
            center.y() + dx * sine + dy * cosine,
        )

    def _hit_test(self, point: QPointF) -> tuple[str, int] | None:
        for index in range(len(self._state.text_overlays) - 1, -1, -1):
            polygon = self._item_polygon("text", index)
            if polygon and polygon.containsPoint(point, Qt.OddEvenFill):
                return ("text", index)
        polygon = self._item_polygon("subtitle", 0)
        if polygon and polygon.containsPoint(point, Qt.OddEvenFill):
            return ("subtitle", 0)
        polygon = self._item_polygon("logo", 0)
        if polygon and polygon.containsPoint(point, Qt.OddEvenFill):
            return ("logo", 0)
        for index in range(len(self._state.blur_regions) - 1, -1, -1):
            polygon = self._item_polygon("blur", index)
            if polygon and polygon.containsPoint(point, Qt.OddEvenFill):
                return ("blur", index)
        return None

    def _canvas_pressed(self, canvas_point: QPointF) -> None:
        point = self._canvas_to_image(canvas_point)
        if point is None or self._last_image is None:
            return

        kind = self._state.selected_item_type
        index = self._state.selected_item_index
        polygon = self._item_polygon(kind, index)
        rect = self._unrotated_item_rect(kind, index)
        mode = "move"
        handle_name = None
        handle_size = self._source_handle_size(
            self._last_image.width(), self._last_image.height()
        )
        if polygon and rect and self._handle_rect_at(
            self._rotation_handle_point(
                polygon,
                rect.center(),
                self._last_image.width(),
                self._last_image.height(),
            ),
            handle_size * 1.8,
        ).contains(point):
            target = (kind, index)
            mode = "rotate"
        elif polygon and (
            handle_name := self._handle_at(point, polygon, handle_size * 1.8)
        ):
            target = (kind, index)
            mode = (
                "resize_x"
                if handle_name in ("left", "right")
                else "resize_y"
                if handle_name in ("top", "bottom")
                else "resize_uniform"
            )
        else:
            target = self._hit_test(point)

        if not target:
            self._state.select_item()
            self._canvas.setCursor(Qt.ArrowCursor)
            return

        kind, index = target
        self._state.select_item(kind, index)
        rect = self._unrotated_item_rect(kind, index)
        center = rect.center()
        angle = self._item_rotation(kind, index)
        anchor = center
        if handle_name:
            opposite = {
                "left": "right",
                "right": "left",
                "top": "bottom",
                "bottom": "top",
                "top_left": "bottom_right",
                "top_right": "bottom_left",
                "bottom_right": "top_left",
                "bottom_left": "top_right",
            }[handle_name]
            anchor = self._selection_handles(self._item_polygon(kind, index))[opposite]
        self._drag = {
            "kind": kind,
            "index": index,
            "mode": mode,
            "handle": handle_name,
            "anchor": anchor,
            "original_width": rect.width(),
            "original_height": rect.height(),
            "resize_angle": angle,
            "start": point,
            "original": self._item_geometry(kind, index),
            "center": center,
            "start_distance": max(
                1.0,
                math.hypot(point.x() - center.x(), point.y() - center.y()),
            ),
            "start_angle": math.degrees(
                math.atan2(point.y() - center.y(), point.x() - center.x())
            ),
        }
        cursors = {
            "resize_uniform": Qt.SizeFDiagCursor,
            "resize_x": Qt.SizeHorCursor,
            "resize_y": Qt.SizeVerCursor,
            "rotate": Qt.CrossCursor,
            "move": Qt.ClosedHandCursor,
        }
        self._canvas.setCursor(cursors[mode])

    def _canvas_moved(self, canvas_point: QPointF) -> None:
        point = self._canvas_to_image(canvas_point)
        if point is None:
            self._canvas.setCursor(Qt.ArrowCursor)
            return
        if not self._drag:
            self._canvas.setCursor(self._hover_cursor(point))
            return

        kind = self._drag["kind"]
        index = self._drag["index"]
        start = self._drag["start"]
        original = self._drag["original"]
        dx, dy = point.x() - start.x(), point.y() - start.y()
        width, height = self._last_image.width(), self._last_image.height()
        mode = self._drag["mode"]

        if mode == "rotate":
            center = self._drag["center"]
            current_angle = math.degrees(
                math.atan2(point.y() - center.y(), point.x() - center.x())
            )
            rotation = self._original_rotation(kind, original)
            self._set_item_rotation(
                kind,
                index,
                self._normalize_angle(
                    rotation + current_angle - self._drag["start_angle"]
                ),
            )
            self._state.state_changed.emit()
            return

        if mode.startswith("resize"):
            handle = self._drag["handle"]
            anchor = self._drag["anchor"]
            original_width = max(1.0, self._drag["original_width"])
            original_height = max(1.0, self._drag["original_height"])
            angle = math.radians(self._drag["resize_angle"])
            axis_x = QPointF(math.cos(angle), math.sin(angle))
            axis_y = QPointF(-math.sin(angle), math.cos(angle))
            delta = point - anchor
            projected_x = delta.x() * axis_x.x() + delta.y() * axis_x.y()
            projected_y = delta.x() * axis_y.x() + delta.y() * axis_y.y()
            sign_x = -1 if "left" in handle else 1
            sign_y = -1 if "top" in handle else 1

            if mode == "resize_uniform":
                diagonal_x = sign_x * original_width
                diagonal_y = sign_y * original_height
                ratio = (
                    projected_x * diagonal_x + projected_y * diagonal_y
                ) / (original_width**2 + original_height**2)
                ratio = max(0.1, min(10.0, ratio))
                ratio_x = ratio_y = ratio
            else:
                ratio_x = max(
                    0.1, min(10.0, sign_x * projected_x / original_width)
                )
                ratio_y = max(
                    0.1, min(10.0, sign_y * projected_y / original_height)
                )

            if kind == "text" and 0 <= index < len(self._state.text_overlays):
                item = self._state.text_overlays[index]
                if mode == "resize_uniform":
                    item.scale = max(0.2, min(5.0, original[2] * ratio))
                elif mode == "resize_x":
                    item.scale_x = max(0.2, min(5.0, original[3] * ratio_x))
                else:
                    item.scale_y = max(0.2, min(5.0, original[4] * ratio_y))
            elif kind == "subtitle":
                item = self._state.subtitle_style
                if mode == "resize_uniform":
                    item.scale_x = max(0.25, min(5.0, original[2] * ratio))
                    item.scale_y = max(0.25, min(5.0, original[3] * ratio))
                elif mode == "resize_x":
                    item.scale_x = max(0.25, min(5.0, original[2] * ratio_x))
                else:
                    item.scale_y = max(0.25, min(5.0, original[3] * ratio_y))
            elif kind == "blur" and 0 <= index < len(self._state.blur_regions):
                item = self._state.blur_regions[index]
                if mode in ("resize_uniform", "resize_x"):
                    item.width = round(
                        max(20, min(width, original[2] * (ratio if mode == "resize_uniform" else ratio_x)))
                    )
                if mode in ("resize_uniform", "resize_y"):
                    item.height = round(
                        max(20, min(height, original[3] * (ratio if mode == "resize_uniform" else ratio_y)))
                    )
            elif kind == "logo" and index == 0 and self._state.logo:
                item = self._state.logo
                if mode in ("resize_uniform", "resize_x"):
                    item.width = round(
                        max(20, min(width, original[2] * (ratio if mode == "resize_uniform" else ratio_x)))
                    )
                if mode == "resize_uniform":
                    item.height = round(max(20, min(height, original[3] * ratio)))
                elif mode == "resize_y":
                    item.height = round(max(20, min(height, original[3] * ratio_y)))

            resized_rect = self._unrotated_item_rect(kind, index)
            if resized_rect:
                center_x, center_y = anchor.x(), anchor.y()
                if handle not in ("top", "bottom"):
                    center_x += axis_x.x() * sign_x * resized_rect.width() / 2
                    center_y += axis_x.y() * sign_x * resized_rect.width() / 2
                if handle not in ("left", "right"):
                    center_x += axis_y.x() * sign_y * resized_rect.height() / 2
                    center_y += axis_y.y() * sign_y * resized_rect.height() / 2
                self._set_item_center(kind, index, QPointF(center_x, center_y))
            self._state.state_changed.emit()
            return

        if kind == "text" and 0 <= index < len(self._state.text_overlays):
            item = self._state.text_overlays[index]
            item.x = round(max(0, min(width - 1, original[0] + dx)))
            item.y = round(max(item.size, min(height, original[1] + dy)))
        elif kind == "subtitle":
            item = self._state.subtitle_style
            item.x = max(0, min(width, original[0] + dx))
            item.y = max(0, min(height, original[1] + dy))
        elif kind == "blur" and 0 <= index < len(self._state.blur_regions):
            item = self._state.blur_regions[index]
            item.x = round(max(0, min(width - item.width, original[0] + dx)))
            item.y = round(max(0, min(height - item.height, original[1] + dy)))
        elif kind == "logo" and index == 0 and self._state.logo:
            item = self._state.logo
            logo_height = self._logo_height(item.width)
            item.x = round(max(0, min(width - item.width, original[0] + dx)))
            item.y = round(max(0, min(height - logo_height, original[1] + dy)))
        self._snap_selected(kind, index, width, height)
        self._state.state_changed.emit()

    def _canvas_released(self, _canvas_point: QPointF) -> None:
        if self._drag:
            self._drag = None
            self._guide_lines = []
            self.refresh()
            self._canvas.setCursor(Qt.OpenHandCursor)

    def _canvas_key_action(self, key: int, modifiers: int) -> None:
        if key == Qt.Key_Delete:
            self._delete_selected()
            return
        if key == Qt.Key_D and modifiers & int(Qt.ControlModifier.value):
            self._duplicate_selected()
            return
        directions = {
            Qt.Key_Left: (-1, 0),
            Qt.Key_Right: (1, 0),
            Qt.Key_Up: (0, -1),
            Qt.Key_Down: (0, 1),
        }
        if key not in directions:
            return
        multiplier = 10 if modifiers & int(Qt.ShiftModifier.value) else 1
        dx, dy = directions[key]
        self._nudge_selected(dx * multiplier, dy * multiplier)

    def _set_safe_area(self, checked: bool) -> None:
        self._show_safe_area = checked
        self.refresh()

    def _center_selected(self) -> None:
        if self._last_image is None:
            return
        kind, index = (
            self._state.selected_item_type,
            self._state.selected_item_index,
        )
        rect = self._unrotated_item_rect(kind, index)
        if not rect:
            return
        width, height = self._last_image.width(), self._last_image.height()
        delta_x = width / 2 - rect.center().x()
        delta_y = height / 2 - rect.center().y()
        if kind == "text":
            item = self._state.text_overlays[index]
        elif kind == "subtitle":
            item = self._state.subtitle_style
        elif kind == "blur":
            item = self._state.blur_regions[index]
        elif kind == "logo" and self._state.logo:
            item = self._state.logo
        else:
            return
        item.x = round(item.x + delta_x)
        item.y = round(item.y + delta_y)
        self._state.state_changed.emit()

    def _duplicate_selected(self) -> None:
        kind, index = (
            self._state.selected_item_type,
            self._state.selected_item_index,
        )
        if kind == "text" and 0 <= index < len(self._state.text_overlays):
            item = copy.deepcopy(self._state.text_overlays[index])
            item.x += 20
            item.y += 20
            self._state.text_overlays.append(item)
            self._state.select_item("text", len(self._state.text_overlays) - 1)
        elif kind == "blur" and 0 <= index < len(self._state.blur_regions):
            item = copy.deepcopy(self._state.blur_regions[index])
            item.x += 20
            item.y += 20
            self._state.blur_regions.append(item)
            self._state.select_item("blur", len(self._state.blur_regions) - 1)

    def _delete_selected(self) -> None:
        kind, index = (
            self._state.selected_item_type,
            self._state.selected_item_index,
        )
        if kind == "text" and 0 <= index < len(self._state.text_overlays):
            self._state.text_overlays.pop(index)
        elif kind == "blur" and 0 <= index < len(self._state.blur_regions):
            self._state.blur_regions.pop(index)
        elif kind == "logo" and self._state.logo:
            self._state.logo = None
        else:
            return
        self._state.select_item()
        self._state.state_changed.emit()

    def _nudge_selected(self, dx: int, dy: int) -> None:
        if self._last_image is None:
            return
        kind, index = (
            self._state.selected_item_type,
            self._state.selected_item_index,
        )
        width, height = self._last_image.width(), self._last_image.height()
        if kind == "text" and 0 <= index < len(self._state.text_overlays):
            item = self._state.text_overlays[index]
            item.x = max(0, min(width - 1, item.x + dx))
            item.y = max(item.size, min(height, item.y + dy))
        elif kind == "subtitle":
            item = self._state.subtitle_style
            item.x = max(0, min(width, item.x + dx))
            item.y = max(0, min(height, item.y + dy))
        elif kind == "blur" and 0 <= index < len(self._state.blur_regions):
            item = self._state.blur_regions[index]
            item.x = max(0, min(width - item.width, item.x + dx))
            item.y = max(0, min(height - item.height, item.y + dy))
        elif kind == "logo" and self._state.logo:
            item = self._state.logo
            item.x = max(0, min(width - item.width, item.x + dx))
            item.y = max(0, min(height - self._logo_height(item.width), item.y + dy))
        else:
            return
        self._state.state_changed.emit()

    def _item_geometry(self, kind: str, index: int) -> tuple[float, ...]:
        if kind == "text":
            item = self._state.text_overlays[index]
            return (
                item.x,
                item.y,
                item.scale,
                item.scale_x,
                item.scale_y,
                item.rotation,
            )
        if kind == "subtitle":
            item = self._state.subtitle_style
            rect = self._unrotated_item_rect(kind, index)
            center = rect.center()
            return (center.x(), center.y(), item.scale_x, item.scale_y, item.rotation)
        if kind == "blur":
            item = self._state.blur_regions[index]
            return (item.x, item.y, item.width, item.height, item.rotation)
        item = self._state.logo
        return (
            (item.x, item.y, item.width, self._logo_height(item.width), item.rotation)
            if item
            else (0, 0, 0, 0, 0)
        )

    @staticmethod
    def _original_rotation(kind: str, geometry: tuple[float, ...]) -> float:
        if kind == "text":
            return geometry[5]
        if kind == "subtitle":
            return geometry[4]
        return geometry[4] if kind in ("blur", "logo") else 0.0

    def _set_item_rotation(self, kind: str, index: int, rotation: float) -> None:
        if kind == "text":
            self._state.text_overlays[index].rotation = rotation
        elif kind == "subtitle":
            self._state.subtitle_style.rotation = rotation
        elif kind == "blur":
            self._state.blur_regions[index].rotation = rotation
        elif kind == "logo" and self._state.logo:
            self._state.logo.rotation = rotation

    @staticmethod
    def _normalize_angle(angle: float) -> float:
        return (angle + 180) % 360 - 180

    def _logo_height(self, width: int) -> int:
        if not self._state.logo:
            return width
        if self._state.logo.height > 0:
            return self._state.logo.height
        logo = self._logo_image(self._state.logo.path)
        if logo is None:
            return width
        return round(width * logo.shape[0] / max(logo.shape[1], 1))

    def _handle_at(
        self, point: QPointF, polygon: QPolygonF, hit_size: float
    ) -> str | None:
        for name, handle_point in self._selection_handles(polygon).items():
            if self._handle_rect_at(handle_point, hit_size).contains(point):
                return name
        return None

    def _hover_cursor(self, point: QPointF):
        kind = self._state.selected_item_type
        index = self._state.selected_item_index
        polygon = self._item_polygon(kind, index)
        rect = self._unrotated_item_rect(kind, index)
        if polygon and rect and self._last_image is not None:
            size = self._source_handle_size(
                self._last_image.width(), self._last_image.height()
            )
            rotate_point = self._rotation_handle_point(
                polygon,
                rect.center(),
                self._last_image.width(),
                self._last_image.height(),
            )
            if self._handle_rect_at(rotate_point, size * 1.8).contains(point):
                return Qt.CrossCursor
            handle = self._handle_at(point, polygon, size * 1.8)
            if handle in ("left", "right"):
                return Qt.SizeHorCursor
            if handle in ("top", "bottom"):
                return Qt.SizeVerCursor
            if handle:
                return Qt.SizeFDiagCursor
        return Qt.OpenHandCursor if self._hit_test(point) else Qt.ArrowCursor

    def _snap_selected(
        self, kind: str, index: int, width: int, height: int
    ) -> None:
        rect = self._unrotated_item_rect(kind, index)
        if not rect:
            self._guide_lines = []
            return
        tolerance = max(6.0, max(width, height) / 140)
        x_candidates = (rect.left(), rect.center().x(), rect.right())
        y_candidates = (rect.top(), rect.center().y(), rect.bottom())
        x_targets = (0.0, width / 2, float(width))
        y_targets = (0.0, height / 2, float(height))
        x_match = min(
            ((abs(candidate - target), candidate, target) for candidate in x_candidates for target in x_targets),
            default=(9999, 0, 0),
        )
        y_match = min(
            ((abs(candidate - target), candidate, target) for candidate in y_candidates for target in y_targets),
            default=(9999, 0, 0),
        )
        shift_x = x_match[2] - x_match[1] if x_match[0] <= tolerance else 0.0
        shift_y = y_match[2] - y_match[1] if y_match[0] <= tolerance else 0.0
        self._guide_lines = []
        if shift_x:
            self._shift_item(kind, index, shift_x, 0)
            self._guide_lines.append(("x", x_match[2]))
        if shift_y:
            self._shift_item(kind, index, 0, shift_y)
            self._guide_lines.append(("y", y_match[2]))

    def _shift_item(self, kind: str, index: int, dx: float, dy: float) -> None:
        if kind == "text":
            item = self._state.text_overlays[index]
        elif kind == "subtitle":
            item = self._state.subtitle_style
        elif kind == "blur":
            item = self._state.blur_regions[index]
        elif kind == "logo" and self._state.logo:
            item = self._state.logo
        else:
            return
        item.x += dx
        item.y += dy

    def _set_item_center(
        self, kind: str, index: int, center: QPointF
    ) -> None:
        rect = self._unrotated_item_rect(kind, index)
        if not rect:
            return
        if kind == "text":
            item = self._state.text_overlays[index]
            item.x = round(center.x() - rect.width() / 2)
            item.y = round(center.y() + rect.height() / 2)
        elif kind == "subtitle":
            item = self._state.subtitle_style
            item.x = center.x()
            item.y = center.y()
        elif kind == "blur":
            item = self._state.blur_regions[index]
            item.x = round(center.x() - rect.width() / 2)
            item.y = round(center.y() - rect.height() / 2)
        elif kind == "logo" and self._state.logo:
            item = self._state.logo
            item.x = round(center.x() - rect.width() / 2)
            item.y = round(center.y() - rect.height() / 2)

    @staticmethod
    def _text_font(family: str, pixel_size: int) -> QFont:
        font = QFont(family)
        font.setPixelSize(pixel_size)
        return font

    def _canvas_to_image(self, point: QPointF) -> QPointF | None:
        if (
            self._last_image is None
            or self._display_rect.isEmpty()
            or not self._display_rect.contains(point)
        ):
            return None
        x = (point.x() - self._display_rect.x()) * self._last_image.width() / self._display_rect.width()
        y = (point.y() - self._display_rect.y()) * self._last_image.height() / self._display_rect.height()
        return QPointF(x, y)

    def _source_handle_size(self, width: int, height: int) -> float:
        return max(10.0, self.HANDLE_SIZE * max(width, height) / 1280)

    @staticmethod
    def _handle_rect_at(point: QPointF, size: float) -> QRectF:
        return QRectF(
            point.x() - size / 2,
            point.y() - size / 2,
            size,
            size,
        )

    def _rotation_handle_point(
        self,
        polygon: QPolygonF,
        center: QPointF,
        width: int,
        height: int,
    ) -> QPointF:
        top_center = QPointF(
            (polygon[0].x() + polygon[1].x()) / 2,
            (polygon[0].y() + polygon[1].y()) / 2,
        )
        dx, dy = top_center.x() - center.x(), top_center.y() - center.y()
        length = max(1.0, math.hypot(dx, dy))
        distance = self._source_handle_size(width, height) * 2.2
        return QPointF(
            top_center.x() + dx / length * distance,
            top_center.y() + dy / length * distance,
        )

    def _subtitle_at(self, current_time: float) -> str:
        path = self._state.srt_path
        if not path or not os.path.isfile(path):
            return ""
        if self._srt_cache[0] != path:
            entries = []
            try:
                with open(path, "r", encoding="utf-8-sig", errors="replace") as file:
                    content = file.read().replace("\r\n", "\n")
                pattern = re.compile(
                    r"(?:^\d+\n)?(\d{2}:\d{2}:\d{2}[,.]\d{3})\s+-->\s+"
                    r"(\d{2}:\d{2}:\d{2}[,.]\d{3})[^\n]*\n(.*?)(?=\n\n|\Z)",
                    re.MULTILINE | re.DOTALL,
                )
                for match in pattern.finditer(content):
                    entries.append(
                        (
                            self._parse_srt_time(match.group(1)),
                            self._parse_srt_time(match.group(2)),
                            " ".join(match.group(3).splitlines()),
                        )
                    )
            except OSError as exc:
                LogService.instance().warning(f"Không đọc được SRT: {exc}")
            self._srt_cache = (path, entries)
        for start, end, text in self._srt_cache[1]:
            if start <= current_time <= end:
                return text
        return ""

    @staticmethod
    def _parse_srt_time(value: str) -> float:
        hours, minutes, seconds = value.replace(",", ".").split(":")
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)

    @staticmethod
    def _is_active(start: float, duration: float, current: float) -> bool:
        return current >= start and (duration <= 0 or current <= start + duration)

    @staticmethod
    def _to_qimage(frame) -> QImage:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        height, width, channels = rgb.shape
        return QImage(
            rgb.data, width, height, channels * width, QImage.Format_RGB888
        ).copy()

    def _display_image(self, image: QImage) -> None:
        pixmap = QPixmap.fromImage(image).scaled(
            self._canvas.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        left = (self._canvas.width() - pixmap.width()) / 2
        top = 0
        self._display_rect = QRectF(left, top, pixmap.width(), pixmap.height())
        self._canvas.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self._canvas.setPixmap(pixmap)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._last_image is not None:
            self._display_image(self._last_image)

    def _video_info_text(self) -> str:
        if not self._state.metadata:
            return "FPS —  •  Chất lượng —"
        width, height = self._state.output_dimensions()
        preview = self._state.preview_fps
        play_fps = preview if preview > 0 else self._fps
        repeated = " (lặp frame)" if play_fps > self._fps + 0.01 else ""
        codec = (self._state.metadata.codec or "video").upper()
        size = self._state.metadata.filesize_str
        return (
            f"FPS gốc {self._fps:.2f}  •  phát {play_fps:g}{repeated}"
            f"  •  {width}×{height}  •  {codec}  •  {size}"
        )

    def _update_video_header(self) -> None:
        metadata = self._state.metadata
        if not metadata:
            self._file_name.setText("Chưa chọn video")
            self._video_details.setText(self._video_info_text())
            self._resolution.setText("16:9")
            return
        self._file_name.setText(metadata.filename or os.path.basename(self._state.video_path or ""))
        self._video_details.setText(self._video_info_text())
        width, height = self._state.output_dimensions()
        divisor = math.gcd(max(1, int(width)), max(1, int(height)))
        self._resolution.setText(f"{width // divisor}:{height // divisor}")

    def _sync_audio_settings(self) -> None:
        self._audio_output.setMuted(self._state.mute)
        self._audio_output.setVolume(max(0.0, min(self._state.volume, 1.0)))
        self._media_player.setPlaybackRate(max(0.25, min(self._state.speed, 3.0)))

    def _on_media_error(self, _error, message: str) -> None:
        if message:
            LogService.instance().warning(f"Không phát được audio preview: {message}")

    def _on_media_status(self, status) -> None:
        if status == QMediaPlayer.EndOfMedia and self._state.is_playing:
            self.stop()

    @staticmethod
    def _format_time(seconds: float) -> str:
        seconds = max(0, int(seconds))
        minutes, seconds = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        return (
            f"{hours:02d}:{minutes:02d}:{seconds:02d}"
            if hours
            else f"{minutes:02d}:{seconds:02d}"
        )
