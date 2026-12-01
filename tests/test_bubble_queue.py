# -*- coding: utf-8 -*-
"""桌宠气泡队列测试：日程优先、倒计时排队、确认后恢复。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt5.QtWidgets import QApplication  # noqa: E402

from main import WhalePet  # noqa: E402


class BubbleQueueTests(unittest.TestCase):
    app = None  # type: QApplication

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        os.environ["WHALE_PET_DATA_DIR"] = self._tmp.name
        self.pet = WhalePet()

    def tearDown(self) -> None:
        self.pet._shutdown_chat()
        self.pet._shutdown_schedule()
        self.pet.close()
        self.pet.deleteLater()
        os.environ.pop("WHALE_PET_DATA_DIR", None)
        self._tmp.cleanup()

    def test_schedule_queues_countdown(self) -> None:
        self.pet.say("距离谷价还有 1 小时", 10.0, priority=60)
        self.assertEqual(self.pet._speech_text, "距离谷价还有 1 小时")

        self.pet.say("12 月 1 日下午啦～", sticky=True, priority=100)
        self.assertTrue(self.pet._schedule_bubble)
        self.assertEqual(self.pet._speech_text, "12 月 1 日下午啦～")
        self.assertEqual(len(self.pet._pending_bubbles), 1)

        self.pet._confirm_schedule_bubble()
        self.assertFalse(self.pet._schedule_bubble)
        self.assertEqual(self.pet._speech_text, "距离谷价还有 1 小时")

    def test_higher_priority_countdown_comes_first(self) -> None:
        self.pet.say("日程", sticky=True)
        self.pet.say("该休息眼睛啦", 10.0, priority=50)
        self.pet.say("距离峰价还有 1 小时", 10.0, priority=60)
        self.pet._confirm_schedule_bubble()
        self.assertEqual(self.pet._speech_text, "距离峰价还有 1 小时")

    def test_thinking_does_not_replace_schedule(self) -> None:
        self.pet.say("今天的计划", sticky=True)
        self.pet.set_thinking(True)
        self.assertTrue(self.pet._schedule_bubble)
        self.assertEqual(self.pet._speech_text, "今天的计划")

        self.pet.set_thinking(False)
        self.assertTrue(self.pet._schedule_bubble)
        self.pet._confirm_schedule_bubble()
        self.assertFalse(self.pet._schedule_bubble)

    def test_confirm_without_schedule_is_safe(self) -> None:
        self.pet.say("普通气泡", 10.0, priority=20)
        self.pet._confirm_schedule_bubble()
        self.assertEqual(self.pet._speech_text, "普通气泡")


if __name__ == "__main__":
    unittest.main()
