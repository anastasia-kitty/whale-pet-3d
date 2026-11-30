# -*- coding: utf-8 -*-
"""峰谷时段和提醒逻辑测试。"""

from __future__ import annotations

import sys
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from whale_price import (  # noqa: E402
    BEIJING,
    PriceReminder,
    format_remaining,
    is_peak,
    next_transition,
)


def at(year: int, month: int, day: int, hour: int, minute: int = 0, second: int = 0):
    return datetime(year, month, day, hour, minute, second, tzinfo=BEIJING)


class PriceScheduleTests(unittest.TestCase):
    def test_peak_ranges(self) -> None:
        self.assertTrue(is_peak(at(2026, 11, 30, 9, 0)))     # 周一 09:00
        self.assertTrue(is_peak(at(2026, 11, 30, 11, 59)))
        self.assertFalse(is_peak(at(2026, 11, 30, 12, 0)))
        self.assertTrue(is_peak(at(2026, 11, 30, 14, 0)))
        self.assertFalse(is_peak(at(2026, 11, 30, 18, 0)))

    def test_weekend_and_holiday_are_off_peak(self) -> None:
        self.assertFalse(is_peak(at(2026, 11, 28, 10, 0)))  # 周六
        self.assertFalse(is_peak(at(2026, 10, 1, 10, 0)))   # 国庆，周四

    def test_next_transition(self) -> None:
        cases = (
            (at(2026, 11, 30, 8, 0), at(2026, 11, 30, 9, 0), "peak_start"),
            (at(2026, 11, 30, 9, 30), at(2026, 11, 30, 12, 0), "peak_end"),
            (at(2026, 11, 30, 12, 30), at(2026, 11, 30, 14, 0), "peak_start"),
            (at(2026, 11, 30, 15, 0), at(2026, 11, 30, 18, 0), "peak_end"),
            (at(2026, 11, 30, 19, 0), at(2026, 12, 1, 9, 0), "peak_start"),
        )
        for now, expected_at, expected_kind in cases:
            event_at, kind = next_transition(now)
            self.assertEqual(event_at, expected_at)
            self.assertEqual(kind, expected_kind)

    def test_friday_evening_goes_to_monday(self) -> None:
        event_at, kind = next_transition(at(2026, 12, 4, 19, 0))
        self.assertEqual(event_at, at(2026, 12, 7, 9, 0))
        self.assertEqual(kind, "peak_start")

    def test_holiday_goes_to_next_workday(self) -> None:
        event_at, kind = next_transition(at(2026, 10, 1, 8, 0))
        self.assertEqual(event_at, at(2026, 10, 8, 9, 0))
        self.assertEqual(kind, "peak_start")

    def test_format_remaining(self) -> None:
        self.assertEqual(format_remaining(3600), "1 小时")
        self.assertEqual(format_remaining(1800), "30 分钟")
        self.assertEqual(format_remaining(5400), "1 小时 30 分钟")


class PriceReminderTests(unittest.TestCase):
    def test_peak_reminder_once_then_spin(self) -> None:
        reminder = PriceReminder()
        update = reminder.update(at(2026, 11, 30, 8, 0))
        self.assertIn("峰价", update.message or "")
        self.assertIn("1 小时", update.message or "")
        self.assertFalse(update.spin)

        again = reminder.update(at(2026, 11, 30, 8, 0, 1))
        self.assertIsNone(again.message)
        self.assertFalse(again.spin)

        start = reminder.update(at(2026, 11, 30, 9, 0, 1))
        self.assertTrue(start.spin)
        self.assertIsNone(start.message)

        after = reminder.update(at(2026, 11, 30, 9, 0, 2))
        self.assertFalse(after.spin)

    def test_valley_reminder_and_spin(self) -> None:
        reminder = PriceReminder()
        update = reminder.update(at(2026, 11, 30, 11, 0))
        self.assertIn("谷价", update.message or "")
        self.assertFalse(update.spin)

        valley = reminder.update(at(2026, 11, 30, 12, 0, 1))
        self.assertTrue(valley.spin)

    def test_second_peak_cycle(self) -> None:
        reminder = PriceReminder()
        peak = reminder.update(at(2026, 11, 30, 13, 0))
        self.assertIn("峰价", peak.message or "")
        self.assertTrue(reminder.update(at(2026, 11, 30, 14, 0, 1)).spin)

        valley = reminder.update(at(2026, 11, 30, 17, 0))
        self.assertIn("谷价", valley.message or "")
        self.assertTrue(reminder.update(at(2026, 11, 30, 18, 0, 1)).spin)

    def test_weekend_reminds_for_monday(self) -> None:
        reminder = PriceReminder()
        weekend = reminder.update(at(2026, 11, 28, 20, 0))
        self.assertIsNone(weekend.message)
        self.assertFalse(weekend.spin)

        monday = reminder.update(at(2026, 11, 30, 8, 0))
        self.assertIn("峰价", monday.message or "")
        self.assertTrue(reminder.update(at(2026, 11, 30, 9, 0, 1)).spin)

    def test_holiday_is_silent(self) -> None:
        reminder = PriceReminder()
        update = reminder.update(at(2026, 10, 1, 8, 0))
        self.assertIsNone(update.message)
        self.assertFalse(update.spin)

    def test_disabled_setting_silences_everything(self) -> None:
        reminder = PriceReminder(SimpleNamespace(price_reminder=False))
        self.assertFalse(reminder.enabled)
        morning = reminder.update(at(2026, 11, 30, 8, 0))
        self.assertFalse(morning)
        switch = reminder.update(at(2026, 11, 30, 9, 0, 1))
        self.assertFalse(switch)


if __name__ == "__main__":
    unittest.main()
