"""Skill 多來源載入。

功能實作位置：
- SkillSource      : 三種來源列舉 text / file / url（AC-5.5）
- load_from_text() : 直接貼上的文字
- load_from_bytes(): .md 與 .zip 檔，含路徑穿越與大小防護（AC-5.5 / 5.6）
- load_from_url()  : 下載並載入，含逾時與大小上限（AC-5.7）
"""

from __future__ import annotations

import io
import zipfile
from enum import Enum

import httpx

from ..core.errors import detail, listing
from .parser import ParsedSkill, SkillParseError, TEMPLATE, parse_skill

MAX_BYTES = 512 * 1024
TIMEOUT = 20.0
TARGET = "skill.md"
TEXT_EXT = (".md", ".markdown", ".txt")
ALLOWED_EXT = TEXT_EXT + (".zip",)


class SkillSource(str, Enum):
    TEXT = "text"
    FILE = "file"
    URL = "url"


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise SkillParseError(
            detail(
                "檔案不是合法的 UTF-8 文字",
                cause=f"第 {exc.start} 個位元組無法解碼",
                fix="用 UTF-8 編碼另存 SKILL.md 後重新上傳。",
            )
        ) from exc


def _check_size(size: int, max_bytes: int) -> None:
    if size > max_bytes:
        raise SkillParseError(
            detail(
                "內容過大，已拒絕載入",
                cause=f"實際 {size} bytes，上限 {max_bytes} bytes",
                fix="精簡技能內容，或拆成多個技能後分別安裝。",
            )
        )


def load_from_text(text: str, *, max_bytes: int = MAX_BYTES) -> ParsedSkill:
    _check_size(len(text.encode("utf-8")), max_bytes)
    return parse_skill(text)


def _from_zip(data: bytes, max_bytes: int) -> ParsedSkill:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        names = archive.namelist()
    except zipfile.BadZipFile as exc:
        raise SkillParseError(
            detail(
                "zip 檔案損壞或格式不正確",
                cause="無法讀取壓縮檔目錄",
                fix="重新壓縮成 zip（內含 SKILL.md）後再上傳。",
            )
        ) from exc

    for name in names:
        if name.startswith("/") or name.startswith("\\") or ".." in name.split("/"):
            raise SkillParseError(
                detail(
                    "zip 內含不安全路徑，已拒絕解壓",
                    cause=f"項目 {name!r} 使用絕對路徑或 ..",
                    fix="改用相對路徑重新壓縮，SKILL.md 放在壓縮檔根目錄。",
                )
            )

    hits = [n for n in names if n.rsplit("/", 1)[-1].lower() == TARGET]
    if not hits:
        raise SkillParseError(
            detail(
                "zip 內找不到 SKILL.md",
                cause=f"壓縮檔內容：{listing(names, empty='壓縮檔是空的')}",
                fix=f"把下列內容存成 SKILL.md 放進壓縮檔：\n{TEMPLATE}",
            )
        )
    pick = min(hits, key=lambda n: (n.count("/"), n))
    info = archive.getinfo(pick)
    _check_size(info.file_size, max_bytes)
    return parse_skill(_decode(archive.read(pick)))


def load_from_bytes(data: bytes, filename: str, *, max_bytes: int = MAX_BYTES) -> ParsedSkill:
    lower = (filename or "").lower()
    if lower.endswith(".zip"):
        _check_size(len(data), max_bytes * 4)
        return _from_zip(data, max_bytes)
    if lower.endswith(TEXT_EXT):
        _check_size(len(data), max_bytes)
        return parse_skill(_decode(data))
    _, dot, ext = lower.rpartition(".")
    actual = f"副檔名 {'.' + ext!r}" if dot else "檔名沒有副檔名"
    raise SkillParseError(
        detail(
            "不支援的檔案格式",
            cause=f"實際收到{actual}",
            fix=f"允許的副檔名：{listing(ALLOWED_EXT)}（zip 內需含 SKILL.md）。",
        )
    )


async def load_from_url(
    url: str,
    *,
    http: httpx.AsyncClient | None = None,
    max_bytes: int = MAX_BYTES,
    timeout: float = TIMEOUT,
) -> ParsedSkill:
    if not url.lower().startswith(("http://", "https://")):
        raise SkillParseError(
            detail(
                "只接受 http 或 https 網址",
                cause=f"實際收到 {url!r}",
                fix="貼上 SKILL.md 的原始檔網址（raw 連結）。",
            )
        )
    client = http or httpx.AsyncClient(timeout=timeout, follow_redirects=True)
    try:
        response = await client.get(url, timeout=timeout)
    except httpx.HTTPError as exc:
        raise SkillParseError(
            detail(
                "下載失敗",
                cause=str(exc),
                fix=f"確認網址可公開存取，或改用 /skill add 直接貼內容：\n{TEMPLATE}",
            )
        ) from exc
    finally:
        if http is None:
            await client.aclose()

    if response.status_code >= 400:
        raise SkillParseError(
            detail(
                "下載失敗",
                cause=f"伺服器回應 HTTP {response.status_code}",
                fix="確認網址存在且不需登入（GitHub 請用 raw 連結）。",
            )
        )
    data = response.content
    _check_size(len(data), max_bytes)
    name = url.split("?", 1)[0].rsplit("/", 1)[-1] or TARGET
    if not name.lower().endswith(ALLOWED_EXT):
        name = TARGET
    return load_from_bytes(data, name, max_bytes=max_bytes)
