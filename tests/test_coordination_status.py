"""coordination-status.py: fake sessions list, job states and transcripts; a real temporary checkout."""
import json
import os
import subprocess

import pytest

from conftest import load_script

status = load_script("coordination-status.py")
NOW = 1_800_000_000


@pytest.fixture
def env(tmp_path):
    checkout = tmp_path / "repo"
    checkout.mkdir()
    subprocess.run(["git", "init", "-q", str(checkout)], check=True)
    state = checkout / ".claude" / "coordination-local"
    (state / "handoff").mkdir(parents=True)
    (state / "queue.md").write_text("# queue\n", encoding="utf-8")

    class Env:
        pass

    e = Env()
    e.checkout, e.state, e.tmp = checkout, state, tmp_path

    def session(name, state_name, started=1, cwd=None, job=None, entries=None, **extra):
        sid = f"{name}-{started}"
        if job is not None:
            folder = tmp_path / "jobs" / sid
            folder.mkdir(parents=True)
            (folder / "state.json").write_text(json.dumps(job), encoding="utf-8")
        if entries is not None:
            folder = tmp_path / "projects" / "p"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"{sid}.jsonl"
            path.write_text("".join(json.dumps(x) + "\n" for x in entries), encoding="utf-8")
            os.utime(path, (NOW - 120, NOW - 120))
        return {"id": sid, "sessionId": sid, "name": name, "state": state_name, "kind": "background",
                "startedAt": started, "cwd": str(cwd or checkout), **extra}

    def run(agents, *extra, cwd=None):
        listing = tmp_path / "agents.json"
        listing.write_text("not json" if agents is None else json.dumps(agents), encoding="utf-8")
        return status.run(["--cwd", str(cwd or checkout), "--agents-file", str(listing), "--now", str(NOW),
                           "--projects-root", str(tmp_path / "projects"), "--jobs-root", str(tmp_path / "jobs"), *extra])

    e.session, e.run = session, run
    return e


def section(out, title):
    """The items under `title: N`."""
    lines = out.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(title + ":"))
    items = []
    for line in lines[start + 1:]:
        if not line.startswith("- "):
            break
        items.append(line)
    return items


def test_a_waiting_session_says_what_it_needs_and_since_when(env):
    job = {"state": "blocked", "tempo": "blocked", "needs": "decide if the shed leaves the test",
           "detail": "gate green", "updatedAt": "2026-11-18T08:00:00Z"}
    [line] = section(env.run([env.session("pfx-a", "blocked", job=job)]), "Waiting for someone")
    assert "decide if the shed leaves the test" in line and "58 days" in line and "claude attach pfx-a-1" in line


def test_a_working_session_stopped_on_a_permission_waits(env):
    by_job = env.session("pfx-a", "working", job={"state": "working", "tempo": "blocked"}, pid=1)
    by_list = env.session("pfx-b", "working", started=2, waitingFor="permission prompt", pid=2)
    out = env.run([by_job, by_list])
    assert len(section(out, "Waiting for someone")) == 2 and "permission prompt" in out
    assert section(out, "Running") == []


def test_a_running_session_shows_its_last_activity(env):
    job = {"state": "working", "tempo": "active", "detail": "running the\n suites"}
    out = env.run([env.session("pfx-a", "working", job=job, entries=[{"type": "user"}], pid=1)])
    assert section(out, "Running") == ["- pfx-a: last activity 2 min ago; running the suites"]


def test_a_stopped_session_shows_only_while_the_queue_keeps_it_open(env):
    (env.state / "queue.md").write_text(
        "- pfx-open waits for the push\n- pfx-over sid abc closed 2026-12-01\n- pfx-fim FECHADA 01/12\n", encoding="utf-8")
    dead = [env.session(n, "stopped", job={"detail": "stopped"}) for n in ("pfx-open", "pfx-over", "pfx-fim", "pfx-none")]
    [line] = section(env.run(dead), "Stopped, still open in the state files")
    assert line.startswith("- pfx-open: stopped") and not line.endswith("; stopped")


def test_a_usage_limit_is_the_reason_shown(env):
    (env.state / "queue.md").write_text("- pfx-a active\n", encoding="utf-8")
    cut = {"type": "assistant", "isApiErrorMessage": True, "error": "rate_limit",
           "apiErrorParams": {"rate_limit_info": {"resetsAt": NOW + 600}}}
    out = env.run([env.session("pfx-a", "failed", entries=[cut])])
    assert "cut by the usage limit, resets" in out


def test_the_newest_session_of_a_name_wins_and_interactive_ones_are_left_out(env):
    old = env.session("pfx-a", "blocked", started=1)
    new = env.session("pfx-a", "working", started=2, pid=1)
    out = env.run([new, old, dict(env.session("me", "working", started=3), kind="interactive")])
    assert section(out, "Waiting for someone") == [] and len(section(out, "Running")) == 1 and "- me" not in out


def test_a_front_in_a_worktree_counts_for_its_checkout_and_another_project_only_with_all(env):
    tree = env.checkout / ".claude" / "worktrees" / "pfx-a"
    tree.mkdir(parents=True)
    other = env.tmp / "other"
    other.mkdir()
    agents = [env.session("pfx-a", "working", cwd=tree, pid=1), env.session("oth-b", "blocked", cwd=other)]
    out = env.run(agents)
    assert "pfx-a: last" in out and "oth-b" not in out and "Worktrees: 1 (pfx-a)" in out
    assert "oth-b" in env.run(agents, "--all")


def test_a_state_file_past_its_cap_is_marked(env):
    (env.state / "handoff" / "coordinator.md").write_text("x" * 5000, encoding="utf-8")
    out = env.run([])
    assert "handoff/coordinator.md 4.9 KB, past its 4 KB cap" in out and "queue.md 0.0 KB\n" in out


def test_it_writes_nothing(env):
    before = sorted(str(p) for p in env.checkout.rglob("*"))
    env.run([env.session("pfx-a", "blocked")], "--all")
    assert sorted(str(p) for p in env.checkout.rglob("*")) == before


def test_an_unreadable_list_is_said(env):
    assert "unreadable" in env.run(None)


def test_outside_a_repo_and_with_nothing_running_it_still_answers(env, tmp_path):
    assert "Running: 0" in env.run([], cwd=tmp_path)
    assert "nothing running" in env.run([], "--all")
