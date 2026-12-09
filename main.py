# -*- coding: utf-8 -*-
"""
DeepSeek 小鲸鱼桌宠 · 3D 版

运行：
    python main.py

特点：
    · 真正的 3D 网格（不是贴图 / 序列帧），可以旋转查看各个角度
    · 纯 PyQt5 + QPainter 软件渲染，不需要 OpenGL、numpy 或模型文件
    · 透明背景、右下角启动、始终置顶、无任务栏图标
    · 支持和小鲸鱼聊天：流式回答、思考过程、历史对话、深度思考
    · 迷你日程表：按日期填写上午 / 下午 / 晚上计划
    · 小鲸鱼日记：本机加密的可选身体记录（经期 / 流量 / 症状）
    · 连续用屏幕 1 小时会冒泡提醒休息眼睛
    · 每 90 分钟提醒喝几口水
    · 峰价/谷价切换前 1 小时提醒，切换时转圈
    · 支持拍拍、喂鱼、喷水、转圈四种互动
    · 可选冬季套装：圣诞帽 + 红围巾

操作：
    · 鼠标移入：显示聊天 / 日程 / 拍拍 / 喂鱼 / 喷水 / 转圈操作条
    · 左键拖动：旋转小鲸鱼
    · 右键拖动 / Shift+左键拖动：移动桌宠
    · 滚轮：缩放
    · 双击：回到初始视角
    · 右键单击：菜单（聊天 / 日程表 / 聊天设置 / 互动 / 冬季套装 / 自动旋转 / 复位 / 回右下角 / 退出）
"""

from __future__ import annotations

import datetime
import math
import sys
import time
from pathlib import Path

from PyQt5.QtCore import (
    QEasingCurve,
    QElapsedTimer,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
)
from PyQt5.QtGui import (
    QAbstractTextDocumentLayout,
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QPainter,
    QPalette,
    QPen,
    QPolygonF,
    QTextDocument,
    QTextOption,
)
from PyQt5.QtWidgets import QApplication, QDialog, QMenu, QWidget

from whale3d import draw_shadow, face_anchors, get_renderer
from whale_config import Settings
from whale_cycle import CycleStore
from whale_effects import WhaleEffects
from whale_price import PriceReminder
from whale_rest import RestReminder, WaterReminder, windows_idle_seconds
from whale_savings import SavingsStore, SavingsStorageError
from whale_schedule import ScheduleStore, current_period, period_key

# ---------------------------------------------------------------------------
# 可调参数
# ---------------------------------------------------------------------------
PET_SIZE = 400                 # 桌宠窗口边长（逻辑像素）
SCREEN_MARGIN = 24             # 离屏幕右下角的距离
INITIAL_YAW = 0.0              # 初始水平角度：0 = 正对镜头，左右眼斑完全对称
INITIAL_PITCH = 1.5            # 初始俯仰角度
INITIAL_ZOOM = 1.04
MIN_PITCH = -58.0
MAX_PITCH = 68.0
MIN_ZOOM = 0.72
MAX_ZOOM = 1.45
YAW_PER_PIXEL = 0.50           # 左键拖动 1 像素转多少度
PITCH_PER_PIXEL = 0.32
IDLE_BOB = True                # 待机时轻轻上下浮动
SHOW_HINT = True               # 第一次出现时显示操作提示
HINT_SECONDS = 5.0
AUTO_SPIN_SPEED = 0.75         # 自动旋转速度（度 / 帧）

# 拖动时用稍低一点的分辨率渲染，松手后恢复到全分辨率
DRAG_RENDER_SCALE = 0.84

# 悬停操作条
ACTION_LABELS = (
    ("chat", "聊天"),
    ("schedule", "日程"),
    ("pat", "拍拍"),
    ("feed", "喂鱼"),
    ("spray", "喷水"),
    ("spin", "转圈"),
)
ACTION_BAR_TOP = 5.0
ACTION_BAR_HEIGHT = 28.0
ACTION_BAR_CHIP_WIDTH = 64.0
ACTION_BAR_GAP = 8.0
ACTION_BAR_ROW_GAP = 6.0
ACTION_BAR_COLUMNS = 3
ACTION_HIDE_DELAY = 1.0        # 鼠标移开后，操作条再停留 1 秒
SPEECH_SECONDS = 3.4           # 回答后气泡停留时间


class WhalePet(QWidget):
    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.NoDropShadowWindowHint,
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setFixedSize(PET_SIZE, PET_SIZE)
        self.setCursor(Qt.OpenHandCursor)
        self.setContextMenuPolicy(Qt.NoContextMenu)
        self.setMouseTracking(True)

        self._renderer = get_renderer()
        self._effects = WhaleEffects()
        self._clock = QElapsedTimer()
        self._clock.start()

        self._hover_inside = False
        self._hover_action = None
        self._bar_alpha = 0.0
        self._actions_grace_until = 0.0
        self._button_pressed = False
        self._spin_frames = []
        self._spin_key = None
        self._spin_duration = 1.35
        self._spin_sheet = QImage()
        self._spin_sheet_cell = 400
        self._spin_sheet_cols = 6
        self._spin_sheet_rows = 6
        self._spin_start_index = 0

        self._yaw = INITIAL_YAW
        self._pitch = INITIAL_PITCH
        self._zoom = INITIAL_ZOOM

        self._mode = None                 # "rotate" / "move"
        self._move_offset = QPoint(0, 0)
        self._last_global = QPoint(0, 0)
        self._press_global = QPoint(0, 0)
        self._right_moved = False
        self._dragging = False

        self._auto_spin = False
        self._hint_started = time.monotonic()
        self._hint_until = (
            self._hint_started + HINT_SECONDS if SHOW_HINT else 0.0
        )

        # 聊天联动：气泡 + 思考状态
        self._chat = None
        self._speech_text = ""
        self._speech_until = 0.0
        self._speech_start = 0.0
        self._speech_duration = SPEECH_SECONDS
        self._thinking = False
        self._thinking_since = 0.0

        # 连续用屏幕提醒
        self._settings = Settings.load()
        self._winter_outfit = bool(self._settings.winter_outfit)
        asset_dir = Path(__file__).resolve().parent / "assets"
        self._winter_hat = QImage(str(asset_dir / "winter_hat.png"))
        self._winter_scarf = QImage(str(asset_dir / "winter_scarf.png"))
        self._rest = RestReminder(self._settings)
        self._water = WaterReminder(self._settings)
        self._price = PriceReminder(self._settings)

        # 日程提醒：启动/时段切换时冒泡，需要点击确认
        self._schedule_store = ScheduleStore()
        self._schedule_window = None
        self._schedule_key = None
        self._schedule_check_at = 0.0
        self._schedule_bubble = False
        self._bubble_confirm_rect = QRectF()
        self._bubble_button_hover = False
        self._bubble_priority = 0
        self._pending_bubbles = []  # type: list
        self._cycle_store = CycleStore()
        self._cycle_asked = False
        self._savings_store = SavingsStore()
        self._savings_check_at = time.monotonic() + 2.0
        self._savings_snoozed_week = None
        self._savings_dialog_open = False

        self._timer = QTimer(self)
        self._timer.setInterval(33)       # 约 30 FPS；待机时只重绘缓存，很轻
        self._timer.timeout.connect(self._tick)
        self._timer.start()

        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(420)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.setEasingCurve(QEasingCurve.OutCubic)

        self._place_bottom_right()

    # ------------------------------------------------------------------
    # 位置 / 窗口
    # ------------------------------------------------------------------
    def _place_bottom_right(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        x = area.right() - self.width() - SCREEN_MARGIN + 1
        y = area.bottom() - self.height() - SCREEN_MARGIN + 1
        self.move(x, y)
        self.raise_()

    def _ensure_on_screen(self) -> None:
        """不让小鲸鱼被完全拖出屏幕。"""
        frame = self.frameGeometry()
        for screen in QApplication.screens():
            if screen.availableGeometry().intersects(frame):
                return
        self._place_bottom_right()

    # ------------------------------------------------------------------
    # 动画 / 绘制
    # ------------------------------------------------------------------
    def _tick(self) -> None:
        now = time.monotonic()
        need_update = False
        was_spin = self._effects.name == "spin"
        if self._auto_spin and not self._dragging and not was_spin:
            self._yaw = (self._yaw + AUTO_SPIN_SPEED) % 360.0
            need_update = True
        if IDLE_BOB and not self._dragging and not self._auto_spin:
            need_update = True
        if now < self._hint_until:
            need_update = True

        if now >= self._schedule_check_at:
            self._schedule_check_at = now + 5.0
            self._check_schedule()

        if now >= self._savings_check_at:
            self._savings_check_at = now + 30.0
            self._check_savings()

        if not self._thinking:
            idle = windows_idle_seconds()
            reminder = self._rest.update(now, idle)
            if reminder:
                self.say(reminder, 10.0, priority=50)
                need_update = True
            water = self._water.update(now, idle)
            if water:
                self.say(water, 12.0, priority=45)
                need_update = True
            price_update = self._price.update()
            if price_update.message:
                self.say(price_update.message, 10.0, priority=60)
                need_update = True
            if price_update.spin:
                self._trigger_effect("spin")
                need_update = True

        if self._schedule_bubble:
            need_update = True
        elif self._thinking:
            need_update = True
        elif self._speech_text:
            if now < self._speech_until:
                need_update = True
            else:
                self._speech_text = ""
                self._speech_until = 0.0
                self._bubble_confirm_rect = QRectF()
                self._bubble_button_hover = False
                self._flush_pending()
                need_update = True

        was_active = self._effects.active
        if self._effects.tick(now):
            need_update = True
        elif was_active:
            need_update = True

        speech_on = self._speech_active(now)
        bar_allowed = (
            self._hover_inside or now < self._actions_grace_until
        ) and not speech_on
        target = 1.0 if (bar_allowed and not self._effects.active) else 0.0
        if abs(self._bar_alpha - target) > 0.01:
            self._bar_alpha += (target - self._bar_alpha) * 0.28
            if abs(self._bar_alpha - target) < 0.02:
                self._bar_alpha = target
            need_update = True
        if not bar_allowed and self._bar_alpha <= 0.01:
            self._actions_grace_until = 0.0

        if need_update:
            self.update()

    def _speech_active(self, now: float) -> bool:
        if self._schedule_bubble:
            return True
        if self._thinking:
            return True
        return bool(self._speech_text) and now < self._speech_until

    def _check_schedule(self) -> None:
        period = current_period()
        key = period_key(period)
        if key == self._schedule_key:
            return
        self._schedule_key = key
        if period is None:
            return
        text = self._schedule_store.bubble_text(period)
        if text:
            self.say(text, sticky=True, priority=100)
        elif self._schedule_bubble:
            self._confirm_schedule_bubble()

    def refresh_schedule(self) -> None:
        """日历保存后立刻刷新当前时段的提醒。"""
        self._schedule_store.load()
        self._schedule_key = None
        self._check_schedule()

    def _render_size(self) -> int:
        if self._dragging and self._mode == "rotate":
            return max(200, int(round(PET_SIZE * DRAG_RENDER_SCALE)))
        return PET_SIZE

    def _current_image(self):
        dpr = max(1.0, float(self.devicePixelRatioF()))
        size = self._render_size()
        return self._renderer.render(
            size,
            self._yaw,
            self._pitch,
            self._zoom,
            dpr=dpr,
        ), size

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

        draw_shadow(painter, PET_SIZE)

        image, render_size = self._current_image()
        now = time.monotonic()
        bob = 0.0
        if IDLE_BOB and not self._dragging:
            phase = self._clock.elapsed() / 1000.0
            bob = math.sin(phase * math.tau / 4.6) * 1.7
        nod = self._effects.nod_offset(now)
        y_shift = bob + nod

        if self._effects.name == "spin":
            progress = (now - self._effects.start) / self._spin_duration
            progress = max(0.0, min(1.0, progress))
            hop = -8.0 * math.sin(math.pi * progress)
            target = QRectF(
                0.0,
                y_shift + hop,
                float(PET_SIZE),
                float(PET_SIZE),
            )
            if not self._spin_sheet.isNull():
                count = self._spin_sheet_cols * self._spin_sheet_rows
                eased = progress * progress * (3.0 - 2.0 * progress)
                index = (
                    self._spin_start_index + int(eased * count)
                ) % count
                col = index % self._spin_sheet_cols
                row = index // self._spin_sheet_cols
                cell = float(self._spin_sheet_cell)
                source = QRectF(
                    col * cell,
                    row * cell,
                    cell,
                    cell,
                )
                painter.drawImage(target, self._spin_sheet, source)
            elif self._spin_frames:
                index = min(
                    len(self._spin_frames) - 1,
                    int(progress * len(self._spin_frames)),
                )
                painter.drawImage(target, self._spin_frames[index])
            else:
                painter.drawImage(target, image)
        else:
            target = QRectF(0.0, y_shift, float(PET_SIZE), float(PET_SIZE))
            painter.drawImage(target, image)

        anchors = face_anchors(
            PET_SIZE,
            self._yaw,
            self._pitch,
            self._zoom,
        )
        if self._effects.name != "spin":
            self._draw_winter_outfit(painter, anchors, y_shift)
        self._effects.draw(painter, anchors, y_shift, now)
        self._draw_speech(painter, anchors, y_shift, now)

        if not self._speech_active(now):
            self._draw_hint(painter)
        self._draw_action_bar(painter)
        painter.end()

    def _draw_winter_outfit(
        self,
        painter: QPainter,
        anchors,
        y_shift: float,
    ) -> None:
        """给小肥鱼戴上圣诞帽和红围巾。"""
        if not self._winter_outfit:
            return
        if self._winter_hat.isNull() or self._winter_scarf.isNull():
            return

        zoom = self._zoom
        depth = 0.84 + 0.16 * math.cos(math.radians(self._yaw))
        mouth = anchors["mouth"]
        head_top = anchors["head_top"]

        # 围巾：围在头部下缘，左右两边贴住头，尾巴垂下来
        scarf_w = 185.0 * zoom * depth
        scarf_h = scarf_w * self._winter_scarf.height() / self._winter_scarf.width()
        scarf_cx = (
            head_top[0] * 0.75
            + mouth[0] * 0.25
            - 28.0 * math.sin(math.radians(self._yaw))
            + 8.0 * zoom
        )
        scarf_top = mouth[1] - 6.0 * zoom + y_shift
        painter.save()
        painter.translate(scarf_cx, scarf_top)
        painter.rotate(-self._yaw * 0.06)
        painter.drawImage(
            QRectF(-scarf_w * 0.5, 0.0, scarf_w, scarf_h),
            self._winter_scarf,
        )
        painter.restore()

        # 帽子：帽檐压在头顶，两个角贴住头部，帽尖朝右后方翘起
        hat_w = 162.0 * zoom * depth
        hat_h = hat_w * self._winter_hat.height() / self._winter_hat.width()
        hat_cx = head_top[0] + 12.0 * zoom
        hat_bottom = head_top[1] + 22.0 * zoom + y_shift
        painter.save()
        painter.translate(hat_cx, hat_bottom)
        painter.rotate(-self._yaw * 0.09)
        painter.drawImage(
            QRectF(-hat_w * 0.5, -hat_h * 0.90, hat_w, hat_h),
            self._winter_hat,
        )
        painter.restore()

    def _draw_speech(
        self,
        painter: QPainter,
        anchors,
        y_shift: float,
        now: float,
    ) -> None:
        """头顶的小对话气泡：日程 / 思考中 / 刚说完的一句话。"""
        if not self._speech_active(now):
            return

        sticky = self._schedule_bubble
        if sticky:
            text = self._speech_text
            alpha = 1.0
        elif self._thinking:
            dots = "." * (int((now - self._thinking_since) * 3.0) % 4)
            text = "让我想想" + dots
            alpha = 1.0
        else:
            text = self._speech_text
            remaining = self._speech_until - now
            elapsed = now - self._speech_start
            fade_in = min(1.0, max(0.0, elapsed / 0.14))
            fade_out = min(1.0, max(0.0, remaining / 0.32))
            alpha = min(fade_in, fade_out)
        if alpha <= 0.01 or not text:
            return

        font = QFont("Microsoft YaHei UI", 9)
        font.setStyleStrategy(QFont.PreferAntialias)
        max_text_w = 268.0
        pad_x = 14.0
        pad_y = 8.0

        # 用 QTextDocument 而不是 drawText 自动换行：中文没有空格，
        # drawText 的 TextWordWrap 容易把长句直接裁掉。
        doc = QTextDocument()
        doc.setDocumentMargin(0)
        doc.setDefaultFont(font)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        doc.setDefaultTextOption(option)
        doc.setPlainText(text)
        doc.setTextWidth(max_text_w)
        text_w = min(max_text_w, max(40.0, doc.idealWidth()))
        doc.setTextWidth(text_w)
        text_h = max(16.0, doc.size().height())
        extra = 34.0 if sticky else 0.0
        box_w = max(text_w + pad_x * 2.0, 122.0 if sticky else 0.0)
        box_h = text_h + pad_y * 2.0 + extra

        anchor_x, anchor_y = anchors["head_top"]
        anchor_y += y_shift
        bottom = anchor_y - 8.0
        top = bottom - box_h
        if top < 40.0:
            top = 40.0
            bottom = top + box_h
        left = anchor_x - box_w / 2.0
        left = max(8.0, min(left, PET_SIZE - box_w - 8.0))
        box = QRectF(left, top, box_w, box_h)

        painter.save()
        painter.setOpacity(alpha)
        painter.setRenderHint(QPainter.Antialiasing, True)

        tail_tip = min(bottom + 11.0, anchor_y - 2.0)
        tail = QPolygonF(
            [
                QPointF(anchor_x - 6.0, bottom - 0.5),
                QPointF(anchor_x + 6.0, bottom - 0.5),
                QPointF(anchor_x, max(tail_tip, bottom + 4.0)),
            ]
        )
        painter.setPen(QPen(QColor(89, 255, 255, 225), 1.3))
        painter.setBrush(QColor(255, 255, 255, 243))
        painter.drawRoundedRect(box, 14.0, 14.0)
        painter.drawPolygon(tail)

        ctx = QAbstractTextDocumentLayout.PaintContext()
        ctx.palette.setColor(QPalette.Text, QColor(61, 72, 112, 248))
        painter.save()
        painter.translate(left + pad_x, top + pad_y)
        doc.documentLayout().draw(painter, ctx)
        painter.restore()

        if sticky:
            btn_w = 82.0
            btn_h = 24.0
            button = QRectF(
                left + box_w - pad_x - btn_w,
                top + box_h - pad_y - btn_h,
                btn_w,
                btn_h,
            )
            self._bubble_confirm_rect = button
            fill = QColor("#4450E8") if self._bubble_button_hover else QColor("#5460FF")
            painter.setPen(Qt.NoPen)
            painter.setBrush(fill)
            painter.drawRoundedRect(button, 10.0, 10.0)
            painter.setFont(QFont("Microsoft YaHei UI", 8))
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(button, Qt.AlignCenter, "知道啦")
        else:
            self._bubble_confirm_rect = QRectF()
        painter.restore()

    def _draw_hint(self, painter: QPainter) -> None:
        now = time.monotonic()
        if now >= self._hint_until:
            return
        remaining = self._hint_until - now
        # 最后 0.8 秒淡出
        alpha = min(1.0, remaining / 0.8)
        alpha = max(0.0, alpha)

        text = "左键旋转 · 右键移动 · 悬停出现互动按钮"
        font = QFont("Microsoft YaHei UI", 8)
        font.setStyleStrategy(QFont.PreferAntialias)
        metrics = QFontMetrics(font)
        text_w = metrics.horizontalAdvance(text)
        pad_x = 13.0
        box_w = text_w + pad_x * 2.0
        box_h = 25.0
        box = QRectF(
            (PET_SIZE - box_w) / 2.0,
            7.0,
            box_w,
            box_h,
        )

        painter.save()
        # 小气泡尾巴
        pointer = QPolygonF(
            [
                QPointF(PET_SIZE / 2.0 - 5.0, box.bottom() - 0.5),
                QPointF(PET_SIZE / 2.0 + 5.0, box.bottom() - 0.5),
                QPointF(PET_SIZE / 2.0, box.bottom() + 6.0),
            ]
        )
        border = QPen(QColor(89, 255, 255, int(205 * alpha)))
        border.setWidthF(1.2)
        border.setJoinStyle(Qt.RoundJoin)
        painter.setPen(border)
        painter.setBrush(QColor(255, 255, 255, int(234 * alpha)))
        painter.drawRoundedRect(box, box_h / 2.0, box_h / 2.0)
        painter.drawPolygon(pointer)
        painter.setFont(font)
        painter.setPen(QColor(61, 72, 112, int(245 * alpha)))
        painter.drawText(box, Qt.AlignCenter, text)
        painter.restore()

    # ------------------------------------------------------------------
    # 悬停操作条
    # ------------------------------------------------------------------
    def _action_layout(self):
        total = (
            ACTION_BAR_CHIP_WIDTH * ACTION_BAR_COLUMNS
            + ACTION_BAR_GAP * (ACTION_BAR_COLUMNS - 1)
        )
        x0 = (PET_SIZE - total) / 2.0
        result = []
        for index, (name, label) in enumerate(ACTION_LABELS):
            row = index // ACTION_BAR_COLUMNS
            column = index % ACTION_BAR_COLUMNS
            rect = QRectF(
                x0 + column * (ACTION_BAR_CHIP_WIDTH + ACTION_BAR_GAP),
                ACTION_BAR_TOP + row * (ACTION_BAR_HEIGHT + ACTION_BAR_ROW_GAP),
                ACTION_BAR_CHIP_WIDTH,
                ACTION_BAR_HEIGHT,
            )
            result.append((name, label, rect))
        return result

    def _action_at(self, pos) -> str:
        now = time.monotonic()
        if self._effects.active or self._speech_active(now):
            return None
        if self._bar_alpha < 0.35:
            return None
        point = QPointF(pos)
        for name, _label, rect in self._action_layout():
            if rect.contains(point):
                return name
        return None

    def _draw_action_bar(self, painter: QPainter) -> None:
        if self._bar_alpha <= 0.01 or self._effects.active:
            return
        if self._speech_active(time.monotonic()):
            return

        alpha = max(0.0, min(1.0, self._bar_alpha))
        font = QFont("Microsoft YaHei UI", 9)
        font.setStyleStrategy(QFont.PreferAntialias)
        painter.save()
        painter.setOpacity(alpha)
        painter.setFont(font)
        for name, label, rect in self._action_layout():
            hovered = name == self._hover_action
            fill = QColor(238, 241, 255, 244) if hovered else QColor(255, 255, 255, 232)
            border = QColor(89, 255, 255, 225)
            pen = QPen(border, 1.2)
            pen.setJoinStyle(Qt.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(fill)
            painter.drawRoundedRect(rect, rect.height() / 2.0, rect.height() / 2.0)
            painter.setPen(QColor(59, 70, 104, 245))
            painter.drawText(rect, Qt.AlignCenter, label)
        painter.restore()

    # ------------------------------------------------------------------
    # 互动
    # ------------------------------------------------------------------
    def _load_spin_sheet(self) -> bool:
        """加载预渲染的 3D 水平转台动画（6×6，共 36 帧）。"""
        if not self._spin_sheet.isNull():
            return True
        path = Path(__file__).resolve().parent / "spin_sheet.png"
        image = QImage(str(path))
        if image.isNull():
            return False
        cols = 6
        rows = 6
        if image.width() % cols or image.height() % rows:
            return False
        cell = image.width() // cols
        if cell <= 0 or image.height() // rows != cell:
            return False
        self._spin_sheet = image
        self._spin_sheet_cell = cell
        self._spin_sheet_cols = cols
        self._spin_sheet_rows = rows
        return True

    def _build_spin_frames(self) -> None:
        """素材缺失时的后备方案：把当前缓存图做成 2D 转圈动画。"""
        image, _render_size = self._current_image()
        dpr = max(1.0, float(image.devicePixelRatio()))
        key = (
            round(self._yaw, 1),
            round(self._pitch, 1),
            round(self._zoom, 3),
            round(dpr, 2),
        )
        if self._spin_key == key and self._spin_frames:
            return
        px = max(2, int(round(PET_SIZE * dpr)))
        count = 36
        frames = []
        for i in range(count):
            u = i / float(count - 1)
            ease = u * u * (3.0 - 2.0 * u)
            angle = 360.0 * ease
            frame = QImage(px, px, QImage.Format_ARGB32_Premultiplied)
            frame.setDevicePixelRatio(dpr)
            frame.fill(Qt.transparent)

            p = QPainter(frame)
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setRenderHint(QPainter.SmoothPixmapTransform, True)

            def draw_at(deg: float, opacity: float) -> None:
                p.save()
                p.setOpacity(opacity)
                p.translate(PET_SIZE * 0.5, PET_SIZE * 0.5)
                p.rotate(deg)
                p.scale(0.91, 0.91)
                p.translate(-PET_SIZE * 0.5, -PET_SIZE * 0.5)
                p.drawImage(
                    QRectF(0.0, 0.0, float(PET_SIZE), float(PET_SIZE)),
                    image,
                )
                p.restore()

            # 一点点残影，让转圈更有速度感
            draw_at(angle - 9.0, 0.16)
            draw_at(angle, 1.0)
            p.end()
            frames.append(frame)
        self._spin_frames = frames
        self._spin_key = key

    def _trigger_effect(self, name: str) -> None:
        if name == "spin":
            if self._effects.active:
                return
            has_sheet = self._load_spin_sheet()
            if not has_sheet:
                self._build_spin_frames()
            if not self._effects.trigger("spin"):
                return
            if has_sheet:
                count = self._spin_sheet_cols * self._spin_sheet_rows
                self._spin_start_index = int(
                    round((self._yaw % 360.0) / 10.0)
                ) % count
        else:
            if not self._effects.trigger(name):
                return
        self._hide_hint()
        self._button_pressed = False
        self._hover_action = None
        self.update()

    def _perform_action(self, name: str) -> None:
        if name in ("chat", "schedule"):
            self._button_pressed = False
            self._hover_action = None
            self.update()
            if name == "chat":
                self._open_chat()
            else:
                self._open_schedule()
            return
        self._trigger_effect(name)

    def _open_chat(self, show_settings: bool = False) -> None:
        if self._chat is None:
            from whale_chat import ChatWindow

            self._chat = ChatWindow(pet=self)
        self._chat.open_window(show_settings=show_settings)
        self._hide_hint()

    def _open_schedule(self) -> None:
        if self._schedule_window is None:
            from whale_schedule_window import ScheduleWindow

            self._schedule_window = ScheduleWindow(
                self._schedule_store,
                pet=self,
                settings=self._settings,
                cycle_store=self._cycle_store,
                savings_store=self._savings_store,
            )
        self._schedule_window.open_window()
        self._hide_hint()

    def _toggle_winter_outfit(self, enabled: bool) -> None:
        self._winter_outfit = bool(enabled)
        self._settings.winter_outfit = self._winter_outfit
        try:
            self._settings.save()
        except OSError:
            pass
        self.update()

    def _shutdown_chat(self) -> None:
        chat = self._chat
        self._chat = None
        if chat is not None:
            try:
                chat.shutdown()
            except Exception:
                pass

    def _shutdown_schedule(self) -> None:
        window = self._schedule_window
        self._schedule_window = None
        if window is not None:
            try:
                window.shutdown()
            except Exception:
                pass

    def _maybe_ask_cycle(self) -> None:
        if self._settings.cycle_prompt_done:
            return
        from whale_cycle_dialog import ask_cycle_intro

        enabled = ask_cycle_intro(self)
        self._settings.cycle_prompt_done = True
        self._settings.cycle_enabled = enabled
        try:
            self._settings.save()
        except OSError:
            pass
        if enabled:
            self.say("日记功能开启啦～可以在日程里记录", 5.0, priority=30)
        if self._schedule_window is not None:
            try:
                self._schedule_window.refresh_cycle_state()
            except Exception:
                pass

    def _check_savings(self) -> None:
        if self._savings_dialog_open:
            return
        if not self._settings.savings_enabled:
            return
        if not self.isVisible() or self._schedule_bubble:
            return
        if self._savings_store.load_error:
            return
        if QApplication.activeModalWidget() is not None:
            return
        now = datetime.datetime.now()
        due = self._savings_store.reminder_week(now)
        if due is None or self._savings_snoozed_week == due.isoformat():
            return
        start_raw = self._settings.savings_start_week
        if start_raw:
            try:
                start = datetime.date.fromisoformat(start_raw)
            except ValueError:
                start = None
            if start is not None and due < start:
                return

        from whale_savings_dialog import SavingsPromptDialog

        self._savings_dialog_open = True
        try:
            dialog = SavingsPromptDialog(
                self, due, self._savings_store.last_record_date()
            )
            result = dialog.exec_()
            if result == QDialog.Accepted and dialog.amount is not None:
                self._savings_store.set_week(due, dialog.amount)
                if self._schedule_window is not None:
                    try:
                        self._schedule_window.refresh_savings_state()
                    except Exception:
                        pass
            else:
                # 本次运行先不反复弹；下次启动会再次提醒
                self._savings_snoozed_week = due.isoformat()
        except (SavingsStorageError, OSError) as exc:
            self.say("小金库保存失败：%s" % str(exc)[:36], 8.0, priority=40)
        finally:
            self._savings_dialog_open = False

    # ------------------------------------------------------------------
    # 聊天联动
    # ------------------------------------------------------------------
    def say(
        self,
        text: str,
        seconds: float = SPEECH_SECONDS,
        priority: int = 20,
        sticky: bool = False,
    ) -> None:
        text = (text or "").strip()
        if not text:
            return
        now = time.monotonic()

        if sticky:
            if self._speech_text and not self._schedule_bubble:
                remaining = self._speech_until - now
                if remaining > 0:
                    self._pending_bubbles.append(
                        (self._speech_text, remaining, self._bubble_priority)
                    )
            self._schedule_bubble = True
            self._speech_text = text
            self._speech_start = now
            self._speech_until = 0.0
            self._bubble_priority = 100
            self._bubble_confirm_rect = QRectF()
            self._bubble_button_hover = False
            self._hide_hint()
            self.update()
            return

        if self._schedule_bubble or self._thinking:
            self._pending_bubbles.append((text, float(seconds), priority))
            return
        if (
            self._speech_text
            and now < self._speech_until
            and priority < self._bubble_priority
        ):
            self._pending_bubbles.append((text, float(seconds), priority))
            return

        self._speech_text = text
        self._bubble_priority = priority
        self._speech_duration = max(0.8, float(seconds))
        self._speech_start = now
        self._speech_until = now + self._speech_duration
        self._bubble_confirm_rect = QRectF()
        self._bubble_button_hover = False
        self._hide_hint()
        self.update()

    def set_thinking(self, on: bool) -> None:
        self._thinking = bool(on)
        self._thinking_since = time.monotonic()
        if on and not self._schedule_bubble:
            self._speech_text = ""
            self._speech_until = 0.0
            self._bubble_priority = 0
            self._bubble_confirm_rect = QRectF()
        if not on and not self._schedule_bubble:
            self._flush_pending()
        self.update()

    def _flush_pending(self) -> None:
        if (
            not self._pending_bubbles
            or self._thinking
            or self._schedule_bubble
        ):
            return
        now = time.monotonic()
        if self._speech_text and now < self._speech_until:
            return
        best_index = 0
        best_priority = self._pending_bubbles[0][2]
        for index, item in enumerate(self._pending_bubbles):
            if item[2] > best_priority:
                best_index = index
                best_priority = item[2]
        text, seconds, priority = self._pending_bubbles.pop(best_index)
        self.say(text, seconds, priority=priority)

    def _confirm_schedule_bubble(self) -> None:
        if not self._schedule_bubble:
            return
        self._schedule_bubble = False
        self._speech_text = ""
        self._speech_until = 0.0
        self._bubble_priority = 0
        self._bubble_confirm_rect = QRectF()
        self._bubble_button_hover = False
        self._flush_pending()
        self.update()

    def apply_settings(self, settings: Settings) -> None:
        """聊天设置保存后同步休息/峰谷提醒开关。"""
        self._settings = settings
        self._winter_outfit = bool(settings.winter_outfit)
        self._rest.configure_from_settings(settings)
        self._water.configure_from_settings(settings)
        self._price.configure_from_settings(settings)

    def celebrate(self) -> None:
        if not self._effects.active:
            self._trigger_effect("pat")

    def _update_hover_action(self, pos) -> None:
        if self._schedule_bubble:
            inside = self._bubble_confirm_rect.contains(QPointF(pos))
            if inside != self._bubble_button_hover:
                self._bubble_button_hover = inside
                self.update()
            self._hover_action = None
            self.setCursor(
                Qt.PointingHandCursor if inside else Qt.ArrowCursor
            )
            return
        action = self._action_at(pos)
        if action != self._hover_action:
            self._hover_action = action
            self.update()
        if action:
            self.setCursor(Qt.PointingHandCursor)
        else:
            self.setCursor(Qt.OpenHandCursor)

    # ------------------------------------------------------------------
    # 鼠标操作
    # ------------------------------------------------------------------
    def mousePressEvent(self, event) -> None:
        self._hide_hint()
        if (
            self._schedule_bubble
            and event.button() == Qt.LeftButton
            and self._bubble_confirm_rect.contains(QPointF(event.pos()))
        ):
            self._confirm_schedule_bubble()
            event.accept()
            return
        if self._effects.name == "spin" and event.button() == Qt.LeftButton:
            event.accept()
            return
        self._press_global = event.globalPos()
        self._last_global = event.globalPos()
        self._right_moved = False
        self._button_pressed = False

        if event.button() == Qt.LeftButton:
            action = self._action_at(event.pos())
            if action:
                self._button_pressed = True
                self._perform_action(action)
                event.accept()
                return
            if event.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier):
                self._start_move(event.globalPos())
            else:
                self._mode = "rotate"
                self._dragging = True
                self.setCursor(Qt.ClosedHandCursor)
                self.raise_()
            event.accept()
            return

        if event.button() in (Qt.RightButton, Qt.MiddleButton):
            self._start_move(event.globalPos())
            event.accept()
            return

        super().mousePressEvent(event)

    def _start_move(self, global_pos: QPoint) -> None:
        self._mode = "move"
        self._dragging = True
        self._move_offset = global_pos - self.frameGeometry().topLeft()
        self.setCursor(Qt.SizeAllCursor)
        self.raise_()

    def mouseMoveEvent(self, event) -> None:
        if not self._dragging:
            self._update_hover_action(event.pos())
            super().mouseMoveEvent(event)
            return

        pos = event.globalPos()
        if self._mode == "rotate" and event.buttons() & Qt.LeftButton:
            dx = pos.x() - self._last_global.x()
            dy = pos.y() - self._last_global.y()
            self._yaw = (self._yaw + dx * YAW_PER_PIXEL) % 360.0
            self._pitch = min(
                MAX_PITCH,
                max(MIN_PITCH, self._pitch + dy * PITCH_PER_PIXEL),
            )
            self._last_global = pos
            self.update()
            event.accept()
            return

        if self._mode == "move":
            if (pos - self._press_global).manhattanLength() > 3:
                self._right_moved = True
            self.move(pos - self._move_offset)
            event.accept()
            return

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._button_pressed:
            self._button_pressed = False
            self._mode = None
            self._dragging = False
            self._update_hover_action(event.pos())
            event.accept()
            return

        if event.button() == Qt.LeftButton and self._mode == "rotate":
            self._mode = None
            self._dragging = False
            self.setCursor(Qt.OpenHandCursor)
            self._ensure_on_screen()
            self.update()
            event.accept()
            return

        if event.button() in (Qt.RightButton, Qt.MiddleButton):
            was_moving = self._mode == "move"
            moved = self._right_moved
            self._mode = None
            self._dragging = False
            self.setCursor(Qt.OpenHandCursor)
            self._ensure_on_screen()
            self.update()
            event.accept()
            if event.button() == Qt.RightButton and was_moving and not moved:
                self._show_menu(event.globalPos())
            return

        if event.button() == Qt.LeftButton and self._mode == "move":
            self._mode = None
            self._dragging = False
            self.setCursor(Qt.OpenHandCursor)
            self._ensure_on_screen()
            self.update()
            event.accept()
            return

        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            if self._effects.name != "spin":
                self._reset_view()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event) -> None:
        self._hide_hint()
        if self._effects.name == "spin":
            event.accept()
            return
        steps = event.angleDelta().y() / 120.0
        if abs(steps) > 0.01:
            self._zoom = min(
                MAX_ZOOM,
                max(MIN_ZOOM, self._zoom * (1.10 ** steps)),
            )
            self.update()
        event.accept()

    def enterEvent(self, event) -> None:
        self._hover_inside = True
        self._actions_grace_until = 0.0
        self._hide_hint()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover_inside = False
        self._hover_action = None
        self._bubble_button_hover = False
        self._actions_grace_until = time.monotonic() + ACTION_HIDE_DELAY
        if not self._dragging:
            self.setCursor(Qt.OpenHandCursor)
        self.update()
        super().leaveEvent(event)

    def _hide_hint(self) -> None:
        self._hint_until = 0.0

    def _reset_view(self) -> None:
        self._yaw = INITIAL_YAW
        self._pitch = INITIAL_PITCH
        self._zoom = INITIAL_ZOOM
        self._auto_spin = False
        self.update()

    # ------------------------------------------------------------------
    # 右键菜单
    # ------------------------------------------------------------------
    def _show_menu(self, global_pos: QPoint) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(
            """
            QMenu {
                background: #FFFFFF;
                color: #3B4668;
                border: 2px solid #59FFFF;
                border-radius: 9px;
                padding: 6px 8px;
                font-size: 13px;
            }
            QMenu::item {
                padding: 7px 28px 7px 14px;
                border-radius: 5px;
            }
            QMenu::item:selected {
                background: #EEF1FF;
                color: #5460FF;
            }
            QMenu::separator {
                height: 1px;
                background: #DDE6FF;
                margin: 5px 8px;
            }
            """
        )

        chat_action = menu.addAction("和小鲸鱼聊天…")
        schedule_action = menu.addAction("日程表…")
        settings_action = menu.addAction("聊天设置…")
        reset_chat_action = menu.addAction("聊天窗回到鲸鱼旁边")
        menu.addSeparator()
        effect_actions = {
            menu.addAction("拍拍"): "pat",
            menu.addAction("喂鱼"): "feed",
            menu.addAction("喷水"): "spray",
            menu.addAction("转圈"): "spin",
        }
        winter_action = menu.addAction("冬季套装")
        winter_action.setCheckable(True)
        winter_action.setChecked(self._winter_outfit)
        menu.addSeparator()
        spin_action = menu.addAction("自动旋转展示")
        spin_action.setCheckable(True)
        spin_action.setChecked(self._auto_spin)
        reset_action = menu.addAction("重置视角")
        menu.addSeparator()
        back_action = menu.addAction("回到右下角")
        menu.addSeparator()
        quit_action = menu.addAction("退出小鲸鱼")

        chosen = menu.exec_(global_pos)
        if chosen == chat_action:
            self._open_chat()
        elif chosen == schedule_action:
            self._open_schedule()
        elif chosen == settings_action:
            self._open_chat(show_settings=True)
        elif chosen == reset_chat_action:
            self._open_chat()
            if self._chat is not None:
                self._chat.reset_position()
        elif chosen in effect_actions:
            self._trigger_effect(effect_actions[chosen])
        elif chosen == winter_action:
            self._toggle_winter_outfit(chosen.isChecked())
        elif chosen == spin_action:
            self._auto_spin = not self._auto_spin
            self._hide_hint()
            self.update()
        elif chosen == reset_action:
            self._reset_view()
        elif chosen == back_action:
            self._place_bottom_right()
        elif chosen == quit_action:
            self._shutdown_chat()
            self._shutdown_schedule()
            QApplication.quit()

    # ------------------------------------------------------------------
    # 显示
    # ------------------------------------------------------------------
    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._fade.state() != QPropertyAnimation.Running:
            self._fade.start()
        if not self._cycle_asked:
            self._cycle_asked = True
            QTimer.singleShot(900, self._maybe_ask_cycle)


def main() -> None:
    if hasattr(QApplication, "setAttribute"):
        QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
        QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    if hasattr(QApplication, "setHighDpiScaleFactorRoundingPolicy") and hasattr(
        Qt, "HighDpiScaleFactorRoundingPolicy"
    ):
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )

    app = QApplication(sys.argv)
    app.setApplicationName("DeepSeek Whale Pet 3D")
    app.setQuitOnLastWindowClosed(True)

    pet = WhalePet()
    app.aboutToQuit.connect(pet._shutdown_chat)
    app.aboutToQuit.connect(pet._shutdown_schedule)
    pet.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
