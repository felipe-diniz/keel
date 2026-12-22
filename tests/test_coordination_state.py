"""coordination-state.py: the coordination state lives inside the checkout, and the old folder moves there safely.

`~/.claude/coordination/<slug>/` sat outside every repo, under home, so each `--add-dir` of it asked to trust the
folder again (on Windows on every launch). The new default is `<main checkout>/.claude/coordination-local/`, ignored
by its own `.gitignore`. The old folder keeps working and moves only when no live session may still use it; nothing is
ever deleted. Every test runs with a temporary HOME and a temporary repo.
"""
import json
import os
import subprocess
import sys

import pytest

from conftest import SCRIPTS, load_script

state = load_script("coordination-state.py")
SLUG = "proj"


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True, encoding="utf-8")


def snapshot(*roots):
    """{relative path: bytes} of every file under the roots, keyed without the root (old and new compare)."""
    files = {}
    for root in roots:
        if not os.path.isdir(root):
            continue
        for base, _, names in os.walk(root):
            for name in names:
                if name.startswith(".keel-") or name == ".gitignore":
                    continue
                full = os.path.join(base, name)
                rel = os.path.relpath(full, root).replace(os.sep, "/")
                with open(full, "rb") as handle:
                    files.setdefault(rel, []).append(handle.read())
    return files


@pytest.fixture
def env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    repo = tmp_path / SLUG
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "a.ts").write_text("x\n", encoding="utf-8")
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x")
    old = home / ".claude" / "coordination" / SLUG
    jobs = home / ".claude" / "jobs"

    class Env:
        pass

    e = Env()
    e.home, e.repo, e.old, e.jobs = home, repo, old, jobs
    e.new = repo / ".claude" / "coordination-local"

    def fill_old():
        (old / "logs" / "proj-x").mkdir(parents=True)
        (old / "handoff").mkdir(parents=True)
        (old / "queue.md").write_text("# Open\n- proj-x: running\n", encoding="utf-8")
        (old / "window.md").write_text("| db | proj-x |\n", encoding="utf-8")
        (old / "logs" / "proj-x" / "suite.log").write_text("42 passed\n", encoding="utf-8")
        (old / "handoff" / "proj-x.md").write_text("next: commit\n", encoding="utf-8")

    def bg(name, add_dirs, sid="11111111-aaaa", cwd=None, flags=True):
        job = jobs / sid[:8]
        job.mkdir(parents=True, exist_ok=True)
        if flags is True:
            respawn = ["-n", name, "--settings", "/lean.json"]
            for d in add_dirs:
                respawn += ["--add-dir", str(d)]
            respawn += ["--permission-mode", "auto"]
            (job / "state.json").write_text(json.dumps({"state": "working", "respawnFlags": respawn}), encoding="utf-8")
        elif flags == "garbage":
            (job / "state.json").write_text("{not json", encoding="utf-8")
        return {"pid": 1, "id": sid[:8], "cwd": str(cwd or repo / ".claude" / "worktrees" / name), "kind": "background",
                "sessionId": sid, "name": name, "status": "busy", "state": "working"}

    def interactive(name, sid, cwd=None):
        return {"pid": 2, "cwd": str(cwd or repo), "kind": "interactive", "sessionId": sid, "name": name,
                "status": "idle"}

    def migrate(agents, current="cccccccc-current"):
        return state.migrate(str(repo), agents, str(jobs), current)

    e.fill_old, e.bg, e.interactive, e.migrate = fill_old, bg, interactive, migrate
    return e


# --- where the state lives -------------------------------------------------------------------------------------------

def test_default_is_inside_the_checkout_and_ignored_by_git(env):
    resolved = state.resolve(str(env.repo), create=True)
    assert os.path.realpath(resolved) == os.path.realpath(env.new)
    (env.new / "queue.md").write_text("# Open\n", encoding="utf-8")
    assert git(env.repo, "status", "--porcelain").stdout == ""
    assert (env.new / ".gitignore").read_text(encoding="utf-8").strip() == "*"
    assert not (env.repo / ".gitignore").exists(), "the project's .gitignore is never edited"


def test_it_does_not_collide_with_the_versioned_profile_folder(env):
    resolved = state.resolve(str(env.repo), create=True)
    assert os.path.realpath(resolved) != os.path.realpath(env.repo / ".claude" / "coordination")


def test_resolve_without_create_writes_nothing(env):
    resolved = state.resolve(str(env.repo), create=False)
    assert os.path.realpath(resolved) == os.path.realpath(env.new)
    assert not env.new.exists()


def test_the_old_folder_keeps_working_until_it_moves(env):
    env.fill_old()
    assert os.path.realpath(state.resolve(str(env.repo), create=True)) == os.path.realpath(env.old)
    assert not env.new.exists()


def test_new_wins_when_both_exist(env):
    env.fill_old()
    env.new.mkdir(parents=True)
    (env.new / "queue.md").write_text("# Open (new)\n", encoding="utf-8")
    assert os.path.realpath(state.resolve(str(env.repo))) == os.path.realpath(env.new)


def test_a_worktree_resolves_to_the_main_checkout(env):
    worktree = env.repo / ".claude" / "worktrees" / "proj-x"
    git(env.repo, "worktree", "add", "-q", "--detach", str(worktree))
    assert os.path.realpath(state.resolve(str(worktree / "src"))) == os.path.realpath(env.new)
    assert os.path.realpath(state.main_checkout(str(worktree))) == os.path.realpath(env.repo)


def test_outside_a_repo_there_is_no_state(tmp_path):
    assert state.main_checkout(str(tmp_path)) is None
    assert state.resolve(str(tmp_path)) is None


def test_state_dir_cli_prints_and_creates(env):
    result = subprocess.run([sys.executable, str(SCRIPTS / "coordination-state.py"), "--state-dir", "--checkout",
                             str(env.repo)], capture_output=True, env=dict(os.environ), timeout=30, encoding="utf-8")
    assert result.returncode == 0
    assert os.path.realpath(result.stdout.strip()) == os.path.realpath(env.new)
    assert (env.new / ".gitignore").is_file()


# --- migration -------------------------------------------------------------------------------------------------------

def test_moves_when_no_live_session_uses_it(env):
    env.fill_old()
    before = snapshot(env.old)
    out = env.migrate([])
    assert "moved" in out and str(env.new) in out
    assert snapshot(env.new) == before
    assert not env.old.exists() or os.path.realpath(env.old) == os.path.realpath(env.new)
    assert git(env.repo, "status", "--porcelain").stdout == ""
    assert env.migrate([]) == ""


def test_old_path_still_reaches_the_state_after_the_move(env):
    if os.name == "nt":
        pytest.skip("a directory symlink needs privileges on Windows")
    env.fill_old()
    env.migrate([])
    assert (env.old / "queue.md").read_text(encoding="utf-8").startswith("# Open")


def test_stays_while_a_live_front_was_launched_with_the_old_add_dir(env):
    env.fill_old()
    before = snapshot(env.old)
    agents = [env.bg("proj-x", [env.old])]
    out = env.migrate(agents)
    assert "proj-x" in out and str(env.old) in out
    assert snapshot(env.old) == before and not env.new.exists()
    assert env.migrate(agents) == "", "warned once"
    assert os.path.realpath(state.resolve(str(env.repo))) == os.path.realpath(env.old)


def test_an_add_dir_below_the_old_folder_counts(env):
    env.fill_old()
    out = env.migrate([env.bg("proj-x", [env.old / "logs"])])
    assert "proj-x" in out and not env.new.exists()


def test_moves_when_the_live_front_uses_another_folder(env):
    env.fill_old()
    before = snapshot(env.old)
    out = env.migrate([env.bg("proj-y", [env.new])])
    assert "moved" in out and snapshot(env.new) == before


def test_stays_when_a_live_front_state_is_unreadable(env):
    env.fill_old()
    for flags in (False, "garbage"):
        env.migrate([env.bg("proj-x", [], flags=flags)])
        assert not env.new.exists(), flags
        assert snapshot(env.old)


def test_stays_while_another_interactive_session_works_in_the_checkout(env):
    env.fill_old()
    out = env.migrate([env.interactive("coord", "dddddddd-other")])
    assert "coord" in out and not env.new.exists()


def test_the_current_session_does_not_hold_the_move(env):
    env.fill_old()
    out = env.migrate([env.interactive("me", "cccccccc-current")])
    assert "moved" in out


def test_a_session_of_another_project_does_not_hold_the_move(env, tmp_path):
    env.fill_old()
    out = env.migrate([env.interactive("other", "eeeeeeee-other", cwd=tmp_path / "elsewhere")])
    assert "moved" in out


def test_an_unreadable_agents_list_moves_nothing(env):
    env.fill_old()
    before = snapshot(env.old)
    out = env.migrate(None)
    assert str(env.old) in out and snapshot(env.old) == before and not env.new.exists()


def test_a_name_clash_moves_nothing_and_keeps_both(env):
    env.fill_old()
    env.new.mkdir(parents=True)
    (env.new / "queue.md").write_text("# Open (new)\n", encoding="utf-8")
    (env.new / "prompts").mkdir()
    (env.new / "prompts" / "front.md").write_text("new prompt\n", encoding="utf-8")
    before_old, before_new = snapshot(env.old), snapshot(env.new)
    out = env.migrate([])
    assert "queue.md" in out and str(env.old) in out and "Nothing was moved" in out
    assert snapshot(env.old) == before_old and snapshot(env.new) == before_new
    assert env.migrate([]) == "", "warned once"


def test_identical_copies_count_as_moved(env):
    env.fill_old()
    env.new.mkdir(parents=True)
    (env.new / "queue.md").write_text("# Open\n- proj-x: running\n", encoding="utf-8")
    before = snapshot(env.old)
    out = env.migrate([])
    assert "moved" in out and "Nothing was moved" not in out
    assert snapshot(env.new) == before
    assert not env.old.exists() or os.path.islink(env.old)


def test_an_empty_new_folder_does_not_hide_the_old_state(env):
    env.fill_old()
    env.new.mkdir(parents=True)
    (env.new / ".gitignore").write_text("*\n", encoding="utf-8")
    assert os.path.realpath(state.resolve(str(env.repo))) == os.path.realpath(env.old)


def test_a_failed_rename_leaves_everything_in_the_old_folder(env, monkeypatch):
    env.fill_old()
    before = snapshot(env.old)

    def cross_device(*_):
        raise OSError(18, "Invalid cross-device link")

    monkeypatch.setattr(state.os, "rename", cross_device)
    out = env.migrate([])
    assert "--migrate" in out
    assert snapshot(env.old) == before
    assert os.path.realpath(state.resolve(str(env.repo))) == os.path.realpath(env.old)


def test_another_disk_is_left_for_the_manual_move(env, monkeypatch):
    env.fill_old()
    before = snapshot(env.old)
    monkeypatch.setattr(state, "same_device", lambda *_: False)
    out = env.migrate([])
    assert "--migrate" in out and snapshot(env.old) == before and not env.new.exists()


def test_the_manual_move_copies_across_disks(env, monkeypatch):
    env.fill_old()
    before = snapshot(env.old)
    real_rename = os.rename

    def no_cross_device_rename(source, target):
        if os.path.realpath(str(source)) == os.path.realpath(str(env.old)):
            raise OSError(18, "Invalid cross-device link")
        return real_rename(source, target)

    monkeypatch.setattr(state.os, "rename", no_cross_device_rename)
    out = state.migrate(str(env.repo), [], str(env.jobs), "c", allow_copy=True)
    assert "moved" in out
    assert snapshot(env.new) == before
    assert not list(env.repo.joinpath(".claude").glob("*keel-partial*"))


def test_a_file_that_fails_to_move_stays_and_is_listed(env, monkeypatch):
    env.fill_old()
    env.new.mkdir(parents=True)
    (env.new / "prompts").mkdir()
    (env.new / "prompts" / "front.md").write_text("new prompt\n", encoding="utf-8")
    before = snapshot(env.old, env.new)
    real = state.move_file

    def locked(source, target):
        if source.endswith("window.md"):
            raise PermissionError(13, "in use")
        return real(source, target)

    monkeypatch.setattr(state, "move_file", locked)
    out = env.migrate([])
    assert "window.md" in out
    assert snapshot(env.old, env.new) == before


def test_a_symlinked_old_folder_is_left_alone(env, tmp_path):
    if os.name == "nt":
        pytest.skip("a directory symlink needs privileges on Windows")
    target = tmp_path / "elsewhere"
    target.mkdir()
    (target / "queue.md").write_text("x\n", encoding="utf-8")
    env.old.parent.mkdir(parents=True)
    os.symlink(target, env.old)
    assert env.migrate([]) == ""
    assert (target / "queue.md").read_text(encoding="utf-8") == "x\n"


def test_nothing_to_move_says_nothing(env):
    assert env.migrate([]) == ""
    assert not env.new.exists()


def test_other_projects_old_folders_are_untouched(env):
    env.fill_old()
    other = env.home / ".claude" / "coordination" / "another"
    other.mkdir(parents=True)
    (other / "queue.md").write_text("theirs\n", encoding="utf-8")
    env.migrate([])
    assert (other / "queue.md").read_text(encoding="utf-8") == "theirs\n"


def test_without_hard_links_each_file_is_copied_exclusively(env, monkeypatch):
    env.fill_old()
    env.new.mkdir(parents=True)
    (env.new / "prompts").mkdir()
    (env.new / "prompts" / "front.md").write_text("new prompt\n", encoding="utf-8")
    before = snapshot(env.old, env.new)

    def no_hard_links(*_):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(state.os, "link", no_hard_links)
    out = env.migrate([])
    assert "moved" in out and "stayed" not in out
    assert snapshot(env.new) == before
    assert not list(env.new.rglob("*keel-partial*"))


def test_an_add_dir_above_the_old_folder_counts(env):
    env.fill_old()
    out = env.migrate([env.bg("proj-x", [env.old.parent])])
    assert "proj-x" in out and not env.new.exists()


@pytest.mark.skipif(os.name == "nt", reason="the fake `claude` is a POSIX shell script")
def test_session_start_moves_it_or_warns_once(env, tmp_path):
    env.fill_old()
    fake_bin = tmp_path / "fakebin"
    fake_bin.mkdir()
    agents_file = tmp_path / "agents.json"
    claude = fake_bin / "claude"
    claude.write_text('#!/bin/sh\ncat "{}"\n'.format(agents_file), encoding="utf-8")
    claude.chmod(0o755)
    run_env = dict(os.environ, HOME=str(env.home), USERPROFILE=str(env.home),
                   PATH=str(fake_bin) + os.pathsep + os.environ["PATH"])
    payload = json.dumps({"cwd": str(env.repo), "session_id": "cccccccc-current", "source": "startup"})

    def session_start():
        result = subprocess.run([sys.executable, str(SCRIPTS / "coordination-sweep.py")], input=payload,
                                capture_output=True, text=True, env=run_env, timeout=60, encoding="utf-8")
        assert result.returncode == 0, result.stderr
        return result.stdout

    before = snapshot(env.old)
    agents_file.write_text(json.dumps([env.bg("proj-x", [env.old])]), encoding="utf-8")
    first = session_start()
    assert "stays in" in first and "proj-x" in first
    assert "stays in" not in session_start()
    assert snapshot(env.old) == before and not env.new.exists()

    agents_file.write_text(json.dumps([]), encoding="utf-8")
    moved = session_start()
    assert "moved this project's coordination state" in moved
    assert snapshot(env.new) == before
    assert git(env.repo, "status", "--porcelain").stdout == ""


@pytest.mark.parametrize("module", ["coordination-state.py", "coordination-watch.py"])
def test_claude_is_found_as_claude_exe_in_local_bin(env, monkeypatch, module):
    scripts = load_script(module)
    monkeypatch.setattr(scripts.shutil, "which", lambda _: None)
    exe = env.home / ".local" / "bin" / "claude.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")
    assert scripts.claude_binary() == str(exe)


@pytest.mark.skipif(os.name == "nt", reason="the fake `claude` is a POSIX shell script")
def test_session_start_sweeps_nothing_while_both_folders_exist(env, tmp_path):
    """A clash keeps both folders; the old queue.md's citations must keep its aged items, and the new is not swept."""
    env.fill_old()
    old_cited = env.old / "handoff" / "front-a.md"
    old_cited.write_text("cited by the old queue\n", encoding="utf-8")
    (env.old / "queue.md").write_text("# Open\n- front-a: handoff/front-a.md\n", encoding="utf-8")
    env.new.mkdir(parents=True)
    (env.new / "queue.md").write_text("# Open (new)\n", encoding="utf-8")
    new_aged = env.new / "logs" / "front-b"
    new_aged.mkdir(parents=True)
    (new_aged / "x.log").write_text("x\n", encoding="utf-8")
    stamp = 1_000_000_000
    for path in (old_cited, new_aged / "x.log", new_aged):
        os.utime(path, (stamp, stamp))
    fake_bin = tmp_path / "fakebin"
    fake_bin.mkdir()
    claude = fake_bin / "claude"
    claude.write_text("#!/bin/sh\necho '[]'\n", encoding="utf-8")
    claude.chmod(0o755)
    run_env = dict(os.environ, HOME=str(env.home), USERPROFILE=str(env.home),
                   PATH=str(fake_bin) + os.pathsep + os.environ["PATH"])
    result = subprocess.run([sys.executable, str(SCRIPTS / "coordination-sweep.py")],
                            input=json.dumps({"cwd": str(env.repo), "session_id": "c"}), capture_output=True,
                            text=True, env=run_env, timeout=60, encoding="utf-8")
    assert "Nothing was moved" in result.stdout
    assert "removed" not in result.stdout
    assert old_cited.is_file() and (new_aged / "x.log").is_file()


def test_the_old_link_does_not_repeat_the_queue_warning(env):
    if os.name == "nt":
        pytest.skip("a directory symlink needs privileges on Windows")
    sweep = load_script("coordination-sweep.py")
    env.fill_old()
    (env.old / "queue.md").write_text("x" * 13_000, encoding="utf-8")
    env.migrate([])
    out = sweep.held_warning([], str(env.old.parent), [(".claude/coordination-local", str(env.new))])
    assert out.count("past its 8 KB cap") == 1
