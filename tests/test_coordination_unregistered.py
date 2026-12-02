"""coordination-sweep.py at SessionStart: a checkout file changed and not cited by the coordination's open state warns."""
import subprocess

import pytest

from conftest import load_script

sweep = load_script("coordination-sweep.py")


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True, encoding="utf-8")


@pytest.fixture
def project(tmp_path):
    repo = tmp_path / "proj"
    (repo / "src").mkdir(parents=True)
    for name in ("a.ts", "b.ts", "c.ts"):
        (repo / "src" / name).write_text("x\n", encoding="utf-8")
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x")
    root = tmp_path / "coordination"
    (root / "proj").mkdir(parents=True)
    return repo, root


def test_uncited_change_warns_with_the_path(project):
    repo, root = project
    (root / "proj" / "queue.md").write_text("# Open\n- front-x: something else\n", encoding="utf-8")
    (repo / "src" / "a.ts").write_text("changed\n", encoding="utf-8")
    out = sweep.unregistered_changes(str(repo), str(root / "proj"))
    assert "src/a.ts" in out
    assert "queue.md" in out


def test_change_cited_by_the_open_state_is_quiet(project):
    repo, root = project
    (root / "proj" / "queue.md").write_text("# Open\n- paused: src/a.ts (measure, then commit)\n", encoding="utf-8")
    (repo / "src" / "a.ts").write_text("changed\n", encoding="utf-8")
    assert sweep.unregistered_changes(str(repo), str(root / "proj")) == ""


def test_a_citation_in_the_coordinator_handoff_counts(project):
    repo, root = project
    (root / "proj" / "queue.md").write_text("# Open\n", encoding="utf-8")
    (root / "proj" / "handoff").mkdir()
    (root / "proj" / "handoff" / "coordinator.md").write_text("owner's WIP: src/a.ts\n", encoding="utf-8")
    (repo / "src" / "a.ts").write_text("changed\n", encoding="utf-8")
    assert sweep.unregistered_changes(str(repo), str(root / "proj")) == ""


def test_only_the_uncited_paths_are_listed(project):
    repo, root = project
    (root / "proj" / "queue.md").write_text("paused: src/a.ts\n", encoding="utf-8")
    for name in ("a.ts", "b.ts"):
        (repo / "src" / name).write_text("changed\n", encoding="utf-8")
    out = sweep.unregistered_changes(str(repo), str(root / "proj"))
    assert "src/b.ts" in out and "src/a.ts" not in out


def test_untracked_files_do_not_warn(project):
    repo, root = project
    (root / "proj" / "queue.md").write_text("# Open\n", encoding="utf-8")
    (repo / "src" / "new.ts").write_text("new\n", encoding="utf-8")
    assert sweep.unregistered_changes(str(repo), str(root / "proj")) == ""


def test_project_without_coordination_state_is_quiet(project, tmp_path):
    repo, _ = project
    (repo / "src" / "a.ts").write_text("changed\n", encoding="utf-8")
    assert sweep.unregistered_changes(str(repo), str(tmp_path / "nothing" / "proj")) == ""


def test_clean_checkout_is_quiet(project):
    repo, root = project
    (root / "proj" / "queue.md").write_text("# Open\n", encoding="utf-8")
    assert sweep.unregistered_changes(str(repo), str(root / "proj")) == ""


def test_a_subdirectory_resolves_to_the_checkout(project):
    repo, root = project
    (root / "proj" / "queue.md").write_text("# Open\n", encoding="utf-8")
    (repo / "src" / "a.ts").write_text("changed\n", encoding="utf-8")
    assert "src/a.ts" in sweep.unregistered_changes(str(repo / "src"), str(root / "proj"))


def test_long_lists_are_cut(project):
    repo, root = project
    (root / "proj" / "queue.md").write_text("# Open\n", encoding="utf-8")
    for i in range(9):
        (repo / "src" / f"f{i}.ts").write_text("x\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "more")
    for i in range(9):
        (repo / "src" / f"f{i}.ts").write_text("changed\n", encoding="utf-8")
    out = sweep.unregistered_changes(str(repo), str(root / "proj"))
    assert "9 file(s)" in out and "+4 more" in out


def test_outside_a_repo_is_quiet(tmp_path):
    assert sweep.unregistered_changes(str(tmp_path), str(tmp_path)) == ""


def test_a_front_worktree_is_not_told_to_write_the_coordinator_queue(project):
    repo, root = project
    (root / "proj" / "queue.md").write_text("# Open\n", encoding="utf-8")
    worktree = repo / ".claude" / "worktrees" / "proj-x"
    git(repo, "worktree", "add", "-q", "--detach", str(worktree))
    (worktree / "src" / "a.ts").write_text("changed\n", encoding="utf-8")
    assert sweep.unregistered_changes(str(worktree), str(root / "proj")) == ""
