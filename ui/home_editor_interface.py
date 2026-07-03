"""Home/Menu workspace for I'm Dsut."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSplitter, QVBoxLayout, QWidget

from backend.services.log_service import LogService
from backend.services.video_project_state import VideoProjectState
from ui.panels.editor_sidebar import EditorSidebar
from ui.panels.logs_panel import LogsPanel
from ui.panels.preview_panel import PreviewPanel


class HomeEditorInterface(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("HomeEditorInterface")
        self._state = VideoProjectState(self)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        heading = QWidget()
        self._heading = heading
        heading.setFixedHeight(50)
        heading_layout = QHBoxLayout(heading)
        heading_layout.setContentsMargins(18, 0, 18, 0)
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
        splitter.setHandleWidth(1)

        self.sidebar = EditorSidebar(self._state)
        splitter.addWidget(self.sidebar)

        right = QWidget()
        self._right = right
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 8)
        right_layout.setSpacing(5)
        self.preview = PreviewPanel(self._state)
        self.logs = LogsPanel()
        right_layout.addWidget(self.preview, 4)
        right_layout.addWidget(self.logs, 2)
        splitter.addWidget(right)
        splitter.setSizes([410, 1090])
        splitter.setStretchFactor(1, 1)

        root.addWidget(heading)
        root.addWidget(splitter, 1)

        self.sidebar.input_card.video_loaded.connect(self.preview.load_video)
        self.logs.export_requested.connect(self.sidebar.export_card.start_export)
        self.logs.preview_requested.connect(self.preview.open_fullscreen)
        LogService.instance().info("Home editor đã sẵn sàng. Hãy chọn một video.")

    def apply_theme(self, dark: bool) -> None:
        background = "#0b1018" if dark else "#f4f7fb"
        border = "#202c3b" if dark else "#cbd6e2"
        self._heading.setStyleSheet(
            f"background:{background}; border-bottom:1px solid {border};"
        )
        self._right.setStyleSheet(f"background:{background};")
        self._splitter.setStyleSheet(
            f"QSplitter::handle {{ background:{border}; }}"
        )
        self._title.setStyleSheet(
            "font-size:17px; font-weight:800;"
            f"color:{'#eef5fc' if dark else '#172333'};"
        )
        self._hint.setStyleSheet(
            "font-size:12px;"
            f"color:{'#708298' if dark else '#65798e'};"
        )
        self.sidebar.apply_theme(dark)
        self.preview.apply_theme(dark)
        self.logs.apply_theme(dark)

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
