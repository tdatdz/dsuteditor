"""State model shared by the Home editor UI and video services."""

from dataclasses import dataclass
from typing import List, Optional

from PySide6.QtCore import QObject, Signal


@dataclass
class VideoMetadata:
    filename: str = ""
    duration: float = 0.0
    fps: float = 0.0
    width: int = 0
    height: int = 0
    codec: str = ""
    audio_codec: str = ""
    filesize: int = 0

    @property
    def resolution_str(self) -> str:
        return f"{self.width}×{self.height}" if self.width and self.height else "—"

    @property
    def duration_str(self) -> str:
        if self.duration <= 0:
            return "—"
        minutes, seconds = divmod(int(self.duration), 60)
        hours, minutes = divmod(minutes, 60)
        return (
            f"{hours:02d}:{minutes:02d}:{seconds:02d}"
            if hours
            else f"{minutes:02d}:{seconds:02d}"
        )

    @property
    def fps_str(self) -> str:
        return f"{self.fps:.2f}" if self.fps > 0 else "—"

    @property
    def filesize_str(self) -> str:
        if self.filesize <= 0:
            return "—"
        size_mb = self.filesize / (1024 * 1024)
        return f"{size_mb / 1024:.1f} GB" if size_mb >= 1024 else f"{size_mb:.1f} MB"


@dataclass
class TextOverlay:
    text: str = "Văn bản mới"
    font: str = "Arial"
    size: int = 36
    scale: float = 1.0
    scale_x: float = 1.0
    scale_y: float = 1.0
    rotation: float = 0.0
    color: str = "#FFFFFF"
    background_enabled: bool = False
    background_color: str = "#000000"
    background_opacity: int = 65
    style: str = "normal"
    x: int = 50
    y: int = 80
    start_time: float = 0.0
    duration: float = 0.0


@dataclass
class BlurRegion:
    x: int = 50
    y: int = 50
    width: int = 240
    height: int = 80
    strength: int = 15
    rotation: float = 0.0
    start_time: float = 0.0
    duration: float = 0.0


@dataclass
class AudioTrack:
    path: str = ""
    volume: float = 0.8
    delay: float = 0.0
    duration: float = 0.0
    loop: bool = False


@dataclass
class LogoOverlay:
    path: str = ""
    x: int = 20
    y: int = 20
    width: int = 120
    height: int = 0
    aspect_ratio: float = 1.0
    rotation: float = 0.0
    start_time: float = 0.0
    duration: float = 0.0


@dataclass
class TimeSegment:
    start: float = 0.0
    end: float = 0.0


@dataclass
class SubtitleStyle:
    font: str = "Segoe UI"
    size: int = 38
    color: str = "#FFFFFF"
    background_enabled: bool = False
    background_color: str = "#000000"
    background_opacity: int = 60
    background_size: int = 2
    style: str = "outline"
    outline_enabled: bool = True
    outline_width: int = 2
    outline_color: str = "#000000"
    shadow_enabled: bool = False
    shadow_depth: int = 4
    shadow_color: str = "#000000"
    x: float = -1.0
    y: float = -1.0
    scale_x: float = 1.0
    scale_y: float = 1.0
    rotation: float = 0.0


class VideoProjectState(QObject):
    """Mutable state for one editing project.

    Widgets update this object and emit ``state_changed``. Preview and export
    consume the same state, preventing UI controls from becoming decorative.
    """

    video_changed = Signal()
    state_changed = Signal()
    selection_changed = Signal(str, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.video_path: Optional[str] = None
        self.metadata: Optional[VideoMetadata] = None
        self.current_frame = 0
        self.is_playing = False

        self.zoom = 1.0
        self.speed = 1.0
        self.preview_fps = 60.0
        self.output_fps = 0.0
        self.rotation = 0
        self.mute = False
        self.volume = 1.0
        self.flip_horizontal = False

        self.text_overlays: List[TextOverlay] = []
        self.blur_regions: List[BlurRegion] = []
        self.audio_tracks: List[AudioTrack] = []
        self.logo: Optional[LogoOverlay] = None
        self.watermark_text = ""
        self.srt_path: Optional[str] = None
        self.subtitle_source_path: Optional[str] = None
        self.subtitle_style = SubtitleStyle()
        self.remove_segments: List[TimeSegment] = []
        self.selected_item_type = ""
        self.selected_item_index = -1

        self.output_folder = ""
        self.output_filename = ""
        self.quality = "source"
        self.resolution = "original"

    def set_video(self, path: str, metadata: VideoMetadata) -> None:
        self.video_path = path
        self.metadata = metadata
        self.current_frame = 0
        self.video_changed.emit()
        self.state_changed.emit()

    def has_video(self) -> bool:
        return bool(self.video_path and self.metadata)

    def current_time(self) -> float:
        if not self.metadata or self.metadata.fps <= 0:
            return 0.0
        return self.current_frame / self.metadata.fps

    def select_item(self, item_type: str = "", index: int = -1) -> None:
        if (
            item_type == self.selected_item_type
            and index == self.selected_item_index
        ):
            return
        self.selected_item_type = item_type
        self.selected_item_index = index
        self.selection_changed.emit(item_type, index)
        self.state_changed.emit()

    def output_dimensions(self) -> tuple[int, int]:
        if not self.metadata:
            return (0, 0)
        if self.rotation in (90, 270):
            return (self.metadata.height, self.metadata.width)
        return (self.metadata.width, self.metadata.height)
