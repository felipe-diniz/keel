"""The PreToolUse guards that deny, run as Claude Code runs them: the real script, the payload JSON on stdin.

Each guard is checked on its allow path, its deny path and on malformed input (exit 0, nothing printed: a guard that
breaks must not stall the session). The decision is read from the JSON the script prints.
"""
import json
import os
import subprocess
import sys

import pytest

from conftest import SCRIPTS

GATE = "critical-review-gate.py"
BASH = "review-bash-guard.py"
MEMORY = "memory-secret-guard.py"
APP = "app-session-guard.py"


def run(script, payload, env=None):
    """(exit code, decision dict or None, stdout) of the script fed with `payload` (a dict, or raw text)."""
    stdin = payload if isinstance(payload, str) else json.dumps(payload)
    full_env = dict(os.environ)
    full_env.pop("KEEL_ALLOW_APP_SESSIONS", None)
    full_env.update(env or {})
    result = subprocess.run([sys.executable, str(SCRIPTS / script)], input=stdin, capture_output=True, text=True,
                            env=full_env, timeout=30, encoding="utf-8")
    out = result.stdout.strip()
    decision = json.loads(out)["hookSpecificOutput"] if out else None
    return result.returncode, decision, out


def assert_allowed(script, payload, env=None):
    code, decision, out = run(script, payload, env)
    assert code == 0 and decision is None, out


def assert_denied(script, payload, *words, env=None):
    code, decision, out = run(script, payload, env)
    assert code == 0, out
    assert decision and decision["hookEventName"] == "PreToolUse" and decision["permissionDecision"] == "deny", out
    for word in words:
        assert word in decision["permissionDecisionReason"], decision["permissionDecisionReason"]
    return decision["permissionDecisionReason"]


MALFORMED = ["", "not json", "[]", "null", '{"tool_name": 3}', '{"tool_input": "x"}']


# --- critical-review-gate.py (Agent|Task) ----------------------------------------------------------------------------

BRIEFING = "Request: fix x\nScope: a.py\nVerified: 3 passed\nRisk: money"


def agent_call(prompt=BRIEFING, subagent="keel:critical-review", **extra):
    return {"tool_name": "Agent", "tool_input": {"subagent_type": subagent, "prompt": prompt, **extra}}


def test_gate_allows_a_complete_briefing():
    assert_allowed(GATE, agent_call())


def test_gate_allows_other_subagents():
    assert_allowed(GATE, agent_call(prompt="map the flow", subagent="keel:explore"))


def test_gate_denies_a_briefing_without_the_four_lines():
    assert_denied(GATE, agent_call(prompt="Request: x\nScope: y"), "Verified", "Risk")


@pytest.mark.parametrize("scope", [
    "Scope (critical slice and siblings): a.py",
    "**Escopo (fatia crítica):** a.py",
    "Escopo crítico: a.py",
    "## Escopo (crítico)\n- a.py",
    "Escopo (worktree /w/front, HEAD at 1a2b; see `git diff`). Recorte crítico: a.py",
    "Escopo (worktree /w/front,\n  diff not committed): a.py",
])
def test_gate_accepts_a_qualified_label(scope):
    """145 of 353 real calls were refused because the label carried a parenthesis (measured 2026-12-22)."""
    assert_allowed(GATE, agent_call(prompt=BRIEFING.replace("Scope: a.py", scope)))


@pytest.mark.parametrize("scope", ["The scope is a.py", "Scope is only what changed in the payment path, see a.py:12",
                                   "a.py"])
def test_gate_still_denies_prose_that_only_mentions_the_label(scope):
    assert_denied(GATE, agent_call(prompt=BRIEFING.replace("Scope: a.py", scope)), "Scope")


def test_gate_denies_a_model_or_effort_override():
    assert_denied(GATE, agent_call(model="opus"), "model")
    assert_denied(GATE, agent_call(effort="max"), "effort")


def second_pass(tmp_path, *after_the_first):
    """The decision on a second gate call, with `after_the_first` (Bash command, failed?) between the two."""
    blocks = [{"type": "tool_use", "id": "a1", "name": "Agent",
               "input": {"subagent_type": "keel:critical-review", "prompt": BRIEFING, "description": "first"}}]
    for number, (command, failed) in enumerate(after_the_first):
        blocks.append({"type": "tool_use", "id": f"b{number}", "name": "Bash", "input": {"command": command}})
        blocks.append({"type": "tool_result", "tool_use_id": f"b{number}", "is_error": failed, "content": "out"})
    transcript = tmp_path / "t.jsonl"
    transcript.write_text("".join(json.dumps({"message": {"content": [b]}}) + "\n" for b in blocks), encoding="utf-8")
    code, decision, _ = run(GATE, dict(agent_call(), transcript_path=str(transcript), tool_use_id="a2"))
    assert code == 0
    return decision and decision["permissionDecision"]


@pytest.mark.parametrize("between", [
    [],
    [("git status", False)],
    [("git commit -m x -- a.py", True)],
    [("git commit --dry-run", False)],
    [("git log --grep commit", False)],
])
def test_gate_asks_on_a_second_pass(tmp_path, between):
    assert second_pass(tmp_path, *between) == "ask"


@pytest.mark.parametrize("command", ["git commit -m x -- a.py", "cd /w && git -C /w commit -m x",
                                     "sha=$(git commit-tree $t -p HEAD -m x)"])
def test_gate_lets_the_next_delivery_through_after_a_commit(tmp_path, command):
    assert second_pass(tmp_path, (command, False)) is None


@pytest.mark.parametrize("raw", MALFORMED)
def test_gate_fails_open_on_malformed_input(raw):
    assert_allowed(GATE, raw)


# --- review-bash-guard.py (Bash) ------------------------------------------------------------------------------------

def bash(command, agent_type=None):
    payload = {"tool_name": "Bash", "tool_input": {"command": command}}
    if agent_type:
        payload["agent_type"] = agent_type
    return payload


def test_bash_guard_allows_reads_inside_the_gate():
    assert_allowed(BASH, bash("git diff -- a.py", "keel:critical-review"))


def test_bash_guard_denies_writes_inside_the_gate():
    assert_denied(BASH, bash("git commit -m x", "keel:critical-review"), "critical-review")


def test_bash_guard_leaves_the_main_session_alone():
    assert_allowed(BASH, bash("git commit -m x && rm -rf build"))


@pytest.mark.parametrize("raw", MALFORMED)
def test_bash_guard_fails_open_on_malformed_input(raw):
    assert_allowed(BASH, raw)


HOOK_BYPASS = [
    "git commit --no-verify -m x",
    "git commit -m x --no-verify",
    "git commit -n -m x",
    "git commit -nm x",
    "git commit -anm 'fix: x'",
    "git commit -am x -n",
    "git commit -vn",
    "git commit -S -n -m x",
    "git commit --no-verif -m x",
    "git -C /repo commit -n -m x",
    "HUSKY_DEBUG=1 git commit --no-verify -m x",
    "cd /repo && git commit --no-verify -m x",
    "git add a.py; git commit -n -m x",
    "bash -c 'git commit --no-verify -m x'",
    "git push --no-verify",
    "git push --no-verify origin HEAD:main",
    "git push origin main --no-verify",
    "git -c core.hooksPath=/dev/null commit -m x",
    "git -c core.hookspath=x push",
    "git --config-env=core.hooksPath=EMPTY commit -m x",
    "git config core.hooksPath /dev/null",
    "git config --local core.hooksPath .nohooks",
    "git config --global core.hooksPath /tmp/none",
    "git config --unset core.hooksPath",
    "git config set core.hooksPath x",
    'git commit "--no-verify" -m x',
    'git -c "core.hooksPath=/dev/null" commit -m x',
    "eval 'git commit -n -m x'",
    "git commit --message=#42 -n",
]

NOT_A_BYPASS = [
    "git commit -m 'skip --no-verify next time'",
    'git commit -m "-n"',
    "git commit -m -n",
    "git commit -mn",
    "git commit -Sn -m x",
    "git commit -F - <<'EOF'\nfix: run with --no-verify? never\nEOF",
    "git commit -m x -- -n",
    "git commit --amend --no-edit",
    "git commit --verify -m x",
    "git push -n",
    "git push --dry-run origin main",
    "git push -o ci.skip origin main",
    "git log -n 5",
    "git show -n1 HEAD",
    "git clean -n",
    "git add -n .",
    "git rm -n a.py",
    "git tag -n",
    "git config --get core.hooksPath",
    "git config core.hooksPath",
    "git config --show-origin core.hooksPath",
    "git config get core.hooksPath",
    "echo 'git commit --no-verify'",
    "grep -rn 'no-verify' docs/",
    "git commit -m x -m 'body with -n and --no-verify'",
    "git merge -n feature",
    'bash -c "git status" && git commit -m "git commit -n is now denied"',
    "git commit -m x # never -n",
    "git config --get core.hooksPath somevalue",
    "git config --get-all core.hooksPath x",
    "git log --format=#%h -n 3",
]


@pytest.mark.parametrize("command", HOOK_BYPASS)
def test_hook_bypass_is_denied_in_every_session(command):
    reason = assert_denied(BASH, bash(command), "the user")
    assert "hook" in reason.lower()


@pytest.mark.parametrize("command", HOOK_BYPASS[:3])
def test_hook_bypass_is_denied_inside_the_gate_too(command):
    assert_denied(BASH, bash(command, "keel:critical-review"))


@pytest.mark.parametrize("command", NOT_A_BYPASS)
def test_what_only_looks_like_a_bypass_passes(command):
    assert_allowed(BASH, bash(command))


# --- memory-secret-guard.py (Write|Edit|MultiEdit) ------------------------------------------------------------------

SECRET = "token: ghp_" + "a1B2" * 9


def test_memory_guard_allows_a_clean_memory_write():
    assert_allowed(MEMORY, {"tool_name": "Write", "tool_input": {"file_path": "/repo/.claude/memory/ana/x.md",
                                                                 "content": "the token lives in APP_TOKEN"}})


def test_memory_guard_ignores_files_outside_memory():
    assert_allowed(MEMORY, {"tool_name": "Write", "tool_input": {"file_path": "/repo/src/x.ts", "content": SECRET}})


def test_memory_guard_denies_a_secret_in_memory():
    assert_denied(MEMORY, {"tool_name": "Edit", "tool_input": {"file_path": "/repo/.claude/memory/ana/x.md",
                                                               "old_string": "a", "new_string": SECRET}},
                  "GitHub token")


@pytest.mark.parametrize("raw", MALFORMED + ['{"tool_name": "MultiEdit", "tool_input": {"edits": "x"}}'])
def test_memory_guard_fails_open_on_malformed_input(raw):
    assert_allowed(MEMORY, raw)


# --- app-session-guard.py (mcp__ccd_session__start_session|mcp__ccd_session__hand_off_to_session) -------------------

APP_TOOLS = ["mcp__ccd_session__start_session", "mcp__ccd_session__hand_off_to_session"]


@pytest.mark.parametrize("tool", APP_TOOLS)
def test_app_session_is_denied_with_the_way_to_open_a_front(tool):
    reason = assert_denied(APP, {"tool_name": tool, "tool_input": {"prompt": "do x"}},
                           "keel:coordinate-sessions", "claude --bg", "KEEL_ALLOW_APP_SESSIONS")
    assert "worktree" in reason and "footer" in reason


@pytest.mark.parametrize("tool", APP_TOOLS)
def test_app_session_opt_out(tool):
    assert_allowed(APP, {"tool_name": tool, "tool_input": {}}, env={"KEEL_ALLOW_APP_SESSIONS": "1"})


@pytest.mark.parametrize("value", ["0", "", "no"])
def test_app_session_opt_out_needs_a_one(value):
    assert_denied(APP, {"tool_name": APP_TOOLS[0], "tool_input": {}}, env={"KEEL_ALLOW_APP_SESSIONS": value})


@pytest.mark.parametrize("tool", ["mcp__ccd_session__list_sessions", "mcp__ccd_window__open_session_in", "Agent"])
def test_app_session_guard_ignores_other_tools(tool):
    assert_allowed(APP, {"tool_name": tool, "tool_input": {}})


@pytest.mark.parametrize("raw", MALFORMED)
def test_app_session_guard_fails_open_on_malformed_input(raw):
    assert_allowed(APP, raw)


# --- front-rm-guard: a front's removal prompt is refused at once, with the rewrite -----------------------------------

FRONT_RM = "front-rm-guard.py"
FRONT = {"KEEL_FRONT": "1"}


def permission(command, tool="Bash"):
    return {"hook_event_name": "PermissionRequest", "tool_name": tool, "tool_input": {"command": command}}


@pytest.mark.parametrize("command", [
    'for f in "${(@f)$(ls)}"; do echo "$f"; done; rm -rf /x/build',
    "O=/x/lists; rm -f $O/*",
    "cd /x\nrmdir old",
    "/bin/rm -r /x/y",
])
def test_a_removal_prompt_in_a_front_is_refused_with_the_rewrite(command):
    code, decision, _ = run(FRONT_RM, permission(command), FRONT)
    assert code == 0 and decision["hookEventName"] == "PermissionRequest"
    assert decision["decision"]["behavior"] == "deny"
    assert "literal absolute path" in decision["decision"]["message"]
    assert "not by the user" in decision["decision"]["message"]


@pytest.mark.parametrize("payload,env", [
    (permission("rm -rf $X/*"), {"KEEL_FRONT": ""}),
    (permission("git push origin main"), FRONT),
    (permission("npm run rm-old; ls form "), FRONT),
    (permission("git commit --no-edit; docker compose up"), FRONT),
    (permission("rm -rf /x", tool="PowerShell"), FRONT),
])
def test_any_other_prompt_is_left_to_the_person(payload, env):
    assert_allowed(FRONT_RM, payload, env)


@pytest.mark.parametrize("raw", MALFORMED)
def test_front_rm_guard_leaves_the_prompt_on_malformed_input(raw):
    assert_allowed(FRONT_RM, raw, FRONT)


def test_the_lean_profile_marks_the_session_as_a_front_and_the_hook_is_registered():
    plugin = SCRIPTS.parent
    lean = plugin / "skills" / "coordinate-sessions" / "templates" / "background-session.settings.json"
    assert json.loads(lean.read_text(encoding="utf-8"))["env"]["KEEL_FRONT"] == "1"
    [group] = json.loads((plugin / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]["PermissionRequest"]
    assert group["matcher"] == "Bash" and FRONT_RM in group["hooks"][0]["command"]
