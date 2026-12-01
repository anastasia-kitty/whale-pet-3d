# -*- coding: utf-8 -*-
"""眼睛休息提醒的纯逻辑测试。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from whale_rest import RestReminder, WaterReminder  # noqa: E402


class RestReminderTests(unittest.TestCase):
    def test_fires_after_interval_then_resets(self) -> None:
        reminder = RestReminder(interval_seconds=10, idle_reset_seconds=5)
        self.assertIsNone(reminder.update(0.0, 0.0))
        for second in range(1, 10):
            self.assertIsNone(reminder.update(float(second), 0.0))
        message = reminder.update(10.1, 0.0)
        self.assertIsNotNone(message)
        assert message is not None
        self.assertIn("1 分钟", message)
        self.assertIsNone(reminder.update(10.2, 0.0))

    def test_long_idle_resets_timer(self) -> None:
        reminder = RestReminder(interval_seconds=10, idle_reset_seconds=5)
        reminder.update(0.0, 0.0)
        reminder.update(6.0, 0.0)
        self.assertIsNone(reminder.update(20.0, 10.0))  # 离开超过阈值，清零
        self.assertIsNone(reminder.update(25.0, 0.0))
        message = reminder.update(30.2, 0.0)
        self.assertIsNotNone(message)

    def test_unknown_idle_counts_wall_time(self) -> None:
        reminder = RestReminder(interval_seconds=10, idle_reset_seconds=5)
        reminder.update(0.0, None)
        for second in range(1, 10):
            self.assertIsNone(reminder.update(float(second), None))
        self.assertIsNotNone(reminder.update(10.1, None))

    def test_disabled_does_not_fire(self) -> None:
        reminder = RestReminder(interval_seconds=10, idle_reset_seconds=5)
        reminder.configure(enabled=False)
        self.assertIsNone(reminder.update(1.0, 0.0))
        self.assertIsNone(reminder.update(100.0, 0.0))
        self.assertEqual(reminder.elapsed_seconds, 0.0)

    def test_settings_toggle_is_respected(self) -> None:
        settings = SimpleNamespace(
            rest_reminder=False,
            rest_interval_minutes=60,
            rest_idle_minutes=5,
        )
        reminder = RestReminder(settings)
        self.assertFalse(reminder.enabled)
        self.assertEqual(reminder.interval_seconds, 3600.0)

    def test_sleep_jump_is_not_counted_in_full(self) -> None:
        reminder = RestReminder(interval_seconds=60, idle_reset_seconds=5)
        reminder.update(0.0, 0.0)
        # 模拟挂起 100 秒后才恢复，一次最多只补记 5 秒
        self.assertIsNone(reminder.update(100.0, 0.0))
        self.assertLessEqual(reminder.elapsed_seconds, 5.0)

    def test_water_reminder_defaults_to_90_minutes(self) -> None:
        reminder = WaterReminder()
        self.assertTrue(reminder.enabled)
        self.assertEqual(reminder.interval_seconds, 90 * 60)

    def test_water_reminder_fires_and_can_be_disabled(self) -> None:
        settings = SimpleNamespace(
            water_reminder=True,
            water_interval_minutes=90,
            rest_idle_minutes=5,
        )
        reminder = WaterReminder(settings)
        reminder._last = 0.0
        reminder._elapsed = reminder.interval_seconds - 0.1
        message = reminder.update(0.2, 0.0)
        self.assertIn("喝水", message or "")

        settings.water_reminder = False
        reminder.configure_from_settings(settings)
        self.assertFalse(reminder.enabled)
        self.assertIsNone(reminder.update(99999.0, 0.0))


if __name__ == "__main__":
    unittest.main()
