"""部署環境時間：給 LLM 的一行中文時間。

- 時區解析（空值或無效退回 UTC + WARNING）: zone L25
- 偏移格式（含半小時、正負號）            : _offset L37
- 中文時間行（日期、星期、時分、時區）    : now_line L44
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

log = logging.getLogger("tgbot")

try:
    UTC: tzinfo = ZoneInfo("UTC")
except (ZoneInfoNotFoundError, OSError):  # 沒裝 tzdata 的系統只剩固定 UTC
    UTC = timezone.utc
_WEEKDAYS = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")
_BAD_ZONE = "時區 %s 無效，改用 UTC"


def zone(name: str | None) -> tzinfo:
    """把 IANA 時區名稱轉成 ZoneInfo；壞名稱不讓對話失敗，退回 UTC。"""
    raw = (name or "").strip()
    if not raw:
        return UTC
    try:
        return ZoneInfo(raw)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        log.warning(_BAD_ZONE, raw)
        return UTC


def _offset(at: datetime) -> str:
    total = int((at.utcoffset() or timedelta()).total_seconds()) // 60
    sign = "-" if total < 0 else "+"
    hours, minutes = divmod(abs(total), 60)
    return f"UTC{sign}{hours}" + (f":{minutes:02d}" if minutes else "")


def now_line(tz: str | None = None, *, at: datetime | None = None) -> str:
    """給 LLM 看的環境時間；無時區資訊的 at 視為 UTC。"""
    here = zone(tz)
    moment = at or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    local = moment.astimezone(here)
    return (
        f"現在是 {local:%Y-%m-%d}（{_WEEKDAYS[local.weekday()]}）{local:%H:%M}，"
        f"時區 {getattr(here, 'key', 'UTC')} ({_offset(local)})"
    )
