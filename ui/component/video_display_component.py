import sys
import cv2
from PySide6.QtWidgets import QWidget, QVBoxLayout
from PySide6.QtCore import Qt, Signal, QRect, QRectF, QEvent
from PySide6.QtGui import QAction, QShortcut, QCursor
from PySide6 import QtCore, QtWidgets, QtGui 
from qfluentwidgets import qconfig, CardWidget, HollowHandleStyle, RoundMenu

from backend.config import config, tr
from backend.bean.subtitle_area import SubtitleArea

class VideoDisplayComponent(QWidget):
    """视频显示组件，包含视频预览和选择框功能"""
    
    # 定义信号
    selections_changed = Signal(list)  # 选择框变化信号
    ab_sections_changed = Signal(list)  # AB分区变化信号
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        
        # 初始化变量
        self.is_drawing = False
        self.selection_rect = SubtitleArea(0, 0, 0, 0)  # 当前正在绘制或调整的选区
        self.selection_rects = []  # 存储多个选区，每个元素为 SubtitleArea
        self.active_selection_index = -1  # 当前活动选区的索引
        self.drag_start_pos = None
        self.resize_edge = None
        self.edge_size = 10  # 调整大小的边缘区域
        self.enable_mouse_events = True  # 控制是否启用鼠标事件
        self.subtitle_sample_text = ""  # optional label drawn inside active selection
        self.subtitle_sample_style = None  # optional SubtitleStyle-like object for sample text
        self.subtitle_sample_index = -1
        self.selection_labels = []
        self.selection_colors = []
        self.allow_new_selection = True
        self.reference_rects = []  # non-editable guide rectangles, e.g. OCR detection area
        
        # AB分区标记相关变量
        self.ab_sections = []  # 存储AB分区标记 [range(start, end), ...]
        self.current_ab_start = -1  # 当前AB分区的起点
        
        # 创建右键菜单
        self.__init_context_menu()
        
        # 获取屏幕大小
        screen = QtWidgets.QApplication.primaryScreen().size()
        self.screen_width = screen.width()
        self.screen_height = screen.height()
        
        # 设置视频预览区域大小（根据屏幕宽度动态调整）
        self.video_preview_width = 960
        self.video_preview_height = self.video_preview_width * 9 // 16
        if self.screen_width // 2 < 960:
            self.video_preview_width = 640
            self.video_preview_height = self.video_preview_width * 9 // 16
            
        # 视频相关参数
        self.frame_width = None
        self.frame_height = None
        self.scaled_width = None
        self.scaled_height = None
        self.border_left = 0
        self.border_top = 0
        self.fps = 30

        self.__init_widgets()
        self.__init_shotcuts()
        
    def __init_widgets(self):
        """初始化组件"""
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        # 视频预览区域和进度条容器
        self.video_container = CardWidget(self)
        self.video_container.setObjectName('videoContainer')
        video_layout = QVBoxLayout()
        video_layout.setSpacing(0)
        video_layout.setContentsMargins(2, 2, 2, 2)
        
        # 创建内部黑色背景容器
        self.black_container = QWidget(self)
        self.black_container.setObjectName('blackContainer')
        self.black_container.setStyleSheet("""
            #blackContainer {
                background-color: black;
                border-radius: 10px;
                border: 0px solid transparent;
            }
        """)
        black_layout = QVBoxLayout()
        black_layout.setContentsMargins(0, 0, 0, 0)
        black_layout.setSpacing(0)
        
        # 视频显示标签
        self.video_display = QtWidgets.QLabel()
        self.video_display.setStyleSheet("""
            background-color: black;
            border-top-left-radius: 10px;
            border-top-right-radius: 10px;
            border: 0px solid transparent;
        """)
        self.video_display.setMinimumSize(320, 180)
        self.video_display.setSizePolicy(
            QtWidgets.QSizePolicy.Expanding,
            QtWidgets.QSizePolicy.Expanding,
        )
        
        self.video_display.setMouseTracking(True)
        self.video_display.setScaledContents(False)
        self.video_display.setAlignment(Qt.AlignCenter)
        self.video_display.mousePressEvent = self.selection_mouse_press
        self.video_display.mouseMoveEvent = self.selection_mouse_move
        self.video_display.mouseReleaseEvent = self.selection_mouse_release
        
        # 视频滑块
        self.video_slider = QtWidgets.QSlider(Qt.Horizontal)
        self.video_slider.setMinimum(0)
        self.video_slider.setFixedHeight(22)
        self.video_slider.setMaximum(100)  # 默认最大值设为100，与进度百分比一致
        self.video_slider.setValue(1)
        self.video_slider.setStyle(HollowHandleStyle({
            "handle.color": QtGui.QColor(255, 255, 255),
            "handle.ring-width": 4,
            "handle.hollow-radius": 6,
            "handle.margin": 1
        }))
        
        # 视频预览区域
        self.video_display.setObjectName('videoDisplay')
        # black_layout.addWidget(self.video_display, 0, Qt.AlignCenter)
        # 创建一个容器来保持比例
        ratio_container = QWidget()
        ratio_layout = QVBoxLayout(ratio_container)
        ratio_layout.setContentsMargins(0, 0, 0, 0)
        ratio_layout.addWidget(self.video_display)

        ratio_container.setMinimumSize(320, 180)
        ratio_container.setSizePolicy(
            QtWidgets.QSizePolicy.Expanding,
            QtWidgets.QSizePolicy.Expanding,
        )

        # 添加到布局
        black_layout.addWidget(ratio_container, 1)

        # 进度条和滑块容器
        control_container = QWidget(self)
        control_layout = QVBoxLayout()
        control_layout.setContentsMargins(8, 8, 8, 8)
        control_layout.addWidget(self.video_slider)
        
        control_container.setLayout(control_layout)
        control_container.setStyleSheet("""
            background-color: black;
            border-bottom-left-radius: 8px;
            border-bottom-right-radius: 8px;        
        """)
        black_layout.addWidget(control_container)
        
        self.black_container.setLayout(black_layout)
        video_layout.addWidget(self.black_container, 1)
        self.video_container.setLayout(video_layout)
        main_layout.addWidget(self.video_container, 1)
    
    def __init_shotcuts(self):
        """初始化快捷键"""

        if sys.platform == "darwin":
            self.shortcut_delete_selection = QShortcut(QtGui.QKeySequence.Backspace, self)
        else:
            self.shortcut_delete_selection = QShortcut(QtGui.QKeySequence.Delete, self)
        self.shortcut_delete_selection.activated.connect(self.__handle_delete_selection)
        self.shortcut_delete_selection.setContext(Qt.ApplicationShortcut)


        # 添加左右键控制slider的快捷键
        self.shortcut_right = QShortcut(QtGui.QKeySequence(Qt.Key_Right), self)
        self.shortcut_right.activated.connect(lambda: self.__adjust_slider_value(self.fps))
        self.shortcut_right.setContext(Qt.ApplicationShortcut)
        
        self.shortcut_left = QShortcut(QtGui.QKeySequence(Qt.Key_Left), self)
        self.shortcut_left.activated.connect(lambda: self.__adjust_slider_value(-self.fps))
        self.shortcut_left.setContext(Qt.ApplicationShortcut)
        
        # 添加Ctrl+左右键控制slider的快捷键
        self.shortcut_ctrl_right = QShortcut(QtGui.QKeySequence("Ctrl+Right"), self)
        self.shortcut_ctrl_right.activated.connect(lambda: self.__adjust_slider_value(self.fps*5))
        self.shortcut_ctrl_right.setContext(Qt.ApplicationShortcut)
        
        self.shortcut_ctrl_left = QShortcut(QtGui.QKeySequence("Ctrl+Left"), self)
        self.shortcut_ctrl_left.activated.connect(lambda: self.__adjust_slider_value(-self.fps*5))
        self.shortcut_ctrl_left.setContext(Qt.ApplicationShortcut)
        
        # 添加Shift+左右键控制slider的快捷键
        self.shortcut_shift_right = QShortcut(QtGui.QKeySequence("Shift+Right"), self)
        self.shortcut_shift_right.activated.connect(lambda: self.__adjust_slider_value(1))
        self.shortcut_shift_right.setContext(Qt.ApplicationShortcut)
        
        self.shortcut_shift_left = QShortcut(QtGui.QKeySequence("Shift+Left"), self)
        self.shortcut_shift_left.activated.connect(lambda: self.__adjust_slider_value(-1))
        self.shortcut_shift_left.setContext(Qt.ApplicationShortcut)

    def update_video_display(self, frame, draw_selection=True):
        """更新视频显示"""
        if frame is None:
            return

        # 调整视频帧大小以适应视频预览区域
        # 将 OpenCV 帧（BGR 格式）转换为 QImage 并显示在 QLabel 上
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb_frame.shape
        bytes_per_line = ch * w
        image = QtGui.QImage(rgb_frame.data, w, h, bytes_per_line, QtGui.QImage.Format_RGB888)
        pix = QtGui.QPixmap.fromImage(image)
        
        # 创建带圆角的图像
        rounded_pix = QtGui.QPixmap(pix.size())
        rounded_pix.fill(Qt.transparent)  # 填充透明背景
        
        painter = QtGui.QPainter(rounded_pix)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)  # 抗锯齿
        painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, True)
        
        # 创建圆角路径
        path = QtGui.QPainterPath()
        rect = QRectF(0, 0, pix.width(), pix.height())
        
        # 手动创建只有左上和右上圆角的路径
        radius = 8
        path.moveTo(radius, 0)
        path.lineTo(pix.width() - radius, 0)
        path.arcTo(pix.width() - radius * 2, 0, radius * 2, radius * 2, 90, -90)
        path.lineTo(pix.width(), pix.height())
        path.lineTo(0, pix.height())
        path.lineTo(0, radius)
        path.arcTo(0, 0, radius * 2, radius * 2, 180, -90)
        path.closeSubpath()
        
        painter.setClipPath(path)
        painter.drawPixmap(0, 0, pix)
        painter.end()
        
        # 保存当前的pixmap用于绘制选择框
        self.current_pixmap = rounded_pix.copy()
        
        self.video_display.setPixmap(rounded_pix)
            
        # 在滑动的过程中, 更新当前激活选区
        self.auto_active_selection()
        # 更新视频显示
        self.update_preview_with_rect(draw_selection=draw_selection)
    
    def auto_active_selection(self):
        """自动激活当前帧所在的选区"""
        current_frame = self.video_slider.value()
        if self.active_selection_index >= 0 and self.active_selection_index < len(self.selection_rects):
            selection_rect = self.selection_rects[self.active_selection_index]
            if selection_rect.in_ab_section(current_frame):
                return
        # 遍历所有选区，找到当前帧所在的选区
        for i in range(len(self.selection_rects) - 1, -1, -1):
            rect = self.selection_rects[i]
            if rect.in_ab_section(current_frame):
                self.active_selection_index = i
                self.selection_rect = rect
                return

    def update_preview_with_rect(self, rect=None, draw_selection=True):
        """更新带有选择框的预览"""
        if not hasattr(self, 'current_pixmap') or self.current_pixmap is None:
            return
            
        # 如果提供了新的矩形，使用它
        if rect is not None and self.active_selection_index >= 0:
            self.selection_rects[self.active_selection_index] = rect
            
        # 创建一个副本用于绘制
        pixmap_copy = self.current_pixmap.copy()
        painter = QtGui.QPainter(pixmap_copy)
        
        # 绘制所有选区
        if draw_selection:
            # 计算缩放比例
            display_size = self.video_display.size()
            pixmap_size = self.current_pixmap.size()
            scale_x = pixmap_size.width() / display_size.width()
            scale_y = pixmap_size.height() / display_size.height()
            video_display_width = self.video_display.width()
            video_display_height = self.video_display.height()
            current_frame = self.video_slider.value()
            for reference in getattr(self, "reference_rects", []):
                self._paint_reference_rect(
                    painter,
                    reference,
                    scale_x,
                    scale_y,
                    video_display_width,
                    video_display_height,
                    current_frame,
                )
            for i, rect in enumerate(self.selection_rects):
                if not rect.in_ab_section(current_frame):
                    continue
                # 设置选择框样式
                if i == self.active_selection_index:
                    if rect.ab_section is not None:
                        # 非全局选区使用深绿
                        pen = QtGui.QPen(QtGui.QColor(0x38, 0x8e, 0x3c))
                    else:
                        # 活动选区使用绿色
                        pen = QtGui.QPen(QtGui.QColor(0, 255, 0))
                else:
                    if rect.ab_section is not None:
                        # 非全局选区使用亮芥末黄
                        pen = QtGui.QPen(QtGui.QColor(0xFF, 0xD5, 0x4f))
                    else:
                        # 非活动选区使用黄色
                        pen = QtGui.QPen(QtGui.QColor(255, 255, 0))
                color_override = None
                if i < len(getattr(self, "selection_colors", [])):
                    color_override = self.selection_colors[i]
                if color_override:
                    pen = QtGui.QPen(QtGui.QColor(color_override))
                    pen.setStyle(Qt.DashLine)
                pen.setWidth(3 if color_override and i == self.active_selection_index else 2)
                painter.setPen(pen)
                
                # 将比例坐标转换为像素坐标
                pixel_rect = QRect(
                    int(rect.xmin * scale_x * video_display_width),
                    int(rect.ymin * scale_y * video_display_height),
                    int(rect.width * scale_x * video_display_width),
                    int(rect.height * scale_y * video_display_height)
                )
                
                sample_text = getattr(self, "subtitle_sample_text", "")
                if sample_text and i == getattr(self, "subtitle_sample_index", -1):
                    sample_pen = self._paint_subtitle_sample(painter, pixel_rect, sample_text)
                    painter.setPen(sample_pen)

                if i < len(getattr(self, "selection_labels", [])) and self.selection_labels[i]:
                    label_color = QtGui.QColor(color_override or "#FFD54F")
                    label_bg = QtGui.QColor(0, 0, 0, 125)
                    label_rect = QRect(pixel_rect.left() + 6, pixel_rect.top() + 5, 56, 22)
                    painter.fillRect(label_rect, label_bg)
                    painter.setPen(label_color)
                    painter.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Bold))
                    painter.drawText(
                        label_rect.adjusted(4, 0, -4, 0),
                        Qt.AlignVCenter | Qt.AlignLeft,
                        self.selection_labels[i],
                    )

                # 绘制选择框
                painter.drawRect(pixel_rect)
            
            # 如果正在绘制新选区，也绘制它
            if self.is_drawing and not self.selection_rect.is_empty():
                pen = QtGui.QPen(QtGui.QColor(0, 255, 0))  # 绿色
                pen.setWidth(2)
                painter.setPen(pen)
                
                # 将比例坐标转换为像素坐标
                rect = self.selection_rect
                pixel_rect = QRect(
                    int(rect.xmin * scale_x * video_display_width),
                    int(rect.ymin * scale_y * video_display_height),
                    int(rect.width * scale_x * video_display_width),
                    int(rect.height * scale_y * video_display_height)
                )
                
                painter.drawRect(pixel_rect)
            
        # 绘制AB分区标记
        total_frames = self.video_slider.maximum()
        if total_frames > 0 and self.ab_sections:
            # 在视频显示区域下方5像素处绘制AB分区标记
            ab_rect_height = 5
            ab_rect_y = pixmap_copy.height() - ab_rect_height
            
            # 设置半透明白色画刷
            painter.setPen(Qt.NoPen)
            painter.setBrush(QtGui.QColor(255, 255, 255, 128))  # 半透明白色
            
            # 计算可用宽度（考虑左右边距）
            left_margin = 15
            right_margin = 15
            available_width = pixmap_copy.width() - left_margin - right_margin
            
            for section_range in self.ab_sections:
                # 计算相对位置
                start_x = left_margin + int((section_range.start / total_frames) * available_width)
                end_x = left_margin + int((section_range.stop / total_frames) * available_width)
                
                # 绘制AB分区矩形
                painter.drawRect(start_x, ab_rect_y, end_x - start_x, ab_rect_height)
        
        # 绘制selection的ab分区
        for i, rect in enumerate(self.selection_rects):
            section_range = rect.ab_section
            if section_range is None:
                continue
            # 在视频显示区域下方2像素处绘制AB分区标记
            ab_rect_height = 2
            ab_rect_y = pixmap_copy.height() - ab_rect_height
            # 设置半透明色画刷
            painter.setPen(Qt.NoPen)
            painter.setBrush(QtGui.QColor(100, 180, 255, 180))  # 半透明黄色
             # 计算可用宽度（考虑左右边距）
            left_margin = 15
            right_margin = 15
            available_width = pixmap_copy.width() - left_margin - right_margin
            # 计算相对位置
            start_x = left_margin + int((section_range.start / total_frames) * available_width)
            end_x = left_margin + int((section_range.stop / total_frames) * available_width)
            
            # 绘制AB分区矩形
            painter.drawRect(start_x, ab_rect_y, end_x - start_x, ab_rect_height)

        # 绘制current_ab_start的高亮竖线
        if self.current_ab_start >= 0 and total_frames > 0:
            # 计算可用宽度（考虑左右边距）
            left_margin = 15
            right_margin = 15
            available_width = pixmap_copy.width() - left_margin - right_margin
            
            # 计算current_ab_start的相对位置
            start_x = left_margin + int((self.current_ab_start / total_frames) * available_width)
            
            # 设置高亮白色画笔
            pen = QtGui.QPen(QtGui.QColor(255, 255, 255))  # 纯白色
            pen.setWidth(2)
            painter.setPen(pen)
            
            # 绘制高亮竖线，高度为5像素
            ab_line_height = 5
            ab_line_y = pixmap_copy.height() - ab_line_height
            painter.drawLine(start_x, ab_line_y, start_x, pixmap_copy.height())
        
        painter.end()
        
        # 更新显示
        self.video_display.setPixmap(pixmap_copy)

    @staticmethod
    def _sample_color(value, fallback):
        color = QtGui.QColor(value if value else fallback)
        return color if color.isValid() else QtGui.QColor(fallback)

    def _paint_subtitle_sample(self, painter, pixel_rect: QRect, sample_text: str):
        style = getattr(self, "subtitle_sample_style", None)
        sample_pen = QtGui.QPen(QtGui.QColor(53, 215, 233), 2, Qt.DashLine)
        rect = QRectF(pixel_rect)
        available_rect = rect.adjusted(6, 3, -6, -3)

        style_name = getattr(style, "style", "outline") if style else "outline"
        base_font_size = max(12, min(34, int(pixel_rect.height() * 0.34)))
        if style:
            size_ratio = max(0.45, min(2.4, getattr(style, "size", 38) / 38))
            base_font_size = max(10, min(max(10, pixel_rect.height() - 6), int(base_font_size * size_ratio)))
        font = QtGui.QFont(getattr(style, "font", "Segoe UI") if style else "Segoe UI")
        font.setPixelSize(base_font_size)
        font.setBold(style_name == "bold" or style is None)
        font.setItalic(style_name == "italic")
        painter.setFont(font)
        metrics = QtGui.QFontMetricsF(font)
        text_flags = Qt.AlignCenter | Qt.TextWordWrap
        measured = metrics.boundingRect(available_rect, text_flags, sample_text)
        text_width = min(available_rect.width(), max(24.0, measured.width() + 2))
        text_height = min(available_rect.height(), max(16.0, measured.height() + 2))
        text_rect = QRectF(
            available_rect.center().x() - text_width / 2,
            available_rect.center().y() - text_height / 2,
            text_width,
            text_height,
        )

        if style and getattr(style, "background_enabled", False):
            background = self._sample_color(getattr(style, "background_color", "#000000"), "#000000")
            background.setAlphaF(max(0.0, min(1.0, getattr(style, "background_opacity", 60) / 100)))
            bg_size = max(0, min(20, int(getattr(style, "background_size", 2))))
            x_padding = max(1, bg_size)
            y_padding = max(1, int(round(bg_size * 0.55)))
            bg_rect = text_rect.adjusted(-x_padding, -y_padding, x_padding, y_padding)
            bg_rect = bg_rect.intersected(rect.adjusted(1, 1, -1, -1))
            painter.setPen(Qt.NoPen)
            painter.setBrush(background)
            painter.drawRoundedRect(bg_rect, 3, 3)
        elif style is None:
            background = QtGui.QColor(40, 44, 50, 95)
            bg_rect = text_rect.adjusted(-2, -1, 2, 1).intersected(rect.adjusted(1, 1, -1, -1))
            painter.setPen(Qt.NoPen)
            painter.setBrush(background)
            painter.drawRoundedRect(bg_rect, 3, 3)

        shadow_enabled = bool(getattr(style, "shadow_enabled", style_name == "shadow")) if style else False
        if shadow_enabled:
            shadow = self._sample_color(getattr(style, "shadow_color", "#000000"), "#000000")
            shadow.setAlpha(190)
            depth = max(1, min(12, int(getattr(style, "shadow_depth", 4))))
            painter.setPen(shadow)
            painter.drawText(text_rect.translated(depth, depth), text_flags, sample_text)

        outline_enabled = bool(getattr(style, "outline_enabled", style_name in ("outline", "bold"))) if style else True
        if outline_enabled:
            outline = self._sample_color(getattr(style, "outline_color", "#111111"), "#111111")
            width = max(1, min(16, int(getattr(style, "outline_width", 2)) * 2))
            painter.setPen(QtGui.QPen(outline, width))
            painter.drawText(text_rect, text_flags, sample_text)

        painter.setPen(self._sample_color(getattr(style, "color", "#FFFFFF") if style else "#FFFFFF", "#FFFFFF"))
        painter.drawText(text_rect, text_flags, sample_text)
        painter.setPen(sample_pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(pixel_rect)
        return sample_pen

    def _paint_reference_rect(
        self,
        painter,
        reference,
        scale_x: float,
        scale_y: float,
        video_display_width: int,
        video_display_height: int,
        current_frame: int,
    ) -> None:
        if isinstance(reference, dict):
            rect = reference.get("rect")
            label = reference.get("label", "")
            color = reference.get("color", "#FFD54F")
        else:
            rect = reference
            label = ""
            color = "#FFD54F"
        if rect is None or not rect.in_ab_section(current_frame):
            return
        pixel_rect = QRect(
            int(rect.xmin * scale_x * video_display_width),
            int(rect.ymin * scale_y * video_display_height),
            int(rect.width * scale_x * video_display_width),
            int(rect.height * scale_y * video_display_height),
        )
        guide_color = self._sample_color(color, "#FFD54F")
        fill = QtGui.QColor(guide_color)
        fill.setAlpha(35)
        painter.fillRect(pixel_rect, fill)
        painter.setPen(QtGui.QPen(guide_color, 2, Qt.DashLine))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(pixel_rect)
        if label:
            label_rect = pixel_rect.adjusted(6, 4, -6, -4)
            painter.setFont(QtGui.QFont("Segoe UI", 10, QtGui.QFont.Bold))
            painter.setPen(guide_color)
            painter.drawText(label_rect, Qt.AlignLeft | Qt.AlignTop, label)
    
    def selection_mouse_press(self, event):
        """鼠标按下事件处理"""
        if not self.enable_mouse_events:
            return
        
        video_display_width = self.video_display.width()
        video_display_height = self.video_display.height()

        # 忽略双击
        if event.type() == QEvent.MouseButtonDblClick:
            return

        # 检查是否点击了已有选区
        pos = event.pos()
        y_ratio = pos.y() / video_display_height if video_display_height > 0 else 0
        x_ratio = pos.x() / video_display_width if video_display_width > 0 else 0
        
        clicked_index = -1
        current_frame = self.video_slider.value()
        for i, rect in enumerate(self.selection_rects):
            if not rect.in_ab_section(current_frame):
                continue
            # 将比例坐标转换为像素坐标用于检测
            pixel_rect = QRect(
                int(rect.xmin * video_display_width),
                int(rect.ymin * video_display_height),
                int(rect.width * video_display_width),
                int(rect.height * video_display_height)
            )
            
            # 检查是否在选区边缘（用于调整大小）
            if self.is_on_rect_edge(pos, pixel_rect):
                clicked_index = i
                self.active_selection_index = i
                # 右键点击边缘时不设置resize_edge，避免意外调整大小
                if event.button() == Qt.LeftButton:
                    self.resize_edge = self.get_resize_edge(pos, pixel_rect)
                    self.drag_start_pos = (y_ratio, x_ratio)
                else:
                    self.resize_edge = None
                self.update_preview_with_rect()
                break
            # 检查是否在选区内部（用于移动或激活）
            elif pixel_rect.contains(pos):
                clicked_index = i
                self.active_selection_index = i
                # 右键点击内部时不设置move模式，避免意外移动
                if event.button() == Qt.LeftButton:
                    self.resize_edge = "move"
                    self.drag_start_pos = (y_ratio, x_ratio)
                else:
                    self.resize_edge = None
                self.update_preview_with_rect()
                break
        
        # 右键点击处理：如果点击了选区则显示上下文菜单，否则也显示菜单
        if event.button() == Qt.RightButton:
            self.context_menu.exec_(QCursor.pos())
            return
        
        # 如果没有点击任何选区且是左键，开始绘制新选区
        if clicked_index == -1 and event.button() == Qt.LeftButton and self.allow_new_selection:
            self.is_drawing = True
            # VSE只保留一个选区
            self.selection_rects = []
            self.selection_rect = SubtitleArea(y_ratio, y_ratio, x_ratio, x_ratio)
            self.drag_start_pos = (y_ratio, x_ratio)
            self.resize_edge = None
            self.active_selection_index = -1

    def is_on_rect_edge(self, pos, pixel_rect):
        """检查点是否在矩形边缘
        注意：这里的pixel_rect是已经转换为像素坐标的QRect对象
        """
        # 右下角
        if abs(pos.x() - pixel_rect.right()) <= self.edge_size and abs(pos.y() - pixel_rect.bottom()) <= self.edge_size:
            return True
        # 右上角
        elif abs(pos.x() - pixel_rect.right()) <= self.edge_size and abs(pos.y() - pixel_rect.top()) <= self.edge_size:
            return True
        # 左下角
        elif abs(pos.x() - pixel_rect.left()) <= self.edge_size and abs(pos.y() - pixel_rect.bottom()) <= self.edge_size:
            return True
        # 左上角
        elif abs(pos.x() - pixel_rect.left()) <= self.edge_size and abs(pos.y() - pixel_rect.top()) <= self.edge_size:
            return True
        # 左边缘
        elif abs(pos.x() - pixel_rect.left()) <= self.edge_size and pixel_rect.top() <= pos.y() <= pixel_rect.bottom():
            return True
        # 右边缘
        elif abs(pos.x() - pixel_rect.right()) <= self.edge_size and pixel_rect.top() <= pos.y() <= pixel_rect.bottom():
            return True
        # 上边缘
        elif abs(pos.y() - pixel_rect.top()) <= self.edge_size and pixel_rect.left() <= pos.x() <= pixel_rect.right():
            return True
        # 下边缘
        elif abs(pos.y() - pixel_rect.bottom()) <= self.edge_size and pixel_rect.left() <= pos.x() <= pixel_rect.right():
            return True
        return False

    def get_resize_edge(self, pos, rect):
        """获取调整大小的边缘类型"""
        # 右下角
        if abs(pos.x() - rect.right()) <= self.edge_size and abs(pos.y() - rect.bottom()) <= self.edge_size:
            return "bottomright"
        # 右上角
        elif abs(pos.x() - rect.right()) <= self.edge_size and abs(pos.y() - rect.top()) <= self.edge_size:
            return "topright"
        # 左下角
        elif abs(pos.x() - rect.left()) <= self.edge_size and abs(pos.y() - rect.bottom()) <= self.edge_size:
            return "bottomleft"
        # 左上角
        elif abs(pos.x() - rect.left()) <= self.edge_size and abs(pos.y() - rect.top()) <= self.edge_size:
            return "topleft"
        # 左边缘
        elif abs(pos.x() - rect.left()) <= self.edge_size and rect.top() <= pos.y() <= rect.bottom():
            return "left"
        # 右边缘
        elif abs(pos.x() - rect.right()) <= self.edge_size and rect.top() <= pos.y() <= rect.bottom():
            return "right"
        # 上边缘
        elif abs(pos.y() - rect.top()) <= self.edge_size and rect.left() <= pos.x() <= rect.right():
            return "top"
        # 下边缘
        elif abs(pos.y() - rect.bottom()) <= self.edge_size and rect.left() <= pos.x() <= rect.right():
            return "bottom"
        return None

    def selection_mouse_move(self, event):
        """鼠标移动事件处理"""
        if not self.enable_mouse_events:
            return
        
        video_display_width = self.video_display.width()
        video_display_height = self.video_display.height()
        
        pos = event.pos()
        y_ratio = pos.y() / video_display_height if video_display_height > 0 else 0
        x_ratio = pos.x() / video_display_width if video_display_width > 0 else 0
        
        # 限制比例值在0-1范围内
        y_ratio = max(0, min(1, y_ratio))
        x_ratio = max(0, min(1, x_ratio))
        
        # 根据不同的操作模式处理鼠标移动
        if self.is_drawing:  # 绘制新选择框
            # 更新选择框的右下角，保留原始拖动方向
            rect = self.selection_rect
            self.selection_rect = SubtitleArea(rect.ymin, y_ratio, rect.xmin, x_ratio, rect.ab_section)
            self.update_preview_with_rect()
        elif self.resize_edge and self.active_selection_index >= 0:  # 调整选择框大小或位置
            rect = self.selection_rects[self.active_selection_index]
            start_y, start_x = self.drag_start_pos
            
            if self.resize_edge == "move":
                # 移动整个选择框
                dy = y_ratio - start_y
                dx = x_ratio - start_x
                
                # 计算新位置，确保不超出边界
                new_ymin = max(0, min(1 - rect.height, rect.ymin + dy))
                new_ymax = min(1, max(new_ymin + rect.height, new_ymin))
                new_xmin = max(0, min(1 - rect.width, rect.xmin + dx))
                new_xmax = min(1, max(new_xmin + rect.width, new_xmin))
                
                _rect = SubtitleArea(new_ymin, new_ymax, new_xmin, new_xmax, rect.ab_section)
                _rect.normalized()
                self.selection_rects[self.active_selection_index] = _rect
                self.drag_start_pos = (y_ratio, x_ratio)
            else:
                ymin = rect.ymin
                ymax = rect.ymax
                xmin = rect.xmin
                xmax = rect.xmax
                if "left" in self.resize_edge:
                    xmin = min(xmax - 0.01, x_ratio)
                if "right" in self.resize_edge:
                    xmax = max(xmin + 0.01, x_ratio)
                if "top" in self.resize_edge:
                    ymin = min(ymax - 0.01, y_ratio)
                if "bottom" in self.resize_edge:
                    ymax = max(ymin + 0.01, y_ratio)

                # 确保选择框在有效范围内
                xmin = max(0, min(xmin, 1))
                xmax = max(0, min(xmax, 1))
                ymin = max(0, min(ymin, 1))
                ymax = max(0, min(ymax, 1))
                
                _rect = SubtitleArea(ymin, ymax, xmin, xmax, rect.ab_section)
                _rect.normalized()
                self.selection_rects[self.active_selection_index] = _rect
            
            self.update_preview_with_rect()
        else:
            # 更新鼠标光标形状
            self.update_cursor_shape(pos)
    
    def selection_mouse_release(self, event):
        """鼠标释放事件处理"""
        if not self.enable_mouse_events:
            return
            
        # 结束绘制或调整
        if self.is_drawing:
            # 标准化选择框（确保ymin < ymax, xmin < xmax）
            rect = self.selection_rect
            rect.normalized()
            
            # 如果选择框有效（不是点击），添加到选区列表
            # 使用比例值计算宽度和高度
            # 转换为像素大小进行判断
            pixel_width = rect.width * self.video_display.width()
            pixel_height = rect.height * self.video_display.height()
            
            if pixel_width > 5 and pixel_height > 5:
                self.selection_rects.append(self.selection_rect)
                self.active_selection_index = len(self.selection_rects) - 1
                
                # 发送选择框变化信号
                self.selections_changed.emit(self.selection_rects)
            
            self.is_drawing = False
            self.selection_rect = (0, 0, 0, 0)  # 重置为空选区
        elif self.resize_edge and self.active_selection_index >= 0:
            # 标准化选择框
            rect = self.selection_rects[self.active_selection_index]
           
            # 确保坐标规范化
            rect.normalized()            
                        
            # 发送选择框变化信号
            self.selections_changed.emit(self.selection_rects)
            
            self.resize_edge = None
        
    def update_cursor_shape(self, pos):
        """根据鼠标位置更新光标形状"""
        video_display_height = self.video_display.height()
        video_display_width = self.video_display.width()
        
        selection_rects = []
        _selection_rects = self.selection_rects.copy()
        # 如果有活动选区，优先检查活动选区
        if self.active_selection_index >= 0 and self.active_selection_index < len(self.selection_rects):
            selection_rects.append(_selection_rects.pop(self.active_selection_index))

        selection_rects.extend(_selection_rects)
        current_frame = self.video_slider.value()
        for rect in selection_rects:
            if not rect.in_ab_section(current_frame):
                continue
            # 确保坐标规范化
            rect.normalized()
            
            # 将比例坐标转换为像素坐标
            pixel_rect = QRect(
                round(rect.xmin * video_display_width),
                round(rect.ymin * video_display_height),
                round(rect.width * video_display_width),
                round(rect.height * video_display_height)
            )
            
            # 检查鼠标是否在选择框边缘
            if self.is_on_rect_edge(pos, pixel_rect):
                # 根据边缘类型设置光标
                edge_type = self.get_resize_edge(pos, pixel_rect)
                if edge_type == "left" or edge_type == "right":
                    self.video_display.setCursor(Qt.SizeHorCursor)
                    return
                elif edge_type == "top" or edge_type == "bottom":
                    self.video_display.setCursor(Qt.SizeVerCursor)
                    return
                elif edge_type == "topleft" or edge_type == "bottomright":
                    self.video_display.setCursor(Qt.SizeFDiagCursor)
                    return
                elif edge_type == "topright" or edge_type == "bottomleft":
                    self.video_display.setCursor(Qt.SizeBDiagCursor)
                    return
            # 检查鼠标是否在选择框内部
            elif pixel_rect.contains(pos):
                self.video_display.setCursor(Qt.SizeAllCursor)
                return
        
        # 如果鼠标不在任何选区上，设置为默认光标
        self.video_display.setCursor(Qt.ArrowCursor)
    
    def set_video_parameters(self, frame_width, frame_height, 
                             scaled_width=None, scaled_height=None, 
                             border_left=0, border_top=0, 
                             fps=30):
        """设置视频参数"""
        self.frame_width = frame_width
        self.frame_height = frame_height
        self.scaled_width = scaled_width
        self.scaled_height = scaled_height
        self.border_left = border_left
        self.border_top = border_top
        self.fps = fps
    
    def get_selection_coordinates(self):
        """获取选择框坐标"""
        return self.selection_rect
    
    def set_selection_rects(self, rects):
        """设置选择框"""
        self.selection_rects = rects
        self.selection_rect = rects[-1] if rects else QRect()
        self.active_selection_index = len(rects) - 1
        self.update_preview_with_rect()

    def set_reference_rects(self, rects):
        """Set non-editable guide rectangles drawn separately from selections."""
        self.reference_rects = rects or []
        self.update_preview_with_rect()
    
    def load_selections_from_config(self):
        """从配置中加载选择框的相对位置和大小"""
        # 从配置中读取选择框的相对位置和大小
        areas_str = config.subtitleSelectionAreas.value
        
        # 检查配置值是否有效
        if not areas_str:
            return False

        # 清空现有选区
        selection_rects = []
        
        # 解析配置字符串
        areas = areas_str.split(";")
        for area in areas:
            try:
                parts = area.split(",")
                ymin, ymax, xmin, xmax = map(float, parts)
                selection_rects.append(SubtitleArea(ymin, ymax, xmin, xmax))
            except ValueError:
                continue
        
        # 更新预览
        self.update_preview_with_rect()
        
        return selection_rects
    
    def preview_coordinates_to_video_coordinates(self, preview_selection_rects):
        """获取选择框在原始视频中的坐标"""
        selection_rects = []
        video_display_height = self.video_display.height()
        video_display_width = self.video_display.width()
        for rect in preview_selection_rects:
                
            # 调整选择框坐标，考虑黑边偏移
            x_adjusted = max(0, rect.xmin - self.border_left)
            y_adjusted = max(0, rect.ymin - self.border_top)
            
            # 如果选择框超出了实际视频区域，需要调整宽度和高度
            w_adjusted = min(rect.width, self.scaled_width - x_adjusted)
            h_adjusted = min(rect.height, self.scaled_height - y_adjusted)
            # 转换为原始视频坐标
            scale_x = self.frame_width / (self.scaled_width * video_display_width)
            scale_y = self.frame_height / (self.scaled_height * video_display_height)

            # 使用round代替int，避免精度丢失
            xmin = round(x_adjusted * scale_x * video_display_width)
            xmax = round((x_adjusted + w_adjusted) * scale_x * video_display_width)
            ymin = round(y_adjusted * scale_y * video_display_height)
            ymax = round((y_adjusted + h_adjusted) * scale_y * video_display_height)
            
            # 确保坐标在有效范围内
            xmin = max(0, min(xmin, self.frame_width))
            xmax = max(0, min(xmax, self.frame_width))
            ymin = max(0, min(ymin, self.frame_height))
            ymax = max(0, min(ymax, self.frame_height))
            
            _rect = SubtitleArea(ymin, ymax, xmin, xmax, rect.ab_section)
            _rect.normalized()
            selection_rects.append(_rect)
        return selection_rects

    def set_dragger_enabled(self, enabled):
        """设置拖动器是否可用"""
        self.enable_mouse_events = enabled
        self.video_display.setMouseTracking(enabled)
        self.video_display.setCursor(Qt.ArrowCursor)

    def save_selections_to_config(self):
        """保存所有选择框的相对位置和大小"""
        areas_str_parts = []
        
        for rect in self.selection_rects:
            # 直接使用比例值，四舍五入到4位小数
            areas_str_parts.append(f"{round(rect.ymin,4)},{round(rect.ymax,4)},{round(rect.xmin,4)},{round(rect.xmax,4)}")
        
        # 更新配置
        config.subtitleSelectionAreas.value = ";".join(areas_str_parts)
        if len(config.subtitleSelectionAreas.value) <= 0:
            config.subtitleSelectionAreas.value = config.subtitleSelectionAreas.defaultValue
        qconfig.save()
    
    def get_selection_rects(self):
        """获取所有选区"""
        return self.selection_rects
    
    def clear_selections(self):
        """清除所有选区"""
        self.selection_rects = []
        self.active_selection_index = -1
        self.update_preview_with_rect()
        self.selections_changed.emit(self.selection_rects)

    def __handle_delete_selection(self):
        """处理删除当前选区的逻辑"""
        try:
            if self.active_selection_index >= 0 and self.selection_rects:
                # 删除当前活跃选区
                self.selection_rects.pop(self.active_selection_index)
                
                # 如果还有其他选区，将最后一个选区设为活跃选区
                if self.selection_rects:
                    self.active_selection_index = len(self.selection_rects) - 1
                else:
                    self.active_selection_index = -1
                
                # 更新显示
                self.update_preview_with_rect()
                
                # 发送选区变化信号
                self.selections_changed.emit(self.selection_rects)
                return True
            return False
        finally:
            # 获取当前鼠标位置
            global_pos = QCursor.pos()
            pos = self.video_display.mapFromGlobal(global_pos)
            self.update_cursor_shape(pos)

    def __handle_mark_for_ab_start(self):
        """处理标记AB分区起点的逻辑"""
        current_frame = self.video_slider.value()
        if current_frame >= 0:
            # 记录新的AB分区起点
            self.current_ab_start = current_frame
            # 更新显示
            self.update_preview_with_rect()
            return True
        return False

    def __handle_mark_for_ab_end(self):
        """处理标记AB分区终点的逻辑"""
        current_frame = self.video_slider.value()
        if current_frame >= 0 and self.current_ab_start >= 0:
            if self.current_ab_start != current_frame:
                # 添加新的AB分区
                self.ab_sections.append(range(self.current_ab_start, current_frame + 1))
                self.current_ab_start = -1  # 重置起点
                self.ab_sections_changed.emit(self.ab_sections)
            
            # 更新显示
            self.update_preview_with_rect()
            return True
        return False

    def __handle_delete_ab_section(self):
        """处理删除当前AB区块的逻辑"""
        current_frame = self.video_slider.value()
        if current_frame >= 0 and self.ab_sections:
            # 查找当前帧所在的AB区块
            for i in range(len(self.ab_sections) - 1, -1, -1):
                section_range = self.ab_sections[i]
                if current_frame in section_range:
                    # 删除该AB区块
                    self.ab_sections.pop(i)
                    
                    # 如果当前有标记的起点，且在被删除的区块内，重置起点
                    if self.current_ab_start in section_range:
                        self.current_ab_start = -1
                    
                    # 发送AB区块变化信号
                    self.ab_sections_changed.emit(self.ab_sections)
                    
                    # 更新显示
                    self.update_preview_with_rect()
                    return True
        return False
    
    def __handle_bind_selection_to_ab_section(self):
        """处理绑定当前选区到AB分区的逻辑"""
        if self.active_selection_index >= 0 and self.selection_rects:
            # 获取当前选区的坐标
            selection_rect = self.selection_rects[self.active_selection_index]
            current_frame = self.video_slider.value()
            if current_frame >= 0 and self.ab_sections:
                # 查找当前帧所在的AB区块
                # 反向查找, 因为AB分区是按顺序添加的, 所以从后往前查找, 可以拿到最后添加的
                for section_range in reversed(self.ab_sections):
                    if current_frame in section_range:
                        # 为了方便使用, 默认支持解绑
                        if selection_rect.ab_section == section_range:
                            selection_rect.ab_section = None
                        else:
                            selection_rect.ab_section = section_range
                        self.update_preview_with_rect()
                        return True
            # 没找到, 设为全局
            selection_rect.ab_section = None
            self.update_preview_with_rect()
            return True
        return False

            
    def __adjust_slider_value(self, delta):
        """调整视频滑块的值"""
        current_value = self.video_slider.value()
        max_value = self.video_slider.maximum()
        new_value = current_value + int(delta)
        
        # 确保新值在有效范围内
        if new_value < self.video_slider.minimum():
            new_value = self.video_slider.minimum()
        elif new_value > max_value:
            new_value = max_value
            
        # 设置新值
        self.video_slider.setValue(new_value)

    def eventFilter(self, obj, event):
        """事件过滤器，处理键盘事件"""
        if event.type() == QEvent.KeyPress:
            # 处理退格键和删除键
            if event.key() == Qt.Key_Backspace or event.key() == Qt.Key_Delete:
                if self.__handle_delete_selection():
                    return True
        # 对于其他事件，继续传递给父类处理
        return super().eventFilter(obj, event)

    def __init_context_menu(self):
        """初始化右键菜单"""
        self.context_menu = RoundMenu()

        self.action_delete_selection = QAction(tr['SubtitleExtractorGUI']['DeleteSelection'], self)
        self.action_delete_selection.setShortcut("DELETE")
        self.action_delete_selection.triggered.connect(self.__handle_delete_selection)
        self.context_menu.addAction(self.action_delete_selection)

    def get_ab_sections(self):
        """获取AB分区标记"""
        return self.ab_sections

    def set_ab_sections(self, sections):
        """设置AB分区标记"""
        self.ab_sections = sections
        self.update_preview_with_rect()

    def clear_ab_sections(self):
        """清除所有AB分区标记"""
        self.ab_sections = []
        self.current_ab_start = -1
        self.update_preview_with_rect()

    def closeEvent(self, event):
        """窗口关闭时断开信号连接"""
        try:
            # 断开信号连接
            self.shortcut_delete_selection.activated.disconnect(self.__handle_delete_selection)
            self.action_delete_selection.triggered.disconnect(self.__handle_delete_selection)
        except Exception as e:
            print(f"Error during close window:", e)
        super().closeEvent(event)
