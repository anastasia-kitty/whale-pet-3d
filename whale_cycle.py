# -*- coding: utf-8 -*-
"""
小鲸鱼日记（身体记录）的数据层。

数据文件：
    data/cycle.enc

整个 JSON 会用 Windows DPAPI 加密后再写入，文件里只有 base64 密文；
不进入 git、不经过聊天 API，也不做任何联网同步。
"""

from __future__ import annotations

import datetime
import json
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set

import whale_secret
from whale_config import data_dir, read_json, write_json_atomic

FLOW_LABELS = {
    "light": "少",
    "medium": "中",
    "heavy": "多",
    "unknown": "未记",
}
FLOW_KEYS = tuple(FLOW_LABELS)

SYMPTOM_LABELS = {
    "cramps": "腹痛",
    "dizzy": "头晕",
    "headache": "头痛",
    "backache": "腰酸",
    "fatigue": "乏力",
    "nausea": "恶心",
    "mood": "情绪波动",
    "breast": "乳房胀痛",
}
SYMPTOM_KEYS = tuple(SYMPTOM_LABELS)


class CycleStorageError(Exception):
    """无法安全保存日记数据时抛出。"""


def _parse_date(value: object) -> Optional[datetime.date]:
    if not isinstance(value, str):
        return None
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        return None


@dataclass
class CycleRecord:
    start: datetime.date
    end: Optional[datetime.date] = None
    flow: str = "medium"
    symptoms: List[str] = field(default_factory=list)
    notes: str = ""
    record_id: str = ""

    def __post_init__(self) -> None:
        if not self.record_id:
            self.record_id = uuid.uuid4().hex[:10]
        if self.flow not in FLOW_LABELS:
            self.flow = "medium"
        self.symptoms = [
            key for key in SYMPTOM_KEYS if key in self.symptoms
        ]

    @property
    def end_or_start(self) -> datetime.date:
        return self.end if self.end is not None and self.end >= self.start else self.start

    def contains(self, day: datetime.date) -> bool:
        return self.start <= day <= self.end_or_start

    def to_dict(self) -> Dict[str, object]:
        return {
            "id": self.record_id,
            "start": self.start.isoformat(),
            "end": self.end.isoformat() if self.end else None,
            "flow": self.flow,
            "symptoms": list(self.symptoms),
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, raw: Dict[str, object]) -> Optional["CycleRecord"]:
        if not isinstance(raw, dict):
            return None
        start = _parse_date(raw.get("start"))
        if start is None:
            return None
        end = _parse_date(raw.get("end"))
        if end is not None and end < start:
            end = None
        symptoms = raw.get("symptoms")
        if not isinstance(symptoms, list):
            symptoms = []
        return cls(
            start=start,
            end=end,
            flow=str(raw.get("flow") or "medium"),
            symptoms=[str(item) for item in symptoms],
            notes=str(raw.get("notes") or ""),
            record_id=str(raw.get("id") or ""),
        )


class CycleStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path is not None else data_dir() / "cycle.enc"
        self.load_error = False
        self._records = []  # type: List[CycleRecord]
        self.load()

    # ------------------------------------------------------------------
    def load(self) -> None:
        self._records = []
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
        periods = payload.get("periods")
        if not isinstance(periods, list):
            return
        for item in periods:
            record = CycleRecord.from_dict(item)
            if record is not None:
                self._records.append(record)
        self._records.sort(key=lambda record: record.start)

    def save(self) -> None:
        if not whale_secret.available():
            raise CycleStorageError(
                "当前系统不支持 DPAPI，日记数据无法安全加密保存。"
            )
        payload = {
            "version": 1,
            "periods": [record.to_dict() for record in self._records],
        }
        token = whale_secret.protect(
            json.dumps(payload, ensure_ascii=False)
        )
        if not token:
            raise CycleStorageError("日记数据加密失败，请检查系统权限。")
        write_json_atomic(self.path, {"enc": token})

    # ------------------------------------------------------------------
    def records(self) -> List[CycleRecord]:
        return list(self._records)

    def record_for_day(self, day: datetime.date) -> Optional[CycleRecord]:
        for record in self._records:
            if record.contains(day):
                return record
        return None

    def upsert(self, record: CycleRecord) -> None:
        for index, existing in enumerate(self._records):
            if existing.record_id == record.record_id:
                self._records[index] = record
                break
        else:
            self._records.append(record)
        self._records.sort(key=lambda item: item.start)
        self.save()

    def delete(self, record_id: str) -> None:
        self._records = [
            record for record in self._records if record.record_id != record_id
        ]
        self.save()

    def marked_days(self) -> Set[datetime.date]:
        days = set()  # type: Set[datetime.date]
        for record in self._records:
            start = record.start
            end = record.end_or_start
            if (end - start).days > 31:
                end = start + datetime.timedelta(days=31)
            current = start
            while current <= end:
                days.add(current)
                current += datetime.timedelta(days=1)
        return days

    def cycle_lengths(self) -> List[int]:
        """相邻两次开始日期的间隔，供之后的预测功能使用。"""
        lengths = []
        for previous, current in zip(self._records, self._records[1:]):
            days = (current.start - previous.start).days
            if days > 0:
                lengths.append(days)
        return lengths


__all__ = [
    "CycleRecord",
    "CycleStorageError",
    "CycleStore",
    "FLOW_LABELS",
    "FLOW_KEYS",
    "SYMPTOM_LABELS",
    "SYMPTOM_KEYS",
]
