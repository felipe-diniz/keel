"""coordination-watch.py: fake `claude agents --json --all`, fake transcripts, a temporary $D and a fake launcher."""
import json
import os
import re
import signal
import stat
import subprocess
import sys
import time

import pytest

from conftest import SCRIPTS, load_script

watch = load_script("coordination-watch.py")
# The fake `claude` launcher below is a shebang script, which Windows can't spawn.
pytestmark = pytest.mark.skipif(os.name == "nt", reason="fake executables are POSIX scripts")

NOW = 1_800_000_000
CHECKOUT = "/work/repo"


def agent(name, sid, state, cwd=CHECKOUT, started=1, live=True, kind="background"):
    e = {"id": sid[:8], "cwd": cwd, "kind": kind, "startedAt": started, "sessionId": sid, "name": name, "state": state}
    if live:
        e["pid"] = 4242
        e["status"] = "busy" if state == "working" else "idle"
    return e


def limit_entry(resets, error="rate_limit"):
    e = {"type": "assistant", "isApiErrorMessage": True, "error": error,
         "message": {"model": "<synthetic>", "content": [{"type": "text", "text": "You've hit your limit"}]}}
    if error == "rate_limit":
        e["apiError"] = "usage_limit_reached"
        e["apiErrorStatus"] = 429
        e["apiErrorParams"] = {"rate_limit_info": {"status": "rejected", "resetsAt": resets}}
    else:
        e["apiErrorStatus"] = 400
    return e


def ok_entry(text="done"):
    return {"type": "assistant", "message": {"model": "m", "content": [{"type": "text", "text": text}]}}


def prompt_entry(text="go on"):
    return {"type": "user", "message": {"role": "user", "content": text}}


@pytest.fixture
def env(tmp_path):
    d = tmp_path / "coord"
    (d / "handoff").mkdir(parents=True)
    (d / "queue.md").write_text("# queue\n", encoding="utf-8")
    projects = tmp_path / "projects" / "-work-repo"
    projects.mkdir(parents=True)
    calls = tmp_path / "calls.jsonl"
    fake = tmp_path / "claude"
    fake.write_text(
        "#!/usr/bin/env python3\nimport json, os, sys\n"
        f"open({str(calls)!r}, 'a', encoding='utf-8')"
        f".write(json.dumps({{'argv': sys.argv[1:], 'cwd': os.getcwd()}}) + '\\n')\n", encoding="utf-8"
    )
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    agents_file = tmp_path / "agents.json"

    class Env:
        pass

    e = Env()
    e.d, e.projects, e.calls, e.fake, e.agents_file, e.tmp = d, projects, calls, fake, agents_file, tmp_path

    def transcript(sid, entries, at=NOW - 3600):
        path = projects / f"{sid}.jsonl"
        path.write_text("".join(json.dumps(x) + "\n" for x in entries), encoding="utf-8")
        os.utime(path, (at, at))

    def run(agents, *extra, now=NOW):
        if agents is None:
            agents_file.write_text("not json", encoding="utf-8")
        else:
            agents_file.write_text(json.dumps(agents), encoding="utf-8")
        argv = ["--once", "--self", "coord", "--self-id", "c-1", "--checkout", CHECKOUT, "--state", str(d), "--claude", str(fake),
                "--agents-file", str(agents_file), "--projects-root", str(tmp_path / "projects"),
                "--now", str(now), "--settings", "/lean.json", "--jobs-root", str(tmp_path / "jobs"), *extra]
        return watch.run(argv)

    def launches():
        if not calls.exists():
            return []
        return [json.loads(x) for x in calls.read_text(encoding="utf-8").splitlines()]

    def job(sid, state, tempo, **more):
        folder = tmp_path / "jobs" / sid[:8]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "state.json").write_text(json.dumps({"state": state, "tempo": tempo, **more}), encoding="utf-8")

    e.transcript, e.run, e.launches, e.job = transcript, run, launches, job
    return e


QUIET = "keel watch: nothing to do"
MINUTE = 60


def usage_entry(tokens):
    return {"type": "assistant", "message": {"model": "m", "content": [], "usage": {
        "input_tokens": 10, "cache_read_input_tokens": tokens - 10, "cache_creation_input_tokens": 0}}}


def message_entry():
    return {"type": "assistant", "message": {"model": "m", "content": [{"type": "tool_use", "name": "SendMessage"}]}}


def origin_entry(kind, meta):
    return {"type": "user", "isMeta": meta, "origin": {"kind": kind}, "message": {"content": "a note"}}


def coordinator():
    return agent("coord", "c-1", None, kind="interactive")


def open_front(env, name="pfx-a"):
    (env.d / "queue.md").write_text(f"active front: {name}\n", encoding="utf-8")


# --- nothing to do: no line, so no call ------------------------------------------------------------------------------

def test_a_working_front_is_quiet(env):
    env.transcript("f-1", [ok_entry()])
    env.job("f-1", "working", "active")
    assert env.run([coordinator(), agent("pfx-a", "f-1", "working")]) == QUIET


def test_no_front_at_all_is_quiet(env):
    assert env.run([coordinator()]) == QUIET


# --- a front that waits for someone ----------------------------------------------------------------------------------

def test_a_permission_request_is_told_once_after_it_lasts(env):
    env.transcript("front-01", [ok_entry()])
    env.job("front-01", "working", "blocked", needs="run\n rm -rf build")
    agents = [coordinator(), agent("pfx-a", "front-01", "working")]
    assert env.run(agents) == QUIET
    assert env.run(agents, now=NOW + watch.CONFIRM) == "keel watch: asks pfx-a: run rm -rf build"
    assert env.run(agents, now=NOW + 60 * MINUTE) == QUIET
    assert "asks pfx-a" in env.run(agents, now=NOW + watch.CONFIRM + watch.AGAIN)


def test_an_answered_request_starts_over(env):
    env.transcript("front-01", [ok_entry()])
    waiting = [coordinator(), dict(agent("pfx-a", "front-01", "working"), waitingFor="permission prompt")]
    env.run(waiting)
    env.run([coordinator(), agent("pfx-a", "front-01", "working")], now=NOW + 60)
    assert env.run(waiting, now=NOW + 3 * MINUTE) == QUIET
    assert "asks pfx-a: permission prompt" in env.run(waiting, now=NOW + 6 * MINUTE)


@pytest.mark.parametrize("live", [True, False])
def test_a_front_blocked_on_a_question_is_told_after_half_an_hour(env, live):
    env.transcript("f-1", [ok_entry()])
    env.job("f-1", "blocked", "blocked", needs="which of the two")
    agents = [coordinator(), agent("pfx-a", "f-1", "blocked", live=live)]
    env.run(agents)
    assert env.run(agents, now=NOW + 10 * MINUTE) == QUIET
    assert "asks pfx-a: which of the two" in env.run(agents, now=NOW + 31 * MINUTE)


def test_another_project_counts_only_when_the_open_state_cites_it(env):
    env.transcript("f-1", [ok_entry()])
    agents = [coordinator(), dict(agent("other", "f-1", "working", cwd="/elsewhere"), waitingFor="permission prompt")]
    env.run(agents)
    assert env.run(agents, now=NOW + 5 * MINUTE) == QUIET
    open_front(env, "other")
    env.run(agents, now=NOW + 6 * MINUTE)
    assert "asks other" in env.run(agents, now=NOW + 9 * MINUTE)


# --- a front that ended ----------------------------------------------------------------------------------------------

def finish(env, entries, state="done", **job):
    """The line 11 minutes after a front seen working ends with `entries`."""
    env.transcript("f-1", [ok_entry()])
    env.run([coordinator(), agent("pfx-a", "f-1", "working")])
    env.transcript("f-1", entries, at=NOW + 60)
    env.job("f-1", state, "idle", **job)
    after = [coordinator(), agent("pfx-a", "f-1", state, live=state == "idle")]
    assert env.run(after, now=NOW + 3 * MINUTE) == QUIET
    return env.run(after, now=NOW + 12 * MINUTE), after


@pytest.mark.parametrize("state", ["done", "stopped", "failed", "idle"])
def test_a_front_that_ends_with_no_report_is_told_once(env, state):
    out, after = finish(env, [prompt_entry(), ok_entry("done")], state)
    assert out == "keel watch: ended pfx-a with no report"
    assert env.run(after, now=NOW + 60 * MINUTE) == QUIET


@pytest.mark.parametrize("entries", [
    [prompt_entry(), message_entry(), ok_entry()],
    [prompt_entry(), message_entry(), ok_entry(), origin_entry("task-notification", False), ok_entry()],
])
def test_a_front_that_reported_is_quiet(env, entries):
    assert finish(env, entries)[0] == QUIET


def test_a_report_before_the_coordinators_last_message_does_not_count(env):
    out, _ = finish(env, [prompt_entry(), message_entry(), origin_entry("peer", True), ok_entry()])
    assert "ended pfx-a" in out


def test_a_front_idle_with_background_work_is_still_working(env):
    assert finish(env, [prompt_entry(), ok_entry("waiting for the suite")], "idle", inFlight={"tasks": 1})[0] == QUIET


def test_a_front_already_over_when_the_watch_starts_is_left(env):
    env.transcript("f-1", [prompt_entry(), ok_entry()])
    assert env.run([coordinator(), agent("pfx-a", "f-1", "done", live=False)]) == QUIET


# --- the usage limit -------------------------------------------------------------------------------------------------

def test_a_front_cut_by_the_limit_is_resumed_here_after_the_reset(env):
    open_front(env)
    env.transcript("f-1", [prompt_entry("work"), limit_entry(NOW - 60)])
    out = env.run([coordinator(), agent("pfx-a", "f-1", "stopped", live=False)])
    assert out == "keel watch: resumed pfx-a"
    [call] = env.launches()
    argv = call["argv"]
    assert argv[:4] == ["--bg", "--resume", "f-1", "-n"] and argv[4] == "pfx-a"
    assert argv[argv.index("--settings") + 1] == "/lean.json"
    assert argv[argv.index("--add-dir") + 1] == str(env.d)
    assert argv[argv.index("--permission-mode") + 1] == "auto"
    assert "handoff/pfx-a.md" in argv[-1]
    assert call["cwd"] == CHECKOUT or not os.path.isdir(CHECKOUT)


def test_resume_is_throttled_and_a_billing_error_waits_longer(env):
    open_front(env)
    agents = [coordinator(), agent("pfx-a", "f-1", "stopped", live=False)]
    env.transcript("f-1", [limit_entry(NOW - 60)])
    env.run(agents)
    env.run(agents, now=NOW + 300)
    assert len(env.launches()) == 1
    env.transcript("f-1", [limit_entry(None, error="billing_error")])
    env.run(agents, now=NOW + 3600)
    assert len(env.launches()) == 1
    env.run(agents, now=NOW + 2 * 3600 + 1)
    assert len(env.launches()) == 2


@pytest.mark.parametrize("queue,entry", [
    ("active front: pfx-a", limit_entry(NOW + 3600)),
    ("nothing open", limit_entry(NOW - 60)),
    ("active front: pfx-a", ok_entry("final report sent")),
])
def test_a_front_is_not_resumed_before_the_reset_nor_when_closed(env, queue, entry):
    (env.d / "queue.md").write_text(queue, encoding="utf-8")
    env.transcript("f-1", [entry])
    assert env.run([coordinator(), agent("pfx-a", "f-1", "stopped", live=False)]) == QUIET
    assert env.launches() == []


def test_the_newest_session_of_a_name_wins(env):
    open_front(env)
    env.transcript("f-old", [limit_entry(NOW - 60)])
    env.transcript("f-new", [ok_entry()])
    out = env.run([coordinator(), agent("pfx-a", "f-new", "working", started=2),
                   agent("pfx-a", "f-old", "stopped", started=1, live=False)])
    assert out == QUIET and env.launches() == []


def test_a_live_front_blocked_by_a_limit_that_reset_is_woken_once(env):
    env.transcript("f-1", [limit_entry(NOW - 60)])
    agents = [coordinator(), agent("pfx-a", "f-1", "blocked")]
    assert env.run(agents) == "keel watch: wake pfx-a"
    assert env.run(agents, now=NOW + 300) == QUIET


def test_the_coordinators_own_cut_holds_every_event_until_the_reset(env):
    env.transcript("c-1", [prompt_entry("step"), limit_entry(NOW + 600)])
    env.transcript("f-1", [ok_entry()])
    agents = [coordinator(), dict(agent("pfx-a", "f-1", "working"), waitingFor="permission prompt")]
    env.run(agents)
    assert env.run(agents, now=NOW + 300) == QUIET
    assert env.run(agents, now=NOW + 660) == QUIET  # the reset passed: Claude Code may continue it by itself
    out = env.run(agents, now=NOW + 600 + watch.RESET_GRACE)
    assert "asks pfx-a" in out and "self: your last turn was cut" in out
    env.transcript("c-1", [prompt_entry("step"), limit_entry(NOW + 600), ok_entry()])
    assert env.run(agents, now=NOW + 3600) == QUIET


# --- the coordinator's context ---------------------------------------------------------------------------------------

def test_a_big_idle_context_asks_for_a_checkpoint_once(env):
    env.transcript("c-1", [usage_entry(310_000)])
    assert env.run([coordinator()]) == "keel watch: checkpoint: your context is at 310k tokens"
    assert env.run([coordinator()], now=NOW + 3600) == QUIET
    assert "checkpoint" in env.run([coordinator()], now=NOW + watch.CHECKPOINT_AGAIN)


@pytest.mark.parametrize("entries,at", [
    ([usage_entry(150_000)], NOW - 3600),
    ([usage_entry(310_000), {"type": "system", "subtype": "compact_boundary"}], NOW - 3600),
    ([prompt_entry()], NOW - 3600),
    ([usage_entry(310_000)], NOW - 10),
])
def test_a_small_compacted_or_busy_context_is_quiet(env, entries, at):
    env.transcript("c-1", entries, at=at)
    assert env.run([coordinator()]) == QUIET


# --- the process -----------------------------------------------------------------------------------------------------

def test_dry_run_launches_nothing_and_writes_nothing(env):
    open_front(env)
    env.transcript("f-1", [limit_entry(NOW - 60)])
    out = env.run([coordinator(), agent("pfx-a", "f-1", "stopped", live=False)], "--dry-run")
    assert out == "keel watch: would resume pfx-a"
    assert env.launches() == [] and sorted(p.name for p in env.d.iterdir()) == ["handoff", "queue.md"]


def test_an_unreadable_list_is_said(env):
    assert "unreadable" in env.run(None)


def start(env, agents, session="c-1"):
    env.agents_file.write_text(json.dumps(agents), encoding="utf-8")
    return subprocess.Popen(
        [sys.executable, str(SCRIPTS / "coordination-watch.py"), "--self", "coord", "--self-id", session, "--checkout",
         CHECKOUT, "--state", str(env.d), "--claude", str(env.fake), "--agents-file", str(env.agents_file),
         "--projects-root", str(env.tmp / "projects"), "--jobs-root", str(env.tmp / "jobs"), "--poll", "0.2"],
        stdout=subprocess.PIPE, text=True, encoding="utf-8")


def wait_for_owner(env, session="c-1"):
    path = env.d / "watch.owner.json"
    for _ in range(100):
        if path.exists() and json.loads(path.read_text(encoding="utf-8"))["session"] == session:
            return
        time.sleep(0.05)
    raise AssertionError("the watch did not start")


def test_the_watch_stays_silent_until_an_event_and_then_ends(env):
    env.transcript("c-1", [ok_entry()])
    process = start(env, [coordinator()])
    wait_for_owner(env)
    time.sleep(0.6)
    assert process.poll() is None
    env.transcript("c-1", [usage_entry(310_000)], at=time.time() - 3600)
    out, _ = process.communicate(timeout=10)
    assert out == "keel watch: checkpoint: your context is at 310k tokens\n"
    assert not (env.d / "watch.owner.json").exists()


def test_a_second_watch_of_the_same_session_does_not_start_and_another_session_takes_over(env):
    agents = [coordinator(), agent("coord", "c-2", None, kind="interactive")]
    first = start(env, agents)
    wait_for_owner(env)
    assert "already running" in start(env, agents).communicate(timeout=10)[0]
    second = start(env, agents, session="c-2")
    assert "replaced by a newer one" in first.communicate(timeout=10)[0]
    second.send_signal(signal.SIGTERM)
    second.communicate(timeout=10)
    assert not (env.d / "watch.owner.json").exists()


def test_a_killed_watch_does_not_block_the_next_one(env):
    first = start(env, [coordinator()])
    wait_for_owner(env)
    first.kill()
    first.communicate(timeout=10)
    second = start(env, [])
    assert "not in the list" in second.communicate(timeout=10)[0]


def test_a_missing_state_directory_is_said(env):
    env.d = env.tmp / "nowhere"
    assert "no state directory" in start(env, []).communicate(timeout=10)[0]


def test_the_old_tick_tells_the_coordinator_to_delete_its_cron():
    out = subprocess.run([sys.executable, str(SCRIPTS / "coordination-tick.py"), "--self", "x"], capture_output=True,
                         text=True, encoding="utf-8").stdout
    assert re.match(r"keel tick: stop, .*delete this cron", out) and out.count("\n") == 1
