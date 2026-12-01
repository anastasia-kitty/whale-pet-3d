# -*- coding: utf-8 -*-
"""
日程的数据层：按日期保存上午 / 下午 / 晚上三格计划。

文件位置和聊天记录一样在 data 目录下：
    data/schedules.json

结构：
    {
      "2026-12-01": {
        "morning": "写数学作业",
        "afternoon": "整理错题",
        "evening": "看一会儿 Python"
      }
    }
"""

from __future__ import annotations

import datetime as _datetime
from pathlib import Path
from typing import Dict, NamedTuple, Optional

from whale_config import data_dir, read_json, write_json_atomic

SLOTS = (
    ("morning", "上午"),
    ("afternoon", "下午"),
    ("evening", "晚上"),
)
SLOT_KEYS = tuple(key for key, _label in SLOTS)
SLOT_LABELS = dict(SLOTS)
WEEKDAY_NAMES = "一二三四五六日"
BUBBLE_MAX_CHARS = 60


class Period(NamedTuple):
    day: _datetime.date
    slot: str
    label: str


def current_period(now: Optional[_datetime.datetime] = None) -> Optional[Period]:
    """
    当前处于哪个计划时段。

    06:00-12:00 上午，12:00-18:00 下午，18:00-24:00 晚上；
    00:00-06:00 不返回（不弹日程气泡）。
    """
    moment = now or _datetime.datetime.now()
    current = moment.time()
    if _datetime.time(6, 0) <= current < _datetime.time(12, 0):
        return Period(moment.date(), "morning", "上午")
    if _datetime.time(12, 0) <= current < _datetime.time(18, 0):
        return Period(moment.date(), "afternoon", "下午")
    if current >= _datetime.time(18, 0):
        return Period(moment.date(), "evening", "晚上")
    return None


def period_key(period: Optional[Period]) -> Optional[tuple]:
    if period is None:
        return None
    return (period.day.isoformat(), period.slot)


def _clean_slot(text: str) -> str:
    return (text or "").strip()


def _flatten(text: str) -> str:
    parts = [line.strip() for line in text.splitlines() if line.strip()]
    return "；".join(parts)


class ScheduleStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path is not None else data_dir() / "schedules.json"
        self._days = {}  # type: Dict[str, Dict[str, str]]
        self.load()

    # ------------------------------------------------------------------
    def load(self) -> None:
        raw = read_json(self.path, {})
        self._days = {}
        if not isinstance(raw, dict):
            return
        for key, value in raw.items():
            if not isinstance(key, str) or not isinstance(value, dict):
                continue
            try:
                _datetime.date.fromisoformat(key)
            except ValueError:
                continue
            slots = {}
            for slot in SLOT_KEYS:
                text = value.get(slot)
                if isinstance(text, str) and text.strip():
                    slots[slot] = text.strip()
            if slots:
                self._days[key] = slots

    def save(self) -> None:
        write_json_atomic(self.path, self._days)

    # ------------------------------------------------------------------
    def get(self, day: _datetime.date) -> Dict[str, str]:
        stored = self._days.get(day.isoformat(), {})
        return {slot: stored.get(slot, "") for slot in SLOT_KEYS}

    def set(self, day: _datetime.date, values: Dict[str, str]) -> None:
        slots = {}
        for slot in SLOT_KEYS:
            text = _clean_slot(values.get(slot, ""))
            if text:
                slots[slot] = text
        if slots:
            self._days[day.isoformat()] = slots
        else:
            self._days.pop(day.isoformat(), None)
        self.save()

    def has_plan(self, day: _datetime.date) -> bool:
        return bool(self._days.get(day.isoformat()))

    def bubble_text(self, period: Period) -> Optional[str]:
        text = _flatten(self.get(period.day).get(period.slot, ""))
        if not text:
            return None
        if len(text) > BUBBLE_MAX_CHARS:
            text = text[:BUBBLE_MAX_CHARS].rstrip() + "…"
        weekday = WEEKDAY_NAMES[period.day.weekday()]
        return (
            "%d 月 %d 日（周%s）%s啦～\n按计划：%s"
            % (period.day.month, period.day.day, weekday, period.label, text)
        )


__all__ = [
    "BUBBLE_MAX_CHARS",
    "Period",
    "SLOTS",
    "SLOT_KEYS",
    "SLOT_LABELS",
    "ScheduleStore",
    "WEEKDAY_NAMES",
    "current_period",
    "period_key",
]
