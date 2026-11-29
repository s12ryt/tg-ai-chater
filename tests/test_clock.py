"""部署環境時間的測試（AC-26.2 ~ AC-26.5）。

- 時區解析與預設 UTC   : test_zone_*
- 中文可讀時間行       : test_now_line_reads_like_chinese
- 時區換算             : test_now_line_converts_into_target_zone
- 偏移格式（含半小時、負號）: test_now_line_offset_*
- 星期中文             : test_now_line_weekday_in_chinese
- 無效時區不讓對話失敗 : test_now_line_survives_bad_zone
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from tgbot.core.clock import now_line, zone

UTC_NOON = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)


def test_zone_accepts_iana_name():
    assert zone("Asia/Taipei").key == "Asia/Taipei"


def test_zone_tolerates_padding():
    assert zone("  Asia/Tokyo  ").key == "Asia/Tokyo"


@pytest.mark.parametrize("raw", [None, "", "   "])
def test_zone_defaults_to_utc_when_unset(raw):
    assert zone(raw).key == "UTC"


def test_zone_falls_back_to_utc_and_warns(caplog):
    with caplog.at_level(logging.WARNING, logger="tgbot"):
        got = zone("Mars/Olympus")
    assert got.key == "UTC"
    assert "Mars/Olympus" in caplog.text


def test_now_line_reads_like_chinese():
    line = now_line("Asia/Taipei", at=datetime(2026, 11, 29, 14, 30, tzinfo=ZoneInfo("Asia/Taipei")))
    assert line == "現在是 2026-11-29（星期日）14:30，時區 Asia/Taipei (UTC+8)"


def test_now_line_converts_into_target_zone():
    line = now_line("Asia/Taipei", at=datetime(2026, 11, 29, 6, 30, tzinfo=timezone.utc))
    assert "14:30" in line


def test_now_line_treats_naive_time_as_utc():
    line = now_line("Asia/Taipei", at=datetime(2026, 11, 29, 6, 30))
    assert "14:30" in line


def test_now_line_offset_handles_half_hour():
    line = now_line("Asia/Kolkata", at=UTC_NOON)
    assert "UTC+5:30" in line
    assert "17:30" in line


def test_now_line_offset_handles_negative():
    line = now_line("America/New_York", at=UTC_NOON)
    assert "UTC-5" in line


def test_now_line_offset_zero_has_sign():
    assert "UTC+0" in now_line("UTC", at=UTC_NOON)


@pytest.mark.parametrize(
    "day,name",
    [(23, "星期一"), (24, "星期二"), (25, "星期三"), (26, "星期四"), (27, "星期五"), (28, "星期六"), (29, "星期日")],
)
def test_now_line_weekday_in_chinese(day, name):
    line = now_line("UTC", at=datetime(2026, 11, day, 9, 0, tzinfo=timezone.utc))
    assert f"（{name}）" in line


def test_now_line_survives_bad_zone():
    line = now_line("Mars/Olympus", at=UTC_NOON)
    assert "12:00" in line
    assert "UTC+0" in line


def test_now_line_without_at_uses_wall_clock():
    assert re.match(r"^現在是 \d{4}-\d{2}-\d{2}（星期.）\d{2}:\d{2}，時區 \S+ \(UTC[+-]\d+(:\d{2})?\)$", now_line("Asia/Taipei"))
