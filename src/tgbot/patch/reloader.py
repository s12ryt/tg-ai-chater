"""補丁後的模組熱重載。

功能實作位置：
- RELOAD_REQUIRED    : 骨架模組白名單，只能回報需重啟（AC-6.12）
- ReloadResult       : 結果彙總 + summary() 文字
- _module_name()     : 檔案路徑轉模組名
- reload_modules()   : 對已載入模組執行 importlib.reload，失敗只回報（AC-6.12）
"""

from __future__ import annotations

import importlib
import sys
from dataclasses import dataclass

RELOAD_REQUIRED = (
    "src/tgbot/bot/app.py",
    "src/tgbot/config.py",
    "run.py",
)
_SRC = "src/"


@dataclass(frozen=True, slots=True)
class ReloadResult:
    reloaded: tuple[str, ...] = ()
    restart_required: tuple[str, ...] = ()
    skipped: tuple[str, ...] = ()
    failed: tuple[str, ...] = ()

    def summary(self) -> str:
        lines = []
        if self.reloaded:
            lines.append(f"已熱重載: {', '.join(self.reloaded)}")
        if self.restart_required:
            lines.append(f"需重啟才會生效: {', '.join(self.restart_required)}")
        if self.failed:
            lines.append(f"重載失敗: {', '.join(self.failed)}")
        if self.skipped:
            lines.append(f"無需重載: {', '.join(self.skipped)}")
        return "\n".join(lines) or "沒有需要重載的模組"


def _module_name(path: str) -> str | None:
    clean = path.replace("\\", "/")
    if not clean.endswith(".py") or not clean.startswith(_SRC):
        return None
    return clean[len(_SRC) : -3].rstrip("/").replace("/", ".").removesuffix(".__init__")


def reload_modules(paths: tuple[str, ...]) -> ReloadResult:
    done: list[str] = []
    restart: list[str] = []
    skipped: list[str] = []
    failed: list[str] = []

    for path in paths:
        clean = path.replace("\\", "/")
        if clean in RELOAD_REQUIRED:
            restart.append(path)
            continue
        name = _module_name(clean)
        module = sys.modules.get(name) if name else None
        if module is None:
            skipped.append(path)
            continue
        try:
            importlib.reload(module)
            done.append(name)
        except Exception as exc:
            failed.append(f"{name}: {exc}")

    return ReloadResult(tuple(done), tuple(restart), tuple(skipped), tuple(failed))
