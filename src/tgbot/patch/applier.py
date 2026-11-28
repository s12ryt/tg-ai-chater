"""補丁套用流程：驗證 → 快照 → 套用 → 測試 → 失敗回滾。

功能實作位置：
- ApplyOutcome        : 不可變結果（applied / rolled_back / snapshot_ref / test_output / error）
- make_pytest_runner(): 以子行程跑 pytest 的預設測試執行器（AC-6.6）
- PatchApplier.apply(): 全流程編排與自動回滾（AC-6.5 ~ 6.8）
"""

from __future__ import annotations

import asyncio
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable

from .differ import validate_diff
from .vcs import GitError, GitRepo

TestRunner = Callable[[], Awaitable[tuple[int, str]]]
MAX_OUTPUT = 3000
TEST_TIMEOUT = 600.0


@dataclass(frozen=True, slots=True)
class ApplyOutcome:
    applied: bool
    rolled_back: bool
    paths: tuple[str, ...]
    snapshot_ref: str = ""
    test_output: str = ""
    error: str = ""


def make_pytest_runner(root: Path, *, timeout: float = TEST_TIMEOUT) -> TestRunner:
    async def runner() -> tuple[int, str]:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "pytest",
            "-q",
            cwd=root,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return 1, f"測試逾時（超過 {timeout} 秒）"
        text = out.decode("utf-8", "replace").strip()
        return proc.returncode or 0, text[-MAX_OUTPUT:]

    return runner


class PatchApplier:
    def __init__(self, repo: GitRepo, *, test_runner: TestRunner) -> None:
        self._repo = repo
        self._run_tests = test_runner

    async def apply(self, diff: str) -> ApplyOutcome:
        paths = validate_diff(diff)
        ref = await self._repo.snapshot()

        try:
            await self._repo.apply(diff)
        except GitError as exc:
            return ApplyOutcome(False, False, paths, ref, error=f"套用失敗: {exc}")

        try:
            code, output = await self._run_tests()
        except Exception as exc:
            await self._rollback(ref)
            return ApplyOutcome(False, True, paths, ref, error=f"測試執行失敗: {exc}")

        if code != 0:
            await self._rollback(ref)
            return ApplyOutcome(
                False, True, paths, ref, test_output=output, error="測試未通過，已自動回滾"
            )
        return ApplyOutcome(True, False, paths, ref, test_output=output)

    async def _rollback(self, ref: str) -> None:
        try:
            await self._repo.restore(ref)
        except GitError:
            pass
