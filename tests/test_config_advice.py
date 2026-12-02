"""PostToolUse (Write|Edit|MultiEdit): editing a lint, type, test, format or size config brings the agent a reminder.

Context only, never a decision: the reminder says not to loosen a rule or raise a ceiling to make a check pass. It
reads no file and runs no git, so it costs nothing on a normal edit.
"""
import json
import os
import subprocess
import sys
import time

import pytest

from conftest import SCRIPTS

SCRIPT = SCRIPTS / "clean-code-size.py"

CONFIGS = [
    ".eslintrc", ".eslintrc.json", ".eslintrc.cjs", "eslint.config.mjs", "eslint.config.ts", ".eslintignore",
    "tsconfig.json", "tsconfig.app.json", "tsconfig.spec.base.json", "tsconfig.base.json", "jsconfig.json",
    "jest.config.ts", "jest.config.js", "vitest.config.ts", "vitest.workspace.ts", "playwright.config.ts",
    ".prettierrc", ".prettierrc.yaml", "prettier.config.js", ".prettierignore", "biome.json", "biome.jsonc",
    "ruff.toml", ".ruff.toml", "mypy.ini", "pytest.ini", ".flake8", "pyrightconfig.json",
    ".stylelintrc.json", "stylelint.config.mjs", "size-budget.json",
]
NOT_CONFIGS = ["src/app.ts", "package.json", "README.md", "src/eslint-helpers.ts", "docs/tsconfig-notes.md",
               "src/jest.setup.ts", "pyproject.toml"]


def run(payload):
    stdin = payload if isinstance(payload, str) else json.dumps(payload)
    result = subprocess.run([sys.executable, str(SCRIPT)], input=stdin, capture_output=True, timeout=30,
                            encoding="utf-8")
    out = result.stdout.strip()
    return result.returncode, (json.loads(out)["hookSpecificOutput"] if out else None)


def edit(path, cwd):
    return {"tool_name": "Edit", "cwd": str(cwd), "hook_event_name": "PostToolUse",
            "tool_input": {"file_path": path, "old_string": "a", "new_string": "b"}}


@pytest.mark.parametrize("name", CONFIGS)
def test_config_edit_brings_the_reminder(tmp_path, name):
    target = tmp_path / "packages" / "app" / name
    target.parent.mkdir(parents=True)
    target.write_text("{}\n", encoding="utf-8")
    code, out = run(edit(str(target), tmp_path))
    assert code == 0 and out and out["hookEventName"] == "PostToolUse", name
    text = out["additionalContext"]
    assert "loosen" in text and "ceiling" in text and "reason" in text and "fix the code" in text.lower()
    assert "permissionDecision" not in out and "decision" not in out


@pytest.mark.parametrize("name", NOT_CONFIGS)
def test_other_files_get_nothing(tmp_path, name):
    target = tmp_path / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("x\n", encoding="utf-8")
    code, out = run(edit(str(target), tmp_path))
    assert code == 0 and out is None, name


def test_a_config_not_yet_on_disk_still_gets_it(tmp_path):
    code, out = run({"tool_name": "Write", "cwd": str(tmp_path),
                     "tool_input": {"file_path": "eslint.config.js", "content": "export default []"}})
    assert code == 0 and out and "loosen" in out["additionalContext"]


@pytest.mark.parametrize("raw", ["", "nope", "[]", '{"tool_input": {"file_path": 3}}'])
def test_malformed_input_is_quiet(raw):
    assert run(raw) == (0, None)


def test_the_check_itself_is_cheap():
    sys.path.insert(0, str(SCRIPTS))
    import importlib.util
    spec = importlib.util.spec_from_file_location("clean_code_size", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    start = time.perf_counter()
    for _ in range(1000):
        module.config_advice(os.path.join("repo", "src", "app.ts"))
        module.config_advice(os.path.join("repo", "tsconfig.json"))
    assert (time.perf_counter() - start) / 2000 < 0.001
