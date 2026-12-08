# -*- coding: utf-8 -*-
"""小金库数据与周日提醒时间测试。"""

from __future__ import annotations

import datetime
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import whale_secret  # noqa: E402
from whale_savings import (  # noqa: E402
    SavingsStore,
    reminder_due_week,
    week_ending,
)


class WeekEndingTests(unittest.TestCase):
    def test_sunday_is_week_end(self) -> None:
        for day in (
            datetime.date(2026, 12, 1),
            datetime.date(2026, 12, 2),
            datetime.date(2026, 12, 6),
        ):
            self.assertEqual(week_ending(day), datetime.date(2026, 12, 6))

    def test_reminder_waits_until_sunday_eight(self) -> None:
        before = datetime.datetime(2026, 12, 6, 19, 59)
        after = datetime.datetime(2026, 12, 6, 20, 0)
        self.assertEqual(reminder_due_week(before), datetime.date(2026, 11, 29))
        self.assertEqual(reminder_due_week(after), datetime.date(2026, 12, 6))

    def test_weekday_points_to_last_sunday(self) -> None:
        monday = datetime.datetime(2026, 12, 7, 9, 0)
        self.assertEqual(reminder_due_week(monday), datetime.date(2026, 12, 6))


class SavingsStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "savings.enc"
        self.store = SavingsStore(self.path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    @unittest.skipUnless(whale_secret.available(), "Windows DPAPI not available")
    def test_encrypted_round_trip(self) -> None:
        sunday = datetime.date(2026, 12, 6)
        self.store.set_week(sunday, 75.5)
        raw_text = self.path.read_text(encoding="utf-8")
        self.assertNotIn("2026-12-06", raw_text)
        self.assertNotIn("75.5", raw_text)

        reopened = SavingsStore(self.path)
        self.assertEqual(reopened.amount_for(sunday), 75.5)
        self.assertEqual(reopened.last_record_date(), sunday)

    def test_normalizes_weekday_to_sunday(self) -> None:
        wednesday = datetime.date(2026, 12, 2)
        sunday = datetime.date(2026, 12, 6)
        self.store._weeks = {sunday: 80.0}
        self.assertTrue(self.store.has_week(wednesday))
        self.assertEqual(self.store.amount_for(wednesday), 80.0)

    def test_month_total_and_reminder(self) -> None:
        sunday = datetime.date(2026, 12, 6)
        self.store._weeks = {sunday: 80.0}
        self.assertEqual(self.store.month_total(2026, 12), 80.0)
        self.assertIsNone(
            self.store.reminder_week(datetime.datetime(2026, 12, 8, 9, 0))
        )
        self.assertEqual(
            self.store.reminder_week(datetime.datetime(2026, 12, 14, 9, 0)),
            datetime.date(2026, 12, 13),
        )

    def test_zero_is_a_valid_record(self) -> None:
        sunday = datetime.date(2026, 12, 6)
        self.store._weeks = {sunday: 0.0}
        self.assertEqual(self.store.amount_for(sunday), 0.0)
        self.assertIsNone(
            self.store.reminder_week(datetime.datetime(2026, 12, 8, 9, 0))
        )


if __name__ == "__main__":
    unittest.main()
