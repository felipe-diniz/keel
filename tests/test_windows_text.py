"""Every hook reads its payload and writes its answer as UTF-8, whatever the machine's locale.

On Windows, Python's stdin and stdout on a pipe use the ANSI code page (cp1252 on most machines), not UTF-8. Claude
Code sends and reads UTF-8: a payload with `Á` (bytes C3 81; 0x81 is undefined in cp1252) breaks the decode, and a
guard that fails open would let the call through; an answer with `→` breaks the encode, and the rules never load.
`PYTHONIOENCODING=cp1252` gives the same stdio on Linux, so this runs on both systems.
"""
import ast
import json
import os
import subprocess
import sys

import pytest
from conftest import PLUGIN, SCRIPTS

TEXT = "Ação Á → résumé"
SECRET = "token: ghp_" + "a1B2" * 9


def run(script, payload, *args, env=None):
    full_env = dict(os.environ, PYTHONIOENCODING="cp1252")
    full_env.pop("KEEL_ALLOW_APP_SESSIONS", None)
    full_env.update(env or {})
    stdin = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    result = subprocess.run([sys.executable, str(SCRIPTS / script), *args], input=stdin, capture_output=True,
                            env=full_env, timeout=60)
    return result.returncode, result.stdout.decode("utf-8"), result.stderr.decode("utf-8", "replace")


def decision(out):
    return json.loads(out)["hookSpecificOutput"] if out.strip() else None


def test_the_rules_reach_the_session_whole():
    code, out, err = run("rules.py", {"source": "startup"})
    rules = (PLUGIN / "rules.md").read_text(encoding="utf-8")
    assert code == 0 and "→" in rules
    assert out.startswith(rules), err


GUARDED = [
    ("memory-secret-guard.py", {"tool_name": "Write", "tool_input": {
        "file_path": "/repo/.claude/memory/ana/x.md", "content": TEXT + "\n" + SECRET}}),
    ("review-bash-guard.py", {"tool_name": "Bash", "tool_input": {"command": f'git commit --no-verify -m "{TEXT}"'}}),
    ("app-session-guard.py", {"tool_name": "mcp__ccd_session__start_session", "tool_input": {"prompt": TEXT}}),
    ("critical-review-gate.py", {"tool_name": "Agent", "tool_input": {"subagent_type": "keel:critical-review",
                                                                      "prompt": "Request: " + TEXT}}),
]


@pytest.mark.parametrize("script,payload", GUARDED, ids=[g[0] for g in GUARDED])
def test_a_guard_still_denies_when_the_payload_has_non_ascii_text(script, payload):
    code, out, err = run(script, payload)
    assert code == 0 and decision(out) and decision(out)["permissionDecision"] == "deny", err


def test_the_config_reminder_survives_a_non_ascii_path(tmp_path):
    target = tmp_path / "configuração" / "tsconfig.json"
    code, out, err = run("clean-code-size.py", {"tool_name": "Edit", "cwd": str(tmp_path),
                                                "tool_input": {"file_path": str(target), "old_string": "a",
                                                               "new_string": TEXT}})
    assert code == 0 and decision(out) and "loosen" in decision(out)["additionalContext"], err


@pytest.mark.parametrize("script,args", [("memory.py", ["--hook"]), ("clean-code.py", ["--hook"]),
                                         ("coordination-sweep.py", []), ("effort.py", ["--hook"]),
                                         ("auto-update.py", ["--hook"])])
def test_a_session_start_hook_takes_a_non_ascii_cwd(tmp_path, script, args):
    cwd = tmp_path / "Área de trabalho"
    cwd.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    env = {"HOME": str(home), "USERPROFILE": str(home), "CLAUDE_CONFIG_DIR": str(home / ".claude")}
    code, _, err = run(script, {"cwd": str(cwd), "source": "startup", "session_id": "s1"}, *args, env=env)
    assert code == 0, err
    assert "Traceback" not in err and "UnicodeDecodeError" not in err and "UnicodeEncodeError" not in err, err


# --- static: every text I/O in the scripts names UTF-8, and every write keeps LF ------------------------------------

def calls(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            words = {k.arg: k.value for k in node.keywords}
            yield node, name, words


def literal(node):
    return node.value if isinstance(node, ast.Constant) else None


def text_mode(node, name, words):
    """The literal mode of a builtin open() / os.fdopen(), or None when it is not a text-mode file call."""
    os_open = isinstance(node.func, ast.Attribute) and getattr(node.func.value, "id", "") == "os" and name == "open"
    if name not in ("open", "fdopen") or os_open:
        return None
    mode = literal(node.args[1]) if len(node.args) > 1 else literal(words["mode"]) if "mode" in words else "r"
    return None if mode is None or "b" in mode else mode


SCRIPT_FILES = sorted(SCRIPTS.glob("*.py"))


@pytest.mark.parametrize("path", SCRIPT_FILES, ids=lambda p: p.name)
def test_every_text_io_names_its_encoding(path):
    """Without it Python uses the locale's code page: cp1252 on Windows, and UTF-8 text breaks."""
    missing = []
    for node, name, words in calls(path):
        path_call = name in ("read_text", "write_text") and isinstance(node.func, ast.Attribute)
        text_call = path_call or text_mode(node, name, words) is not None
        piped = name in ("run", "Popen", "check_output") and any(literal(words.get(k)) is True
                                                                 for k in ("text", "universal_newlines"))
        if (text_call or piped) and "encoding" not in words:
            missing.append(node.lineno)
    assert not missing, f"{path.name}: lines {missing}"


@pytest.mark.parametrize("path", SCRIPT_FILES, ids=lambda p: p.name)
def test_every_text_write_keeps_lf(path):
    """On Windows a text write turns \\n into \\r\\n: a tracked file the hook rewrites would show as changed."""
    crlf = [node.lineno for node, name, words in calls(path)
            if (text_mode(node, name, words) or "r").strip("+t") in ("w", "a", "x") and "newline" not in words]
    assert not crlf, f"{path.name}: lines {crlf}"
