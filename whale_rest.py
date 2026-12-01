# -*- coding: utf-8 -*-
"""
眼睛休息提醒。

规则：
    - 连续处于「有输入」状态满 60 分钟，提醒一次；
    - 键盘/鼠标空闲超过 5 分钟，认为你离开了，重新计时；
    - 提醒后重新计时，不会每分钟都弹。

Windows 下用 GetLastInputInfo 读取全局空闲时间；其他平台没有全局输入检测，
只能按程序运行时间计算。
"""

from __future__ import annotations

import ctypes
import sys
import time
from typing import List, Optional

DEFAULT_INTERVAL_MINUTES = 60
DEFAULT_IDLE_MINUTES = 5

_MESSAGES = (
    "已经连续用屏幕 {minutes} 分钟啦，抬头看看远处，眨眼休息一下吧～",
    "一小时到啦～站起来走两步、喝口水，让眼睛也放个假吧！",
    "小鲸鱼提醒：看看窗外 20 秒，再继续也不迟～",
)

if sys.platform.startswith("win"):
    from ctypes import wintypes

    class _LastInputInfo(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("dwTime", wintypes.DWORD),
        ]

    try:
        _user32 = ctypes.windll.user32
        _kernel32 = ctypes.windll.kernel32
        _user32.GetLastInputInfo.argtypes = [
            ctypes.POINTER(_LastInputInfo)
        ]
        _user32.GetLastInputInfo.restype = wintypes.BOOL
        _kernel32.GetTickCount.argtypes = []
        _kernel32.GetTickCount.restype = wintypes.DWORD
    except Exception:  # noqa: BLE001 - 受限环境里不要拖垮桌宠
        _user32 = None
        _kernel32 = None
else:
    _LastInputInfo = None
    _user32 = None
    _kernel32 = None


def windows_idle_seconds() -> Optional[float]:
    """返回距离上一次键盘/鼠标输入的秒数；非 Windows 或失败返回 None。"""
    if _user32 is None or _kernel32 is None or _LastInputInfo is None:
        return None
    try:
        info = _LastInputInfo()
        info.cbSize = ctypes.sizeof(_LastInputInfo)
        if not _user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        tick = _kernel32.GetTickCount()
        elapsed = (int(tick) - int(info.dwTime)) & 0xFFFFFFFF
        return elapsed / 1000.0
    except Exception:  # noqa: BLE001
        return None


class RestReminder:
    def __init__(
        self,
        settings=None,
        interval_seconds: Optional[float] = None,
        idle_reset_seconds: Optional[float] = None,
    ) -> None:
        self._enabled = True
        self._interval = DEFAULT_INTERVAL_MINUTES * 60.0
        self._idle_reset = DEFAULT_IDLE_MINUTES * 60.0
        self._elapsed = 0.0
        self._last = None  # type: Optional[float]
        self._message_index = 0
        if settings is not None:
            self.configure_from_settings(settings)
        if interval_seconds is not None:
            self._interval = max(1.0, float(interval_seconds))
        if idle_reset_seconds is not None:
            self._idle_reset = max(1.0, float(idle_reset_seconds))

    # ------------------------------------------------------------------
    def configure_from_settings(self, settings) -> None:
        interval = float(
            getattr(settings, "rest_interval_minutes", DEFAULT_INTERVAL_MINUTES)
        )
        idle = float(
            getattr(settings, "rest_idle_minutes", DEFAULT_IDLE_MINUTES)
        )
        self.configure(
            enabled=bool(getattr(settings, "rest_reminder", True)),
            interval_minutes=interval,
            idle_minutes=idle,
        )

    def configure(
        self,
        enabled: bool = True,
        interval_minutes: float = DEFAULT_INTERVAL_MINUTES,
        idle_minutes: float = DEFAULT_IDLE_MINUTES,
    ) -> None:
        self._enabled = bool(enabled)
        self._interval = max(60.0, float(interval_minutes) * 60.0)
        self._idle_reset = max(60.0, float(idle_minutes) * 60.0)
        if not self._enabled:
            self._elapsed = 0.0
            self._last = None

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def elapsed_seconds(self) -> float:
        return self._elapsed

    @property
    def interval_seconds(self) -> float:
        return self._interval

    @property
    def remaining_seconds(self) -> float:
        return max(0.0, self._interval - self._elapsed)

    # ------------------------------------------------------------------
    def update(self, now: float, idle_seconds: Optional[float] = None) -> Optional[str]:
        """
        每次界面 tick 调一次。

        idle_seconds 为 None 表示当前平台无法检测空闲，按运行时间计算。
        返回要显示的提醒文案；没有提醒返回 None。
        """
        if not self._enabled:
            self._last = now
            return None
        if self._last is None:
            self._last = now
            return None

        delta = float(now) - float(self._last)
        self._last = float(now)
        if delta <= 0:
            if delta < -1.0:
                self._elapsed = 0.0
            return None

        # 程序被挂起/休眠后不要一次补记很长时间
        delta = min(delta, 5.0)

        if idle_seconds is not None and idle_seconds >= self._idle_reset:
            self._elapsed = 0.0
            return None

        self._elapsed += delta
        if self._elapsed < self._interval:
            return None
        self._elapsed = 0.0
        return self._next_message()

    def _next_message(self) -> str:
        minutes = max(1, int(round(self._interval / 60.0)))
        template = _MESSAGES[self._message_index % len(_MESSAGES)]
        self._message_index += 1
        return template.format(minutes=minutes)

    def reset(self) -> None:
        self._elapsed = 0.0
        self._last = time.monotonic()


DEFAULT_WATER_MINUTES = 90
_WATER_MESSAGES = (
    "喝水时间到啦～去倒杯温水，小口喝几口吧～",
    "补充水分时间～别等渴了才喝，喝几口再继续吧～",
    "小鲸鱼提醒：水杯该续上啦，喝几口温水再忙～",
)


class WaterReminder(RestReminder):
    """喝水提醒：默认每 90 分钟一次，空闲 5 分钟重新计时。"""

    def __init__(self, settings=None) -> None:
        super().__init__()
        if settings is not None:
            self.configure_from_settings(settings)
        else:
            self.configure(
                interval_minutes=DEFAULT_WATER_MINUTES,
                idle_minutes=DEFAULT_IDLE_MINUTES,
            )

    def configure_from_settings(self, settings) -> None:
        self.configure(
            enabled=bool(getattr(settings, "water_reminder", True)),
            interval_minutes=float(
                getattr(settings, "water_interval_minutes", DEFAULT_WATER_MINUTES)
            ),
            idle_minutes=float(
                getattr(settings, "rest_idle_minutes", DEFAULT_IDLE_MINUTES)
            ),
        )

    def _next_message(self) -> str:
        template = _WATER_MESSAGES[self._message_index % len(_WATER_MESSAGES)]
        self._message_index += 1
        return template


__all__ = [
    "DEFAULT_IDLE_MINUTES",
    "DEFAULT_INTERVAL_MINUTES",
    "DEFAULT_WATER_MINUTES",
    "RestReminder",
    "WaterReminder",
    "windows_idle_seconds",
]
