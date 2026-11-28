"""git 快照與回滾（補丁安全網）。

功能實作位置：
- GitError          : git 指令失敗或逾時
- GitRepo._run()    : 非阻塞執行 git 並套用逾時（NF-2 / NF-3）
- GitRepo.snapshot(): 以 stash create 建立含未提交變更的回滾點（AC-6.5）
- GitRepo.apply()   : git apply --index 全有全無套用（AC-6.8）
- GitRepo.restore() : 回復到指定快照並清掉新增檔（AC-6.7）
"""

from __future__ import annotations

import asyncio
from pathlib import Path

TIMEOUT = 60.0


class GitError(Exception):
    """git 操作失敗。"""


class GitRepo:
    def __init__(self, root: Path, *, timeout: float = TIMEOUT) -> None:
        self._root = Path(root)
        self._timeout = timeout

    async def _run(self, *args: str, stdin: str | None = None) -> str:
        try:
            proc = await asyncio.create_subprocess_exec(
                "git",
                *args,
                cwd=self._root,
                stdin=asyncio.subprocess.PIPE if stdin else None,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError as exc:
            raise GitError(f"無法執行 git: {exc}") from exc
        try:
            out, err = await asyncio.wait_for(
                proc.communicate(stdin.encode() if stdin else None), self._timeout
            )
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise GitError(f"git {args[0]} 逾時（超過 {self._timeout} 秒）") from None
        if proc.returncode != 0:
            detail = (err or out).decode("utf-8", "replace").strip()
            raise GitError(f"git {args[0]} 失敗: {detail}")
        return out.decode("utf-8", "replace")

    async def snapshot(self) -> str:
        head = (await self._run("rev-parse", "HEAD")).strip()
        await self._run("add", "-A")
        stash = (await self._run("stash", "create")).strip()
        return stash or head

    async def apply(self, diff: str) -> None:
        text = diff if diff.endswith("\n") else diff + "\n"
        await self._run("apply", "--index", "--whitespace=nowarn", "-", stdin=text)

    async def restore(self, ref: str) -> None:
        await self._run("cat-file", "-e", f"{ref}^{{commit}}")
        await self._run("reset", "--hard", ref)
        await self._run("clean", "-fd")
