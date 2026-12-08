# -*- coding: utf-8 -*-
"""小金库：每周储蓄记录（本机 DPAPI 加密）。"""

from __future__ import annotations

import datetime
import json
from pathlib import Path
from typing import Dict, List, Optional

import whale_secret
from whale_config import data_dir, read_json, write_json_atomic

WEEKDAY_SUNDAY = 6
REMINDER_HOUR = 20


class SavingsStorageError(Exception):
    """无法安全保存小金库数据时抛出。"""


def week_ending(day: datetime.date) -> datetime.date:
    """返回 day 所在周的周日（周一为一周开始，周日为结束）。"""
    return day + datetime.timedelta(days=(6 - day.weekday()) % 7)


def reminder_due_week(now: datetime.datetime) -> datetime.date:
    """
    当前应该提醒/补记的那一周（用该周周日表示）。

    周日 20:00 之前，提醒上一周；20:00 之后提醒本周；
    周一到周六，提醒刚刚过去的周日。
    """
    sunday = now.date() - datetime.timedelta(
        days=(now.weekday() + 1) % 7
    )
    if now.weekday() == WEEKDAY_SUNDAY and now.time() < datetime.time(REMINDER_HOUR, 0):
        sunday -= datetime.timedelta(days=7)
    return sunday


def format_amount(value: float) -> str:
    if abs(value - round(value)) < 0.005:
        return "%d" % int(round(value))
    return "%.2f" % value


class SavingsStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path is not None else data_dir() / "savings.enc"
        self.load_error = False
        self._weeks = {}  # type: Dict[datetime.date, float]
        self.load()

    # ------------------------------------------------------------------
    def load(self) -> None:
        self._weeks = {}
        self.load_error = False
        raw = read_json(self.path, None)
        if not isinstance(raw, dict):
            return
        token = raw.get("enc")
        if not isinstance(token, str) or not token:
            return
        clear = whale_secret.unprotect(token)
        if clear is None:
            self.load_error = True
            return
        try:
            payload = json.loads(clear)
        except ValueError:
            self.load_error = True
            return
        if not isinstance(payload, dict):
            self.load_error = True
            return
        weeks = payload.get("weeks")
        if not isinstance(weeks, dict):
            return
        for key, value in weeks.items():
            try:
                day = datetime.date.fromisoformat(str(key))
                amount = round(float(value), 2)
            except (ValueError, TypeError):
                continue
            if amount >= 0:
                self._weeks[week_ending(day)] = amount

    def save(self) -> None:
        if not whale_secret.available():
            raise SavingsStorageError(
                "当前系统不支持 DPAPI，小金库无法安全加密保存。"
            )
        payload = {
            "version": 1,
            "weeks": {
                day.isoformat(): amount
                for day, amount in sorted(self._weeks.items())
            },
        }
        token = whale_secret.protect(
            json.dumps(payload, ensure_ascii=False)
        )
        if not token:
            raise SavingsStorageError("小金库数据加密失败，请检查系统权限。")
        write_json_atomic(self.path, {"enc": token})

    # ------------------------------------------------------------------
    def has_week(self, day: datetime.date) -> bool:
        return week_ending(day) in self._weeks

    def amount_for(self, day: datetime.date) -> Optional[float]:
        return self._weeks.get(week_ending(day))

    def set_week(self, day: datetime.date, amount: float) -> None:
        value = round(float(amount), 2)
        if value < 0:
            raise ValueError("金额不能是负数")
        self._weeks[week_ending(day)] = value
        self.save()

    def delete_week(self, day: datetime.date) -> None:
        self._weeks.pop(week_ending(day), None)
        self.save()

    def weeks(self) -> List[datetime.date]:
        return sorted(self._weeks)

    def last_record_date(self) -> Optional[datetime.date]:
        if not self._weeks:
            return None
        return max(self._weeks)

    def month_total(self, year: int, month: int) -> float:
        return round(
            sum(
                amount
                for day, amount in self._weeks.items()
                if day.year == year and day.month == month
            ),
            2,
        )

    def month_records(self, year: int, month: int) -> Dict[datetime.date, float]:
        return {
            day: amount
            for day, amount in sorted(self._weeks.items())
            if day.year == year and day.month == month
        }

    def reminder_week(self, now: datetime.datetime) -> Optional[datetime.date]:
        """需要提醒的周日；已经记过则返回 None。"""
        due = reminder_due_week(now)
        return None if self.has_week(due) else due


__all__ = [
    "SavingsStorageError",
    "SavingsStore",
    "format_amount",
    "reminder_due_week",
    "week_ending",
]
