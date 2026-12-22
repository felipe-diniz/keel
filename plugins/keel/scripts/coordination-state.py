#!/usr/bin/env python3
"""Where the coordination state (`$D`) lives, and the move of the old folder into the checkout.

The state lives in `<main checkout>/.claude/coordination-local/`, ignored by its own `.gitignore` (`*`): inside the
repository, so the workspace trust of the repo covers it and `--add-dir` of it asks nothing; a worktree resolves to the
main checkout's folder. It sits next to the versioned profile folder `.claude/coordination/`, never in it.

The old default, `~/.claude/coordination/<checkout name>/`, sat outside every repo, under home: each `--add-dir` of it
asked to trust the folder again (on Windows on every launch). It keeps working: while it exists and the new folder
does not, it is still the state. At session start it moves into the checkout only when no live session may still use
it: a background session launched with `--add-dir` on it (its job's `respawnFlags`; flags that can't be read count as
in use when the session works in this checkout) or another live session working in this checkout. Otherwise one
warning, and both stay readable. The move goes file by file and never overwrites: a name the new folder already has
stays in the old one and is listed. Nothing is ever deleted; the emptied old folder becomes a link to the new one where
the system allows it.

Usage:
  coordination-state.py --state-dir [--checkout <path>]   prints `$D` for the checkout (creating the new folder when
                                                          neither exists)
  coordination-state.py --migrate [--checkout <path>] [--from <old dir>]
                                                          moves an old folder now, with the same live-session check
                                                          (`--from` for one not named after the checkout)
"""
import filecmp
import glob
import json
import os
import shutil
import subprocess
import sys

NEW_DIR = os.path.join(".claude", "coordination-local")
# The coordination skill wrote to this literal path, whatever CLAUDE_CONFIG_DIR says.
LEGACY_ROOT = os.path.join("~", ".claude", "coordination")
# Bytes each open-state file may hold: whoever resumes the coordination reads all three (references/state.md).
CAPS = {"queue.md": 8 * 1024, "window.md": 2 * 1024, "handoff/coordinator.md": 4 * 1024}
DEAD_STATES = ("done", "stopped", "failed")


def git(cwd, *args):
    return subprocess.run(["git", "-C", cwd] + list(args), capture_output=True, timeout=8,
                          encoding="utf-8", errors="replace")


def main_checkout(cwd):
    """The main checkout's root for any path inside it or inside one of its worktrees, or None outside a repo."""
    try:
        result = git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
        if result.returncode != 0:
            result = git(cwd, "rev-parse", "--git-common-dir")
        if result.returncode != 0:
            return None
        common = os.path.realpath(os.path.join(cwd, result.stdout.strip()))
        if os.path.basename(common) == ".git":
            return os.path.dirname(common)
        top = git(cwd, "rev-parse", "--show-toplevel")
        return os.path.realpath(top.stdout.strip()) if top.returncode == 0 and top.stdout.strip() else None
    except (OSError, subprocess.SubprocessError):
        return None


def legacy_root():
    return os.path.expanduser(LEGACY_ROOT)


def legacy_dir(checkout):
    return os.path.join(legacy_root(), os.path.basename(checkout.rstrip("/\\")))


def ensure_ignored(state):
    """The folder ignores itself, so the project's `.gitignore` is never edited."""
    path = os.path.join(state, ".gitignore")
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("*\n")


def resolve(cwd, create=False):
    """`$D` for the checkout of `cwd`: the new folder when it exists, else the old one when it exists, else the new one
    (created, with its `.gitignore`, only with `create`). None outside a repo."""
    checkout = main_checkout(cwd)
    if not checkout:
        return None
    new, old = os.path.join(checkout, NEW_DIR), legacy_dir(checkout)
    if os.path.isdir(new) and (has_content(new) or not os.path.isdir(old)):
        if create:
            ensure_ignored(new)
        return new
    if os.path.isdir(old):
        return old
    if create:
        os.makedirs(new, exist_ok=True)
        ensure_ignored(new)
    return new


# --- who may still use the old folder --------------------------------------------------------------------------------

def claude_binary():
    found = shutil.which("claude")
    if found:
        return found
    candidates = [os.path.expanduser(os.path.join("~", ".local", "bin", name)) for name in ("claude", "claude.exe")]
    candidates += sorted(glob.glob(os.path.expanduser(
        "~/.vscode*/extensions/anthropic.claude-code-*/resources/native-binary/claude")))[-1:]
    return next((path for path in candidates if os.path.isfile(path)), None)


def live_agents():
    """The live sessions of this machine (`claude agents --json`), or None when the list can't be read."""
    binary = claude_binary()
    if not binary:
        return None
    try:
        result = subprocess.run([binary, "agents", "--json"], capture_output=True, timeout=8,
                                encoding="utf-8", errors="replace")
        sessions = json.loads(result.stdout) if result.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return [item for item in sessions if isinstance(item, dict)] if isinstance(sessions, list) else None


def is_live(agent):
    return agent.get("state") not in DEAD_STATES and ("pid" in agent or agent.get("status") in ("busy", "idle"))


def respawn_flags(jobs_root, agent):
    """The command-line flags a background session was launched with, or None when they can't be read."""
    job = agent.get("id")
    if not isinstance(job, str) or not job or os.sep in job or "/" in job:
        return None
    try:
        with open(os.path.join(jobs_root, job, "state.json"), encoding="utf-8") as handle:
            flags = json.load(handle).get("respawnFlags")
    except (OSError, ValueError, AttributeError):
        return None
    return flags if isinstance(flags, list) and all(isinstance(flag, str) for flag in flags) else None


def added_dirs(flags):
    """The values of `--add-dir` (variadic: every word up to the next option) and `--add-dir=<dir>`."""
    found, index = [], 0
    while index < len(flags):
        flag = flags[index]
        index += 1
        if flag.startswith("--add-dir="):
            found.append(flag.split("=", 1)[1])
        elif flag == "--add-dir":
            while index < len(flags) and not flags[index].startswith("-"):
                found.append(flags[index])
                index += 1
    return found


def canonical(path):
    return os.path.normcase(os.path.realpath(os.path.expanduser(path)))


def within(path, root):
    path = canonical(path)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def live_users(checkout, old, agents, jobs_root, current_session):
    """The names of the live sessions that may still use the old folder."""
    old_root, checkout_root, users = canonical(old), canonical(checkout), []
    for agent in agents:
        if not is_live(agent):
            continue
        name = str(agent.get("name") or agent.get("sessionId") or "?")
        cwd = agent.get("cwd") if isinstance(agent.get("cwd"), str) else ""
        flags = respawn_flags(jobs_root, agent)
        if flags is not None:
            dirs = [canonical(os.path.join(cwd, d) if cwd else d) for d in added_dirs(flags)]
            if any(within(d, old_root) or within(old_root, d) for d in dirs):
                users.append(name)
            continue
        if agent.get("sessionId") != current_session and cwd and within(cwd, checkout_root):
            users.append(name)
    return users


# --- the move --------------------------------------------------------------------------------------------------------

def has_content(folder):
    """True when the folder holds anything besides its own `.gitignore`."""
    try:
        return any(name != ".gitignore" for name in os.listdir(folder))
    except OSError:
        return False


def same_device(a, b):
    try:
        return os.stat(a).st_dev == os.stat(b).st_dev
    except OSError:
        return False


def same_file(a, b):
    if os.path.islink(a) or os.path.islink(b):
        return os.path.islink(a) and os.path.islink(b) and os.readlink(a) == os.readlink(b)
    return os.path.isfile(b) and filecmp.cmp(a, b, shallow=False)


def plan_merge(old, new):
    """(to move, already in new, clashes): relative paths of every file and link under `old`."""
    move, already, clash = [], [], []
    for base, dirs, files in os.walk(old):
        rel_base = os.path.relpath(base, old)
        names = files + [d for d in dirs if os.path.islink(os.path.join(base, d))]
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(base, d))]
        for name in names:
            rel = os.path.normpath(os.path.join(rel_base, name))
            if rel == ".gitignore":
                continue
            target = os.path.join(new, rel)
            parts = rel.split(os.sep)
            blocked = any(os.path.lexists(os.path.join(new, *parts[:k])) and
                          not os.path.isdir(os.path.join(new, *parts[:k])) for k in range(1, len(parts)))
            if blocked:
                clash.append(rel)
            elif os.path.lexists(target):
                (already if same_file(os.path.join(old, rel), target) else clash).append(rel)
            else:
                move.append(rel)
    return move, already, clash


def move_file(source, target):
    """Moves one file or link and never overwrites: a hard link, or else an exclusive copy; False when the target
    exists."""
    if os.path.islink(source):
        try:
            os.symlink(os.readlink(source), target)
        except FileExistsError:
            return False
        os.unlink(source)
        return True
    try:
        os.link(source, target)
    except FileExistsError:
        return False
    except OSError:
        created = False
        try:
            with open(source, "rb") as src, open(target, "xb") as dst:
                created = True
                shutil.copyfileobj(src, dst)
        except FileExistsError:
            if not created:
                return False
            raise
        except BaseException:
            if created:
                os.unlink(target)
            raise
        try:
            shutil.copystat(source, target)
        except OSError:
            pass
    os.unlink(source)
    return True


def merge_into(old, new, move, already):
    """Moves the planned files and drops the old copies already identical in new; returns what stayed."""
    stayed = []
    for rel in move:
        try:
            os.makedirs(os.path.dirname(os.path.join(new, rel)), exist_ok=True)
            if not move_file(os.path.join(old, rel), os.path.join(new, rel)):
                stayed.append(rel)
        except OSError:
            stayed.append(rel)
    for rel in already:
        try:
            os.unlink(os.path.join(old, rel))
        except OSError:
            stayed.append(rel)
    return [path.replace(os.sep, "/") for path in stayed]


def copy_whole(old, new):
    """Copies old to a staging folder next to new, checks every file, then renames it into place (atomic): new exists
    only complete. Then the old copy goes. Returns what stayed in old."""
    for stale in glob.glob(glob.escape(new) + ".keel-partial-*"):
        shutil.rmtree(stale, ignore_errors=True)
    staging = "{}.keel-partial-{}".format(new, os.getpid())
    shutil.copytree(old, staging, symlinks=True)
    source, copy = snapshot_sizes(old), snapshot_sizes(staging)
    if source != copy:
        shutil.rmtree(staging, ignore_errors=True)
        raise OSError("the copy differs from the source")
    os.rename(staging, new)
    shutil.rmtree(old, ignore_errors=True)
    return sorted(snapshot_sizes(old)) if os.path.lexists(old) else []


def snapshot_sizes(folder):
    sizes = {}
    for base, dirs, files in os.walk(folder):
        for name in files + [d for d in dirs if os.path.islink(os.path.join(base, d))]:
            path = os.path.join(base, name)
            sizes[os.path.relpath(path, folder)] = os.lstat(path).st_size
    return sizes


def remove_empty_dirs(root):
    for base, _, _ in sorted(os.walk(root), key=lambda item: -len(item[0])):
        try:
            os.rmdir(base)
        except OSError:
            pass


def marker(checkout):
    return os.path.join(legacy_root(), "." + os.path.basename(checkout.rstrip("/\\")) + ".keel-migration")


def warn_once(checkout, key, text):
    path = marker(checkout)
    try:
        with open(path, encoding="utf-8") as handle:
            if handle.read().strip() == key:
                return ""
    except OSError:
        pass
    try:
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(key + "\n")
    except OSError:
        pass
    return text


def manual_line(checkout):
    launcher = os.path.join(os.path.dirname(os.path.abspath(__file__)), "run-python.sh").replace(os.sep, "/")
    return "sh {} coordination-state.py --migrate --checkout {}".format(launcher, checkout)


def migrate(cwd, agents, jobs_root, current_session, old=None, allow_copy=False):
    """Moves the old folder into the checkout when nobody may still use it; returns the line to print, or "".

    All or nothing on content: a file the new folder holds under the same name with other content stops the move. New
    absent (or only its `.gitignore`): one atomic rename, or with `allow_copy` (never at session start, where a big copy
    could outlast the hook) a checked copy renamed into place. New with content: file by file, never overwriting."""
    checkout = main_checkout(cwd)
    if not checkout:
        return ""
    old = old or legacy_dir(checkout)
    if os.path.islink(old) or not os.path.isdir(old):
        return ""
    new = os.path.join(checkout, NEW_DIR)
    if agents is None:
        return warn_once(checkout, "unreadable", (
            "keel: this project's coordination state is still in {} (the old place, outside the repo): the live "
            "sessions list could not be read, so it was not moved to {}. Keep using the old path; it moves at a later "
            "session start.\n").format(old, new))
    users = live_users(checkout, old, agents, jobs_root, current_session)
    if users:
        return warn_once(checkout, "live", (
            "keel: this project's coordination state stays in {} while live session(s) may use it ({}): keep that "
            "path for them. It moves to {} (inside the checkout, no trust prompt) at a session start after they "
            "close.\n").format(old, ", ".join(sorted(users)), new))
    if not allow_copy and not same_device(old, checkout):
        return warn_once(checkout, "copy", (
            "keel: this project's coordination state stays in {}: it is on another disk than the checkout, and a copy "
            "at session start could outlast the hook. Once no front uses it, run `{}`.\n").format(
                old, manual_line(checkout)))
    if has_content(new):
        move, already, clash = plan_merge(old, new)
        if clash:
            shown = ", ".join(c.replace(os.sep, "/") for c in clash[:5]) + (
                " and {} more".format(len(clash) - 5) if len(clash) > 5 else "")
            return warn_once(checkout, "clash", (
                "keel: this project's coordination state is in two places, {} (the one in use) and the old {}, with "
                "different files under the same name: {}. Nothing was moved and neither is swept while both exist; "
                "merge those files by hand and the next session start moves the rest.\n").format(new, old, shown))
        stayed = merge_into(old, new, move, already)
        remove_empty_dirs(old)
        if os.path.isdir(old) and os.listdir(old) == [".gitignore"]:
            os.unlink(os.path.join(old, ".gitignore"))
            os.rmdir(old)
    else:
        if not os.path.exists(os.path.join(old, ".gitignore")):
            ensure_ignored(old)
        if os.path.isdir(new):
            os.unlink(os.path.join(new, ".gitignore")) if os.path.exists(os.path.join(new, ".gitignore")) else None
            os.rmdir(new)
        os.makedirs(os.path.dirname(new), exist_ok=True)
        try:
            os.rename(old, new)
            stayed = []
        except OSError:
            if not allow_copy:
                return warn_once(checkout, "copy", (
                    "keel: this project's coordination state stays in {}: it could not be renamed into {} (another "
                    "disk?). Once no front uses it, run `{}`.\n").format(old, new, manual_line(checkout)))
            stayed = copy_whole(old, new)
    linked = False
    if not os.path.lexists(old):
        try:
            os.symlink(new, old, target_is_directory=True)
            linked = True
        except OSError:
            pass
    try:
        os.unlink(marker(checkout))
    except OSError:
        pass
    text = ("keel: moved this project's coordination state from {} to {}: inside the checkout, covered by its trust "
            "(no prompt for --add-dir) and ignored by git. Use that path as $D from now on{}.").format(
                old, new, "; the old path links to it" if linked else "")
    if stayed:
        shown = ", ".join(stayed[:5]) + (" and {} more".format(len(stayed) - 5) if len(stayed) > 5 else "")
        text += (" {} item(s) could not be moved and stayed in {}: {}. Neither folder is swept while both exist; the "
                 "next session start retries.").format(len(stayed), old, shown)
    return text + "\n"


def main(argv):
    import argparse
    parser = argparse.ArgumentParser(prog="coordination-state.py")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--state-dir", action="store_true", help="print $D for the checkout")
    mode.add_argument("--migrate", action="store_true", help="move the old folder into the checkout now")
    parser.add_argument("--checkout", default=os.getcwd())
    parser.add_argument("--from", dest="old", help="the old folder, when not named after the checkout")
    parser.add_argument("--jobs-root", default=os.path.expanduser(os.path.join("~", ".claude", "jobs")),
                        help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.state_dir:
        state = resolve(args.checkout, create=True)
        if not state:
            print("not inside a git repository: {}".format(args.checkout), file=sys.stderr)
            return 1
        print(state)
        return 0
    old = os.path.abspath(os.path.expanduser(args.old)) if args.old else None
    out = migrate(args.checkout, live_agents(), args.jobs_root, os.environ.get("CLAUDE_SESSION_ID"), old,
                  allow_copy=True)
    print(out.strip() or "nothing to move")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout, sys.stderr):  # UTF-8 and LF, as Claude Code; not a Windows pipe
        stream.reconfigure(encoding="utf-8", newline="\n")
    sys.exit(main(sys.argv[1:]))
