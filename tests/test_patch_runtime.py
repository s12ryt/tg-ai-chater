"""AC-6.5 ~ AC-6.13：git 快照、補丁套用、自動測試回滾、熱重載。"""

import asyncio
import subprocess
from pathlib import Path

import pytest

from tgbot.patch.applier import ApplyOutcome, PatchApplier
from tgbot.patch.differ import DiffError
from tgbot.patch.reloader import RELOAD_REQUIRED, reload_modules
from tgbot.patch.vcs import GitError, GitRepo


def run(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, timeout=30
    )
    if out.returncode != 0:
        raise RuntimeError(out.stderr)
    return out.stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    run(root, "init", "-b", "main")
    run(root, "config", "user.name", "t")
    run(root, "config", "user.email", "t@localhost")
    run(root, "config", "core.autocrlf", "false")
    (root / "src").mkdir()
    (root / "src" / "m.py").write_bytes(b"VALUE = 1\n")
    run(root, "add", "-A")
    run(root, "commit", "-m", "init")
    return root


def diff_value(old: str = "VALUE = 1", new: str = "VALUE = 2") -> str:
    return (
        "--- a/src/m.py\n"
        "+++ b/src/m.py\n"
        "@@ -1 +1 @@\n"
        f"-{old}\n"
        f"+{new}\n"
    )


class TestGitRepo:
    async def test_snapshot_returns_commit_sha(self, repo: Path):
        git = GitRepo(repo)
        ref = await git.snapshot()
        assert len(ref) >= 7
        assert ref in run(repo, "rev-parse", "HEAD")

    async def test_snapshot_includes_uncommitted_work(self, repo: Path):
        (repo / "src" / "m.py").write_text("VALUE = 9\n", encoding="utf-8")
        git = GitRepo(repo)
        ref = await git.snapshot()
        (repo / "src" / "m.py").write_text("VALUE = 0\n", encoding="utf-8")
        await git.restore(ref)
        assert (repo / "src" / "m.py").read_text(encoding="utf-8") == "VALUE = 9\n"

    async def test_apply_changes_file(self, repo: Path):
        await GitRepo(repo).apply(diff_value())
        assert (repo / "src" / "m.py").read_text(encoding="utf-8") == "VALUE = 2\n"

    async def test_apply_bad_diff_raises_git_error(self, repo: Path):
        with pytest.raises(GitError):
            await GitRepo(repo).apply(diff_value(old="NOT_THERE = 5"))

    async def test_failed_apply_leaves_file_untouched(self, repo: Path):
        with pytest.raises(GitError):
            await GitRepo(repo).apply(
                diff_value() + "--- a/src/x.py\n+++ b/src/x.py\n@@ -1 +1 @@\n-q\n+w\n"
            )
        assert (repo / "src" / "m.py").read_text(encoding="utf-8") == "VALUE = 1\n"

    async def test_restore_reverts_applied_patch(self, repo: Path):
        git = GitRepo(repo)
        ref = await git.snapshot()
        await git.apply(diff_value())
        await git.restore(ref)
        assert (repo / "src" / "m.py").read_text(encoding="utf-8") == "VALUE = 1\n"

    async def test_restore_removes_new_untracked_file(self, repo: Path):
        git = GitRepo(repo)
        ref = await git.snapshot()
        await git.apply("--- /dev/null\n+++ b/src/n.py\n@@ -0,0 +1 @@\n+X = 1\n")
        assert (repo / "src" / "n.py").exists()
        await git.restore(ref)
        assert not (repo / "src" / "n.py").exists()

    async def test_restore_unknown_ref_raises(self, repo: Path):
        with pytest.raises(GitError):
            await GitRepo(repo).restore("deadbeefdeadbeef")

    async def test_non_repo_directory_raises(self, tmp_path: Path):
        with pytest.raises(GitError):
            await GitRepo(tmp_path).snapshot()

    async def test_command_timeout_reported(self, repo: Path):
        with pytest.raises(GitError, match="逾時"):
            await GitRepo(repo, timeout=0.0001).snapshot()


class TestApplier:
    def _applier(self, repo: Path, *, outcome=(0, "2 passed"), record=None):
        async def runner():
            if record is not None:
                record.append("test")
            return outcome

        return PatchApplier(GitRepo(repo), test_runner=runner)

    async def test_success_returns_applied_outcome(self, repo: Path):
        result = await self._applier(repo).apply(diff_value())
        assert isinstance(result, ApplyOutcome)
        assert result.applied is True
        assert result.rolled_back is False
        assert result.paths == ("src/m.py",)
        assert (repo / "src" / "m.py").read_text(encoding="utf-8") == "VALUE = 2\n"

    async def test_success_records_snapshot_ref(self, repo: Path):
        result = await self._applier(repo).apply(diff_value())
        assert result.snapshot_ref

    async def test_success_includes_test_output(self, repo: Path):
        result = await self._applier(repo).apply(diff_value())
        assert "2 passed" in result.test_output

    async def test_tests_are_executed_after_apply(self, repo: Path):
        record: list[str] = []
        await self._applier(repo, record=record).apply(diff_value())
        assert record == ["test"]

    async def test_failing_tests_trigger_rollback(self, repo: Path):
        applier = self._applier(repo, outcome=(1, "1 failed"))
        result = await applier.apply(diff_value())
        assert result.applied is False
        assert result.rolled_back is True
        assert (repo / "src" / "m.py").read_text(encoding="utf-8") == "VALUE = 1\n"

    async def test_failing_tests_report_output(self, repo: Path):
        result = await self._applier(repo, outcome=(1, "assert 1 == 2")).apply(diff_value())
        assert "assert 1 == 2" in result.test_output
        assert "測試" in result.error

    async def test_rejected_path_never_touches_repo(self, repo: Path):
        record: list[str] = []
        applier = self._applier(repo, record=record)
        with pytest.raises(DiffError):
            await applier.apply("--- a/.env\n+++ b/.env\n@@ -1 +1 @@\n-a\n+b\n")
        assert record == []

    async def test_empty_diff_rejected_before_snapshot(self, repo: Path):
        with pytest.raises(DiffError):
            await self._applier(repo).apply("")

    async def test_apply_failure_returns_failed_outcome(self, repo: Path):
        result = await self._applier(repo).apply(diff_value(old="MISSING = 1"))
        assert result.applied is False
        assert result.rolled_back is False
        assert result.error
        assert (repo / "src" / "m.py").read_text(encoding="utf-8") == "VALUE = 1\n"

    async def test_apply_failure_skips_tests(self, repo: Path):
        record: list[str] = []
        await self._applier(repo, record=record).apply(diff_value(old="MISSING = 1"))
        assert record == []

    async def test_test_runner_exception_triggers_rollback(self, repo: Path):
        async def runner():
            raise RuntimeError("runner died")

        applier = PatchApplier(GitRepo(repo), test_runner=runner)
        result = await applier.apply(diff_value())
        assert result.rolled_back is True
        assert "runner died" in result.error
        assert (repo / "src" / "m.py").read_text(encoding="utf-8") == "VALUE = 1\n"

    async def test_outcome_is_immutable(self, repo: Path):
        result = await self._applier(repo).apply(diff_value())
        with pytest.raises(Exception):
            result.applied = False  # type: ignore[misc]


class TestPytestRunner:
    async def test_default_runner_reports_exit_code_and_output(self, repo: Path):
        from tgbot.patch.applier import make_pytest_runner

        (repo / "tests").mkdir()
        (repo / "tests" / "test_ok.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
        runner = make_pytest_runner(repo, timeout=120)
        code, output = await runner()
        assert code == 0
        assert "passed" in output

    async def test_default_runner_timeout_returns_nonzero(self, repo: Path):
        from tgbot.patch.applier import make_pytest_runner

        runner = make_pytest_runner(repo, timeout=0.0001)
        code, output = await runner()
        assert code != 0
        assert "逾時" in output


class TestReloader:
    async def test_reloads_loaded_module(self):
        import tgbot.skills.injector as injector

        result = reload_modules(("src/tgbot/skills/injector.py",))
        assert "tgbot.skills.injector" in result.reloaded
        assert result.restart_required == ()
        assert injector is not None

    async def test_unloaded_module_is_skipped_not_reloaded(self):
        result = reload_modules(("src/tgbot/never_imported_xyz.py",))
        assert result.reloaded == ()
        assert result.restart_required == ()
        assert result.skipped == ("src/tgbot/never_imported_xyz.py",)

    async def test_skeleton_module_requires_restart(self):
        for path in RELOAD_REQUIRED:
            result = reload_modules((path,))
            assert result.restart_required == (path,)
            assert result.reloaded == ()

    async def test_non_python_file_is_skipped(self):
        result = reload_modules(("README.md",))
        assert result.skipped == ("README.md",)

    async def test_test_files_are_skipped(self):
        result = reload_modules(("tests/test_config.py",))
        assert result.reloaded == ()

    async def test_failed_reload_reported_not_raised(self, monkeypatch):
        import importlib

        import tgbot.skills.injector  # noqa: F401

        def boom(module):
            raise ImportError("broken module")

        monkeypatch.setattr(importlib, "reload", boom)
        result = reload_modules(("src/tgbot/skills/injector.py",))
        assert result.reloaded == ()
        assert any("broken module" in f for f in result.failed)

    async def test_summary_text_mentions_restart(self):
        result = reload_modules((RELOAD_REQUIRED[0],))
        assert "重啟" in result.summary()

    async def test_summary_text_mentions_reloaded_module(self):
        import tgbot.skills.injector  # noqa: F401

        summary = reload_modules(("src/tgbot/skills/injector.py",)).summary()
        assert "tgbot.skills.injector" in summary

    async def test_multiple_paths_handled_together(self):
        import tgbot.skills.injector  # noqa: F401

        result = reload_modules(
            ("src/tgbot/skills/injector.py", "README.md", RELOAD_REQUIRED[0])
        )
        assert result.reloaded == ("tgbot.skills.injector",)
        assert result.restart_required == (RELOAD_REQUIRED[0],)
        assert result.skipped == ("README.md",)

    async def test_reload_is_sync_and_fast(self):
        await asyncio.sleep(0)
        assert reload_modules(()).summary()
