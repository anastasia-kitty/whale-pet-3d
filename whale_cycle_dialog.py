# -*- coding: utf-8 -*-
"""小鲸鱼日记的界面：首次询问 + 经期记录编辑。"""

from __future__ import annotations

import datetime
from typing import List, Optional

from PyQt5.QtCore import QDate, QPoint, QRectF, Qt
from PyQt5.QtGui import QColor, QPainter, QPen
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QDateEdit,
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
    ComboBox,
    INK,
    INK_SOFT,
    MUTED,
    RADIUS,
    SHADOW,
    WHITE,
    IconButton,
    ui_font,
)
from whale_cycle import (
    CycleRecord,
    FLOW_KEYS,
    FLOW_LABELS,
    SYMPTOM_KEYS,
    SYMPTOM_LABELS,
)


def _date_edit(parent: QWidget, day: datetime.date) -> QDateEdit:
    edit = QDateEdit(parent)
    edit.setCalendarPopup(True)
    edit.setDisplayFormat("yyyy-MM-dd")
    edit.setDate(QDate(day.year, day.month, day.day))
    edit.setFont(ui_font(9))
    edit.setFixedHeight(34)
    edit.setStyleSheet(
        """
        QDateEdit {
            background:#F7F9FF; border:1px solid #E4EAFF; border-radius:9px;
            padding:3px 9px; color:#3B4668;
        }
        QDateEdit:focus { background:#FFFFFF; border-color:#B9C5FF; }
        """
    )
    return edit


def _ghost_button(text: str, parent: QWidget) -> QPushButton:
    button = QPushButton(text, parent)
    button.setCursor(Qt.PointingHandCursor)
    button.setFont(ui_font(9))
    button.setFixedHeight(34)
    button.setStyleSheet(
        """
        QPushButton {
            background:#F4F6FF; color:#5A6488; border:1px solid #E1E7FF;
            border-radius:9px; padding:5px 14px;
        }
        QPushButton:hover { background:#EAEEFF; color:#5460FF; }
        """
    )
    return button


def _primary_button(text: str, parent: QWidget) -> QPushButton:
    button = QPushButton(text, parent)
    button.setCursor(Qt.PointingHandCursor)
    button.setFont(ui_font(9, bold=True))
    button.setFixedHeight(34)
    button.setStyleSheet(
        """
        QPushButton {
            background:#5460FF; color:#FFFFFF; border:none;
            border-radius:9px; padding:5px 18px;
        }
        QPushButton:hover { background:#4450E8; }
        """
    )
    return button


class _FramelessDialog(QDialog):
    def __init__(self, parent: Optional[QWidget], width: int, height: int) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.Dialog
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setFixedSize(width, height)
        self.setWindowModality(Qt.ApplicationModal)
        self._drag_offset = None  # type: Optional[QPoint]

    def _center_on_parent(self) -> None:
        parent = self.parentWidget()
        if parent is not None:
            center = parent.frameGeometry().center()
        else:
            center = QApplication.primaryScreen().availableGeometry().center()
        screen = QApplication.screenAt(center)
        if screen is None:
            screen = QApplication.primaryScreen()
        area = screen.availableGeometry()
        x = center.x() - self.width() // 2
        y = center.y() - self.height() // 2
        x = max(area.left() + 8, min(x, area.right() - self.width() - 8))
        y = max(area.top() + 8, min(y, area.bottom() - self.height() - 8))
        self.move(x, y)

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

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and event.pos().y() < 60:
            self._drag_offset = event.globalPos() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPos() - self._drag_offset)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)


class CycleIntroDialog(_FramelessDialog):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent, 440, 310)
        self._enabled = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            SHADOW + 22, SHADOW + 18, SHADOW + 22, SHADOW + 18
        )
        layout.setSpacing(9)

        title = QLabel("小鲸鱼想问你一件事", self)
        title.setFont(ui_font(13, bold=True))
        title.setStyleSheet("color:%s;" % INK)
        layout.addWidget(title)

        body = QLabel(
            "要不要开启「小鲸鱼日记」？\n\n"
            "可以记录经期、流量和身体感受，慢慢了解自己的周期。\n"
            "数据只保存在这台电脑上，用 Windows 加密；\n"
            "不会上传到 GitHub，也不会发到聊天 API。\n\n"
            "以后也可以在日程里手动打开或关闭。",
            self,
        )
        body.setFont(ui_font(9))
        body.setStyleSheet("color:%s;" % INK_SOFT)
        body.setWordWrap(True)
        layout.addWidget(body)
        layout.addStretch(1)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        later = _ghost_button("暂时不用", self)
        later.clicked.connect(self.reject)
        buttons.addWidget(later)
        enable = _primary_button("开启日记", self)
        enable.clicked.connect(self._enable)
        buttons.addWidget(enable)
        layout.addLayout(buttons)

        self._center_on_parent()

    def _enable(self) -> None:
        self._enabled = True
        self.accept()

    def result_enabled(self) -> bool:
        return self._enabled


class CycleRecordDialog(_FramelessDialog):
    def __init__(
        self,
        parent: Optional[QWidget],
        default_start: datetime.date,
        existing: Optional[CycleRecord] = None,
    ) -> None:
        super().__init__(parent, 460, 590)
        self._existing = existing
        self.result_record = None  # type: Optional[CycleRecord]
        self.deleted = False
        self._symptom_boxes = {}  # type: dict
        self._build_ui(default_start, existing)
        self._center_on_parent()

    def _build_ui(
        self,
        default_start: datetime.date,
        existing: Optional[CycleRecord],
    ) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            SHADOW + 20, SHADOW + 16, SHADOW + 20, SHADOW + 16
        )
        layout.setSpacing(8)

        title_row = QHBoxLayout()
        title = QLabel(
            "日记 · 编辑记录" if existing else "日记 · 记录经期", self
        )
        title.setFont(ui_font(12, bold=True))
        title.setStyleSheet("color:%s;" % INK)
        title_row.addWidget(title)
        title_row.addStretch(1)
        close = IconButton("✕", "关闭", danger=True, parent=self)
        close.clicked.connect(self.reject)
        title_row.addWidget(close)
        layout.addLayout(title_row)

        privacy = QLabel("只保存在本机并加密，不会上传。", self)
        privacy.setFont(ui_font(8))
        privacy.setStyleSheet("color:%s;" % MUTED)
        layout.addWidget(privacy)

        date_row = QHBoxLayout()
        date_row.setSpacing(10)
        date_row.addWidget(self._label("开始"))
        self._start_edit = _date_edit(self, existing.start if existing else default_start)
        date_row.addWidget(self._start_edit, 1)
        layout.addLayout(date_row)

        end_row = QHBoxLayout()
        end_row.setSpacing(10)
        end_row.addWidget(self._label("结束"))
        self._end_edit = _date_edit(
            self,
            existing.end if existing and existing.end else (
                existing.start if existing else default_start
            ),
        )
        end_row.addWidget(self._end_edit, 1)
        self._ongoing = QCheckBox("还在进行中", self)
        self._ongoing.setFont(ui_font(8))
        self._ongoing.setStyleSheet("color:%s;" % INK_SOFT)
        self._ongoing.toggled.connect(self._on_ongoing_toggled)
        end_row.addWidget(self._ongoing)
        layout.addLayout(end_row)

        flow_row = QHBoxLayout()
        flow_row.setSpacing(10)
        flow_row.addWidget(self._label("流量"))
        self._flow_combo = ComboBox(self)
        self._flow_combo.setFont(ui_font(9))
        self._flow_combo.setFixedHeight(32)
        self._flow_combo.setStyleSheet(
            """
            QComboBox {
                background:#F7F9FF; border:1px solid #E4EAFF; border-radius:9px;
                padding:2px 9px; color:#3B4668;
            }
            QComboBox QAbstractItemView {
                background:#FFFFFF; border:1px solid #DDE6FF;
                selection-background-color:#EEF1FF; selection-color:#5460FF;
                padding:4px;
            }
            QComboBox::drop-down { border:none; width:22px; background:transparent; }
            """
        )
        for key in FLOW_KEYS:
            self._flow_combo.addItem(FLOW_LABELS[key], key)
        flow_row.addWidget(self._flow_combo, 1)
        layout.addLayout(flow_row)

        layout.addWidget(self._label("身体感受（可多选）"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(4)
        selected = set(existing.symptoms) if existing else set()
        for index, key in enumerate(SYMPTOM_KEYS):
            box = QCheckBox(SYMPTOM_LABELS[key], self)
            box.setFont(ui_font(9))
            box.setChecked(key in selected)
            box.setStyleSheet("color:%s;" % INK_SOFT)
            self._symptom_boxes[key] = box
            grid.addWidget(box, index // 2, index % 2)
        layout.addLayout(grid)

        layout.addWidget(self._label("备注（可选）"))
        self._notes = QPlainTextEdit(self)
        self._notes.setFont(ui_font(9))
        self._notes.setFixedHeight(64)
        self._notes.setPlainText(existing.notes if existing else "")
        self._notes.setStyleSheet(
            """
            QPlainTextEdit {
                background:#F7F9FF; border:1px solid #E4EAFF; border-radius:9px;
                padding:5px 8px; color:#3B4668;
                selection-background-color:#C9D2FF;
            }
            QPlainTextEdit:focus { background:#FFFFFF; border-color:#B9C5FF; }
            """
        )
        layout.addWidget(self._notes)

        layout.addStretch(1)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        if existing is not None:
            delete = _ghost_button("删除记录", self)
            delete.clicked.connect(self._delete)
            buttons.addWidget(delete)
        buttons.addStretch(1)
        cancel = _ghost_button("取消", self)
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        save = _primary_button("保存", self)
        save.clicked.connect(self._save)
        buttons.addWidget(save)
        layout.addLayout(buttons)

        if existing is None:
            self._ongoing.setChecked(True)
        else:
            self._ongoing.setChecked(existing.end is None)
        self._on_ongoing_toggled(self._ongoing.isChecked())
        flow_index = self._flow_combo.findData(
            existing.flow if existing else "medium"
        )
        self._flow_combo.setCurrentIndex(max(0, flow_index))

    def _label(self, text: str) -> QLabel:
        label = QLabel(text, self)
        label.setFont(ui_font(9, bold=True))
        label.setStyleSheet("color:%s;" % INK_SOFT)
        return label

    def _on_ongoing_toggled(self, checked: bool) -> None:
        self._end_edit.setEnabled(not checked)

    def _save(self) -> None:
        start = self._start_edit.date().toPyDate()
        end = None if self._ongoing.isChecked() else self._end_edit.date().toPyDate()
        if end is not None and end < start:
            QMessageBox.warning(self, "日期不对", "结束日期不能早于开始日期。")
            return
        symptoms = [
            key for key, box in self._symptom_boxes.items() if box.isChecked()
        ]
        self.result_record = CycleRecord(
            start=start,
            end=end,
            flow=str(self._flow_combo.currentData() or "medium"),
            symptoms=symptoms,
            notes=self._notes.toPlainText().strip(),
            record_id=self._existing.record_id if self._existing else "",
        )
        self.accept()

    def _delete(self) -> None:
        if self._existing is None:
            return
        box = QMessageBox(self)
        box.setWindowTitle("删除记录")
        box.setText("要删除这条日记记录吗？")
        box.setIcon(QMessageBox.NoIcon)
        delete = box.addButton("删除", QMessageBox.DestructiveRole)
        box.addButton("取消", QMessageBox.RejectRole)
        box.exec_()
        if box.clickedButton() is delete:
            self.deleted = True
            self.accept()


def ask_cycle_intro(parent: Optional[QWidget] = None) -> bool:
    dialog = CycleIntroDialog(parent)
    dialog.exec_()
    return dialog.result_enabled()


__all__ = [
    "CycleIntroDialog",
    "CycleRecordDialog",
    "ask_cycle_intro",
]
