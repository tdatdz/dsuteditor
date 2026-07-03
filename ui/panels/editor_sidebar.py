"""Scrollable tool rail for the Home editor."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QWidget
from qfluentwidgets import ScrollArea

from backend.services.video_project_state import VideoProjectState
from ui.cards.blur_card import BlurCard
from ui.cards.branding_card import BrandingCard
from ui.cards.export_card import ExportCard
from ui.cards.music_card import MusicCard
from ui.cards.text_overlay_card import TextOverlayCard
from ui.cards.transform_card import TransformCard
from ui.cards.trim_card import TrimCard
from ui.cards.video_input_card import VideoInputCard


class EditorSidebar(ScrollArea):
    def __init__(self, state: VideoProjectState, parent=None):
        super().__init__(parent)
        self._state = state
        self.setMinimumWidth(350)
        self.setMaximumWidth(440)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        content = QWidget()
        self._content_widget = content
        layout = QVBoxLayout(content)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        self.input_card = VideoInputCard(state)
        self.export_card = ExportCard(state)
        self.text_card = TextOverlayCard(state)
        self._cards = (
            self.input_card,
            TransformCard(state),
            self.text_card,
            BlurCard(state),
            MusicCard(state),
            BrandingCard(state),
            TrimCard(state),
            self.export_card,
        )
        for card in self._cards:
            layout.addWidget(card)
        layout.addStretch()

        self.setWidget(content)
        self.setWidgetResizable(True)
        self.apply_theme(True)

    def apply_theme(self, dark: bool) -> None:
        background = "#0d131d" if dark else "#eef3f8"
        self.setStyleSheet(
            f"QScrollArea {{ background:{background}; border:none; }}"
        )
        self._content_widget.setStyleSheet(f"background:{background};")
        for card in self._cards:
            card.apply_theme(dark)
