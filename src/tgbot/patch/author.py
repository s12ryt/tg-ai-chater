"""由 LLM 讀取專案原碼並產生 unified diff。

功能實作位置：
- AuthorError          : 產生補丁失敗
- SYSTEM               : 要求模型只輸出 unified diff 的系統指示
- extract_diff()       : 從模型回覆抽出 diff（容忍 code fence 與前言）
- PatchAuthor._context(): 蒐集可公開的原碼片段，排除保護路徑
- PatchAuthor.write()  : 組 prompt → 呼叫模型 → 抽 diff → 路徑驗證
"""

from __future__ import annotations

from pathlib import Path

from ..llm import ChatMessage, LLMError
from .differ import DiffError, validate_diff

CONTEXT_BUDGET = 60_000
_EXTS = (".py", ".toml", ".md")
_SKIP_PARTS = {".git", ".venv", "data", "secrets", "__pycache__", "htmlcov", ".pytest_cache"}
_FENCE = "```"
SYSTEM = (
    "你是本專案的維護者。依使用者需求修改原碼，"
    "只輸出一份可被 `git apply` 套用的 unified diff，不要任何解釋。"
    "路徑使用 a/ 與 b/ 前綴，禁止修改 .env、.git、data 等敏感路徑，"
    "若需求涉及新行為，請同時補上對應的測試檔修改。"
)


class AuthorError(Exception):
    """無法產生有效補丁。"""


def extract_diff(text: str) -> str:
    if not text or not text.strip():
        raise AuthorError("模型沒有回覆內容")
    body = text
    if _FENCE in body:
        blocks = body.split(_FENCE)
        for block in blocks[1::2]:
            candidate = block.split("\n", 1)[-1] if block[:10].strip().isalpha() else block
            if "--- " in candidate:
                body = candidate
                break
    start = body.find("--- ")
    if start < 0 or "@@" not in body:
        raise AuthorError("模型回覆不含 unified diff")
    body = body[start:]
    return body if body.endswith("\n") else body + "\n"


class PatchAuthor:
    def __init__(self, root: Path, llm, *, context_budget: int = CONTEXT_BUDGET) -> None:
        self._root = Path(root)
        self._llm = llm
        self._budget = context_budget
        self.last_context = ""

    def _files(self) -> list[Path]:
        out = []
        for path in sorted(self._root.rglob("*")):
            if not path.is_file() or path.suffix not in _EXTS:
                continue
            rel = path.relative_to(self._root)
            if _SKIP_PARTS & set(rel.parts) or rel.name.startswith("."):
                continue
            out.append(path)
        return out

    def _context(self) -> str:
        chunks: list[str] = []
        used = 0
        for path in self._files():
            rel = path.relative_to(self._root).as_posix()
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            block = f"### {rel}\n```\n{text}\n```"
            if used + len(block) > self._budget:
                break
            used += len(block)
            chunks.append(block)
        return "\n\n".join(chunks)

    async def write(self, request: str) -> str:
        if not request or not request.strip():
            raise AuthorError("補丁需求不可為空")
        self.last_context = self._context()
        prompt = f"# 專案原碼\n\n{self.last_context}\n\n# 需求\n\n{request.strip()}"
        try:
            reply = await self._llm.complete(
                system=SYSTEM, messages=[ChatMessage(role="user", content=prompt)], tools=[]
            )
        except LLMError:
            raise AuthorError("模型產生補丁失敗，請稍後再試。") from None
        diff = extract_diff(reply.text)
        try:
            validate_diff(diff)
        except DiffError as exc:
            raise AuthorError(str(exc)) from exc
        return diff
