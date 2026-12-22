"""hooks.json runs every script through the portable launcher, and the launcher finds a real Python 3.

Claude Code runs a hook command with `sh -c` on macOS and Linux and with Git Bash on Windows. Windows usually has
`python` or `py -3` and no `python3`, or the Microsoft Store `python3` stub that only prints how to install it; the
launcher must pick a working interpreter, never the stub, and pass the hook's stdin through untouched.
"""
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

from conftest import PLUGIN, SCRIPTS

HOOKS = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
LAUNCHER = SCRIPTS / "run-python.sh"
COMMAND = re.compile(r'^sh "\$\{CLAUDE_PLUGIN_ROOT\}/scripts/run-python\.sh" ([\w.-]+\.py)( --?[\w-]+)*$')
SH = shutil.which("sh") or shutil.which("bash")
POSIX_ONLY = pytest.mark.skipif(os.name == "nt", reason="fake executables are POSIX shell scripts")
DENY_PAYLOAD = json.dumps({"tool_name": "mcp__ccd_session__start_session", "tool_input": {}})


def all_hooks():
    for event, groups in HOOKS.items():
        for group in groups:
            for hook in group["hooks"]:
                yield event, group.get("matcher", ""), hook


@pytest.mark.parametrize("event,matcher,hook", list(all_hooks()), ids=lambda v: v if isinstance(v, str) else "")
def test_every_command_goes_through_the_launcher_to_an_existing_script(event, matcher, hook):
    match = COMMAND.match(hook["command"])
    assert match, "{} {}: {}".format(event, matcher, hook["command"])
    assert (SCRIPTS / match.group(1)).is_file(), match.group(1)
    assert "python3" not in hook["command"]


@pytest.mark.parametrize("event,matcher,hook", [h for h in all_hooks() if h[0] in ("PreToolUse", "PermissionRequest", "PostToolUse")],
                         ids=lambda v: v if isinstance(v, str) else "")
def test_a_tool_hook_that_fails_to_start_never_blocks_the_tool(event, matcher, hook):
    assert hook.get("onFailure") == "continue", "{} {}".format(event, matcher)


def test_the_app_session_tools_have_their_guard():
    matchers = {group.get("matcher") for group in HOOKS["PreToolUse"]}
    assert "mcp__ccd_session__start_session|mcp__ccd_session__hand_off_to_session" in matchers


def run_launcher(script, path_dirs, stdin="", env=None):
    full_env = {"PATH": os.pathsep.join(str(d) for d in path_dirs), "HOME": os.environ.get("HOME", "/tmp")}
    full_env.update(env or {})
    return subprocess.run([SH, str(LAUNCHER), script], input=stdin, capture_output=True, text=True, env=full_env,
                          timeout=30, encoding="utf-8")


def fake(directory, name, body):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def counted_python(directory, name, log):
    return fake(directory, name, 'echo {} >> "{}"\nexec "{}" "$@"'.format(name, log, sys.executable))


@POSIX_ONLY
def test_python3_is_used_first_and_without_a_probe(tmp_path):
    log = tmp_path / "calls"
    bin_dir = tmp_path / "bin"
    counted_python(bin_dir, "python3", log)
    counted_python(bin_dir, "python", log)
    result = run_launcher("app-session-guard.py", [bin_dir], DENY_PAYLOAD)
    assert result.returncode == 0 and '"deny"' in result.stdout, result.stderr
    assert log.read_text(encoding="utf-8").split() == ["python3"]


@POSIX_ONLY
def test_only_python_on_path(tmp_path):
    bin_dir = tmp_path / "bin"
    os.makedirs(bin_dir)
    os.symlink(sys.executable, bin_dir / "python")
    result = run_launcher("app-session-guard.py", [bin_dir], DENY_PAYLOAD)
    assert result.returncode == 0 and '"deny"' in result.stdout, result.stderr


@POSIX_ONLY
def test_only_py_launcher_on_path(tmp_path):
    bin_dir = tmp_path / "bin"
    fake(bin_dir, "py", '[ "$1" = -3 ] || exit 3\nshift\nexec "{}" "$@"'.format(sys.executable))
    result = run_launcher("app-session-guard.py", [bin_dir], DENY_PAYLOAD)
    assert result.returncode == 0 and '"deny"' in result.stdout, result.stderr


@POSIX_ONLY
def test_the_store_stub_is_skipped(tmp_path):
    stub_dir = tmp_path / "AppData" / "Local" / "Microsoft" / "WindowsApps"
    fake(stub_dir, "python3", 'echo "Python was not found; run without arguments to install from the Microsoft '
                              'Store" >&2\nexit 49')
    bin_dir = tmp_path / "bin"
    os.makedirs(bin_dir)
    os.symlink(sys.executable, bin_dir / "python")
    result = run_launcher("app-session-guard.py", [stub_dir, bin_dir], DENY_PAYLOAD)
    assert result.returncode == 0 and '"deny"' in result.stdout, result.stderr


@POSIX_ONLY
def test_a_real_store_python_is_used(tmp_path):
    store = tmp_path / "WindowsApps"
    log = tmp_path / "calls"
    counted_python(store, "python3", log)
    result = run_launcher("app-session-guard.py", [store], DENY_PAYLOAD)
    assert result.returncode == 0 and '"deny"' in result.stdout, result.stderr


@POSIX_ONLY
def test_keel_python_wins(tmp_path):
    log = tmp_path / "calls"
    counted_python(tmp_path / "bin", "python3", log)
    chosen = counted_python(tmp_path / "other", "mypython", log)
    result = run_launcher("app-session-guard.py", [tmp_path / "bin"], DENY_PAYLOAD, env={"KEEL_PYTHON": str(chosen)})
    assert '"deny"' in result.stdout and log.read_text(encoding="utf-8").split() == ["mypython"]


@POSIX_ONLY
def test_no_python_is_quiet_on_a_tool_hook_and_says_so_at_session_start(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    tool = run_launcher("app-session-guard.py", [empty], DENY_PAYLOAD)
    assert tool.returncode == 0 and tool.stdout == ""
    assert "Python 3" in tool.stderr, "a caller outside hooks (D=$(...)) sees why it got nothing"
    start = run_launcher("rules.py", [empty])
    assert start.returncode == 0 and "Python 3" in start.stdout and "keel" in start.stdout


@POSIX_ONLY
def test_arguments_and_stdin_reach_the_script(tmp_path):
    bin_dir = tmp_path / "bin"
    os.makedirs(bin_dir)
    os.symlink(sys.executable, bin_dir / "python3")
    result = subprocess.run([SH, str(LAUNCHER), "review-bash-guard.py", "--self-test"], capture_output=True, text=True,
                            env={"PATH": str(bin_dir)}, timeout=60, encoding="utf-8")
    assert result.returncode == 0 and "0 failures" in result.stdout, result.stdout + result.stderr


@pytest.mark.skipif(SH is None, reason="no sh or bash on this machine")
def test_the_launcher_runs_with_this_machine_path():
    """On Windows CI this is Git Bash with the runner's real `python`/`py`: the case the user hit."""
    result = subprocess.run([SH, str(LAUNCHER).replace("\\", "/"), "app-session-guard.py"], input=DENY_PAYLOAD,
                            capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert result.returncode == 0 and '"deny"' in result.stdout, result.stdout + result.stderr
