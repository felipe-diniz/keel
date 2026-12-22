# The coordination state (`$D`)

Read when writing to `queue.md`, `window.md` or the checkpoint, when closing a delivery, when the state grows, or when
`$D` is in the old place or asks to trust a folder.

## Where it lives

`$D` is `<main checkout>/.claude/coordination-local/`, ignored by its own `.gitignore` (`*`; the project's
`.gitignore` is never edited), next to the versioned profile folder `.claude/coordination/`. Inside the repo, the
workspace trust covers it: `--add-dir "$D"` asks nothing, on any system; a worktree resolves to the same folder.
`coordination-state.py --state-dir --checkout "$CHECKOUT"` prints it (SKILL §0). `git clean -x` in the checkout would
delete it, as it would `.claude/worktrees/`.

The old default, `~/.claude/coordination/<checkout name>/`, sat outside every repo and asked to trust it again on each
launch (on Windows, every time). It keeps working: while it exists and the new folder does not, it is `$D`. The
SessionStart sweep moves it in when no live session may use it (a background session launched with `--add-dir` on it,
or another live session working in this checkout); otherwise it warns once and both stay readable. With no new folder,
the move is one atomic rename: `$D` switches only once everything is there. Into a new folder that already holds
files, it goes file by file and never overwrites; a file both hold with different content stops the whole move (both
listed, nothing moved), an identical one counts as moved. While both folders exist, neither is swept, since each one's
open state may cite what the other holds. On another disk the sweep does not copy (a big state could outlast the hook):
it says to run `coordination-state.py --migrate`, which copies to a staging folder, checks it and renames it into
place. Nothing is deleted except an old file already identical in the new folder; the emptied old folder becomes a
link to the new one where the system allows it. An old folder under another name moves with
`coordination-state.py --migrate --from <old dir> --checkout "$CHECKOUT"`.

What else a coordinator or a front touches outside the repo, none of it passed by `--add-dir`, so none asks for trust:
the plugin's own files (`--settings "$P"`, the skill's references and scripts, read in place), the job's scratch
(`$CLAUDE_JOB_DIR/tmp`), the auto memory and the transcripts under `~/.claude/projects/`, the jobs' state under
`~/.claude/jobs/` (read by the watch and the close) and `claude agents`. Files for the owner go where the owner's
instructions say (a permission, not a trust prompt).

| Path | What it is | Cap | Removed by the sweep |
|---|---|---|---|
| `queue.md` | **only what is open**: owner decisions and approvals still valid (literal, date, scope), active front, queue, owner pending items, the line of each committed front (`<session> <sessionId> <shas>`) and the last green integration gate | ~8 KB | never |
| `queue-archive/YYYY-MM.md` | the closed diary, moved out of `queue.md` when the delivery closes | never read whole; `grep` | after 90 days |
| `window.md` | **only the table** of who holds each resource that exists only once, and each one's queue | ~2 KB | never |
| `prompts/` | the front part of each session's prompt (SKILL §4); `_*.md` are shared blocks | | after 14 days; `_*.md` never |
| `logs/<session>/` | the assembled prompt and the long outputs, text only | | after 3 days |
| `handoff/<session>.md` | the HANDOFF the session maintains, for whoever resumes | | after 14 days |
| `handoff/coordinator.md` | the coordinator checkpoint (SKILL §8): decisions in progress, next step, live sessions with name and full sessionId; rewritten at each checkpoint, never appended | ~4 KB | never |

- The next coordinator reads `queue.md`, `window.md` and the checkpoint: that is why they have a cap
  (`coordination-state.py` CAPS), and the session start warns when one passes it. When closing a delivery, its diary
  goes to `queue-archive/`, `queue.md` keeps what is open, and the line of a returned resource leaves `window.md`.
- A standing owner approval lives in the project memory, not in `queue.md`.
- Nothing in `$D` goes to git; what stays for real goes to the front's PRD or doc and to memory.
- Each front is closed at once with `coordination-sweep.py --close` ([cleanup.md](cleanup.md)). Nobody deletes state by
  hand.

## What the machine and the branch have only one of

The tree is one, with WIP from other sessions and from the owner. The project's resource table is in the profile
(`$P_DIR/profile.md`); the principles always hold:

- **Git index and branch:** commit by temporary index in a shared tree ([commit-by-index.md](commit-by-index.md)).
  Never stash, reset, checkout or restore of someone else's file, clean, `add -A`/`add .`.
- **Shared generator** (ORM client, build cache, Nx daemon, engine project): one at a time, with notice.
- **Dependencies** (`install`, lockfile): only with the window, with no suite running in another session.
- **The owner's servers:** do not stop or restart them; start another only with the window and the owner's yes.
- **Shared indexes** (i18n, `MEMORY.md`, `CLAUDE.md`, risk doc, skills, PRDs, barrels, routes): a targeted insertion
  reread at that moment, never rewrite from an old read; commit by hunk or by key.

The coordinator grants and records it in `window.md`.
