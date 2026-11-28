"""AC-20.1 ~ AC-20.9：Docker 工作流（.github/workflows/docker.yml）結構。

- 觸發與併發                          -> test_triggers_and_concurrency
- pytest 關卡                         -> test_docker_build_waits_for_pytest
- PR 不登入、不推送                   -> test_pull_requests_never_log_in_or_push
- GHCR 登入與最小權限                 -> test_ghcr_login_and_least_privilege
- 標籤規則與建置接線                  -> test_tag_rules_and_build_wiring
- action 主版本釘選                   -> test_actions_are_pinned_to_major_versions
- 檔頭標註                            -> test_header_annotates_each_section_within_35_lines
"""

import re
from functools import cache
from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "docker.yml"

PR_GATE = "${{ github.event_name != 'pull_request' }}"

_HEADER_TARGETS = {
    "觸發": "on:",
    "併發": "concurrency:",
    "權限": "permissions:",
    "測試": "test:",
    "建置": "docker:",
    "登入": "docker/login-action@",
    "標籤": "docker/metadata-action@",
    "推送": "docker/build-push-action@",
}


@cache
def _wf() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def _on(wf: dict) -> dict:
    """YAML 1.1 把裸鍵 `on` 解析成 True。"""
    return wf["on"] if "on" in wf else wf[True]


def _job(name: str) -> dict:
    return _wf()["jobs"][name]


def _step(job: dict, prefix: str) -> dict:
    """回傳第一個 uses 或 run 以 prefix 開頭的步驟。"""
    for step in job["steps"]:
        if step.get("uses", step.get("run", "")).startswith(prefix):
            return step
    raise AssertionError(f"找不到步驟：{prefix}")


def _annotated_line(name: str, header: list[str]) -> int:
    for line in header:
        if m := re.match(rf"#\s*{name}\s.*\bL(\d+)\s*$", line):
            return int(m.group(1))
    raise AssertionError(f"檔頭 35 行內缺少標註：{name}")


def test_triggers_and_concurrency():
    on = _on(_wf())
    assert on["push"] == {"branches": ["main"], "tags": ["v*"]}
    assert on["pull_request"] == {"branches": ["main"]}
    assert "workflow_dispatch" in on
    assert _wf()["concurrency"] == {
        "group": "docker-${{ github.ref }}",
        "cancel-in-progress": True,
    }


def test_docker_build_waits_for_pytest():
    test = _job("test")
    assert _job("docker")["needs"] == "test"
    assert test["runs-on"] == _job("docker")["runs-on"] == "ubuntu-latest"
    setup = _step(test, "actions/setup-python@")["with"]
    assert setup["python-version"] == "3.11"
    assert setup["cache"] == "pip"
    runs = [s.get("run", "") for s in test["steps"]]
    assert runs[-1] == "python -m pytest"
    assert any(r.endswith('-e ".[dev]"') for r in runs)


def test_pull_requests_never_log_in_or_push():
    docker = _job("docker")
    assert _step(docker, "docker/login-action@")["if"] == "github.event_name != 'pull_request'"
    assert _step(docker, "docker/build-push-action@")["with"]["push"] == PR_GATE
    assert sum("secrets.GITHUB_TOKEN" in str(s) for s in docker["steps"]) == 1
    assert "secrets." not in str(_job("test"))


def test_ghcr_login_and_least_privilege():
    docker = _job("docker")
    assert _wf()["permissions"] == {"contents": "read"}
    assert "permissions" not in _job("test")
    assert docker["permissions"] == {"contents": "read", "packages": "write"}
    assert _step(docker, "docker/login-action@")["with"] == {
        "registry": "ghcr.io",
        "username": "${{ github.actor }}",
        "password": "${{ secrets.GITHUB_TOKEN }}",
    }


def test_tag_rules_and_build_wiring():
    meta = _step(_job("docker"), "docker/metadata-action@")
    assert meta["id"] == "meta"
    assert meta["with"]["images"] == "ghcr.io/${{ github.repository }}"
    assert meta["with"]["flavor"] == "latest=false"
    assert meta["with"]["tags"].splitlines() == [
        "type=ref,event=branch",
        "type=semver,pattern={{version}}",
        "type=semver,pattern={{major.minor}}",
        "type=sha",
        "type=raw,value=latest,enable=${{ github.ref_type == 'tag' }}",
    ]
    assert _step(_job("docker"), "docker/build-push-action@")["with"] == {
        "context": ".",
        "push": PR_GATE,
        "tags": "${{ steps.meta.outputs.tags }}",
        "labels": "${{ steps.meta.outputs.labels }}",
        "cache-from": "type=gha",
        "cache-to": "type=gha,mode=max",
    }


def test_actions_are_pinned_to_major_versions():
    for job in _wf()["jobs"].values():
        assert job["steps"][0]["uses"].startswith("actions/checkout@v")
        for step in job["steps"]:
            if "uses" in step:
                assert re.fullmatch(r"[\w.-]+/[\w.-]+@v\d+", step["uses"]), step["uses"]


def test_header_annotates_each_section_within_35_lines():
    lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
    for name, needle in _HEADER_TARGETS.items():
        assert needle in lines[_annotated_line(name, lines[:35]) - 1], name
