#!/usr/bin/env python3
"""keel: watches the coordinated fronts at no token cost, and ends only when the coordinator has something to do.

The coordinator starts it once, as a background command. It looks every two minutes at `claude agents --json --all`,
at each front's job state and at the tail of its transcript. While nothing needs the coordinator it prints nothing and
no call is made; when something does, it prints one line and exits, and the end of a background command wakes the
session. Events of that line:

- `asks <name>: <what>`: a front is stopped on a permission request, or has waited half an hour for an answer.
- `ended <name> with no report`: a front finished its turn, has nothing running, and sent no message in that turn.
- `wake <name>`: a live front stopped at a usage limit that has already reset; it needs a message to go on.
- `self`: the coordinator's own last turn was cut by a limit that has already reset.
- `checkpoint`: the coordinator's context passed CONTEXT_CAP while it sat idle.

A front that the limit stopped and that the open state still cites is resumed right here, with `claude --bg --resume`
and the lean profile, without waking anyone; the next line mentions it. While the coordinator itself is cut, events
are held: a wake then would be refused and lost.

A front counts when its cwd is in the checkout or when the open state (`queue.md`, `window.md`,
`handoff/coordinator.md`) cites its name. Interactive sessions and the coordinator itself are not fronts.

It ends by itself, with no line to act on, when the coordinator's session is gone or a newer watch took over.

Usage: coordination-watch.py --self <coordinator name> --self-id <its sessionId> --checkout <path> --state <D>
       [--once [--dry-run]]
"""
import argparse
import glob
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time

DEAD = ("done", "stopped", "failed")
OPEN_STATE = ("queue.md", "window.md", "handoff/coordinator.md", "fila.md", "janela.md", "handoff/coordenadora.md")
POLL = 120                   # seconds between looks
CONFIRM = 120                # a permission request must outlive one look: auto mode answers most of them by itself
ANSWER_WAIT = 30 * 60        # a front that ended its turn asking has already sent its message; this is the net
ENDED_WAIT = 10 * 60         # a finished front gets this long to send its report
AGAIN = 24 * 3600            # the same request is not repeated before this while it stays unanswered
RESET_GRACE = 180            # Claude Code continues an open session by itself after the reset: let it go first
RETRY_LIMIT = 30 * 60        # do not resume or wake the same front twice inside this window
RETRY_BILLING = 2 * 3600     # a billing error has no reset time: retry at this cadence
CONTEXT_CAP = 200_000        # tokens of the coordinator's context past which a checkpoint pays off
CHECKPOINT_AGAIN = 6 * 3600  # the owner may be away: do not repeat the checkpoint before this
MAX_AGE = 8 * 86400          # a limit cut older than the longest limit window is not a stall anymore
GONE_LOOKS = 3               # looks without the coordinator in the list before the watch ends
UNREADABLE_LOOKS = 30        # looks with no readable list before saying so
TAIL_BYTES = 512 * 1024
MEMO_FILE = "watch.json"
OWNER_FILE = "watch.owner.json"
HERE = os.path.dirname(os.path.abspath(__file__))
LEAN = os.path.join(HERE, "..", "skills", "coordinate-sessions", "templates", "background-session.settings.json")


def claude_binary():
    found = shutil.which("claude")
    if found:
        return found
    for name in ("claude", "claude.exe"):
        local = os.path.expanduser(os.path.join("~", ".local", "bin", name))
        if os.path.exists(local):
            return local
    hits = sorted(glob.glob(os.path.expanduser(
        "~/.vscode*/extensions/anthropic.claude-code-*/resources/native-binary/claude")))
    return hits[-1] if hits else "claude"


def read_agents(args):
    try:
        if args.agents_file:
            with open(args.agents_file, encoding="utf-8") as f:
                data = json.load(f)
        else:
            out = subprocess.run([args.claude, "agents", "--json", "--all"], capture_output=True, text=True,
                                 timeout=30, encoding="utf-8", errors="replace")
            data = json.loads(out.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if isinstance(data, dict):
        data = data.get("agents", [])
    return [e for e in data if isinstance(e, dict)] if isinstance(data, list) else None


def open_state(state):
    parts = []
    for rel in OPEN_STATE:
        try:
            with open(os.path.join(state, rel), errors="replace", encoding="utf-8") as f:
                parts.append(f.read())
        except OSError:
            pass
    return "\n".join(parts)


def cited(name, text):
    return bool(name) and re.search(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", text) is not None


def transcript_path(root, sid):
    hits = glob.glob(os.path.join(glob.escape(root), "*", glob.escape(sid) + ".jsonl"))
    return max(hits, key=os.path.getmtime) if hits else None


def tail_entries(path):
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - TAIL_BYTES))
            raw = f.read().decode("utf-8", errors="replace")
    except (OSError, TypeError):
        return []
    entries = []
    for line in raw.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and not e.get("isSidechain"):
            entries.append(e)
    return entries


def cut(entry):
    """('limit', resetsAt) / ('billing', None) when the entry is a usage error, else None."""
    if entry.get("type") != "assistant" or not entry.get("isApiErrorMessage"):
        return None
    if entry.get("error") == "rate_limit" or entry.get("apiError") == "usage_limit_reached":
        info = (entry.get("apiErrorParams") or {}).get("rate_limit_info") or entry.get("quotaLimits") or {}
        resets = info.get("resetsAt")
        return ("limit", resets if isinstance(resets, (int, float)) else None)
    if entry.get("error") == "billing_error":
        return ("billing", None)
    return None


def last_turn(path):
    for e in reversed(tail_entries(path)):
        if e.get("type") == "assistant":
            return cut(e)
    return None


def context_tokens(path):
    """The context of the session's last real call: what it sent, read from the cache and wrote to it."""
    for e in reversed(tail_entries(path)):
        message = e.get("message")
        usage = message.get("usage") if e.get("type") == "assistant" and isinstance(message, dict) else None
        if usage and not e.get("isApiErrorMessage"):
            return sum(usage.get(key) or 0 for key in
                       ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        if e.get("subtype") == "compact_boundary":
            return 0
    return 0


def is_prompt(e):
    if e.get("type") != "user" or e.get("isMeta"):
        return False
    content = (e.get("message") or {}).get("content")
    if isinstance(content, str):
        return True
    return isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "text" for b in content)


def reported(path):
    """The front's last turn sent a message (its report, a decision or a request). A turn starts at a prompt or at a
    message from another session; the notice of its own background work only continues it."""
    for e in reversed(tail_entries(path)):
        origin = e.get("origin")
        kind = origin.get("kind") if isinstance(origin, dict) else None
        if e.get("type") == "user" and (kind == "peer" or (is_prompt(e) and kind != "task-notification")):
            return False
        content = (e.get("message") or {}).get("content") if e.get("type") == "assistant" else None
        if isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "tool_use" and
                                             b.get("name") == "SendMessage" for b in content):
            return True
    return False


def job_state(jobs_root, e):
    try:
        with open(os.path.join(jobs_root, str(e.get("id") or ""), "state.json"), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def request_of(e, job):
    """(what the front waits for, seconds it must last to count) or None when it waits for nobody."""
    text = re.sub(r"\s+", " ", str(e.get("waitingFor") or job.get("needs") or "")).strip()[:160]
    if e.get("state") == "blocked":
        return text or "an answer", ANSWER_WAIT
    if e.get("waitingFor") or (job.get("tempo") == "blocked" and job.get("state") == "working"):
        return text or "a permission request", CONFIRM
    return None


def changed_at(path, default):
    try:
        return os.path.getmtime(path)
    except (OSError, TypeError):
        return default


def is_live(e):
    return e.get("state") not in DEAD and ("pid" in e or e.get("status") in ("busy", "idle"))


def hhmm(epoch):
    return time.strftime("%H:%M", time.localtime(epoch))


def is_self(e, args):
    return e.get("sessionId") == args.self_id


def fronts(agents, args, text):
    """The newest session of each front's name."""
    newest = {}
    for e in agents:
        name = e.get("name")
        if e.get("kind") == "interactive" or not name or is_self(e, args) or name == args.self:
            continue
        cwd = (e.get("cwd") or "").rstrip("/")
        if cwd == args.checkout or cwd.startswith(args.checkout + "/") or cited(name, text):
            if name not in newest or (e.get("startedAt") or 0) >= (newest[name].get("startedAt") or 0):
                newest[name] = e
    return newest


def limit_over(stop, now, grace=0):
    kind, resets = stop
    return kind == "billing" or not resets or resets + grace <= now


def due(memo, key, gap, now):
    """True, and noted, when `key` was not acted on in the last `gap` seconds."""
    if now - memo.get(key, 0) < gap:
        return False
    memo[key] = now
    return True


def retry_gap(stop):
    return RETRY_BILLING if stop[0] == "billing" else RETRY_LIMIT


def look_at_front(name, e, args, text, memo, now):
    """(event or None, whether to resume it) for one front. `memo` keeps, across looks and restarts of the watch, when
    a request was first seen (`since`), when it was told (`asks`) and which fronts were seen working (`worked`)."""
    path = transcript_path(args.projects_root, e.get("sessionId") or "-")
    stop = last_turn(path) if path else None
    job = job_state(args.jobs_root, e)
    alive = is_live(e)
    if alive or e.get("state") == "blocked":
        if stop and e.get("state") == "blocked":
            wake = alive and limit_over(stop, now) and due(memo, "limit " + name, retry_gap(stop), now)
            return (f"wake {name}" if wake else None), False
        request = request_of(e, job)
        if request:
            what, lasting = request
            since = memo.setdefault("since " + name, now)
            told = now - since >= lasting and due(memo, "asks " + name, AGAIN, now)
            return (f"asks {name}: {what}" if told else None), False
        memo.pop("since " + name, None)
        memo.pop("asks " + name, None)
        if e.get("status") != "idle" or (job.get("inFlight") or {}).get("tasks"):
            memo["worked " + name] = now
            return None, False
    elif stop and e.get("state") in ("stopped", "failed") and cited(name, text):
        recent = now - changed_at(path, 0) < MAX_AGE
        resume = recent and limit_over(stop, now) and due(memo, "limit " + name, retry_gap(stop), now)
        return None, resume
    if "worked " + name not in memo:
        return None, False
    if path and reported(path):
        memo.pop("worked " + name)
        return None, False
    if now - max(memo["worked " + name], changed_at(path, 0)) < ENDED_WAIT:
        return None, False
    memo.pop("worked " + name)
    return f"ended {name} with no report", False


def look(agents, args, memo, now):
    """(events, fronts to resume) of one look. Changes only `memo`."""
    text = open_state(args.state)
    own = transcript_path(args.projects_root, args.self_id)
    own_cut = last_turn(own) if own else None
    held = own_cut is not None and not limit_over(own_cut, now, RESET_GRACE)
    events, resume = [], []
    for name, e in sorted(fronts(agents, args, text).items()):
        kept = dict(memo)
        event, again = look_at_front(name, e, args, text, memo, now)
        if again:
            resume.append((name, e))
        if event and held:  # nobody can hear it now: forget it was told, so that it is told after the reset
            memo.clear()
            memo.update(kept)
        elif event:
            events.append(event)
    if held or not own:
        return events, resume
    if own_cut and due(memo, "self", retry_gap(own_cut), now):
        events.append("self: your last turn was cut by the usage limit, which has reset; continue the interrupted step")
    context = context_tokens(own)
    if context >= CONTEXT_CAP and not own_cut and now - changed_at(own, now) >= POLL and \
            due(memo, "checkpoint " + args.self_id, CHECKPOINT_AGAIN, now):
        events.append(f"checkpoint: your context is at {context // 1000}k tokens")
    return events, resume


def launch(args, name, entry):
    prompt = (f"keel watch: the usage limit that stopped this session has reset. Continue the interrupted step from "
              f"your HANDOFF ({os.path.join(args.state, 'handoff', name + '.md')}); the coordinator is {args.self}.")
    cmd = [args.claude, "--bg", "--resume", entry["sessionId"], "-n", name, "--settings", args.settings,
           "--add-dir", args.state, "--permission-mode", "auto", prompt]
    cwd = entry.get("cwd") if os.path.isdir(entry.get("cwd") or "") else None
    try:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=60,
                              encoding="utf-8", errors="replace").returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def load_memo(state, now):
    """What the last looks left, without the entries nobody can need anymore."""
    data = read_json(os.path.join(state, MEMO_FILE))
    return {k: v for k, v in data.items() if isinstance(v, (int, float)) and now - v < MAX_AGE}


def one_look(args, memo, now):
    """The events of one look with the resumes done, or None when the sessions list can't be read."""
    agents = read_agents(args)
    if agents is None:
        return None, None
    before = dict(memo)
    events, resume = look(agents, args, memo, now)
    resumed = []
    for name, entry in resume:
        if args.dry_run:
            resumed.append(f"would resume {name}")
        elif launch(args, name, entry):
            resumed.append(f"resumed {name}")
        else:
            events.append(f"resume failed {name}")
    if memo != before and not args.dry_run:
        write_json(os.path.join(args.state, MEMO_FILE), memo)
    here = any(is_self(e, args) and e.get("state") not in DEAD for e in agents)
    return (events, resumed), here


def line(events, resumed):
    return "keel watch: " + "; ".join(events + resumed)


def running(pid):
    """False only when the process is known to be gone. Windows has no harmless probe: the heartbeat decides there."""
    if os.name == "nt" or not isinstance(pid, int):
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        pass
    return True


def take_over(args, now):
    """This watch's token, or None when one for the same coordinator is already looking."""
    path = os.path.join(args.state, OWNER_FILE)
    owner = read_json(path)
    if owner.get("session") == args.self_id and now - changed_at(path, 0) < 3 * args.poll and running(owner.get("pid")):
        return None
    token = f"{os.getpid()}-{now}"
    write_json(path, {"session": args.self_id, "token": token, "pid": os.getpid()})
    return token


def watch(args):
    if not os.path.isdir(args.state):
        return f"keel watch: no state directory at {args.state} (check --state)"
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # so that a stopped watch leaves no owner file behind
    token = take_over(args, time.time())
    if token is None:
        return "keel watch: already running for this session; nothing to do"
    owner, resumed, gone, unreadable = os.path.join(args.state, OWNER_FILE), [], 0, 0
    try:
        while True:
            now = time.time()
            if read_json(owner).get("token") != token:
                return "keel watch: replaced by a newer one; nothing to do"
            os.utime(owner)
            found, here = one_look(args, load_memo(args.state, now), now)
            unreadable = unreadable + 1 if found is None else 0
            if unreadable >= UNREADABLE_LOOKS:
                return "keel watch: the sessions list is unreadable; check `claude agents --json --all`"
            if found is not None:
                resumed += found[1]
                gone = 0 if here else gone + 1
                if gone >= GONE_LOOKS:
                    return "keel watch: the coordinator's session is not in the list (check --self-id); nothing to do"
                if found[0]:
                    return line(found[0], resumed)
            time.sleep(args.poll)
    finally:
        if read_json(owner).get("token") == token:
            os.unlink(owner)


def run(argv):
    p = argparse.ArgumentParser(prog="coordination-watch.py")
    p.add_argument("--self", required=True, help="the coordinator's session name")
    p.add_argument("--self-id", required=True, help="the coordinator's full sessionId")
    p.add_argument("--checkout", required=True)
    p.add_argument("--state", required=True, help="the coordination state directory ($D)")
    p.add_argument("--settings", default=os.path.normpath(LEAN))
    p.add_argument("--claude", default=None)
    p.add_argument("--once", action="store_true", help="one look, then exit")
    p.add_argument("--dry-run", action="store_true", help="with --once: no launch, no state written")
    p.add_argument("--poll", type=float, default=POLL, help=argparse.SUPPRESS)
    p.add_argument("--agents-file", help=argparse.SUPPRESS)
    p.add_argument("--projects-root", default=os.path.expanduser("~/.claude/projects"), help=argparse.SUPPRESS)
    p.add_argument("--jobs-root", default=os.path.expanduser("~/.claude/jobs"), help=argparse.SUPPRESS)
    p.add_argument("--now", type=float, default=None, help=argparse.SUPPRESS)
    args = p.parse_args(argv)
    if args.dry_run and not args.once:
        p.error("--dry-run needs --once")
    args.checkout = os.path.abspath(os.path.expanduser(args.checkout)).rstrip("/")
    args.state = os.path.abspath(os.path.expanduser(args.state))
    args.claude = args.claude or claude_binary()
    if not args.once:
        return watch(args)
    now = args.now if args.now is not None else time.time()
    found, _ = one_look(args, load_memo(args.state, now), now)
    if found is None:
        return "keel watch: the sessions list is unreadable; check `claude agents --json --all`"
    return line(*found) if any(found) else "keel watch: nothing to do"


def main(argv=None):
    print(run(sys.argv[1:] if argv is None else argv), flush=True)
    return 0


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout, sys.stderr):  # UTF-8 and LF, as Claude Code; not a Windows pipe
        stream.reconfigure(encoding="utf-8", newline="\n")
    sys.exit(main())
