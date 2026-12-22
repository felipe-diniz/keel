#!/usr/bin/env python3
"""keel: where the coordinated sessions stand, in one read-only call.

Prints, for the checkout of `--cwd` (or every checkout with `--all`), the background sessions grouped by what they
need: the ones waiting for someone, the running ones, and the ones that stopped with work the open state still lists.
Then the size of the state files against their caps and the worktrees left. It never launches, writes or deletes.

What a session waits for comes from Claude Code itself: `waitingFor` in `claude agents --json`, and `needs` and
`detail` in its job state (`~/.claude/jobs/<id>/state.json`). The usage-limit cut comes from the transcript, as in
coordination-watch.py.

Usage: coordination-status.py [--cwd <path>] [--all]
"""
import argparse
import datetime
import importlib.util
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CLOSED = re.compile(r"\b(closed|fechad[ao]s?|encerrad[ao]s?|conclu[ií]d[ao]s?)\b", re.I)
STOPPED_SHOWN = 10
TEXT_CAP = 200
WORKTREES = os.sep + os.path.join(".claude", "worktrees") + os.sep


def load(filename):
    spec = importlib.util.spec_from_file_location(filename[:-3].replace("-", "_"), os.path.join(HERE, filename))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


watch = load("coordination-watch.py")
coordination_state = load("coordination-state.py")


def ago(seconds):
    minutes = max(0, int(seconds // 60))
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h" if minutes < 48 * 60 else f"{minutes // 1440} days"


def short(value):
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text if len(text) <= TEXT_CAP else text[:TEXT_CAP - 1] + "…"


def last_activity(entry, job, transcript):
    """Epoch of the last sign of life: the transcript's change, else the job's update, else the start."""
    if transcript:
        try:
            return os.path.getmtime(transcript)
        except OSError:
            pass
    try:
        return datetime.datetime.fromisoformat(str(job.get("updatedAt")).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return (entry.get("startedAt") or 0) / 1000


def still_open(name, text):
    """The open state cites the session in a line that does not say it closed."""
    return any(watch.cited(name, line) and not CLOSED.search(line) for line in text.splitlines())


def checkout_of(entry):
    cwd = os.path.normpath(entry.get("cwd") or "")
    return cwd.split(WORKTREES)[0]


def newest_by_name(agents):
    newest = {}
    for entry in agents:
        if entry.get("kind") != "interactive" and entry.get("name"):
            seen = newest.get(entry["name"])
            if seen is None or (entry.get("startedAt") or 0) >= (seen.get("startedAt") or 0):
                newest[entry["name"]] = entry
    return newest


def classify(entry, args, text, now):
    """(group, line) of one session, or None when it is over and nothing open cites it."""
    name, job = entry["name"], watch.job_state(args.jobs_root, entry)
    transcript = watch.transcript_path(args.projects_root, entry.get("sessionId") or "-")
    quiet = ago(now - last_activity(entry, job, transcript))
    stop = watch.last_turn(transcript) if transcript else None
    limit = ""
    if stop:
        kind, resets = stop
        limit = "cut by a billing error" if kind == "billing" else (
            f"cut by the usage limit, resets {watch.hhmm(resets)}" if resets and resets > now else
            "cut by the usage limit, already reset")
    detail = short(job.get("detail"))
    detail = "" if detail == entry.get("state") else detail
    if entry.get("state") in watch.DEAD:
        if not still_open(name, text):
            return None
        why = limit or detail
        return "stopped", f"{name}: {entry['state']} {quiet} ago" + (f"; {why}" if why else "")
    asks = short(entry.get("waitingFor") or job.get("needs"))
    if entry.get("state") == "blocked" or entry.get("waitingFor") or job.get("tempo") == "blocked":
        why = limit or asks or detail or "a permission request or a question"
        return "waiting", f"{name}: for {quiet}; {why} (answer: claude attach {entry.get('id')})"
    return "running", f"{name}: last activity {quiet} ago" + (f"; {detail}" if detail else "")


def state_lines(state):
    lines = []
    for relative, cap in coordination_state.CAPS.items():
        try:
            size = os.path.getsize(os.path.join(state, *relative.split("/")))
        except OSError:
            continue
        mark = f", past its {cap // 1024} KB cap" if size > cap else ""
        lines.append(f"{relative} {size / 1024:.1f} KB{mark}")
    return lines


def worktree_names(checkout):
    try:
        return sorted(e.name for e in os.scandir(os.path.join(checkout, ".claude", "worktrees")) if e.is_dir())
    except OSError:
        return []


def report(checkout, entries, args, now):
    state = coordination_state.resolve(checkout) if os.path.isdir(checkout) else None
    text = watch.open_state(state) if state else ""
    groups = {"waiting": [], "running": [], "stopped": []}
    for entry in sorted(entries, key=lambda e: -(e.get("startedAt") or 0)):
        found = classify(entry, args, text, now)
        if found:
            groups[found[0]].append(found[1])
    lines = [f"# {os.path.basename(checkout)} ({checkout})"]
    for key, title in (("waiting", "Waiting for someone"), ("running", "Running"),
                       ("stopped", "Stopped, still open in the state files")):
        shown = groups[key][:STOPPED_SHOWN] if key == "stopped" else groups[key]
        lines.append(f"{title}: {len(groups[key])}")
        lines += [f"- {line}" for line in shown]
        if len(shown) < len(groups[key]):
            lines.append(f"- and {len(groups[key]) - len(shown)} more")
    if state and os.path.isdir(state):
        lines.append(f"State: {state}")
        lines += [f"- {line}" for line in state_lines(state)]
    trees = worktree_names(checkout)
    if trees:
        lines.append(f"Worktrees: {len(trees)} ({', '.join(trees[:8])}{', …' if len(trees) > 8 else ''})")
    return "\n".join(lines), any(groups.values())


def run(argv):
    p = argparse.ArgumentParser(prog="coordination-status.py")
    p.add_argument("--cwd", default=os.getcwd())
    p.add_argument("--all", action="store_true", help="every checkout with a background session")
    p.add_argument("--agents-file", help=argparse.SUPPRESS)
    p.add_argument("--projects-root", default=os.path.expanduser("~/.claude/projects"), help=argparse.SUPPRESS)
    p.add_argument("--jobs-root", default=os.path.expanduser("~/.claude/jobs"), help=argparse.SUPPRESS)
    p.add_argument("--now", type=float, default=None, help=argparse.SUPPRESS)
    args = p.parse_args(argv)
    args.claude = watch.claude_binary()
    now = args.now if args.now is not None else time.time()
    agents = watch.read_agents(args)
    if agents is None:
        return "keel status: the sessions list is unreadable; check `claude agents --json --all`"
    by_checkout = {}
    for entry in newest_by_name(agents).values():
        by_checkout.setdefault(checkout_of(entry), []).append(entry)
    if args.all:
        reports = [report(c, entries, args, now) for c, entries in sorted(by_checkout.items())]
        return "\n\n".join(text for text, busy in reports if busy) or "keel status: nothing running, waiting or open"
    checkout = coordination_state.main_checkout(args.cwd) or os.path.realpath(args.cwd)
    mine = [e for c, entries in by_checkout.items() if os.path.realpath(c) == checkout for e in entries]
    return report(checkout, mine, args, now)[0]


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout, sys.stderr):  # UTF-8 and LF, as Claude Code; not a Windows pipe
        stream.reconfigure(encoding="utf-8", newline="\n")
    print(run(sys.argv[1:]))
