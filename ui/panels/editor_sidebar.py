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
from ui.enterprise_theme import enterprise_tokens


class EditorSidebar(ScrollArea):
    def __init__(self, state: VideoProjectState, parent=None):
        super().__init__(parent)
        self._state = state
        self.setObjectName("EditorSidebar")
        self.setMinimumWidth(320)
        self.setMaximumWidth(420)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        content = QWidget()
        self._content_widget = content
        layout = QVBoxLayout(content)
        layout.setContentsMargins(14, 14, 14, 14)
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
        )
        for card in self._cards:
            layout.addWidget(card)
        layout.addStretch()

        self.setWidget(content)
        self.setWidgetResizable(True)
        self.apply_theme(True)

    def apply_theme(self, dark: bool) -> None:
        t = enterprise_tokens(dark)
        background = t["bg"]
        self.setStyleSheet(
            f"QScrollArea#EditorSidebar {{ background:{background}; border:none; }}"
            f"QScrollArea#EditorSidebar QScrollBar:vertical {{ background:{t['surface_alt']}; width:8px; border-radius:4px; }}"
            f"QScrollArea#EditorSidebar QScrollBar::handle:vertical {{ background:{t['border']}; min-height:32px; border-radius:4px; }}"
            f"QScrollArea#EditorSidebar QScrollBar::handle:vertical:hover {{ background:{t['accent']}; }}"
            "QScrollArea#EditorSidebar QScrollBar::add-line:vertical,"
            "QScrollArea#EditorSidebar QScrollBar::sub-line:vertical { height:0; }"
        )
        self._content_widget.setStyleSheet(f"background:{background};")
        for card in self._cards:
            card.apply_theme(dark)
