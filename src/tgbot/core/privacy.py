"""無痕前綴：訊息開頭帶前綴就整則忽略（不送模型、不寫任何資料）。

- 預設前綴（可用 PRIVACY_PREFIX 覆寫）: PREFIX L10
- 開頭偵測（容忍前導空白、區分大小寫）: hidden L13
"""

from __future__ import annotations


PREFIX = "$$dfu"


def hidden(text: str | None, prefix: str = PREFIX) -> bool:
    """訊息是否該整則忽略；前綴設成空字串視為停用。"""
    mark = (prefix or "").strip()
    return bool(mark) and (text or "").lstrip().startswith(mark)
