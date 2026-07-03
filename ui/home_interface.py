import os
from pathlib import Path
import cv2
import threading
import multiprocessing
import time
import traceback
from PySide6.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout
from PySide6.QtCore import Slot, QRect, Signal, QTimer
from PySide6.QtGui import QTextCharFormat, QColor
from PySide6 import QtWidgets
from qfluentwidgets import (PushButton, CardWidget, PlainTextEdit, FluentIcon)
from ui.setting_interface import SettingInterface
from ui.component.video_display_component import VideoDisplayComponent
from ui.component.task_list_component import TaskListComponent, TaskStatus, TaskOptions
from ui.icon.my_fluent_icon import MyFluentIcon
from backend.config import APP_ROOT, config, tr
from backend.tools.subtitle_extractor_remote_call import SubtitleExtractorRemoteCall
from backend.tools.process_manager import ProcessManager

class HomeInterface(QWidget):
    progress_signal = Signal(int, int, int, bool, int) 
    append_log_signal = Signal(list)
    task_error_signal = Signal(object)
    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.setObjectName("HomeInterface")
        # 初始化一些变量
        self.video_path = None
        self.video_cap = None
        self.fps = None
        self.frame_count = None
        self.frame_width = None
        self.frame_height = None
        self.se = None  # 后台字幕提取器

        # 添加自动滚动控制标志
        self.auto_scroll = True
        self.running_task = False
        self.running_process = None
        self.running_sub_process_pids = []
        self._preview_playing = False
        self._preview_timer = QTimer(self)
        self._preview_timer.timeout.connect(self._play_next_frame)
        
        # 当前正在处理的任务索引
        self.current_processing_task_index = -1

        self.__init_widgets()
        self.progress_signal.connect(self.update_progress)
        self.append_log_signal.connect(self.append_log)
        self.task_error_signal.connect(self.on_task_error)
        try:
            print(tr['Main']['AcceleratorWarning'])
        except UnicodeEncodeError:
            pass

    def __init_widgets(self):
        """创建主页面"""
        root_layout = QVBoxLayout(self)
        root_layout.setSpacing(10)
        root_layout.setContentsMargins(16, 12, 16, 14)

        self._page_header = QWidget(self)
        self._page_header.setObjectName("ocrPageHeader")
        header_layout = QVBoxLayout(self._page_header)
        header_layout.setContentsMargins(14, 9, 14, 9)
        header_layout.setSpacing(2)
        self._page_title = QtWidgets.QLabel("I’M DSUT  /  VIDEO OCR")
        self._page_title.setObjectName("ocrPageTitle")
        self._page_hint = QtWidgets.QLabel(
            "Trích xuất phụ đề trực tiếp từ hình ảnh video · chọn vùng, cấu hình OCR và xử lý theo hàng đợi"
        )
        self._page_hint.setObjectName("ocrPageHint")
        header_layout.addWidget(self._page_title)
        header_layout.addWidget(self._page_hint)
        root_layout.addWidget(self._page_header)

        main_layout = QHBoxLayout()
        main_layout.setSpacing(10)
        root_layout.addLayout(main_layout, 1)

        # 左侧视频区域
        left_layout = QVBoxLayout()
        left_layout.setSpacing(7)

        preview_title = QtWidgets.QLabel("KHUNG HÌNH & VÙNG NHẬN DIỆN")
        preview_title.setObjectName("ocrSectionTitle")
        left_layout.addWidget(preview_title)
        
        # 创建视频显示组件
        self.video_display_component = VideoDisplayComponent(self)
        self.video_display_component.ab_sections_changed.connect(self.ab_sections_changed)
        self.video_display_component.selections_changed.connect(self.selections_changed)
        left_layout.addWidget(self.video_display_component)
        
        # 获取视频显示和滑块的引用
        self.video_display = self.video_display_component.video_display
        self.video_slider = self.video_display_component.video_slider
        self.video_slider.valueChanged.connect(self.slider_changed)
        self.video_slider.sliderPressed.connect(self._pause_preview)

        playback_row = QHBoxLayout()
        playback_row.setContentsMargins(0, 0, 0, 0)
        playback_row.setSpacing(7)
        playback_row.addStretch()
        self.preview_back_button = PushButton("−5 giây")
        self.preview_back_button.clicked.connect(
            lambda: self._seek_preview_seconds(-5)
        )
        self.preview_play_button = PushButton("Phát")
        self.preview_play_button.setIcon(FluentIcon.PLAY)
        self.preview_play_button.clicked.connect(self._toggle_preview_playback)
        self.preview_forward_button = PushButton("+5 giây")
        self.preview_forward_button.clicked.connect(
            lambda: self._seek_preview_seconds(5)
        )
        self.preview_time_label = QtWidgets.QLabel("00:00 / 00:00")
        self.preview_time_label.setMinimumWidth(105)
        playback_row.addWidget(self.preview_back_button)
        playback_row.addWidget(self.preview_play_button)
        playback_row.addWidget(self.preview_forward_button)
        playback_row.addWidget(self.preview_time_label)
        playback_row.addStretch()
        left_layout.addLayout(playback_row)
        
        # 输出文本区域
        self.output_text = PlainTextEdit()
        self.output_text.setMinimumHeight(150)
        self.output_text.setReadOnly(True)
        self.output_text.document().setDocumentMargin(10)
        # 连接滚动条值变化信号
        self.output_text.verticalScrollBar().valueChanged.connect(self.on_scroll_change)
        
        output_container = CardWidget(self)
        output_container.setObjectName("ocrOutputCard")
        output_layout = QVBoxLayout()
        output_layout.setContentsMargins(10, 8, 10, 10)
        output_title = QtWidgets.QLabel("NHẬT KÝ OCR")
        output_title.setObjectName("ocrSectionTitle")
        output_layout.addWidget(output_title)
        output_layout.addWidget(self.output_text)
        output_container.setLayout(output_layout)
        left_layout.addWidget(output_container)

        main_layout.addLayout(left_layout, 2)

        # 右侧设置区域
        right_layout = QVBoxLayout()
        right_layout.setSpacing(8)

        # 设置容器
        settings_container = CardWidget(self)
        self._settings_container = settings_container
        settings_container.setObjectName("ocrSettingsCard")
        settings_outer = QVBoxLayout(settings_container)
        settings_outer.setContentsMargins(10, 8, 10, 10)
        settings_outer.setSpacing(5)
        settings_title = QtWidgets.QLabel("THIẾT LẬP NHẬN DIỆN")
        settings_title.setObjectName("ocrSectionTitle")
        settings_outer.addWidget(settings_title)
        settings_content = QWidget(settings_container)
        settings_content.setLayout(SettingInterface(settings_content))
        settings_outer.addWidget(settings_content)
        right_layout.addWidget(settings_container)
        
        # 添加任务列表容器
        task_list_container = CardWidget(self)
        self._task_list_container = task_list_container
        task_list_container.setObjectName("ocrTaskCard")
        task_list_layout = QHBoxLayout()
        task_list_layout.setContentsMargins(10, 8, 10, 8)
        task_list_layout.setSpacing(0)
        task_column = QVBoxLayout()
        task_column.setSpacing(5)
        task_title = QtWidgets.QLabel("HÀNG ĐỢI XỬ LÝ")
        task_title.setObjectName("ocrSectionTitle")
        task_column.addWidget(task_title)
        self.task_list_component = TaskListComponent(self)
        self.task_list_component.task_selected.connect(self.on_task_selected)
        self.task_list_component.task_deleted.connect(self.on_task_deleted)
        task_column.addWidget(self.task_list_component, 1)
        task_list_layout.addLayout(task_column)
        task_list_container.setLayout(task_list_layout)
        right_layout.addWidget(task_list_container, 1)  # 占满剩余空间
        
        # 操作按钮容器
        button_container = CardWidget(self)
        self._button_container = button_container
        button_container.setObjectName("ocrActionCard")
        button_layout = QHBoxLayout()
        button_layout.setContentsMargins(12, 10, 12, 10)
        button_layout.setSpacing(8)
        
        self.file_button = PushButton("Thêm video", self)
        self.file_button.setIcon(FluentIcon.FOLDER)
        self.file_button.clicked.connect(self.open_file)
        button_layout.addWidget(self.file_button)

        self.edit_area_button = PushButton("Sửa vùng OCR", self)
        self.edit_area_button.setIcon(FluentIcon.EDIT)
        self.edit_area_button.clicked.connect(self._edit_selected_region)
        button_layout.addWidget(self.edit_area_button)

        self.delete_task_button = PushButton("Xóa", self)
        self.delete_task_button.setIcon(FluentIcon.DELETE)
        self.delete_task_button.clicked.connect(self._delete_selected_task)
        button_layout.addWidget(self.delete_task_button)
        
        self.run_button = PushButton("Chạy hàng đợi", self)
        self.run_button.setIcon(FluentIcon.PLAY)
        self.run_button.clicked.connect(self.run_button_clicked)
        button_layout.addWidget(self.run_button)
        
        self.stop_button = PushButton(tr['SubtitleExtractorGUI']['Stop'], self)
        self.stop_button.setIcon(MyFluentIcon.Stop)
        self.stop_button.setVisible(False)
        self.stop_button.clicked.connect(self.stop_button_clicked)
        
        button_layout.addWidget(self.stop_button)
        button_layout.addStretch()
        self.task_list_component.table.itemSelectionChanged.connect(
            self._refresh_action_state
        )
        self._refresh_action_state()
        
        button_container.setLayout(button_layout)
        right_layout.addWidget(button_container)

        main_layout.addLayout(right_layout, 1)
        self._surface_widgets = (
            output_container,
            settings_container,
            task_list_container,
            button_container,
        )
        self._ocr_section_labels = (
            preview_title,
            output_title,
            settings_title,
            task_title,
        )

    def apply_theme(self, dark: bool):
        background = "#0b111a" if dark else "#eef3f8"
        surface = "#101925" if dark else "#ffffff"
        elevated = "#142131" if dark else "#e8f0f7"
        border = "#2a3a4e" if dark else "#c5d1dd"
        text = "#edf5fc" if dark else "#172333"
        muted = "#8fa2b7" if dark else "#52677b"
        self.setStyleSheet(
            f"#HomeInterface {{ background:{background}; }}"
            f"#ocrPageHeader {{ background:{surface}; border:1px solid {border};"
            "border-left:4px solid #28bfd2; border-radius:8px; }}"
            f"QLabel#ocrPageTitle {{ color:{text}; background:transparent;"
            "font-size:15px; font-weight:800; }}"
            f"QLabel#ocrPageHint {{ color:{muted}; background:transparent;"
            "font-size:11px; }}"
            f"QLabel#ocrSectionTitle {{ color:{text}; background:{elevated};"
            "border-left:3px solid #28bfd2; border-radius:4px;"
            "padding:5px 8px; font-size:11px; font-weight:800; }}"
        )
        self._page_header.setStyleSheet(
            f"background:{surface}; border:1px solid {border};"
            "border-left:4px solid #28bfd2; border-radius:8px;"
        )
        self._page_title.setStyleSheet(
            f"color:{text}; background:transparent;"
            "font-size:15px; font-weight:800;"
        )
        self._page_hint.setStyleSheet(
            f"color:{muted}; background:transparent; font-size:11px;"
        )
        for label in getattr(self, "_ocr_section_labels", ()):
            label.setStyleSheet(
                f"color:{text}; background:{elevated};"
                "border-left:3px solid #28bfd2; border-radius:4px;"
                "padding:5px 8px; font-size:11px; font-weight:800;"
            )
        surface_style = (
            f"background:{surface}; border:1px solid {border}; border-radius:8px;"
        )
        for widget in getattr(self, "_surface_widgets", ()):
            widget.setStyleSheet(
                f"#{widget.objectName()} {{ {surface_style} }}"
            )
        self.output_text.setStyleSheet(
            f"QPlainTextEdit {{ background:{'#080d14' if dark else '#f8fbfd'};"
            f"color:{text}; border:1px solid {border}; border-radius:6px;"
            "font:11px Consolas; padding:5px; }}"
        )
        if hasattr(self, "task_list_component"):
            self.task_list_component.setStyleSheet(
                f"QWidget {{ color:{text}; }}"
                f"QTableView {{ background:{surface}; color:{text};"
                f"alternate-background-color:{elevated}; gridline-color:{border};"
                f"border:1px solid {border}; }}"
                f"QHeaderView::section {{ background:{elevated}; color:{text};"
                f"border:0; border-right:1px solid {border}; padding:5px; }}"
            )
        if hasattr(self, "_settings_container"):
            self._settings_container.setStyleSheet(
                f"#ocrSettingsCard {{ {surface_style} }}"
                + f" QLabel {{ color:{text}; background:transparent; }}"
            )
    
    def on_scroll_change(self, value):
        """监控滚动条位置变化"""
        scrollbar = self.output_text.verticalScrollBar()
        # 如果滚动到底部，启用自动滚动
        if value == scrollbar.maximum():
            self.auto_scroll = True
        # 如果用户向上滚动，禁用自动滚动
        elif self.auto_scroll and value < scrollbar.maximum():
            self.auto_scroll = False

    
    def slider_changed(self, value):
        if self.video_cap is not None and self.video_cap.isOpened():
            frame_no = self.video_slider.value()
            self.video_cap.set(cv2.CAP_PROP_POS_FRAMES, frame_no)
            ret, frame = self.video_cap.read()
            if ret:
                # 更新预览图像
                self.update_preview(frame)

    def ab_sections_changed(self, ab_sections):
        get_current_task_index = self.task_list_component.get_current_task_index()
        if get_current_task_index == -1:
            return
        self.task_list_component.update_task_option(get_current_task_index, TaskOptions.AB_SECTIONS, ab_sections)

    def selections_changed(self, selections):
        get_current_task_index = self.task_list_component.get_current_task_index()
        if get_current_task_index == -1:
            return
        self.task_list_component.update_task_option(get_current_task_index, TaskOptions.SUB_AREAS, selections)

    def on_task_selected(self, index, file_path):
        """处理任务被选中事件
        
        Args:
            index: 任务索引
            file_path: 文件路径
        """
        # 加载选中的视频进行预览
        self.load_video(file_path)
        ab_sections = self.task_list_component.get_task_option(index, TaskOptions.AB_SECTIONS, [])
        self.video_display_component.set_ab_sections(ab_sections)
        self.apply_task_selection(index)

    def apply_task_selection(self, index):
        """
        从任务列表中获取选区信息
        如果选区信息不存在, 则从已设置的选区中加载
        如果仍然不存在已设置选区则从配置文件中加载
        """
        selections = self.task_list_component.get_task_option(index, TaskOptions.SUB_AREAS, [])
        # 优先从已设置选区中加载
        if len(selections) <= 0:
            tasks = self.task_list_component.get_all_tasks()
            for i, _ in enumerate(tasks):
                selections = self.task_list_component.get_task_option(i, TaskOptions.SUB_AREAS, []).copy()
                if len(selections) > 0:
                    self.append_output('update subarea', selections)
                    self.task_list_component.update_task_option(index, TaskOptions.SUB_AREAS, selections)
                    break
        
        if len(selections) <= 0:
            selections = self.video_display_component.load_selections_from_config()

        self.video_display_component.set_selection_rects(selections)
        self.task_list_component.update_task_option(index, TaskOptions.SUB_AREAS, selections)
        return selections

    
    def on_task_deleted(self, index):
        """处理任务被删除事件
        
        Args:
            index: 任务索引
        """
        # 如果删除的是正在处理的任务，则需要更新状态
        if index == self.current_processing_task_index:
            self.current_processing_task_index = -1
        
        task = self.task_list_component.get_task(0)
        if task:
            # 如果还有任务，选中第一个
            self.task_list_component.select_task(0)

    def update_preview(self, frame):
        # 先缩放图像
        resized_frame = self._img_resize(frame)

        # 设置视频参数
        self.video_display_component.set_video_parameters(
            self.frame_width, self.frame_height, 
            self.scaled_width if hasattr(self, 'scaled_width') else None,
            self.scaled_height if hasattr(self, 'scaled_height') else None,
            self.border_left if hasattr(self, 'border_left') else 0,
            self.border_top if hasattr(self, 'border_top') else 0,
            self.fps if self.fps is not None else 30,
        )
        
        # 更新视频显示（这会同时保存current_pixmap）
        self.video_display_component.update_video_display(resized_frame)

    def _img_resize(self, image):
        height, width = image.shape[:2]
        
        video_preview_width = self.video_display_component.video_preview_width
        video_preview_height = self.video_display_component.video_preview_height
        # 计算等比缩放后的尺寸
        target_ratio = video_preview_width / video_preview_height
        image_ratio = width / height
        
        if image_ratio > target_ratio:
            # 宽度适配，高度按比例缩放
            new_width = video_preview_width
            new_height = int(new_width / image_ratio)
            top_border = (video_preview_height - new_height) // 2
            bottom_border = video_preview_height - new_height - top_border
            left_border = 0
            right_border = 0
        else:
            # 高度适配，宽度按比例缩放
            new_height = video_preview_height
            new_width = int(new_height * image_ratio)
            left_border = (video_preview_width - new_width) // 2
            right_border = video_preview_width - new_width - left_border
            top_border = 0
            bottom_border = 0
        
        # 先缩放图像
        resized = cv2.resize(image, (new_width, new_height))
        
        # 添加黑边以填充到目标尺寸
        padded = cv2.copyMakeBorder(
            resized, 
            top_border, bottom_border, 
            left_border, right_border, 
            cv2.BORDER_CONSTANT, 
            value=[0, 0, 0]
        )
        
        # 保存边框信息，用于坐标转换
        self.border_left = left_border / video_preview_width
        self.border_right = right_border / video_preview_width
        self.border_top = top_border / video_preview_height
        self.border_bottom = bottom_border / video_preview_height
        self.original_width = width
        self.original_height = height
        self.is_vertical = width < height
        self.scaled_width = new_width / video_preview_width
        self.scaled_height = new_height / video_preview_height
        
        return padded

    def stop_button_clicked(self):
        try:
            self.running_task = False
            for pid in self.running_sub_process_pids:
                ProcessManager.instance().terminate_by_pid(pid)
            running_process = self.running_process
            if running_process:
                ProcessManager.instance().terminate_by_process(running_process)
            # 更新任务状态为待处理
            if self.current_processing_task_index >= 0:
                self.task_list_component.update_task_status(self.current_processing_task_index, TaskStatus.PENDING)
        finally:    
            self.running_sub_process_pids = []
            self.running_process = None
            self.run_button.setVisible(True)
            self.stop_button.setVisible(False)

    def run_button_clicked(self):
        if not self.task_list_component.get_pending_tasks():
            self.append_output(tr['SubtitleExtractorGUI']['OpenVideoFirst'])
            return
            
        try:
            # 获取所有待执行的任务
            pending_tasks = self.task_list_component.get_pending_tasks()
            if not pending_tasks:
                return
            
            self.run_button.setVisible(False)
            self.stop_button.setVisible(True)
            # 开启后台线程处理视频
            def task():
                self.running_task = True
                try:
                    while self.running_task:
                        try:
                            pending_tasks = self.task_list_component.get_pending_tasks()
                            if not pending_tasks:
                                print("No pending tasks. Exiting.")
                                break
                            pending_task = pending_tasks[0]
                            # 更新当前处理的任务索引
                            self.current_processing_task_index, task = pending_task
                            if not self.load_video(task.path):
                                self.append_output(tr['SubtitleExtractorGUI']['OpenVideoFailed'].format(task.path))
                                self.task_list_component.update_task_status(self.current_processing_task_index, TaskStatus.FAILED)
                                continue
                            
                            # 获取字幕区域坐标
                            subtitle_areas = self.apply_task_selection(self.current_processing_task_index)
                            if not subtitle_areas or len(subtitle_areas) <= 0:
                                self.append_output(tr['SubtitleExtractorGUI']['SelectSubtitleArea'].format(task.path))
                                self.task_list_component.update_task_status(self.current_processing_task_index, TaskStatus.FAILED)
                                continue

                            self.video_display_component.save_selections_to_config()

                            # 更新任务状态为运行中
                            self.task_list_component.update_task_progress(self.current_processing_task_index, 0)
                            
                            # 选中当前任务
                            self.task_list_component.select_task(self.current_processing_task_index)
                            
                            self.task_list_component.update_task_status(self.current_processing_task_index, TaskStatus.PROCESSING)
                            options = {}
                            for key in task.options:
                                value = task.options[key]
                                if key == TaskOptions.SUB_AREAS.value:
                                    value = self.video_display_component.preview_coordinates_to_video_coordinates(value)
                                    value = value[0] if len(value) > 0 else None
                                options[key] = value
                            # 清理缓存, 使用动态路径
                            task.output_path = None
                            
                            from datetime import datetime
                            base_dir = (
                                config.saveDirectory.value
                                or os.path.join(APP_ROOT, "output")
                            )
                            now_str = datetime.now().strftime("%d.%m.%Y_%H.%M")
                            save_directory = os.path.abspath(os.path.join(base_dir, now_str))
                            if not os.path.exists(save_directory):
                                os.makedirs(save_directory)
                                
                            output_path = os.path.abspath(os.path.join(save_directory, f'{Path(task.path).stem}.srt'))
                            task.output_path = output_path
                            
                            process = self.run_subtitle_extractor_process(task.path, output_path, options)
                            
                            # 更新任务状态为已完成
                            task = self.task_list_component.get_task(self.current_processing_task_index)
                            if process.exitcode == 0 and task and task.status == TaskStatus.PROCESSING:
                                self.progress_signal.emit(100, 100, 100, True, 100)
                                # 任务完成, 更新输出路径为只读
                                task.output_path = output_path
                                self.task_list_component.update_task_status(self.current_processing_task_index, TaskStatus.COMPLETED)
                            else:
                                self.task_list_component.update_task_status(self.current_processing_task_index, TaskStatus.FAILED)
                            
                        except Exception as e:
                            print(e)
                            self.append_output(f"Error: {e}")
                            # 更新任务状态为失败
                            if self.current_processing_task_index >= 0:
                                self.task_list_component.update_task_status(self.current_processing_task_index, TaskStatus.FAILED)
                            break
                        finally:
                            if self.video_cap:
                                self.video_cap.release()
                                self.video_cap = None
                            time.sleep(1)
                finally:
                    self.running_task = False
                    self.run_button.setVisible(True)
                    self.stop_button.setVisible(False)

            threading.Thread(target=task, daemon=True).start()
        except Exception as e:
            print(traceback.format_exc())
            self.append_output(f"Error: {e}")
            # 没有待执行的任务，恢复按钮状态
            self.run_button.setVisible(True)
            self.stop_button.setVisible(False)

    @staticmethod
    def extractor_process(queue, video_path, output_path, options):
        """
        在子进程中执行字幕提取的函数
        
        Args:
            video_path: 视频文件路径
            output_path: 输出文件路径
            options: 选项
        """
        sr = None
        try:
            from backend.main import SubtitleExtractor
            sr = SubtitleExtractor(video_path)
            sr.subtitle_output_path = output_path
            for key in options:
                setattr(sr, key, options[key])
            sr.add_progress_listener(lambda progress_ocr, progress_frame_extract, progress_total, isFinished, progress_post=0: SubtitleExtractorRemoteCall.remote_call_update_progress(queue, progress_ocr, progress_frame_extract, progress_total, isFinished, progress_post))
            sr.append_output = lambda *args: SubtitleExtractorRemoteCall.remote_call_append_log(queue, args)
            sr.manage_process = lambda pid: SubtitleExtractorRemoteCall.remote_call_manage_process(queue, pid)
            sr.run()
        except Exception as e:
            traceback.print_exc()
            SubtitleExtractorRemoteCall.remote_call_catch_error(queue, e)
        finally:
            if sr:
                sr.isFinished = True
                sr.vsf_running = False
            SubtitleExtractorRemoteCall.remote_call_finish(queue)
            ProcessManager.instance().terminate_all()
            

    # 修改run_subtitle_extractor_process方法
    def run_subtitle_extractor_process(self, video_path, output_path, options):
        """
        使用多进程执行字幕提取，并等待进程完成
        
        Args:
            video_path: 视频文件路径
            output_path: 输出文件路径
            options: 任务选项
        """

        subtitle_extractor_remote_caller = SubtitleExtractorRemoteCall()
        subtitle_extractor_remote_caller.register_update_progress_callback(self.progress_signal.emit)
        subtitle_extractor_remote_caller.register_log_callback(self.append_log_signal.emit)
        subtitle_extractor_remote_caller.register_manage_process_callback(lambda pid: (
                ProcessManager.instance().add_pid(pid),
                self.running_sub_process_pids.append(pid),
            )
        )
        subtitle_extractor_remote_caller.register_error_callback(self.task_error_signal.emit)
        process = multiprocessing.Process(
            target=HomeInterface.extractor_process,
            args=(subtitle_extractor_remote_caller.queue, video_path, output_path, options)
        )
        try:
            if not self.running_task:
                return process
            process.start()
            ProcessManager.instance().add_process(process)
            self.running_process = process
            process.join()
            print(f"Process exited with code {process.exitcode}")
        finally:
            subtitle_extractor_remote_caller.stop()
        return process

    @Slot()
    def processing_finished(self):
        pending_tasks = self.task_list_component.get_pending_tasks()
        if pending_tasks:
            # 还有待执行任务, 忽略
            return
        # 处理完成后恢复界面可用性
        self.run_button.setVisible(True)
        self.stop_button.setVisible(False)
        self.se = None
        # 重置视频滑块
        self.video_slider.setValue(1)
        # 重置当前处理任务索引
        self.current_processing_task_index = -1

    @Slot(int, bool)
    def update_progress(self, progress_remover, progress_finder, progress_total, isFinished, progress_post=0):
        try:
            pos = min(self.frame_count - 1, int(progress_remover / 100 * self.frame_count))
            if pos != self.video_slider.value():
                self.video_slider.setValue(pos)

            # 更新任务进度（加权：帧提取5% + OCR 90% + 后处理5%）
            if self.current_processing_task_index >= 0:
                displayed = min(100, int(progress_remover * 0.9 + progress_finder * 0.05 + progress_post * 0.05))
                # 确保进度不会回退
                if not hasattr(self, '_last_task_progress'):
                    self._last_task_progress = {}
                task_idx = self.current_processing_task_index
                last_progress = self._last_task_progress.get(task_idx, -1)
                if displayed >= last_progress or isFinished:
                    self._last_task_progress[task_idx] = displayed
                    self.task_list_component.update_task_progress(
                        task_idx,
                        displayed,
                    )
            
            # 检查是否完成
            if isFinished:
                self.processing_finished()
        except Exception as e:
            # 捕获任何异常，防止崩溃
            print(f"更新进度时出错: {str(e)}")

    @Slot(list)
    def append_log(self, log):
        self.append_output(*log)

    def append_output(self, *args):
        """添加文本到输出区域并控制滚动
        Args:
            *args: 要输出的内容，多个参数将用空格连接
        """
        text = ' '.join(str(arg) for arg in args).rstrip()

        # 根据消息类型选择颜色
        fmt = QTextCharFormat()
        if '【完成】' in text or '【结束】' in text:
            fmt.setForeground(QColor('#10b981'))
        elif '【处理中】' in text:
            fmt.setForeground(QColor('#3b82f6'))
        elif '【警告】' in text or '【重要提示】' in text:
            fmt.setForeground(QColor('#f59e0b'))
        elif text.startswith('---'):
            fmt.setForeground(QColor('#d1d5db'))
        elif '成功打开视频' in text:
            fmt.setForeground(QColor('#10b981'))
        elif '无法打开视频' in text or '请先打开视频' in text or '错误' in text or 'Error' in text:
            fmt.setForeground(QColor('#ef4444'))
        elif text.startswith('  '):
            fmt.setForeground(QColor('#6b7280'))

        cursor = self.output_text.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(text + '\n', fmt)
        print(*args)  # 保持原始的 print 行为
        # 如果启用了自动滚动，则滚动到底部
        if self.auto_scroll:
            scrollbar = self.output_text.verticalScrollBar()
            scrollbar.setValue(scrollbar.maximum())

    @Slot(object)
    def on_task_error(self, e):
        self.append_output(tr['SubtitleExtractorGUI']['ErrorDuringProcessing'].format(str(e)))
        if self.current_processing_task_index >= 0:
            self.task_list_component.update_task_status(self.current_processing_task_index, TaskStatus.FAILED)

    def load_video(self, video_path):
        self.video_path = video_path
        if self.video_cap:
            self.video_cap.release()
            self.video_cap = None
        self.video_cap = cv2.VideoCapture(self.video_path)
        if not self.video_cap.isOpened():
            return False
        ret, frame = self.video_cap.read()
        if not ret:
            return False
        self.frame_count = int(self.video_cap.get(cv2.CAP_PROP_FRAME_COUNT))
        self.frame_height = int(self.video_cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.frame_width = int(self.video_cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.fps = self.video_cap.get(cv2.CAP_PROP_FPS)
        
        self.update_preview(frame)
        self.video_slider.setMaximum(self.frame_count)
        self.video_slider.setValue(1)
        self.video_display_component.set_dragger_enabled(True)
        return True
        self.video_slider.setMaximum(self.frame_count)
        self.video_slider.setValue(1)
        self.video_display_component.set_dragger_enabled(True)
        return True


    def open_file(self):
        files, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self,
            tr['SubtitleExtractorGUI']['Open'],
            "",
            "All Files (*.*);;MP4 Files (*.mp4);;FLV Files (*.flv);;WMV Files (*.wmv);;AVI Files (*.avi)"
        )
        if files:
            files_loaded = []
            # 倒序打开, 确保第一个视频截图显示在屏幕上
            for path in reversed(files):
                if self.load_video(path):
                    self.append_output(f"{tr['SubtitleExtractorGUI']['OpenVideoSuccess']}: {path}")
                    files_loaded.append(path)
                else:
                    self.append_output(f"{tr['SubtitleExtractorGUI']['OpenVideoFailed']}: {path}")
            # 正序添加, 确保任务列表顺序一致
            for path in reversed(files_loaded):
                # 添加到任务列表
                self.task_list_component.add_task(path)
            index = max(0, self.task_list_component.find_task_index_by_path(path))
            self.task_list_component.select_task(index)

    def closeEvent(self, event):
        """窗口关闭时断开信号连接"""
        try:
            # 断开信号连接
            self.progress_signal.disconnect(self.update_progress)
            self.append_log_signal.disconnect(self.append_log)
            self.task_error_signal.disconnect(self.on_task_error)
            self.video_display_component.video_slider.valueChanged.disconnect(self.slider_changed)
            self.video_display_component.ab_sections_changed.disconnect(self.ab_sections_changed)
            self.video_display_component.selections_changed.disconnect(self.selections_changed)
            # 释放视频资源
            if self.video_cap:
                self.video_cap.release()
                self.video_cap = None
                
            # 确保所有子进程都已终止
            ProcessManager.instance().terminate_all()
        except Exception as e:
            print(f"Error during close window:", e)
        super().closeEvent(event)
