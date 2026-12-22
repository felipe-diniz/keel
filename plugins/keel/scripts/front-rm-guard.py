#!/usr/bin/env python3
"""The plugin's PermissionRequest (Bash) hook, for background sessions only (the coordinated fronts).

Claude Code asks a person about an `rm` whose target or surrounding command it can't read for sure, even in auto mode.
In a front nobody is there to answer: it stops until the prompt times out or the owner notices. This hook answers in
their place with a refusal that says how to rewrite the command, and the front goes on in the same turn.

It never approves anything. It stays silent, and the prompt opens as usual, in an interactive session, for any other
tool and for a command with no removal. A background session is known by CLAUDE_JOB_DIR, which Claude Code sets in it,
and not by anything in keel's launch profile: a coordinator open since before an update still launches with the old one.

Usage: reads the PermissionRequest JSON on stdin.
"""
import json
import os
import re
import sys

REMOVAL = re.compile(r"(?<![\w./-])(?:/bin/)?(?:rm|rmdir)(?=\s)")
MESSAGE = (
    "keel: refused by a hook, not by the user. Claude Code could not tell what this command removes, and nobody is "
    "here to answer its prompt. Nothing in the command ran. Send it again in parts: the removal alone in its own Bash "
    "call, with the literal absolute path (no variable before a `*`, no `$(...)` as the target), and the rest in "
    "another call, without zsh-only syntax such as `${(@f)...}` or `${(L)x}` (use `while IFS= read -r f`). Remove only "
    "what this session created. The same check reads it again. If the removal alone is refused too, leave the files, go on, and list them in the "
    "final report."
)


def answer(payload, env):
    command = (payload.get("tool_input") or {}).get("command")
    if not env.get("CLAUDE_JOB_DIR") or payload.get("tool_name") != "Bash" or not isinstance(command, str):
        return None
    if not REMOVAL.search(command):
        return None
    return {"hookSpecificOutput": {"hookEventName": "PermissionRequest",
                                   "decision": {"behavior": "deny", "message": MESSAGE}}}


def main():
    try:
        payload = json.load(sys.stdin)
        out = answer(payload, os.environ) if isinstance(payload, dict) else None
    except (ValueError, AttributeError):
        return 0  # an unreadable payload leaves the prompt to the person
    if out:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout, sys.stderr):  # UTF-8 and LF, as Claude Code; not a Windows pipe
        stream.reconfigure(encoding="utf-8", newline="\n")
    sys.exit(main())
