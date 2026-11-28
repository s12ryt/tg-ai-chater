"""指令用法與檔案檢查的三段式防呆文案（AC-12.3 ~ 12.9）。

功能實作位置：
- USAGE / EXAMPLES : 各指令的子指令清單與可複製範例
- usage_text()     : 未知或缺少子指令的三段式用法訊息
- file_reject()    : 技能檔副檔名與大小檢查，通過回空字串
"""

from __future__ import annotations

from pathlib import PurePosixPath

from ..core.errors import detail, listing, suggest

ALLOWED_EXT = (".md", ".markdown", ".txt", ".zip")
MAX_FILE = 2 * 1024 * 1024

MCP_EXAMPLE = '{"mcpServers": {"git": {"command": "uvx", "args": ["mcp-server-git"]}}}'
SKILL_EXAMPLE = "---\nname: git\ndescription: 什麼時候該用這個技能\n---\n\n技能內容"
CALLED_WITHOUT_TEXT = detail(
    "你叫了我，但沒有說要做什麼",
    cause="把 @我 的部分拿掉之後，訊息是空的",
    fix="在 @我 後面接上要問的事，例如：@我 幫我整理這段對話的重點",
)

USAGE: dict[str, tuple[tuple[str, str], ...]] = {
    "mcp": (
        ("add", f"/mcp add {MCP_EXAMPLE}"),
        ("list", "/mcp list"),
        ("remove", "/mcp remove git"),
    ),
    "skill": (
        ("add", "/skill add <SKILL.md 內容或 https 網址>"),
        ("list", "/skill list"),
        ("on", "/skill on git"),
        ("off", "/skill off git"),
        ("remove", "/skill remove git"),
    ),
    "patch": (
        ("<需求>", "/patch 讓 /help 顯示版本號"),
        ("list", "/patch list"),
    ),
    "ctx": (
        ("set", "/ctx set 128000"),
        ("show", "/ctx"),
    ),
}


def usage_text(command: str, verb: str) -> str:
    entries = USAGE.get(command, ())
    verbs = [name for name, _ in entries]
    clean = verb.strip()
    if clean:
        hits = suggest(clean, verbs)
        cause = f"子指令 {clean!r} 不是 /{command} 認得的用法"
        if hits:
            cause += f"，最接近的是：{listing(hits)}"
    else:
        cause = f"沒有提供子指令，/{command} 需要指定要做什麼"
    lines = [f"  {sample}" for _, sample in entries] or [f"  /{command}"]
    return detail(
        f"/{command} 的用法不正確",
        cause=cause,
        fix="可用的用法：\n" + "\n".join(lines),
    )


def file_reject(filename: str, size: int) -> str:
    name = (filename or "").strip()
    ext = PurePosixPath(name).suffix.lower()
    if not ext or ext not in ALLOWED_EXT:
        actual = f"副檔名 {ext!r}" if ext else "檔案沒有副檔名"
        return detail(
            "這個檔案不能當作技能安裝",
            cause=f"只接受技能檔，實際收到{actual}",
            fix=f"允許的副檔名：{listing(ALLOWED_EXT)}；內容需為 SKILL.md 格式。",
        )
    if size > MAX_FILE:
        return detail(
            "檔案過大，已拒絕下載",
            cause=f"實際 {size} bytes，上限 {MAX_FILE} bytes",
            fix="請只保留 SKILL.md 與必要說明後重新上傳。",
        )
    return ""
