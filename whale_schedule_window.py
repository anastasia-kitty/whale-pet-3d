# -*- coding: utf-8 -*-
"""
迷你日程日历窗口。

一个月视图 + 选中日期的上午/下午/晚上三格计划。
数据由 whale_schedule.ScheduleStore 负责保存。
"""

from __future__ import annotations

import calendar
import datetime
from typing import Dict, Optional

from PyQt5.QtCore import QPoint, QPointF, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QPainter, QPen
from PyQt5.QtWidgets import (
    QApplication,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from whale_chat import (
    BLUE,
    CYAN,
    INK,
    INK_SOFT,
    LINE,
    MUTED,
    PANEL,
    RADIUS,
    SHADOW,
    WHITE,
    IconButton,
    ToggleSwitch,
    ui_font,
)
from whale_config import Settings
from whale_cycle import CycleStore, CycleStorageError
from whale_cycle_dialog import CycleRecordDialog
from whale_savings import (
    SavingsStorageError,
    SavingsStore,
    format_amount,
    week_ending,
)
from whale_savings_dialog import SavingsPromptDialog
from whale_schedule import (
    SLOTS,
    WEEKDAY_NAMES,
    ScheduleStore,
)


class DayCell(QWidget):
    clicked = pyqtSignal(object)

    def __init__(
        self,
        day: datetime.date,
        has_plan: bool,
        selected: bool,
        today: bool,
        cycle_mark: bool = False,
        savings_mark: bool = False,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.day = day
        self.has_plan = has_plan
        self.selected = selected
        self.today = today
        self.cycle_mark = cycle_mark
        self.savings_mark = savings_mark
        self.setFixedHeight(38)
        self.setCursor(Qt.PointingHandCursor)
        if cycle_mark:
            self.setToolTip("日记：已记录")

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit(self.day)
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(2, 2, self.width() - 4, self.height() - 4)
        if self.selected:
            fill = QColor(BLUE)
            border = QColor(BLUE)
            text_color = QColor(WHITE)
        elif self.today:
            fill = QColor("#EEF1FF")
            border = QColor("#C9D3FF")
            text_color = QColor(BLUE)
        else:
            fill = QColor(0, 0, 0, 0)
            border = QColor(0, 0, 0, 0)
            text_color = QColor(INK)
        painter.setPen(QPen(border, 1.0))
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, 9, 9)

        if self.cycle_mark:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 145, 178, 62))
            painter.drawEllipse(rect.adjusted(1.5, 1.5, -1.5, -1.5))
            painter.setBrush(QColor(255, 190, 208, 42))
            painter.drawEllipse(rect.adjusted(-1.0, 3.0, 1.0, -3.0))

        painter.setPen(text_color)
        painter.setFont(ui_font(9, bold=self.selected or self.today))
        painter.drawText(
            QRectF(rect.left(), rect.top(), rect.width(), rect.height() - 2),
            Qt.AlignCenter,
            str(self.day.day),
        )
        if self.has_plan:
            dot_color = QColor(WHITE) if self.selected else QColor(CYAN)
            painter.setPen(Qt.NoPen)
            painter.setBrush(dot_color)
            painter.drawEllipse(
                QPointF(rect.center().x(), rect.bottom() - 5.0), 2.2, 2.2
            )
        if self.savings_mark:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#7BE0B8") if self.selected else QColor("#2F8F6B"))
            painter.drawEllipse(
                QRectF(rect.right() - 9.0, rect.top() + 6.0, 4.0, 4.0)
            )


class DragHeader(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._drag_offset = None  # type: Optional[QPoint]

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_offset = (
                event.globalPos() - self.window().frameGeometry().topLeft()
            )
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.window().move(event.globalPos() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)


class ScheduleWindow(QWidget):
    def __init__(
        self,
        store: ScheduleStore,
        pet=None,
        settings: Optional[Settings] = None,
        cycle_store: Optional[CycleStore] = None,
        savings_store: Optional[SavingsStore] = None,
    ) -> None:
        super().__init__(
            None,
            Qt.FramelessWindowHint
            | Qt.Tool
            | Qt.WindowStaysOnTopHint
            | Qt.NoDropShadowWindowHint,
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setFixedSize(480, 720)
        self._store = store
        self._pet = pet
        self._settings = settings or Settings.load()
        self._cycle_store = cycle_store or CycleStore()
        self._savings_store = savings_store or SavingsStore()
        self._cycle_visible = False
        self._savings_visible = False
        self._today = datetime.date.today()
        self._month = self._today.replace(day=1)
        self._selected = self._today
        self._dirty = False
        self._loading = False
        self._edits = {}  # type: Dict[str, QPlainTextEdit]
        self._build_ui()
        self._load_day(self._selected)
        self._rebuild_calendar()

    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            SHADOW + 16, SHADOW + 12, SHADOW + 16, SHADOW + 12
        )
        layout.setSpacing(7)

        header = DragHeader(self)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(8)
        title = QLabel("小鲸鱼日程", header)
        title.setFont(ui_font(13, bold=True))
        title.setStyleSheet("color:%s;" % INK)
        header_layout.addWidget(title)
        header_layout.addStretch(1)
        self._savings_button = QPushButton("¥", header)
        self._savings_button.setCursor(Qt.PointingHandCursor)
        self._savings_button.setFont(ui_font(12, bold=True))
        self._savings_button.setFixedSize(28, 28)
        self._savings_button.setToolTip("小金库：每周存钱记录")
        self._savings_button.clicked.connect(self._toggle_savings)
        header_layout.addWidget(self._savings_button)
        close_button = IconButton("✕", "关闭日程", danger=True, parent=header)
        close_button.clicked.connect(self.hide)
        header_layout.addWidget(close_button)
        layout.addWidget(header)

        month_row = QHBoxLayout()
        month_row.setSpacing(6)
        prev_button = IconButton("‹", "上个月", parent=self)
        prev_button.clicked.connect(lambda: self._shift_month(-1))
        month_row.addWidget(prev_button)
        self._month_label = QLabel("", self)
        self._month_label.setFont(ui_font(11, bold=True))
        self._month_label.setStyleSheet("color:%s;" % INK)
        self._month_label.setAlignment(Qt.AlignCenter)
        month_row.addWidget(self._month_label, 1)
        next_button = IconButton("›", "下个月", parent=self)
        next_button.clicked.connect(lambda: self._shift_month(1))
        month_row.addWidget(next_button)
        today_button = QPushButton("今天", self)
        today_button.setCursor(Qt.PointingHandCursor)
        today_button.setFont(ui_font(8))
        today_button.setFixedSize(54, 28)
        today_button.setStyleSheet(
            """
            QPushButton {
                background:#F4F6FF; color:#5A6488; border:1px solid #E1E7FF;
                border-radius:9px;
            }
            QPushButton:hover { background:#EAEEFF; color:#5460FF; }
            """
        )
        today_button.clicked.connect(self._go_today)
        month_row.addWidget(today_button)
        layout.addLayout(month_row)

        week_row = QHBoxLayout()
        week_row.setSpacing(2)
        for name in WEEKDAY_NAMES:
            label = QLabel(name, self)
            label.setFont(ui_font(8))
            label.setStyleSheet("color:%s;" % MUTED)
            label.setAlignment(Qt.AlignCenter)
            week_row.addWidget(label, 1)
        layout.addLayout(week_row)

        self._grid = QGridLayout()
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(2)
        for column in range(7):
            self._grid.setColumnStretch(column, 1)
        layout.addLayout(self._grid)

        selected_row = QHBoxLayout()
        selected_row.setSpacing(7)
        self._selected_label = QLabel("", self)
        self._selected_label.setFont(ui_font(9, bold=True))
        self._selected_label.setStyleSheet("color:%s;" % INK_SOFT)
        selected_row.addWidget(self._selected_label, 1)

        self._cycle_button = QPushButton("记录经期", self)
        self._cycle_button.setCursor(Qt.PointingHandCursor)
        self._cycle_button.setFont(ui_font(8))
        self._cycle_button.setFixedSize(72, 26)
        self._cycle_button.setStyleSheet(
            """
            QPushButton {
                background:#FFF1F5; color:#C05A78; border:1px solid #FFD6E1;
                border-radius:8px;
            }
            QPushButton:hover { background:#FFE6EE; }
            """
        )
        self._cycle_button.clicked.connect(self._open_cycle_dialog)
        selected_row.addWidget(self._cycle_button)

        diary_label = QLabel("日记", self)
        diary_label.setFont(ui_font(8))
        diary_label.setStyleSheet("color:%s;" % MUTED)
        diary_label.setToolTip("小鲸鱼日记：经期、流量与身体感受（仅本机加密）")
        selected_row.addWidget(diary_label)
        self._cycle_switch = ToggleSwitch(self._cycle_visible, self)
        self._cycle_switch.setToolTip("显示/记录小鲸鱼日记")
        self._cycle_switch.toggled.connect(self._on_cycle_toggled)
        selected_row.addWidget(self._cycle_switch)
        layout.addLayout(selected_row)
        self._update_cycle_controls()

        for slot, label in SLOTS:
            row = QHBoxLayout()
            row.setSpacing(8)
            slot_label = QLabel(label, self)
            slot_label.setFont(ui_font(9))
            slot_label.setStyleSheet("color:%s;" % INK_SOFT)
            slot_label.setFixedWidth(32)
            row.addWidget(slot_label, 0, Qt.AlignTop)
            edit = QPlainTextEdit(self)
            edit.setFont(ui_font(9))
            edit.setFixedHeight(54)
            edit.setPlaceholderText("写点计划…")
            edit.setStyleSheet(
                """
                QPlainTextEdit {
                    background:#F7F9FF; border:1px solid #E4EAFF;
                    border-radius:9px; padding:4px 7px; color:#3B4668;
                    selection-background-color:#C9D2FF;
                }
                QPlainTextEdit:focus { background:#FFFFFF; border-color:#B9C5FF; }
                """
            )
            edit.textChanged.connect(self._on_text_changed)
            self._edits[slot] = edit
            row.addWidget(edit, 1)
            layout.addLayout(row)

        button_row = QHBoxLayout()
        button_row.setSpacing(8)
        self._savings_total = QLabel("", self)
        self._savings_total.setFont(ui_font(8, bold=True))
        self._savings_total.setStyleSheet("color:#2F8F6B;")
        self._savings_total.hide()
        button_row.addWidget(self._savings_total)
        self._status = QLabel("", self)
        self._status.setFont(ui_font(8))
        self._status.setStyleSheet("color:%s;" % MUTED)
        button_row.addWidget(self._status, 1)
        clear_button = QPushButton("清空当天", self)
        clear_button.setCursor(Qt.PointingHandCursor)
        clear_button.setFont(ui_font(8))
        clear_button.setFixedSize(76, 32)
        clear_button.setStyleSheet(
            """
            QPushButton {
                background:#F4F6FF; color:#5A6488; border:1px solid #E1E7FF;
                border-radius:9px;
            }
            QPushButton:hover { background:#EAEEFF; color:#5460FF; }
            """
        )
        clear_button.clicked.connect(self._clear_day)
        button_row.addWidget(clear_button)
        save_button = QPushButton("保存", self)
        save_button.setCursor(Qt.PointingHandCursor)
        save_button.setFont(ui_font(9, bold=True))
        save_button.setFixedSize(88, 32)
        save_button.setStyleSheet(
            """
            QPushButton {
                background:#5460FF; color:#FFFFFF; border:none;
                border-radius:9px; padding:5px 14px;
            }
            QPushButton:hover { background:#4450E8; }
            """
        )
        save_button.clicked.connect(self._save_clicked)
        button_row.addWidget(save_button)
        layout.addLayout(button_row)

    # ------------------------------------------------------------------
    def _month_label_text(self) -> str:
        return "%d 年 %d 月" % (self._month.year, self._month.month)

    def _rebuild_calendar(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._month_label.setText(self._month_label_text())

        first = self._month
        offset = first.weekday()
        days_in_month = calendar.monthrange(first.year, first.month)[1]
        cycle_days = (
            self._cycle_store.marked_days() if self._cycle_visible else set()
        )
        savings_days = (
            set(
                self._savings_store.month_records(
                    self._month.year, self._month.month
                )
            )
            if self._savings_visible
            else set()
        )
        for index in range(42):
            day_number = index - offset + 1
            if 1 <= day_number <= days_in_month:
                day = datetime.date(first.year, first.month, day_number)
                cell = DayCell(
                    day,
                    self._store.has_plan(day),
                    day == self._selected,
                    day == self._today,
                    cycle_mark=day in cycle_days,
                    savings_mark=day in savings_days,
                    parent=self,
                )
                cell.clicked.connect(self._select_day)
                self._grid.addWidget(cell, index // 7, index % 7)
            else:
                blank = QWidget(self)
                blank.setFixedHeight(38)
                self._grid.addWidget(blank, index // 7, index % 7)
        self._update_savings_controls()

    def _load_day(self, day: datetime.date) -> None:
        self._selected = day
        plan = self._store.get(day)
        self._loading = True
        for slot, _label in SLOTS:
            edit = self._edits[slot]
            edit.blockSignals(True)
            edit.setPlainText(plan.get(slot, ""))
            edit.blockSignals(False)
        self._loading = False
        self._dirty = False
        weekday = WEEKDAY_NAMES[day.weekday()]
        self._selected_label.setText(self._selected_label_text(day))
        self._status.setText("")
        self._status.setStyleSheet("color:%s;" % MUTED)
        self._update_cycle_controls()
        self._update_savings_controls()

    def _selected_label_text(self, day: datetime.date) -> str:
        text = "%d 月 %d 日 · 周%s" % (day.month, day.day, WEEKDAY_NAMES[day.weekday()])
        if self._savings_visible and day.weekday() == 6:
            amount = self._savings_store.amount_for(day)
            text += " · 本周 " + (
                "¥%s" % format_amount(amount) if amount is not None else "未记"
            )
        return text

    def _update_savings_controls(self) -> None:
        if not hasattr(self, "_savings_button"):
            return
        active = self._savings_visible
        if active:
            self._savings_button.setStyleSheet(
                """
                QPushButton {
                    background:#E8F8F1; color:#2F8F6B; border:1px solid #BFE8D6;
                    border-radius:8px;
                }
                QPushButton:hover { background:#DDF4E9; }
                """
            )
        else:
            self._savings_button.setStyleSheet(
                """
                QPushButton {
                    background:#F4F6FF; color:#8A93B5; border:1px solid #E1E7FF;
                    border-radius:8px;
                }
                QPushButton:hover { background:#EAEEFF; color:#5460FF; }
                """
            )
        self._savings_total.setVisible(active)
        if active:
            total = self._savings_store.month_total(
                self._month.year, self._month.month
            )
            self._savings_total.setText(
                "%d月已存 ¥%s" % (self._month.month, format_amount(total))
            )
            self._selected_label.setText(self._selected_label_text(self._selected))

    def _update_cycle_controls(self) -> None:
        if not hasattr(self, "_cycle_button"):
            return
        self._cycle_switch.blockSignals(True)
        self._cycle_switch.setChecked(self._cycle_visible)
        self._cycle_switch.blockSignals(False)
        self._cycle_button.setVisible(self._cycle_visible)
        record = (
            self._cycle_store.record_for_day(self._selected)
            if self._cycle_visible
            else None
        )
        self._cycle_button.setText("编辑经期" if record else "记录经期")

    def _settings_ref(self) -> Settings:
        if self._pet is not None and hasattr(self._pet, "_settings"):
            return self._pet._settings
        return self._settings

    def _on_cycle_toggled(self, enabled: bool) -> None:
        self._cycle_visible = bool(enabled)
        settings = self._settings_ref()
        self._settings = settings
        if self._cycle_visible and not settings.cycle_enabled:
            settings.cycle_enabled = True
            try:
                settings.save()
            except OSError as exc:
                self._status.setText("日记开关保存失败：%s" % exc)
                self._status.setStyleSheet("color:#C0455A;")
        if self._cycle_visible and self._cycle_store.load_error:
            QMessageBox.warning(
                self,
                "日记读取失败",
                "这台电脑暂时解不开已有的日记数据，可能来自另一台电脑。",
            )
        self._update_cycle_controls()
        self._rebuild_calendar()

    def refresh_cycle_state(self) -> None:
        self._settings = self._settings_ref()
        self._cycle_visible = False
        self._update_cycle_controls()
        self._rebuild_calendar()

    def refresh_savings_state(self) -> None:
        self._settings = self._settings_ref()
        self._update_savings_controls()
        self._rebuild_calendar()

    def _toggle_savings(self) -> None:
        settings = self._settings_ref()
        self._settings = settings
        if not settings.savings_enabled:
            settings.savings_enabled = True
            if not settings.savings_start_week:
                settings.savings_start_week = week_ending(
                    datetime.date.today()
                ).isoformat()
            try:
                settings.save()
            except OSError as exc:
                self._status.setText("小金库开关保存失败：%s" % exc)
                self._status.setStyleSheet("color:#C0455A;")
            self._savings_visible = True
        else:
            self._savings_visible = not self._savings_visible
        if self._savings_visible and self._savings_store.load_error:
            QMessageBox.warning(
                self,
                "小金库读取失败",
                "这台电脑暂时解不开已有的小金库数据，可能来自另一台电脑。",
            )
        self._update_savings_controls()
        self._rebuild_calendar()

    def _open_savings_week(self, day: datetime.date) -> None:
        week = week_ending(day)
        amount = self._savings_store.amount_for(week)
        previous = [
            item for item in self._savings_store.weeks() if item < week
        ]
        dialog = SavingsPromptDialog(
            self,
            week,
            previous[-1] if previous else None,
            amount,
            edit_mode=True,
        )
        if dialog.exec_() != QDialog.Accepted:
            return
        try:
            if dialog.deleted:
                self._savings_store.delete_week(week)
            elif dialog.amount is not None:
                self._savings_store.set_week(week, dialog.amount)
        except (SavingsStorageError, OSError) as exc:
            QMessageBox.warning(self, "小金库保存失败", str(exc))
            return
        self._update_savings_controls()
        self._rebuild_calendar()

    def _open_cycle_dialog(self) -> None:
        if not self._cycle_visible:
            return
        existing = self._cycle_store.record_for_day(self._selected)
        dialog = CycleRecordDialog(self, self._selected, existing)
        if dialog.exec_() != QDialog.Accepted:
            return
        try:
            if dialog.deleted and existing is not None:
                self._cycle_store.delete(existing.record_id)
            elif dialog.result_record is not None:
                self._cycle_store.upsert(dialog.result_record)
        except (CycleStorageError, OSError) as exc:
            QMessageBox.warning(self, "日记保存失败", str(exc))
            return
        self._update_cycle_controls()
        self._rebuild_calendar()
        if day == self._selected:
            return
        if self._dirty:
            self._save_current(notify=False, refresh=False)
        self._month = day.replace(day=1)
        self._load_day(day)
        self._rebuild_calendar()

    def _select_day(self, day: datetime.date) -> None:
        if self._savings_visible and day.weekday() == 6:
            if day != self._selected:
                if self._dirty:
                    self._save_current(notify=False, refresh=False)
                self._month = day.replace(day=1)
                self._load_day(day)
                self._rebuild_calendar()
            self._open_savings_week(day)
            return
        if day == self._selected:
            return
        if self._dirty:
            self._save_current(notify=False, refresh=False)
        self._month = day.replace(day=1)
        self._load_day(day)
        self._rebuild_calendar()

    def _shift_month(self, delta: int) -> None:
        if self._dirty:
            self._save_current(notify=False, refresh=False)
        year = self._month.year
        month = self._month.month + delta
        while month < 1:
            month += 12
            year -= 1
        while month > 12:
            month -= 12
            year += 1
        self._month = datetime.date(year, month, 1)
        days = calendar.monthrange(year, month)[1]
        selected = datetime.date(year, month, min(self._selected.day, days))
        self._load_day(selected)
        self._rebuild_calendar()

    def _go_today(self) -> None:
        self._today = datetime.date.today()
        if self._dirty:
            self._save_current(notify=False, refresh=False)
        self._month = self._today.replace(day=1)
        self._load_day(self._today)
        self._rebuild_calendar()

    def _on_text_changed(self) -> None:
        if self._loading:
            return
        self._dirty = True
        self._status.setText("有未保存的修改")
        self._status.setStyleSheet("color:#B7791F;")

    def _collect(self) -> Dict[str, str]:
        return {
            slot: edit.toPlainText()
            for slot, edit in self._edits.items()
        }

    def _save_current(self, notify: bool = False, refresh: bool = True) -> bool:
        try:
            self._store.set(self._selected, self._collect())
        except OSError as exc:
            self._status.setText("保存失败：%s" % exc)
            self._status.setStyleSheet("color:#C0455A;")
            return False
        self._dirty = False
        self._status.setText("已保存")
        self._status.setStyleSheet("color:#2E9E6B;")
        if refresh:
            self._rebuild_calendar()
        if notify and self._pet is not None and hasattr(
            self._pet, "refresh_schedule"
        ):
            try:
                self._pet.refresh_schedule()
            except Exception:
                pass
        return True

    def _save_clicked(self) -> None:
        self._save_current(notify=True)

    def _clear_day(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle("清空计划")
        box.setText("要把这一天的上午、下午、晚上都清空吗？")
        box.setIcon(QMessageBox.NoIcon)
        box.setStyleSheet(
            """
            QMessageBox { background:#FFFFFF; }
            QLabel { color:#3B4668; font-size:13px; }
            QPushButton {
                background:#F4F6FF; color:#5A6488; border:1px solid #E1E7FF;
                border-radius:8px; padding:5px 16px; min-width:64px;
            }
            QPushButton:hover { background:#EAEEFF; color:#5460FF; }
            """
        )
        clear = box.addButton("清空", QMessageBox.DestructiveRole)
        box.addButton("取消", QMessageBox.RejectRole)
        box.exec_()
        if box.clickedButton() is not clear:
            return
        self._loading = True
        for edit in self._edits.values():
            edit.blockSignals(True)
            edit.clear()
            edit.blockSignals(False)
        self._loading = False
        self._dirty = True
        self._save_current(notify=True)

    # ------------------------------------------------------------------
    def open_window(self) -> None:
        self._settings = self._settings_ref()
        self._cycle_visible = False
        self._savings_visible = False
        self._update_cycle_controls()
        self._update_savings_controls()
        today = datetime.date.today()
        if today != self._today:
            self._today = today
            self._month = today.replace(day=1)
            self._load_day(today)
            self._rebuild_calendar()
        if not self.isVisible():
            self._place_window()
            self.show()
        self.raise_()
        self.activateWindow()
        self._edits["morning"].setFocus()

    def _place_window(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        if self._pet is not None:
            anchor = self._pet.frameGeometry()
            pet_screen = QApplication.screenAt(anchor.center())
            if pet_screen is not None:
                area = pet_screen.availableGeometry()
            x = anchor.left() - self.width() + SHADOW - 12
            if x < area.left():
                x = anchor.right() + 12 - SHADOW
            y = anchor.bottom() - (self.height() - SHADOW)
        else:
            x = area.right() - self.width() - 40
            y = area.top() + 40
        x = max(area.left(), min(x, area.right() - self.width() + 1))
        y = max(area.top(), min(y, area.bottom() - self.height() + 1))
        self.move(x, y)

    def _save_if_dirty(self) -> None:
        if self._dirty:
            self._save_current(notify=False, refresh=False)

    def closeEvent(self, event) -> None:
        self._save_if_dirty()
        event.ignore()
        self.hide()

    def hideEvent(self, event) -> None:
        self._save_if_dirty()
        super().hideEvent(event)

    def shutdown(self) -> None:
        self._save_if_dirty()

    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        panel = QRectF(
            SHADOW,
            SHADOW,
            self.width() - 2 * SHADOW,
            self.height() - 2 * SHADOW,
        )
        for spread, alpha in ((8, 10), (5, 16), (2, 24)):
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(30, 38, 70, alpha))
            painter.drawRoundedRect(
                panel.adjusted(-spread, -spread + 2, spread, spread + 2),
                RADIUS + spread,
                RADIUS + spread,
            )
        painter.setPen(QPen(QColor("#E1E7FF"), 1.0))
        painter.setBrush(QColor(WHITE))
        painter.drawRoundedRect(panel, RADIUS, RADIUS)


__all__ = ["ScheduleWindow"]
