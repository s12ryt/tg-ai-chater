"""unified diff 解析與路徑守衛。

功能實作位置：
- DiffError        : diff 無效或路徑不被允許（AC-6.2 / 6.3 / 6.4）
- PROTECTED        : 禁止修改的路徑前綴與檔名（AC-6.3）
- affected_paths() : 從 diff 取出受影響檔案路徑（AC-6.1）
- validate_diff()  : 檢查 diff 結構與每個路徑的安全性（AC-6.2 ~ 6.4）
"""

from __future__ import annotations

import posixpath

from ..core.errors import detail, listing

PROTECTED = (".env", ".git/", "data/", "secrets/", ".venv/", "id_rsa")
_PROTECTED_SUFFIX = (".pem", ".key")
_NULL = "/dev/null"
MINIMAL = "--- a/src/tgbot/x.py\n+++ b/src/tgbot/x.py\n@@ -1 +1 @@\n-舊的一行\n+新的一行"


class DiffError(Exception):
    """補丁 diff 無效。"""


def _clean(raw: str) -> str:
    path = raw.split("\t", 1)[0].strip().replace("\\", "/")
    for prefix in ("a/", "b/"):
        if path.startswith(prefix):
            return path[2:]
    return path


def affected_paths(diff: str) -> tuple[str, ...]:
    found: list[str] = []
    pending: str | None = None
    for line in diff.replace("\r\n", "\n").split("\n"):
        if line.startswith("--- "):
            pending = _clean(line[4:])
        elif line.startswith("+++ "):
            plus = _clean(line[4:])
            path = plus if plus != _NULL else (pending or _NULL)
            if path != _NULL and path not in found:
                found.append(path)
            pending = None
    return tuple(found)


def _escaped(path: str, cause: str) -> DiffError:
    return DiffError(
        detail(
            f"路徑超出專案目錄：{path!r}",
            cause=cause,
            fix="只能修改專案內的相對路徑，例如 src/tgbot/bot/service.py。",
        )
    )


def _guard(path: str) -> None:
    if path.startswith("/") or (len(path) > 1 and path[1] == ":"):
        raise _escaped(path, "使用了絕對路徑")
    normalized = posixpath.normpath(path)
    if normalized.startswith("../") or normalized == "..":
        raise _escaped(path, "使用 .. 跳出專案根目錄")
    parts = normalized.split("/")
    for item in PROTECTED:
        name = item.rstrip("/")
        if normalized == name or normalized.startswith(f"{name}/") or name in parts:
            raise DiffError(
                detail(
                    f"路徑屬於保護清單，不可修改：{path!r}",
                    cause=f"命中保護規則 {item!r}",
                    fix=f"保護清單：{listing(PROTECTED)}；請改動程式碼檔案而非設定或機密。",
                )
            )
    if normalized.endswith(_PROTECTED_SUFFIX):
        hit = next(s for s in _PROTECTED_SUFFIX if normalized.endswith(s))
        raise DiffError(
            detail(
                f"路徑屬於保護清單，不可修改：{path!r}",
                cause=f"命中保護規則：副檔名 {hit!r}",
                fix=f"金鑰類檔案（{listing(_PROTECTED_SUFFIX)}）一律不可由補丁修改。",
            )
        )


def validate_diff(diff: str) -> tuple[str, ...]:
    if not diff or not diff.strip():
        raise DiffError(
            detail(
                "diff 內容為空",
                cause="沒有收到任何補丁文字",
                fix=f"最小合法的 unified diff：\n{MINIMAL}",
            )
        )
    text = diff.replace("\r\n", "\n")
    paths = affected_paths(text)
    if not paths:
        raise DiffError(
            detail(
                "找不到 unified diff 檔案標頭",
                cause="缺少 --- a/<路徑> 與 +++ b/<路徑> 兩行",
                fix=f"最小合法的 unified diff：\n{MINIMAL}",
            )
        )
    if not any(line.startswith("@@") for line in text.split("\n")):
        raise DiffError(
            detail(
                "diff 缺少 hunk",
                cause="沒有任何 @@ -舊行,行數 +新行,行數 @@ 區塊",
                fix=f"補上 @@ 區塊，最小合法的 unified diff：\n{MINIMAL}",
            )
        )
    for path in paths:
        _guard(path)
    return paths
