# -*- coding: utf-8 -*-
"""
DeepSeek 峰谷时段提醒。

DeepSeek 的计费规则（以官方价格页为准）：
    北京时间周一至周五，09:00-12:00、14:00-18:00 为高峰时段；
    其余时间（含周末、中国法定节假日）为空闲时段，价格约为高峰的一半。

提醒逻辑：
    - 高峰/空闲切换前 60 分钟，冒泡提示「距离峰价/谷价还有多久」；
    - 切换发生的瞬间，小鲸鱼转一圈；
    - 周末和法定节假日按谷价处理，不提醒也不转圈。

2026 年节假日取自国务院办公厅 2026 年放假安排；2027 年安排公布后需要更新
HOLIDAYS_2026（或换成当年的日期集合）。
"""

from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional, Tuple

BEIJING = timezone(timedelta(hours=8))

PEAK_RANGES = (
    (time(9, 0), time(12, 0)),
    (time(14, 0), time(18, 0)),
)

_D9 = time(9, 0)
_D12 = time(12, 0)
_D14 = time(14, 0)
_D18 = time(18, 0)


def _days(start: date, count: int):
    return {start + timedelta(days=index) for index in range(count)}


# 国务院办公厅关于 2026 年部分节假日安排的通知
# https://www.gov.cn/zhengce/zhengceku/202511/content_7047091.htm
HOLIDAYS_2026 = frozenset(
    _days(date(2026, 1, 1), 3)       # 元旦 1/1 - 1/3
    | _days(date(2026, 2, 15), 9)    # 春节 2/15 - 2/23
    | _days(date(2026, 4, 4), 3)     # 清明 4/4 - 4/6
    | _days(date(2026, 5, 1), 5)     # 劳动节 5/1 - 5/5
    | _days(date(2026, 6, 19), 3)    # 端午 6/19 - 6/21
    | _days(date(2026, 9, 25), 3)    # 中秋 9/25 - 9/27
    | _days(date(2026, 10, 1), 7)    # 国庆 10/1 - 10/7
)

HOLIDAYS = HOLIDAYS_2026


def _to_beijing(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=BEIJING)
    return value.astimezone(BEIJING)


def is_workday(day: date) -> bool:
    """周一至周五且不是法定节假日（调休上班的周末仍按周末算）。"""
    return day.weekday() < 5 and day not in HOLIDAYS


def is_peak(value: datetime) -> bool:
    local = _to_beijing(value)
    if not is_workday(local.date()):
        return False
    current = local.time()
    return any(start <= current < end for start, end in PEAK_RANGES)


def _at(value: datetime, hour: int) -> datetime:
    return value.replace(hour=hour, minute=0, second=0, microsecond=0)


def next_transition(value: datetime) -> Tuple[datetime, str]:
    """返回下一个峰谷切换时间，以及类型 peak_start / peak_end。"""
    local = _to_beijing(value)
    current = local.time()
    day = local.date()

    if is_peak(local):
        end_hour = 12 if current < _D12 else 18
        return _at(local, end_hour), "peak_end"

    if is_workday(day):
        if current < _D9:
            return _at(local, 9), "peak_start"
        if _D12 <= current < _D14:
            return _at(local, 14), "peak_start"

    next_day = day + timedelta(days=1)
    while not is_workday(next_day):
        next_day += timedelta(days=1)
    return datetime.combine(next_day, _D9, tzinfo=BEIJING), "peak_start"


def _recent_transition(local: datetime, peak: bool) -> Optional[datetime]:
    """刚刚跨过的那个切换点；用于判断要不要转圈。"""
    current = local.time()
    if peak:
        if current < _D12:
            return _at(local, 9)
        return _at(local, 14)
    if current >= _D18:
        return _at(local, 18)
    if _D12 <= current < _D14:
        return _at(local, 12)
    return None


def format_remaining(seconds: float) -> str:
    minutes = max(1, int(math.ceil(seconds / 60.0)))
    if minutes >= 60 and minutes % 60 == 0:
        return "%d 小时" % (minutes // 60)
    if minutes > 60:
        return "%d 小时 %d 分钟" % (minutes // 60, minutes % 60)
    return "%d 分钟" % minutes


def _reminder_text(kind: str, seconds: float) -> str:
    remaining = format_remaining(seconds)
    if kind == "peak_start":
        return (
            "距离峰价还有 %s，能挪的任务可以先放一放，谷价更省钱哦～"
            % remaining
        )
    return "距离谷价还有 %s，再坚持一下，马上就到便宜时段啦～" % remaining


class PriceUpdate:
    def __init__(self) -> None:
        self.message = None  # type: Optional[str]
        self.spin = False

    def __bool__(self) -> bool:
        return bool(self.message or self.spin)


class PriceReminder:
    def __init__(self, settings=None, advance_minutes: int = 60) -> None:
        self._advance = max(1, int(advance_minutes)) * 60
        self._enabled = True
        self._last_peak = None  # type: Optional[bool]
        self._reminded_key = None  # type: Optional[Tuple[str, str]]
        if settings is not None:
            self.configure_from_settings(settings)

    @property
    def enabled(self) -> bool:
        return self._enabled

    def configure_from_settings(self, settings) -> None:
        new_enabled = bool(getattr(settings, "price_reminder", True))
        if not new_enabled or not self._enabled:
            # 关闭或重新打开时重置状态，避免恢复时补转一圈
            self._last_peak = None
            self._reminded_key = None
        self._enabled = new_enabled

    def update(self, now: Optional[datetime] = None) -> PriceUpdate:
        result = PriceUpdate()
        if not self._enabled:
            return result

        local = _to_beijing(now or datetime.now(BEIJING))
        peak = is_peak(local)

        if self._last_peak is None:
            self._last_peak = peak
        elif peak != self._last_peak:
            transition = _recent_transition(local, peak)
            if transition is not None:
                elapsed = (local - transition).total_seconds()
                if 0 <= elapsed <= 120:
                    result.spin = True
            self._last_peak = peak

        event_at, kind = next_transition(local)
        remaining = (event_at - local).total_seconds()
        key = (event_at.isoformat(), kind)
        if 0 < remaining <= self._advance and self._reminded_key != key:
            self._reminded_key = key
            result.message = _reminder_text(kind, remaining)
        return result


__all__ = [
    "BEIJING",
    "HOLIDAYS",
    "HOLIDAYS_2026",
    "PEAK_RANGES",
    "PriceReminder",
    "PriceUpdate",
    "format_remaining",
    "is_peak",
    "is_workday",
    "next_transition",
]
