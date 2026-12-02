"""memory.py --hook at SessionStart: warns when the developer's MEMORY.md passes what Claude Code loads.

Claude Code loads only the first 200 lines or 25 KB of the auto memory index: what is past it never reaches the agent.
"""
import json
import subprocess

import pytest

from conftest import load_script

memory = load_script("memory.py")


@pytest.fixture
def project(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_DISABLE_AUTO_MEMORY", raising=False)
    repo = tmp_path / "repo"
    (repo / ".claude").mkdir(parents=True)
    auto = tmp_path / "auto-memory"
    auto.mkdir()
    (repo / ".claude" / "settings.json").write_text(json.dumps({"autoMemoryDirectory": str(auto)}), encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    return repo, auto


def index_lines(count, width=20):
    return "".join("- [m{0}](m{0}.md) - {1}\n".format(i, "x" * width) for i in range(count))


@pytest.mark.parametrize("source", ["startup", "clear"])
def test_too_many_lines_warns(project, source):
    repo, auto = project
    (auto / "MEMORY.md").write_text(index_lines(230), encoding="utf-8")
    out = memory.hook_output(str(repo), source)
    assert "MEMORY.md" in out and "230 lines" in out and "200 lines" in out


def test_too_many_bytes_warns(project):
    repo, auto = project
    (auto / "MEMORY.md").write_text(index_lines(150, width=200), encoding="utf-8")
    out = memory.hook_output(str(repo), "startup")
    assert "MEMORY.md" in out and "25 KB" in out


def test_an_index_within_the_limits_is_quiet(project):
    repo, auto = project
    (auto / "MEMORY.md").write_text(index_lines(199), encoding="utf-8")
    assert "200 lines" not in memory.hook_output(str(repo), "startup")


def test_no_index_is_quiet(project):
    repo, _ = project
    assert "200 lines" not in memory.hook_output(str(repo), "startup")


def test_auto_memory_off_is_quiet(project, monkeypatch):
    repo, auto = project
    (auto / "MEMORY.md").write_text(index_lines(300), encoding="utf-8")
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_AUTO_MEMORY", "1")
    assert "200 lines" not in memory.hook_output(str(repo), "startup")


def test_compaction_does_not_repeat_it(project):
    repo, auto = project
    (auto / "MEMORY.md").write_text(index_lines(300), encoding="utf-8")
    assert "200 lines" not in memory.hook_output(str(repo), "compact")
