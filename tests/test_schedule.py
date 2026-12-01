# -*- coding: utf-8 -*-
"""日程数据层测试。"""

from __future__ import annotations

import datetime
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from whale_schedule import (  # noqa: E402
    BUBBLE_MAX_CHARS,
    Period,
    ScheduleStore,
    current_period,
    period_key,
)


class PeriodTests(unittest.TestCase):
    def test_period_boundaries(self) -> None:
        self.assertIsNone(current_period(datetime.datetime(2026, 12, 1, 5, 59)))
        self.assertEqual(
            current_period(datetime.datetime(2026, 12, 1, 6, 0)).label,
            "上午",
        )
        self.assertEqual(
            current_period(datetime.datetime(2026, 12, 1, 12, 0)).label,
            "下午",
        )
        self.assertEqual(
            current_period(datetime.datetime(2026, 12, 1, 18, 0)).label,
            "晚上",
        )
        self.assertEqual(
            current_period(datetime.datetime(2026, 12, 1, 23, 59)).label,
            "晚上",
        )

    def test_period_key_contains_date_and_slot(self) -> None:
        period = current_period(datetime.datetime(2026, 12, 1, 15, 0))
        self.assertEqual(period_key(period), ("2026-12-01", "afternoon"))
        self.assertIsNone(period_key(None))


class ScheduleStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "schedules.json"
        self.store = ScheduleStore(self.path)
        self.day = datetime.date(2026, 12, 1)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_set_get_and_reload(self) -> None:
        self.store.set(
            self.day,
            {
                "morning": "写数学作业",
                "afternoon": "整理错题",
                "evening": "",
            },
        )
        self.assertTrue(self.store.has_plan(self.day))
        plan = self.store.get(self.day)
        self.assertEqual(plan["morning"], "写数学作业")
        self.assertEqual(plan["afternoon"], "整理错题")
        self.assertEqual(plan["evening"], "")

        reopened = ScheduleStore(self.path)
        self.assertEqual(reopened.get(self.day)["morning"], "写数学作业")

    def test_clearing_removes_day(self) -> None:
        self.store.set(self.day, {"morning": "写作业"})
        self.store.set(
            self.day, {"morning": "", "afternoon": "", "evening": ""}
        )
        self.assertFalse(self.store.has_plan(self.day))

    def test_bubble_text_and_truncation(self) -> None:
        self.store.set(
            self.day,
            {"afternoon": "整理错题\n背单词"},
        )
        period = Period(self.day, "afternoon", "下午")
        text = self.store.bubble_text(period)
        self.assertIn("12 月 1 日", text or "")
        self.assertIn("下午", text or "")
        self.assertIn("整理错题", text or "")
        self.assertIn("背单词", text or "")

        self.store.set(self.day, {"afternoon": "很长的计划" * 30})
        long_text = self.store.bubble_text(period)
        self.assertIsNotNone(long_text)
        assert long_text is not None
        self.assertIn("…", long_text)
        self.assertLessEqual(len(long_text), BUBBLE_MAX_CHARS + 30)

    def test_empty_slot_has_no_bubble(self) -> None:
        period = Period(self.day, "morning", "上午")
        self.assertIsNone(self.store.bubble_text(period))


if __name__ == "__main__":
    unittest.main()
