#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
@Author  : Fang Yao（原作者） / 改写：Jason Eric
@Time    : 2021/4/1 6:07 下午（原始时间）
@FileName: gui.py
@desc: 字幕提取器图形化界面（由 PySimpleGUI 改写为 PySide6）
"""

import sys
import os

# ``pythonw.exe`` and windowed PyInstaller builds start with stdout/stderr set
# to None.  PaddleOCR/tqdm write progress from spawned OCR workers, so this
# must run at module import time (not only inside main()).  Windows
# multiprocessing imports this module again as ``__mp_main__``.
_headless_log_stream = None


def _configure_headless_logging():
    """Provide every GUI/worker process with a valid UTF-8 output stream."""
    global _headless_log_stream
    if sys.stdout is not None and sys.stderr is not None:
        return

    app_root = os.path.dirname(os.path.abspath(__file__))
    log_path = os.environ.get(
        "IMDSUT_LOG_FILE",
        os.path.join(app_root, "logs", "app.log"),
    )
    log_path = os.path.abspath(log_path)
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    _headless_log_stream = open(
        log_path,
        "a",
        encoding="utf-8",
        buffering=1,
    )
    if sys.stdout is None:
        sys.stdout = _headless_log_stream
    if sys.stderr is None:
        sys.stderr = _headless_log_stream


_configure_headless_logging()

os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
import configparser
import cv2
import multiprocessing
from PySide6.QtCore import Qt, QTimer
from PySide6 import QtCore, QtWidgets, QtGui
from PySide6.QtWidgets import QApplication, QWidget
from qfluentwidgets import (MSFluentWindow, PushButton, Slider, ProgressBar, PlainTextEdit,
                          setTheme, Theme, FluentIcon, CardWidget, SettingCardGroup,
                          ComboBoxSettingCard, SwitchSettingCard, setThemeColor, OptionsConfigItem,
                          OptionsValidator, SubtitleLabel, HollowHandleStyle, qconfig, ConfigItem, QConfig,
                          NavigationWidget, NavigationItemPosition, isDarkTheme, InfoBar,
                          SegmentedWidget)

from qframelesswindow.utils import getSystemAccentColor
from backend.config import APP_ROOT, config, tr, VERSION
from backend.tools.theme_listener import SystemThemeListener
from backend.tools.process_manager import ProcessManager
from ui.advanced_setting_interface import AdvancedSettingInterface
from ui.home_editor_interface import HomeEditorInterface
from ui.home_interface import HomeInterface
from ui.gemini_subtitle_interface import GeminiSubtitleInterface
from ui.timeline_sync_interface import TimelineSyncInterface
from ui.tts_dubbing_interface import TTSDubbingInterface
from ui.auto_render_interface import AutoRenderInterface
from ui.enterprise_theme import enterprise_app_stylesheet, enterprise_tokens


class ImDsutApp(MSFluentWindow):
    def __init__(self):
        super().__init__()
        # 禁用云母效果
        self.setMicaEffectEnabled(False)

        self._ui_settings = QtCore.QSettings("ImDsut", "VideoEditor")
        self._dark_mode = (
            str(self._ui_settings.value("ui/theme", "dark")) != "light"
        )
        setTheme(Theme.DARK if self._dark_mode else Theme.LIGHT)
        setThemeColor("#21b8ca")

        # Enterprise video-editing screens need enough horizontal room for
        # sidebar + queue + preview. Below this width Qt starts compressing
        # cards/tables and controls overlap each other.
        self.setMinimumSize(1450, 780)
        self.setWindowTitle("I'm Dsut · Video Editor v" + VERSION)
        self._build_top_shell()

        # 创建界面布局
        self._create_layout()
        self._connectSignalToSlot()
        self._lazy_check_update()

    def _build_top_shell(self):
        """Replace the library's vertical rail with the product's top navigation."""
        self.hBoxLayout.removeWidget(self.navigationInterface)
        self.hBoxLayout.removeWidget(self.stackedWidget)
        self.navigationInterface.hide()

        shell = QtWidgets.QWidget(self)
        shell_layout = QtWidgets.QVBoxLayout(shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)

        top_bar = QtWidgets.QWidget(shell)
        self._top_bar = top_bar
        top_bar.setFixedHeight(92)
        top_layout = QtWidgets.QVBoxLayout(top_bar)
        top_layout.setContentsMargins(22, 10, 22, 8)
        top_layout.setSpacing(6)

        logo = QtWidgets.QLabel("I’M DSUT")
        self._shell_logo = logo
        logo.setText("🎬  I'M DSUT · Video Editor v" + VERSION)
        self.topNavigation = SegmentedWidget(top_bar)
        self.themeButton = PushButton()
        self.themeButton.setFixedSize(118, 36)
        self.themeButton.clicked.connect(self._toggle_theme)
        ffmpeg_status = QtWidgets.QLabel("●  FFmpeg sẵn sàng")
        self._ffmpeg_status = ffmpeg_status
        ocr_status = QtWidgets.QLabel("⊙  OCR tích hợp")
        self._ocr_status = ocr_status

        title_row = QtWidgets.QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(14)
        title_row.addWidget(logo)
        title_row.addStretch()
        title_row.addWidget(self.themeButton)
        title_row.addWidget(ffmpeg_status)
        title_row.addWidget(ocr_status)
        top_layout.addLayout(title_row)

        nav_row = QtWidgets.QHBoxLayout()
        nav_row.setContentsMargins(0, 0, 0, 0)
        nav_row.setSpacing(0)
        nav_row.addWidget(self.topNavigation, 1)
        top_layout.addLayout(nav_row)
        shell_layout.addWidget(top_bar)
        shell_layout.addWidget(self.stackedWidget, 1)

        self.hBoxLayout.setContentsMargins(0, 48, 0, 0)
        self.hBoxLayout.addWidget(shell, 1)
        self._shell = shell
        self._apply_shell_theme()

    def _toggle_theme(self):
        self._dark_mode = not self._dark_mode
        self._ui_settings.setValue(
            "ui/theme", "dark" if self._dark_mode else "light"
        )
        setTheme(Theme.DARK if self._dark_mode else Theme.LIGHT)
        self._apply_shell_theme()
        if hasattr(self, "homeEditorInterface"):
            self.homeEditorInterface.apply_theme(self._dark_mode)
        if hasattr(self, "autoRenderInterface"):
            self.autoRenderInterface.apply_theme(self._dark_mode)
        if hasattr(self, "homeInterface"):
            self.homeInterface.apply_theme(self._dark_mode)
        if hasattr(self, "geminiSubtitleInterface"):
            self.geminiSubtitleInterface.apply_theme(self._dark_mode)
        if hasattr(self, "ttsDubbingInterface"):
            self.ttsDubbingInterface.apply_theme(self._dark_mode)
        if hasattr(self, "timelineSyncInterface") and hasattr(
            self.timelineSyncInterface, "apply_theme"
        ):
            self.timelineSyncInterface.apply_theme(self._dark_mode)
        if hasattr(self, "advancedSettingInterface") and hasattr(
            self.advancedSettingInterface, "apply_theme"
        ):
            self.advancedSettingInterface.apply_theme(self._dark_mode)

    def _apply_shell_theme(self):
        dark = self._dark_mode
        tokens = enterprise_tokens(dark)
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(enterprise_app_stylesheet(dark))
        self._top_bar.setStyleSheet(
            f"background:{tokens['window']}; border-bottom:1px solid {tokens['border']};"
        )
        self._shell_logo.setStyleSheet(
            "font-size:18px; font-weight:900; letter-spacing:0px;"
            f"color:{tokens['text']}; background:transparent;"
        )
        self.themeButton.setText("Chế độ sáng" if dark else "Chế độ tối")
        if hasattr(self, "topNavigation"):
            self.topNavigation.setStyleSheet(
                "SegmentedWidget { background:transparent; }"
                "SegmentedItem {"
                " background:transparent;"
                f" color:{tokens['text_soft']};"
                " border:1px solid transparent;"
                " border-radius:8px; padding:8px 15px; font-weight:800;"
                "}"
                f"SegmentedItem:hover {{ background:{tokens['surface_alt']}; border-color:{tokens['border_soft']}; }}"
                "SegmentedItem:checked {"
                f" background:{tokens['surface_strong']}; color:{tokens['text']};"
                f" border:1px solid {tokens['border']};"
                " border-bottom:3px solid #35d6e7;"
                "}"
            )
        self._ffmpeg_status.setStyleSheet(
            "font-size:12px; font-weight:700; color:#39d98a;"
            f"background:{'#10231f' if dark else '#e7f8f1'};"
            "border:1px solid #1d6f54; border-radius:8px; padding:8px 14px;"
        )
        self._ocr_status.setStyleSheet(
            "font-size:12px; font-weight:700; color:#56a8ff;"
            f"background:{tokens['surface']};"
            f"border:1px solid {tokens['border']}; border-radius:8px; padding:8px 14px;"
        )

    def _lazy_check_update(self):
        """ 延迟检查更新 """
        if not config.checkUpdateOnStartup.value:
            return
        self.check_update_timer = QtCore.QTimer(self)
        self.check_update_timer.setSingleShot(True)
        self.check_update_timer.timeout.connect(lambda: self.advancedSettingInterface.check_update(ignore=True))
        self.check_update_timer.start(2000)

    def _connectSignalToSlot(self):
        config.appRestartSig.connect(self._showRestartTooltip)

    def _showRestartTooltip(self):
        """ show restart tooltip """
        InfoBar.success(
            'Updated successfully',
            'Configuration takes effect after restart',
            duration=5000,
            parent=self
        )

    def _create_layout(self):
        # 创建主页面和高级设置页面
        self.homeEditorInterface = HomeEditorInterface(self)
        self.homeEditorInterface.setObjectName("HomeEditorInterface")

        self.autoRenderInterface = AutoRenderInterface(self)
        self.autoRenderInterface.setObjectName("AutoRenderInterface")
        if hasattr(self.homeEditorInterface, "_state"):
            self.autoRenderInterface.bind_menu_state(self.homeEditorInterface._state)

        self.homeInterface = HomeInterface(self)
        self.homeInterface.setObjectName("HomeInterface")
        self.homeInterface.subtitle_ready.connect(
            self._apply_subtitle_to_editor
        )

        self.geminiSubtitleInterface = GeminiSubtitleInterface(self)
        self.geminiSubtitleInterface.setObjectName("GeminiSubtitleInterface")
        self.geminiSubtitleInterface.subtitle_ready.connect(
            self._apply_subtitle_to_editor
        )

        self.timelineSyncInterface = TimelineSyncInterface(self)
        self.timelineSyncInterface.setObjectName("TimelineSyncInterface")

        self.ttsDubbingInterface = TTSDubbingInterface(self)
        self.ttsDubbingInterface.setObjectName("TTSDubbingInterface")

        self.advancedSettingInterface = AdvancedSettingInterface(self)
        self.advancedSettingInterface.setObjectName("AdvancedSettingInterface")

        # 添加到主窗口作为子界面
        self.addSubInterface(self.homeEditorInterface, FluentIcon.HOME, "Menu")
        self.addSubInterface(
            self.autoRenderInterface,
            FluentIcon.VIDEO,
            "Auto Render Video",
        )
        self.addSubInterface(self.homeInterface, FluentIcon.SEARCH, "Video OCR")
        self.addSubInterface(
            self.geminiSubtitleInterface,
            FluentIcon.ROBOT,
            "Lấy / dịch SRT/TXT",
        )
        self.addSubInterface(self.ttsDubbingInterface, FluentIcon.MICROPHONE, "TTS Lồng tiếng")
        self.addSubInterface(self.timelineSyncInterface, FluentIcon.FONT, "Đồng bộ phụ đề")
        self.addSubInterface(
            self.advancedSettingInterface,
            FluentIcon.SETTING,
            "Cài đặt",
            NavigationItemPosition.BOTTOM,
        )
        interfaces = (
            (self.homeEditorInterface, "Menu"),
            (self.autoRenderInterface, "Auto Render Video"),
            (self.homeInterface, "Video OCR"),
            (self.geminiSubtitleInterface, "Lấy / dịch SRT/TXT"),
            (self.ttsDubbingInterface, "TTS Lồng tiếng"),
            (self.timelineSyncInterface, "Đồng bộ phụ đề"),
            (self.advancedSettingInterface, "Cài đặt"),
        )
        nav_icons = {
            self.homeEditorInterface.objectName(): FluentIcon.HOME,
            self.autoRenderInterface.objectName(): FluentIcon.VIDEO,
            self.homeInterface.objectName(): FluentIcon.SEARCH,
            self.geminiSubtitleInterface.objectName(): FluentIcon.ROBOT,
            self.ttsDubbingInterface.objectName(): FluentIcon.MICROPHONE,
            self.timelineSyncInterface.objectName(): FluentIcon.FONT,
            self.advancedSettingInterface.objectName(): FluentIcon.SETTING,
        }
        for interface, title in interfaces:
            self.topNavigation.addItem(
                interface.objectName(),
                title,
                onClick=lambda _checked=False, target=interface: self.switchTo(
                    target
                ),
                icon=nav_icons.get(interface.objectName()),
            )
        for item in self.topNavigation.items.values():
            item.setFixedHeight(42)
        self.topNavigation.setCurrentItem(self.homeEditorInterface.objectName())
        self.homeEditorInterface.apply_theme(self._dark_mode)
        self.autoRenderInterface.apply_theme(self._dark_mode)
        self.homeInterface.apply_theme(self._dark_mode)
        self.geminiSubtitleInterface.apply_theme(self._dark_mode)
        self.ttsDubbingInterface.apply_theme(self._dark_mode)
        if hasattr(self.timelineSyncInterface, "apply_theme"):
            self.timelineSyncInterface.apply_theme(self._dark_mode)
        if hasattr(self.advancedSettingInterface, "apply_theme"):
            self.advancedSettingInterface.apply_theme(self._dark_mode)

    def switchTo(self, interface: QWidget):
        super().switchTo(interface)
        if hasattr(self, "topNavigation"):
            self.topNavigation.setCurrentItem(interface.objectName())
        if hasattr(interface, "on_activated"):
            QTimer.singleShot(0, interface.on_activated)
        if interface == self.advancedSettingInterface:
            QTimer.singleShot(222, lambda: self.advancedSettingInterface.macos_scrollarea_issue_workaround())
            # try again
            QTimer.singleShot(666, lambda: self.advancedSettingInterface.macos_scrollarea_issue_workaround())

    def _apply_subtitle_to_editor(self, path: str):
        self.homeEditorInterface.apply_subtitle(path)
        self.switchTo(self.homeEditorInterface)

    def closeEvent(self, event):
        """程序关闭时保存窗口位置并恢复标准输出和标准错误"""
        self.save_window_position()
        # 断开信号连接
        # self.themeListener.terminate()
        # self.themeListener.deleteLater()
        ProcessManager().instance().terminate_all()
        if hasattr(self, "autoRenderInterface"):
            self.autoRenderInterface.shutdown()
        self.homeEditorInterface.shutdown()
        super().closeEvent(event)

    def _onThemeChangedFinished(self):
        super()._onThemeChangedFinished()

    def save_window_position(self):
        """保存窗口位置到配置文件"""
        # 保存窗口位置和大小；先夹到当前可见屏幕内，避免下次启动时窗口
        # 因为 DPI/多屏切换或误拖动而半截跑到屏幕外。
        rect = self.normalGeometry() if self.isMaximized() else self.geometry()
        x, y, width, height = self._safe_window_geometry(
            rect.x(), rect.y(), rect.width(), rect.height()
        )
        config.set(config.windowX, x)
        config.set(config.windowY, y)
        config.set(config.windowW, width)
        config.set(config.windowH, height)

    def update_progress(self):
        # 定时器轮询更新进度（现在更新到视频滑块上）
        if self.se is not None:
            try:
                pos = min(self.frame_count - 1, int(self.se.progress_total / 100 * self.frame_count))
                if pos != self.video_slider.value():
                    self.video_slider.setValue(pos)
                # 检查是否完成
                if self.se.isFinished:
                    self.processing_finished()
            except Exception as e:
                # 捕获任何异常，防止崩溃
                print(f"更新进度时出错: {str(e)}")

    def load_window_position(self):
        # 尝试读取窗口位置
        try:
            x = config.windowX.value
            y = config.windowY.value
            width = config.windowW.value
            height = config.windowH.value

            if x is None or y is None:
                self.center_window()
                return

            x, y, width, height = self._safe_window_geometry(x, y, width, height)
            self.setGeometry(x, y, width, height)
        except Exception as e:
            print(e)
            self.center_window()

    def _safe_window_geometry(self, x, y, width, height):
        """Return a window geometry fully clamped inside an available screen."""
        minimum = self.minimumSize()
        width = max(minimum.width(), int(width or minimum.width()))
        height = max(minimum.height(), int(height or minimum.height()))
        x = int(x or 0)
        y = int(y or 0)
        candidate = QtCore.QRect(x, y, width, height)

        screens = QtWidgets.QApplication.screens() or [QtWidgets.QApplication.primaryScreen()]
        screen_rect = None
        for screen in screens:
            available = screen.availableGeometry()
            if available.intersects(candidate) or available.contains(candidate.center()):
                screen_rect = available
                break
        if screen_rect is None:
            screen_rect = QtWidgets.QApplication.primaryScreen().availableGeometry()

        width = min(width, screen_rect.width())
        height = min(height, screen_rect.height())
        x = max(screen_rect.left(), min(x, screen_rect.right() - width + 1))
        y = max(screen_rect.top(), min(y, screen_rect.bottom() - height + 1))
        return x, y, width, height
    
    def center_window(self):
        """将窗口居中显示"""
        screen_rect = QtWidgets.QApplication.primaryScreen().availableGeometry()
        window_rect = self.frameGeometry()
        center_point = screen_rect.center()
        window_rect.moveCenter(center_point)
        self.move(window_rect.topLeft())

    def keyPressEvent(self, event):
        """处理键盘事件"""
        # 检测Ctrl+C组合键
        if event.key() == QtCore.Qt.Key_C and event.modifiers() == QtCore.Qt.ControlModifier:
            print("\n程序被用户中断(Ctrl+C)，正在退出...")
            self.close()
        else:
            super().keyPressEvent(event)


SubtitleExtractorGUI = ImDsutApp


def main():
    """Start the desktop application from source or a packaged executable."""
    _configure_headless_logging()
    multiprocessing.freeze_support()
    try:
        multiprocessing.set_start_method("spawn")
    except RuntimeError:
        pass

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)

    app = QApplication(sys.argv)

    default_font = QtGui.QFont("Segoe UI", 10)
    app.setFont(default_font)

    # 启动进程管理器
    ProcessManager().instance()

    window = ImDsutApp()
    window.load_window_position()
    window.show()
    if os.environ.get("IMDSUT_SMOKE_TEST") == "1":
        QtCore.QTimer.singleShot(1200, app.quit)
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
