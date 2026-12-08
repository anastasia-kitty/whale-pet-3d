# -*- coding: utf-8 -*-
"""小金库的每周输入弹窗。"""

from __future__ import annotations

import datetime
from typing import Optional

from PyQt5.QtCore import QLocale, Qt
from PyQt5.QtGui import QDoubleValidator
from PyQt5.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from whale_chat import INK, INK_SOFT, MUTED, SHADOW, ui_font
from whale_cycle_dialog import _FramelessDialog, _ghost_button, _primary_button
from whale_savings import format_amount


class SavingsPromptDialog(_FramelessDialog):
    def __init__(
        self,
        parent: Optional[QWidget],
        week: datetime.date,
        last_record: Optional[datetime.date],
        amount: Optional[float] = None,
        edit_mode: bool = False,
    ) -> None:
        super().__init__(parent, 430, 315)
        self.week = week
        self.amount = None  # type: Optional[float]
        self.deleted = False
        self._edit_mode = edit_mode
        self._build_ui(week, last_record, amount)
        self._center_on_parent()

    def _build_ui(
        self,
        week: datetime.date,
        last_record: Optional[datetime.date],
        amount: Optional[float],
    ) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            SHADOW + 22, SHADOW + 18, SHADOW + 22, SHADOW + 18
        )
        layout.setSpacing(8)

        if self._edit_mode:
            title_text = "修改这一周" if amount is not None else "补记这一周"
        else:
            title_text = "这周存了多少呀？"
        title = QLabel(title_text, self)
        title.setFont(ui_font(13, bold=True))
        title.setStyleSheet("color:%s;" % INK)
        layout.addWidget(title)

        start = week - datetime.timedelta(days=6)
        range_label = QLabel(
            "%d 月 %d 日 – %d 月 %d 日（周日）"
            % (start.month, start.day, week.month, week.day),
            self,
        )
        range_label.setFont(ui_font(9))
        range_label.setStyleSheet("color:%s;" % INK_SOFT)
        layout.addWidget(range_label)

        if self._edit_mode and amount is not None:
            last_text = "修改这一周的记录，改完点保存。"
        elif last_record is None:
            last_text = "还没有记录过，这是第一周。"
        else:
            last_text = "上次记录：%d 月 %d 日" % (
                last_record.month,
                last_record.day,
            )
        last_label = QLabel(last_text, self)
        last_label.setFont(ui_font(8))
        last_label.setStyleSheet("color:%s;" % MUTED)
        layout.addWidget(last_label)

        input_row = QHBoxLayout()
        input_row.setSpacing(8)
        prefix = QLabel("¥", self)
        prefix.setFont(ui_font(16, bold=True))
        prefix.setStyleSheet("color:#2F8F6B;")
        input_row.addWidget(prefix)
        self._amount_edit = QLineEdit(self)
        self._amount_edit.setFont(ui_font(14, bold=True))
        self._amount_edit.setPlaceholderText("0.00")
        self._amount_edit.setFixedHeight(42)
        validator = QDoubleValidator(0.0, 999999.0, 2, self)
        validator.setNotation(QDoubleValidator.StandardNotation)
        validator.setLocale(QLocale(QLocale.Chinese, QLocale.China))
        self._amount_edit.setValidator(validator)
        if amount is not None:
            self._amount_edit.setText(format_amount(amount))
        self._amount_edit.setStyleSheet(
            """
            QLineEdit {
                background:#F3FBF7; border:1px solid #CDEBDD; border-radius:9px;
                padding:6px 10px; color:#245C47;
                selection-background-color:#BFE8D6;
            }
            QLineEdit:focus { background:#FFFFFF; border-color:#8FD3B8; }
            """
        )
        input_row.addWidget(self._amount_edit, 1)
        layout.addLayout(input_row)

        hint = QLabel("只记数字就好，比如 75 或 75.50。", self)
        hint.setFont(ui_font(8))
        hint.setStyleSheet("color:%s;" % MUTED)
        layout.addWidget(hint)

        layout.addStretch(1)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        if self._edit_mode and amount is not None:
            delete = _ghost_button("删除记录", self)
            delete.clicked.connect(self._delete)
            buttons.addWidget(delete)
        buttons.addStretch(1)
        later = _ghost_button("取消" if self._edit_mode else "稍后", self)
        later.clicked.connect(self.reject)
        buttons.addWidget(later)
        zero = _ghost_button("这周没存", self)
        zero.clicked.connect(self._save_zero)
        buttons.addWidget(zero)
        save = _primary_button("保存" if self._edit_mode else "存好了", self)
        save.clicked.connect(self._save_amount)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    def _save_zero(self) -> None:
        self.amount = 0.0
        self.accept()

    def _save_amount(self) -> None:
        text = self._amount_edit.text().strip()
        if not text:
            QMessageBox.warning(self, "还差一点", "填一个金额，或者点「这周没存」。")
            return
        try:
            value = round(float(text), 2)
        except ValueError:
            QMessageBox.warning(self, "金额不对", "请填一个数字，比如 75。")
            return
        if value < 0:
            QMessageBox.warning(self, "金额不对", "金额不能是负数。")
            return
        self.amount = value
        self.accept()

    def _delete(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle("删除记录")
        box.setText("要删除这一周的小金库记录吗？")
        box.setIcon(QMessageBox.NoIcon)
        delete = box.addButton("删除", QMessageBox.DestructiveRole)
        box.addButton("取消", QMessageBox.RejectRole)
        box.exec_()
        if box.clickedButton() is delete:
            self.deleted = True
            self.accept()


__all__ = ["SavingsPromptDialog"]
