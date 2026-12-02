# -*- coding: utf-8 -*-
"""小鲸鱼日记数据层测试（加密、范围、增删）。"""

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
from whale_cycle import CycleRecord, CycleStore  # noqa: E402


class CycleStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "cycle.enc"
        self.store = CycleStore(self.path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    @unittest.skipUnless(whale_secret.available(), "Windows DPAPI not available")
    def test_encrypted_round_trip(self) -> None:
        start = datetime.date(2026, 12, 1)
        record = CycleRecord(
            start=start,
            end=start + datetime.timedelta(days=4),
            flow="heavy",
            symptoms=["cramps", "dizzy"],
            notes="今天有点头晕",
        )
        self.store.upsert(record)

        raw_text = self.path.read_text(encoding="utf-8")
        self.assertNotIn("今天有点头晕", raw_text)
        self.assertNotIn("cramps", raw_text)

        reopened = CycleStore(self.path)
        records = reopened.records()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].start, start)
        self.assertEqual(records[0].end, start + datetime.timedelta(days=4))
        self.assertEqual(records[0].flow, "heavy")
        self.assertIn("dizzy", records[0].symptoms)
        self.assertEqual(records[0].notes, "今天有点头晕")

    def test_marked_days_and_lookup(self) -> None:
        start = datetime.date(2026, 12, 1)
        record = CycleRecord(
            start=start,
            end=start + datetime.timedelta(days=2),
        )
        # 直接写入内存，避免依赖 DPAPI
        self.store._records = [record]
        self.assertEqual(len(self.store.marked_days()), 3)
        self.assertIsNotNone(self.store.record_for_day(start))
        self.assertIsNotNone(
            self.store.record_for_day(start + datetime.timedelta(days=1))
        )
        self.assertIsNone(
            self.store.record_for_day(start + datetime.timedelta(days=3))
        )

    def test_ongoing_record_marks_start_only(self) -> None:
        start = datetime.date(2026, 12, 1)
        self.store._records = [CycleRecord(start=start, end=None)]
        self.assertEqual(self.store.marked_days(), {start})
        self.assertEqual(self.store.cycle_lengths(), [])

    def test_cycle_lengths(self) -> None:
        first = datetime.date(2026, 10, 1)
        second = first + datetime.timedelta(days=34)
        third = second + datetime.timedelta(days=39)
        self.store._records = [
            CycleRecord(start=first),
            CycleRecord(start=second),
            CycleRecord(start=third),
        ]
        self.assertEqual(self.store.cycle_lengths(), [34, 39])

    def test_corrupt_file_sets_error(self) -> None:
        self.path.write_text('{"enc": "not-a-valid-token"}', encoding="utf-8")
        store = CycleStore(self.path)
        self.assertTrue(store.load_error)
        self.assertEqual(store.records(), [])


if __name__ == "__main__":
    unittest.main()
