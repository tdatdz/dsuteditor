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

        self.setMinimumSize(1080, 700)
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
        top_bar.setFixedHeight(58)
        top_layout = QtWidgets.QHBoxLayout(top_bar)
        top_layout.setContentsMargins(20, 0, 20, 0)
        top_layout.setSpacing(18)

        logo = QtWidgets.QLabel("I’M DSUT")
        self._shell_logo = logo
        self.topNavigation = SegmentedWidget(top_bar)
        self.themeButton = PushButton()
        self.themeButton.setFixedWidth(112)
        self.themeButton.clicked.connect(self._toggle_theme)
        ffmpeg_status = QtWidgets.QLabel("●  FFmpeg sẵn sàng")
        self._ffmpeg_status = ffmpeg_status
        ocr_status = QtWidgets.QLabel("OCR tách biệt")
        self._ocr_status = ocr_status

        top_layout.addWidget(logo)
        top_layout.addWidget(self.topNavigation)
        top_layout.addStretch()
        top_layout.addWidget(self.themeButton)
        top_layout.addWidget(ffmpeg_status)
        top_layout.addWidget(ocr_status)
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
        if hasattr(self, "homeInterface"):
            self.homeInterface.apply_theme(self._dark_mode)
        if hasattr(self, "geminiSubtitleInterface"):
            self.geminiSubtitleInterface.apply_theme(self._dark_mode)

    def _apply_shell_theme(self):
        dark = self._dark_mode
        self._top_bar.setStyleSheet(
            "background:#0a0f17; border-bottom:1px solid #223044;"
            if dark
            else "background:#f7fafc; border-bottom:1px solid #cad5e2;"
        )
        self._shell_logo.setStyleSheet(
            "font-size:18px; font-weight:800; letter-spacing:1px;"
            f"color:{'#f2f7fb' if dark else '#172333'};"
        )
        self.themeButton.setText("Chế độ sáng" if dark else "Chế độ tối")
        self._ffmpeg_status.setStyleSheet(
            "font-size:11px; color:#1b9b72;"
            f"background:{'#10231f' if dark else '#e7f8f1'};"
            "border:1px solid #39a985; border-radius:10px; padding:4px 9px;"
        )
        self._ocr_status.setStyleSheet(
            f"font-size:11px; color:{'#8ca0b6' if dark else '#52667b'};"
            f"background:{'#111925' if dark else '#edf3f8'};"
            "border:1px solid #8a9bae; border-radius:10px; padding:4px 9px;"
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

        self.advancedSettingInterface = AdvancedSettingInterface(self)
        self.advancedSettingInterface.setObjectName("AdvancedSettingInterface")

        # 添加到主窗口作为子界面
        self.addSubInterface(self.homeEditorInterface, FluentIcon.HOME, "Menu")
        self.addSubInterface(self.homeInterface, FluentIcon.SEARCH, "Video OCR")
        self.addSubInterface(
            self.geminiSubtitleInterface,
            FluentIcon.ROBOT,
            "Lấy / dịch SRT/TXT",
        )
        self.addSubInterface(self.timelineSyncInterface, FluentIcon.FONT, "Đồng bộ phụ đề")
        self.addSubInterface(
            self.advancedSettingInterface,
            FluentIcon.SETTING,
            "Cài đặt",
            NavigationItemPosition.BOTTOM,
        )
        interfaces = (
            (self.homeEditorInterface, "Menu"),
            (self.homeInterface, "Video OCR"),
            (self.geminiSubtitleInterface, "Lấy / dịch SRT/TXT"),
            (self.timelineSyncInterface, "Đồng bộ phụ đề"),
            (self.advancedSettingInterface, "Cài đặt"),
        )
        for interface, title in interfaces:
            self.topNavigation.addItem(
                interface.objectName(),
                title,
                onClick=lambda _checked=False, target=interface: self.switchTo(
                    target
                ),
            )
        for item in self.topNavigation.items.values():
            item.setFixedHeight(44)
        self.topNavigation.setCurrentItem(self.homeEditorInterface.objectName())
        self.homeEditorInterface.apply_theme(self._dark_mode)
        self.homeInterface.apply_theme(self._dark_mode)
        self.geminiSubtitleInterface.apply_theme(self._dark_mode)

    def switchTo(self, interface: QWidget):
        super().switchTo(interface)
        if hasattr(self, "topNavigation"):
            self.topNavigation.setCurrentItem(interface.objectName())
        if interface == self.homeEditorInterface:
            QTimer.singleShot(0, self.homeEditorInterface.on_activated)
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
        self.homeEditorInterface.shutdown()
        super().closeEvent(event)

    def _onThemeChangedFinished(self):
        super()._onThemeChangedFinished()

    def save_window_position(self):
        """保存窗口位置到配置文件"""
        # 保存窗口位置和大小
        config.set(config.windowX, self.x())
        config.set(config.windowY, self.y())
        config.set(config.windowW, self.width())
        config.set(config.windowH, self.height())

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

            if not x or not y:
                self.center_window()
                return

            # 确保窗口在屏幕内
            screen_rect = QtWidgets.QApplication.primaryScreen().availableGeometry()
            if (x >= 0 and y >= 0 and 
                x + width <= screen_rect.width() and 
                y + height <= screen_rect.height()):
                self.setGeometry(x, y, width, height)
            else:
                self.center_window()
        except Exception as e:
            print(e)
            self.center_window()
    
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
_headless_log_stream = None


def _configure_headless_logging():
    """Give pythonw/PyInstaller windowless builds a persistent error stream."""
    global _headless_log_stream
    if sys.stdout is not None and sys.stderr is not None:
        return

    log_path = os.environ.get(
        "IMDSUT_LOG_FILE",
        os.path.join(APP_ROOT, "logs", "app.log"),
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
