#!/usr/bin/env python3
"""PreToolUse (mcp__ccd_session__start_session|mcp__ccd_session__hand_off_to_session): fronts open as `claude --bg`.

The desktop app's session tools open a new session, or hand the conversation off to one, without what a keel front
gets from `keel:coordinate-sessions`: the lean profile, its own worktree under `.claude/worktrees/` and the rules footer
in the prompt. A front opened that way loses quality, so the call is denied with the way to open it. The owner who
wants the app session anyway sets `KEEL_ALLOW_APP_SESSIONS=1` (in the environment or in the settings' `env`).
Unexpected input lets the call through: this guards quality, not security.

Usage: reads the PreToolUse JSON on stdin.
"""
import json
import os
import sys

APP_SESSION_TOOLS = ("mcp__ccd_session__start_session", "mcp__ccd_session__hand_off_to_session")
OPT_OUT = "KEEL_ALLOW_APP_SESSIONS"
REASON = (
    "Not opened: keel opens a front as a `claude --bg` session through the keel:coordinate-sessions skill (§2): the "
    "lean profile, its own worktree under .claude/worktrees/ and the rules footer in the prompt. A session the app "
    "opens starts without them and loses quality. For short work, stay in this session; for a front, follow the "
    "skill's launch. If the user wants the app session anyway, the user sets {opt_out}=1 (environment or the "
    "settings' env) and restarts."
).format(opt_out=OPT_OUT)


def decide(payload):
    if not isinstance(payload, dict) or payload.get("tool_name") not in APP_SESSION_TOOLS:
        return None
    if os.environ.get(OPT_OUT) == "1":
        return None
    return REASON


def main():
    try:
        reason = decide(json.load(sys.stdin))
    except Exception:
        return
    if reason:
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }, ensure_ascii=False))


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout, sys.stderr):  # UTF-8 and LF, as Claude Code; not a Windows pipe
        stream.reconfigure(encoding="utf-8", newline="\n")
    main()
