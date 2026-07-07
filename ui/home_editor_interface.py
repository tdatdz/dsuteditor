"""Home/Menu workspace for I'm Dsut."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSplitter, QVBoxLayout, QWidget

from backend.services.log_service import LogService
from backend.services.video_project_state import VideoProjectState
from ui.enterprise_theme import enterprise_tokens
from ui.panels.editor_sidebar import EditorSidebar
from ui.panels.logs_panel import LogsPanel
from ui.panels.preview_panel import PreviewPanel


class HomeEditorInterface(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("HomeEditorInterface")
        self._state = VideoProjectState(self)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(12)

        heading = QWidget()
        self._heading = heading
        heading.setFixedHeight(40)
        heading_layout = QHBoxLayout(heading)
        heading_layout.setContentsMargins(0, 0, 0, 0)
        title = QLabel("I’M DSUT  /  MENU")
        self._title = title
        hint = QLabel("Editor video nhanh")
        self._hint = hint
        heading_layout.addWidget(title)
        heading_layout.addSpacing(10)
        heading_layout.addWidget(hint)
        heading_layout.addStretch()

        splitter = QSplitter(Qt.Horizontal)
        self._splitter = splitter
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(10)

        self.sidebar = EditorSidebar(self._state)
        splitter.addWidget(self.sidebar)

        right = QWidget()
        self._right = right
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(10)
        self.preview = PreviewPanel(self._state)
        self.logs = LogsPanel()
        if not getattr(self.sidebar.export_card, "_expanded", False):
            self.sidebar.export_card.toggle()
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(10)
        bottom_row.addWidget(self.sidebar.export_card, 1)
        bottom_row.addWidget(self.logs, 1)
        right_layout.addWidget(self.preview, 7)
        right_layout.addLayout(bottom_row, 3)
        splitter.addWidget(right)
        splitter.setSizes([430, 1160])
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)

        root.addWidget(heading)
        root.addWidget(splitter, 1)

        self.sidebar.input_card.video_loaded.connect(self.preview.load_video)
        self.logs.preview_requested.connect(self.preview.open_fullscreen)
        self.logs.output_folder_selected.connect(self.sidebar.export_card.set_base_folder)
        LogService.instance().info("Home editor đã sẵn sàng. Hãy chọn một video.")

    def apply_theme(self, dark: bool) -> None:
        t = enterprise_tokens(dark)
        background = t["bg"]
        border = t["border_soft"]
        self.setStyleSheet(f"#HomeEditorInterface {{ background:{background}; }}")
        self._heading.setStyleSheet(
            f"background:{background}; border:none;"
        )
        self._right.setStyleSheet(f"background:{background};")
        self._splitter.setStyleSheet(
            f"QSplitter::handle {{ background:{border}; margin:10px 3px; border-radius:4px; }}"
            f"QSplitter::handle:hover {{ background:{t['accent']}; }}"
        )
        self._title.setStyleSheet(
            "font-size:17px; font-weight:800;"
            f"color:{t['text']};"
        )
        self._hint.setStyleSheet(
            "font-size:12px;"
            f"color:{t['muted']};"
        )
        self.sidebar.apply_theme(dark)
        self.preview.apply_theme(dark)
        self.logs.apply_theme(dark)
        self.sidebar.export_card.apply_theme(dark)

    def close(self) -> bool:
        self.shutdown()
        return super().close()

    def shutdown(self) -> None:
        self.preview.stop()
        self.sidebar.text_card.shutdown()
        self.sidebar.export_card.shutdown()

    def on_activated(self) -> None:
        self.sidebar.verticalScrollBar().setValue(0)

    def apply_subtitle(self, path: str) -> None:
        self.sidebar.text_card._apply_subtitle_path(path)
        self._state.state_changed.emit()
