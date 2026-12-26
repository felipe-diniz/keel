# keel

A [Claude Code](https://code.claude.com) plugin that ships a ready-made working method: five agents, a single pre-commit review gate, a skill for running several fronts in parallel as background sessions, web skills (public sites, product screens, the modern web platform, SEO), an LGPD skill that teaches the law and hunts personal-data leaks in code, and per-developer versioned project memory. The main session thinks and decides. Wide reading, isolated writing and web research run outside it, in separate contexts.

Install it and start working. There is no setup step.

![keel in a Claude Code session](docs/media/demo.gif)

## Why use it

**Quality where it matters**

- There is one review gate, `keel:critical-review`, before the commit. It runs only when the session changed a critical-risk invariant (money, auth, tenant isolation and the like).
- It runs once, at the end, with tests green, at max effort. It reviews the critical hunks and their siblings (callers, consumers, the tests on that path).
- Changes with no critical risk ship with tests and lint. Docs, i18n and the rest pay no review tax.
- The `implement` agent does not touch critical domains. That work stays in the main session.

**Lower cost and faster sessions**

- Wide reading goes to `keel:explore` (haiku, read-only), which returns only a synthesis with `file:line` references. Isolated writing goes to `keel:implement` (sonnet), and tests to `keel:test` (sonnet), reviewed by the main session. Web research goes to `keel:research` (sonnet). The main context stays small, so each turn is cheaper and compaction comes later.
- The lean profile used for background sessions cut the per-call base from 72k to 40k tokens. The skill listing in background sessions went from 22,662 to 4,779 characters.
- Each rule lives in one place, and a skill keeps a short core with the detail in references read on demand. In 3.4.0 the coordinator's core went from 23,395 to 19,693 bytes, under the 20,000 characters that come back after compaction, and what every session carries stayed at about 13.8 KB with a new skill on board. Test-pinned caps keep it there ([CHANGELOG](CHANGELOG.md)).
- The 400k compaction window cost the same as 300k in measurement and compacts less often. Each compaction loses detail.
- The rules say what compaction must preserve: the request in the user's own words, literal approvals, files, commands with their results, and the gate state.

**Long autonomous runs**

- Parallel fronts run as real background sessions (`claude --bg`) for 12 to 20 hours, one session per front, with a queue, a resource window and a commit mode.
- Questions from every front are asked up front, before the run starts.
- With nobody there to type `/clear`, a relay replaces it: the coordinator opens its successor, checks that it is alive and exits.

**Shared, versioned memory per developer**

- Each developer writes to their own folder in `.claude/memory/`, so merges never conflict on the index. The team still reads each other's lessons, and git gives history and review. Details in [Versioned memory](#versioned-memory).

**Guardrails enforced by hooks, not by hope**

- The gate hook refuses a call without a briefing, and asks for confirmation on a second pass with no commit since the last.
- Inside the reviewer, a Bash guard blocks anything that changes state: git that mutates the tree, writes outside the temp directory, full test suites, builds, servers, migrations, package installs and external network.
- A secret guard keeps private keys, tokens in known formats and passwords in connection URLs out of memory.
- In a coordinated front, a removal Claude Code can't read is refused at once with the way to rewrite it, instead of leaving the front stopped on a prompt nobody sees. The hook only refuses, it never approves.
- In every session, git hooks are not skipped: `git commit --no-verify` (or `-n`), `git push --no-verify` and swapping `core.hooksPath` are refused; when you authorize it, you run the command yourself.
- The desktop app's session tools are refused: a front opens as a `claude --bg` session with the lean profile, its own worktree and the rules footer, not as an app session that starts without them.
- Editing a lint, type, test, format or size config brings the agent a reminder: don't loosen a rule or raise a ceiling to make a check pass; fix the code.

**A direct output style**

- `keel:direct` starts with the result, with no preamble. It cuts response text, which is the most expensive token (output), and skips the "may I proceed?" round trip on routine work.
- Decisions that belong to you become questions with the recommended option first.
- All plugin text is in English; the session still answers in your language.

**Zero setup**

- Install and start. It keeps itself up to date: the first session turns on background auto-update for its marketplace (`/keel:auto-update off` to opt out).
- If you had copied the agents, hooks, skill or rules into `~/.claude` by hand, `/keel:migrate` removes those copies so nothing runs twice.

## What's included

| Piece | Name | Role |
| --- | --- | --- |
| Agent | `keel:explore` | Wide reading of local code and docs. Read-only, haiku, starts without the CLAUDE.md. |
| Agent | `keel:implement` | Isolated, non-critical writing: a new file, docs, a mechanical refactor. |
| Agent | `keel:test` | Writes and fixes tests from the behaviors the main session lists, critical paths included; never production code. Loads the project's test skill and returns red/green evidence for the main session to review. Sonnet. |
| Agent | `keel:research` | Web research: providers, external docs, prices, limits, rules. |
| Agent | `keel:critical-review` | Pre-commit gate for critical risk: review, QA of the critical slice, measurement, tests and the rule's doc. Returns APPROVED or BLOCKED. |
| Hook | gate | Refuses the gate call without `Request:`, `Scope:`, `Verified:` and `Risk:`, or with a `model`/`effort` override. A qualified label (`Scope (critical slice):`) counts. Asks for confirmation on a 2nd pass with no commit since the last; after a commit, the next delivery has its own pass. |
| Hook | Bash guard | In every session, refuses skipping git hooks (`git commit --no-verify` or `-n`, `git push --no-verify`, `git -c core.hooksPath=...`, `git config core.hooksPath <value>`); `-n` in other git commands and the words inside a message or a heredoc pass. Inside `keel:critical-review`, also refuses anything that changes state: the gate reads and measures. |
| Hook | app sessions | Refuses the desktop app's `start_session` and `hand_off_to_session`, with the way to open the front through `keel:coordinate-sessions`. `KEEL_ALLOW_APP_SESSIONS=1` turns it off. |
| Hook | rules | At session start and after every compaction, puts the routing, critical-risk, gate and compaction rules in context ([rules.md](plugins/keel/rules.md)). |
| Hook | memory | At session start, injects the other developers' memory indexes, and warns when your `MEMORY.md` passes what Claude Code loads (200 lines or 25 KB). In a project that already versions memory per developer, it can create your folder and link it when nothing has to move. |
| Hook | coordination sweep | At session start, moves an old `~/.claude/coordination/<project>/` into the checkout's `.claude/coordination-local/` when no live session uses it, and removes expired coordination state (logs after 3 days, handoffs and prompts after 14, the archived diary after 90) and the expired safety refs. Keeps what a live session owns and what the open state cites by path. With `--close <session>`, the coordinator removes one closed front's state, scratch, worktree and window lines at once. |
| Hook | auto-update | At the first session after the install, turns on background auto-update for keel's marketplace in `~/.claude/settings.json`, with a backup. Respects an explicit `off`, managed settings and the project's settings. |
| Hook | effort | At session start, when nothing decides the effort of the session's model (Claude 5.5 or newer; from the hook input, or else the newest transcript's), saves `high` for it under `modelSettings` in `~/.claude/settings.json`, with a backup; it applies from the next session on. Respects a level saved with `/effort`, `CLAUDE_CODE_EFFORT_LEVEL`, managed settings and the project's settings. |
| Hook | front removal guard | Only in a background session, as the coordinated fronts are (Claude Code sets `CLAUDE_JOB_DIR` there): when Claude Code is about to ask a person about an `rm` it can't read for sure, refuses it at once and tells the front how to rewrite it. It never approves; every other prompt opens as usual. |
| Hook | memory secret guard | Refuses a Write or Edit into memory that contains a credential. |
| Hook | clean-code | At session start, suggests `/keel:clean-code` when a code project has no size budget or its package is behind. After each Write/Edit, warns the agent when the edited file passes its ceiling (or 1,000 lines without a budget), and reminds it not to loosen a lint, type, test, format or size config to make a check pass; never blocks. |
| Output style | `keel:direct` | Proactive outside critical risk and business rules. Starts with the result, no preamble. A user decision becomes a question with the recommended option first. Comes on with the plugin ([direct.md](plugins/keel/output-styles/direct.md)). |
| Skill | `/keel:coordinate-sessions` | Coordinates fronts in `claude --bg` sessions. |
| Skill | `/keel:web-craft` | Public sites and landing pages: design that does not look generic and keeps the brand, motion with GSAP, ScrollTrigger and Lenis plus a Three.js scene delivered by default on a new site or redesign (ready recipe in `stack.md`), ideas brought unasked and a share-ready link (`proactive.md`), marketing copy, Core Web Vitals (the thresholds every skill links to) and verification on the rendered page. A project's own design or frontend skill wins where it is more specific. |
| Skill | `/keel:product-ui` | Screens of a product or app: type, spacing and radius scales, color as signal, buttons, fields, modals, tables and status badges, work screens, the casual-user ruler, interface copy and the UI audit rubric. Defaults for a project without a design system; the project's own wins. |
| Skill | `/keel:web-platform` | The modern web platform for any screen: Baseline as the support policy, forms and autofill, accessibility, INP and navigation (bfcache, Speculation Rules, view transitions), dialog, popover and anchor positioning, modern CSS, Temporal and time zones, client security (CSP, Trusted Types, SRI, sanitizing, passkeys), each mapped to Next.js App Router and React 19, plus React Compiler and react-hook-form pitfalls. Support claims checked on webstatus.dev with the date. |
| Skill | `/keel:seo` | SEO and AI search of a public site: crawl and indexing, canonical, hreflang, sitemap and robots, structured data with the retired types, AI crawlers and `llms.txt`, E-E-A-T and YMYL health content, images and social cards, and the audit rubric. |
| Skill | `/keel:lgpd` | Brazil's LGPD, two modes. Teach: legal bases (arts. 7 and 11), health data, data subject rights, controller vs processor in a multi-tenant SaaS, retention, anonymization, international transfer, incident deadlines of Res. CD/ANPD 15/2024, records and RIPD, with the article for each claim and "to validate" for what is counsel's. Hunt: a procedure with grep signals, severity and fix for personal data in logs, alerts, APM and analytics, cross-tenant access, plain-text sensitive fields, exports, missing purge, consent, debug routes and secrets. It does not replace the encarregado (DPO) or counsel. |
| Skill | `/keel:security` | Defensive security for the team's own systems, four modes. Respond: the order after an intrusion (evidence, contain, scope, close, rotate, remove persistence, restore), with production changes proposed as exact steps for a person to approve. Hunt: 14 patterns with signal, fix and test (authentication, authorization, injection, SSRF, upload, sign-in, limits, money flows, CI, desktop clients). Detect: automated attacks in exported logs. Harden: any host, with files for servers (VPS, virtual machine, Docker, Windows), AWS and Google Cloud. No exploits, no attacks. Isolation and personal data stay with `lgpd`, the browser side with `web-platform`. |
| Skill | `/keel:clean-code` | Clean code with numbers, equal in every project: one responsibility per file, new files up to 1,000 lines with a ratchet for existing ones, CRAP < 10, structural duplication >= 0.8 removed or justified, behavior tests and mutants killed, refactoring with behavior pinned. Measures with Robert C. Martin's crapper, dryer and mutator, pinned by SHA, hash-checked and run without network. A project's own architecture skill wins where more specific. |
| Skill | `/keel:showcase` | Marketing and release-note media from the project's real screens with seed data: vertical Reel 1080x1920, landscape release video 1920x1080 with WebVTT, post art, carousel and covers, kinetic or word-timed captions, optional ElevenLabs narration and music (a music file works without a key), and the copy method for social posts and release notes with the WhatsApp message. Configured per project in `.claude/showcase.json`; the owner publishes. |
| Skill | `/keel:human-text` | Text people read or hear, clear at first read and sounding like a person wrote it, in pt-BR and English: interface, errors, guides, release notes, messages, posts, scripts, narration, dialogue, stories and game text. The plain-words test, what to leave unexplained, a catalogue of machine-writing habits with bad and good examples, how to review a batch, and text for children by age band (what never to say to a child, and the ECA Digital articles that touch the text). `text-check.py` finds the mechanical part. The goal is the reader, not an AI detector. A project's own text skill wins. |
| Command | `/keel:migrate` | Removes an old manual install and the plugin under its old name (see below). |
| Command | `/keel:auto-update` | Turns keel's background auto-update on or off, or shows where it stands. A hook turns it on at the first session after the install. |
| Command | `/keel:status` | Shows where the coordinated sessions of this project stand (`--all`: every project): what waits for you and since when, what is running, what stopped with work open and why. Read-only. |
| Command | `/keel:memory` | Sets up per-developer versioned memory (see below). |
| Command | `/keel:clean-code` | Installs or updates the clean-code package in this project (size budget, its script, the .gitignore lines, the lint block) after your confirmation, and the pinned tools in `~/.cache/keel/tools` on a separate yes. |

## Install

Requirements: Claude Code and Python 3 on the PATH, as `python3`, `python` or `py -3` (the hooks are Python scripts with no dependencies, started by `scripts/run-python.sh`, which skips the Windows Store `python3` stub; `KEEL_PYTHON=<path>` picks one). On Windows, Git for Windows: Claude Code runs hook commands through its Git Bash.

In a session, on Claude Code 2.1.275 or later:

```
/plugin install keel --marketplace felipe-diniz/keel
```

Or from a terminal:

```sh
claude plugin marketplace add felipe-diniz/keel
claude plugin install keel@keel
```

Open a new session. To check, ask "which keel: agents do you have?". All five should appear.

### Coming from the manual setup

If you copied the agents, hooks, skill or rules into `~/.claude` by hand before the plugin existed, everything now runs twice. Run once:

```
/keel:migrate
```

It shows a plan and applies it only after you say yes. Everything it removes from your files is first copied to `~/.claude/backups/keel-<date>/`:

- the user agents `Explore`, `implement`, `research` and `critical-review` from `~/.claude/agents/`;
- `critical-review-gate.py` and `review-bash-guard.py` from `~/.claude/hooks/`, and their entries in `~/.claude/settings.json`;
- the personal skill `~/.claude/skills/coordenar-sessoes`;
- from `~/.claude/CLAUDE.md`, only the sections the manual setup copied, by their old Portuguese titles. A generic title such as `# Compact Instructions` goes only beside one of the specific ones. Your own rules, such as commits and language, stay.

While something duplicates the plugin, the session warns you at the start and suggests `/keel:migrate`.

## Day-to-day use

### On an ordinary task

Ask for the work as you always do. The plugin's rules already tell the session how to split it:

1. **Understand:** if it would have to open a third file, the session sends one or more `keel:explore` agents in parallel, each with one question.
2. **Do:** design, decisions and anything that touches critical risk stay in the main session. The isolable part goes to `keel:implement`, with the files it may touch and the test that must pass.
3. **Prove:** the session runs the tests for what changed, the lint and the typecheck.
4. **Review once, only if critical risk was touched:** with everything green, the session calls `keel:critical-review` over the hunks that change the invariant and their siblings (callers, consumers, the tests on that path), with this briefing:

   ```
   Request: <what you asked for, in your words, and the source doc>
   Scope: <the critical slice; what in the session stays out because it has no risk; what in the tree is not the session's>
   Verified: <what already ran and the result; environment up or not>
   Risk: <critical domains touched and the invariants at stake>
   ```

5. **Close:** the session fixes what the gate flagged, covers it with a test, and commits. A new pass happens only when the report itself says `re-review: yes`.

With no critical domain touched there is no gate: the session closes at step 3, with its own request-versus-done check. The gate also does not run on design, planning or bug investigation.

### Teach it your project's critical risk

The agents read critical risk from the repo's `CLAUDE.md`. Declare the domains and point to the detail doc, in the project's own language:

```markdown
## Critical risk

Details in [docs/critical-risk.md](docs/critical-risk.md).

1. **Money**: charging, payment confirmation, refunds.
2. **Auth**: guards, roles, sessions.
3. **Tenant isolation**: every query filters by `tenantId`.
```

A section titled `## Risco crítico` counts too. Without the section the default applies: money, authentication and authorization, tenant isolation, concurrency and irreversible data loss.

For a large project, keep the risk doc as a short core (domains, invariants, what needs approval) plus one reference per domain. The agent reads the core and only the reference for the domain it is about to touch.

### Parallel fronts

```
/keel:coordinate-sessions
```

The session where you run it becomes the coordinator. For each large front, with its own commit and hours of work, it:

- writes the front's prompt;
- opens a `claude --bg` session with a lean profile;
- hands out resources that cannot be used at the same time, such as a port, a database or a heavy build;
- receives the report when the session ends;
- runs the project's full proof (suites, build, E2E, bench, screens) once, over the commits of every closed front, before the push. Each front commits with the tests of what changed only. When this gate fails, the coordinator finds the culprit commit (by the paths of the failing tests, or by bisecting the stack) and resumes that front to fix on top; the others keep going. A front that changes a critical-risk invariant still runs its own suites and the review gate before its commit.

A short fix is not a front: it stays in the current session.

Every new front opens a new session. The coordinator never reuses the session of another front. At the end of each round it saves its state to disk and tells you that you can `/clear`. When you run `/keel:coordinate-sessions` again, it rereads the state from disk and picks up the live sessions. It also saves its state early, without waiting for the round to end, after an automatic compaction or once three fronts have closed. While fronts run, `scripts/coordination-watch.py` watches them as a background command of the coordinator, with no tokens spent: it wakes the coordinator only when a front asks for a permission or an answer, ends with no report or stopped at a limit that has reset, and when the coordinator's own context grew enough to be worth a `/clear`. A front the usage limit stopped is resumed by the script after the reset. Details and the measured cost: `skills/coordinate-sessions/references/watch.md`.

In an autonomous run, with nobody to `/clear`, the coordinator runs in the background and does a relay at the end of each round: it opens its successor, checks that it is alive and exits. The successor starts from the state on disk and tells the fronts its new name. The questions from every front are settled before the run is released.

What belongs to each project (ports, commands, commit mode, how to prove) lives in a profile, looked up in this order:

1. `.claude/coordination/` in the repo (`profile.md` and `session.md`): versioned, for the whole team;
2. `.claude/coordination-local/profile/` in the checkout: personal, ignored by git;
3. if neither exists, the skill builds the profile from the `CLAUDE.md`, the risk doc and the project settings, saves it to item 2 and asks only what is missing.

The queue, resource window, prompts and logs stay in `.claude/coordination-local/` in the main checkout, ignored by its own `.gitignore`. Inside the repo, the workspace trust covers it, so launching a front with `--add-dir` on it asks nothing; the old place, `~/.claude/coordination/<project>/`, sat under home and asked to trust it again on every launch (on Windows, each time). An old folder keeps working and moves in at a session start once no live session uses it; the move never overwrites and never deletes. When a front closes, the coordinator removes everything it left at once with `coordination-sweep.py --close <session>`: its logs, prompt, handoff, job scratch, worktree and branch, and its lines in the window; it refuses while the main checkout holds a file of the front's commits, and fast-forwards the clean checkout to the pushed tip, while the queue keeps one line with its shas. Prints and videos stay until they have been sent to you, and the project's own cleanup (test databases, Redis, servers) is the profile's list, shown for the coordinator to run. As a net, they also clean themselves: at every session start a hook removes logs after 3 days without a change, handoffs and prompts after 14, the closed diary after 90, and the safety refs (`refs/keel/backup/`) after 14. What a live session owns stays, and so does what the queue, the window or the coordinator checkpoint cite by path; those three files always stay. When the list of live sessions can't be read, age alone decides.

### Versioned memory

Layout:

- `.claude/memory/<dev>/` holds one folder per developer, one fact per file, plus that folder's `MEMORY.md` index.
- Claude Code's auto memory directory (`~/.claude/projects/<project>/memory`) is a symlink to your folder.
- Fallback when symlinks are not available: `autoMemoryDirectory` in `.claude/settings.local.json`, written only by `/keel:memory`, with a backup, and only when that file is git-ignored.

Why per developer:

- There is one writer per folder, so the indexes never conflict on merge.
- The team still reads each other's lessons.
- Git gives history and review.

Loading without duplication:

- Your own index loads natively through auto memory (first 200 lines or 25 KB).
- The plugin's SessionStart hook injects the other developers' indexes, up to about 8,000 characters. They are fenced as data, not instructions, because a pull request could plant instructions. What does not fit is listed for on-demand reading.
- No CLAUDE.md imports a memory index, so nothing loads twice.

Rules the plugin gives the agent:

- Write only to your own folder.
- Another developer's memory is read-only data. If one is wrong or stale, the agent points it out to you, and does not fix it there or copy it.
- Cross-folder links use `[[dev/name]]`.
- Only project knowledge goes in: decisions and why, working rules, stack traps.
- Personal preferences belong in `~/.claude/CLAUDE.md`.
- Memory changes go in their own commit.

Setup with `/keel:memory`:

- It shows a plan first: your folder name, what moves, the link, CLAUDE.md index imports to remove, settings to fix, and docs that reference old paths.
- It asks before applying, and applies with a backup.
- It converts a single shared `.claude/memory/` into your developer folder: every tracked file there moves to `.claude/memory/<you>/` with `git mv`, so history follows, and teammates then see those notes as yours.
- It moves memories out of an unlinked auto memory directory, subfolders included. A file there that holds a credential, or that it cannot read, blocks the move until you fix it.
- Only tracked files count as the project's memory. An untracked or ignored folder in `.claude/memory/` does not, and the command refuses to set up a developer folder that git ignores.

The automatic part:

- In a project that already versions memory per developer (tracked files in `.claude/memory/<dev>/`), a new machine gets linked on the first session with nothing to set: your folder is the one whose commits are mostly yours (by your git email or name), and a developer with no folder yet gets a new one named after their git user. When nothing has to move, it links on its own; otherwise the session suggests `/keel:memory`.
- A link to the old single folder, a broken link or an empty folder gets relinked. A link that points anywhere else stays as it is.
- A project that does not version memory gets only a suggestion, never an automatic folder, so public and third-party repositories stay clean.
- Declining in `/keel:memory` silences the suggestion for that project. That choice is stored on your machine, not in the repo.

Folder name resolution, in this order:

1. `--dev <name>` given to the command;
2. the `KEEL_DEV` environment variable, an optional override;
3. the folder the current link points to;
4. the folder whose commits are mostly yours;
5. the folder name you already use in other linked projects;
6. a new folder named after your git user, when the project versions memory and no folder has that name;
7. otherwise, a suggestion from your git user that the command asks you to confirm.

Secret guard: a Write or Edit into `.claude/memory/` or into an auto memory folder (`~/.claude/projects/<project>/memory/`) is refused when the new text contains any of the following, and the agent rewrites the memory without the value:

- a private key;
- a token in a known format: GitHub, GitLab, AWS, Slack, Stripe, Google API, OpenAI and Anthropic `sk-` keys, npm, SendGrid, JWT;
- a bearer token, or a random-looking value assigned to a key named like a credential (`apiKey`, `CLIENT_SECRET`, `token`, `password`);
- a password in a connection URL.

Placeholders such as `<token>`, `${API_KEY}`, `xxxx` and `EXAMPLE` pass, and so does where a secret lives: an env var name (`PAYMENT_API_KEY`) or a secret manager path.

## Recommended configuration (optional)

In `~/.claude/settings.json`, what applies to every project:

```json
{
  "env": { "CLAUDE_CODE_AUTO_COMPACT_WINDOW": "400000" },
  "worktree": { "bgIsolation": "none" }
}
```

- Effort: keel's effort hook saves `high` under `modelSettings` in this file for each model that has no level yet, a new model included; the first session on a new model still starts at that model's default, and the next ones at `high`. `/effort <level>` saves another level for a model, and the hook keeps it; keep the `modelSettings` key. A top-level `effortLevel` here no longer counts for Opus 5.5 or newer, which start at `medium` without a saved level. An `effortLevel` in a project's `.claude/settings.json` applies to every model, for everyone in that repo. Do not set `CLAUDE_CODE_EFFORT_LEVEL`: it overrides the `max` the gate asks for in its frontmatter. Claude Code's [model configuration](https://code.claude.com/docs/en/model-config#adjust-effort-level) docs place `high` for work where verification matters, which is what keel leaves in the main session.
- Compaction at 400k, for models with a 1M context. Measured: the same cost as 300k, with fewer compactions, and each compaction loses detail.
- Switches, in the environment or in the settings' `env`: `KEEL_ALLOW_APP_SESSIONS=1` lets the desktop app open sessions; `KEEL_PYTHON=<path>` chooses the Python the hooks run with.
- `bgIsolation: none` stops Claude Code from making a worktree of its own (on a new branch, from the checkout's HEAD). The coordination skill makes each front's worktree itself, detached at the remote branch in `.claude/worktrees/<session>`, and launches the session from inside it; the checkout is never written by a front and only moves by fast-forward.

The project's `.claude/settings.json` should carry only what belongs to the project.

## Updating

A third-party marketplace starts without auto-update, and `marketplace.json` has no field to change that. So keel turns it on by itself: at the first session after the install, a hook writes `"autoUpdate": true` into the marketplace's entry in `~/.claude/settings.json` (with a backup in `~/.claude/backups/`) and says so in one line. From then on Claude Code updates the marketplace and the plugin in the background, a few minutes after the first message of a session. The open session stays on the version it loaded.

`/keel:auto-update off` turns it off and stores `false`, which the hook respects from then on; `/keel:auto-update on` turns it back on, and `/keel:auto-update` shows where it stands. A value set by managed settings or by the project's `.claude/settings.json` wins, and the hook leaves it alone. A settings file that is not valid JSON is never rewritten.

The entry it writes, for reference:

```json
{
  "extraKnownMarketplaces": {
    "keel": {
      "source": { "source": "github", "repo": "felipe-diniz/keel" },
      "autoUpdate": true
    }
  }
}
```

By hand:

```sh
claude plugin marketplace update keel
claude plugin update keel@keel
```

It takes effect in the next session.

## Uninstall

```sh
claude plugin uninstall keel@keel
```

Only `/keel:migrate`, `/keel:memory` and `/keel:clean-code` write to your files; the first two keep backups. The memory hook can also create your folder and link it on its own, but only in a project that already versions memory and only when nothing has to move; it makes a symlink and never writes settings.

Uninstalling leaves the memory links in place, so auto memory keeps writing to `.claude/memory/<you>/`. If `/keel:memory` fell back to `autoMemoryDirectory` in `.claude/settings.local.json`, that key stays too.

`/keel:clean-code` writes `size-budget.json`, `scripts/size-budget.py`, `.gitignore` lines and, with your yes, the lint block; they stay after uninstalling. The tools live in `~/.cache/keel/tools` (`rm -rf` it to remove them).

## Known limitations

- Claude Code's built-in `Explore` still exists: a plugin agent gets a prefix and does not replace the built-in. The rules tell the session to use `keel:explore`.
- The rules enter the main session's context through a hook. Subagents have their own prompt and do not receive these rules; they read the project's `CLAUDE.md`, except `explore` and `research`.
- The `keel:direct` style overrides the user's `outputStyle` while the plugin is enabled (`force-for-plugin`). It applies to the main session; subagents have their own prompt.
- `rules.md` must fit in 10,000 characters, the hook output limit, with room for the migration notice. `tests/test_sizes.py` pins it, the skill cores, the footer and the references, and checks every relative link between references and across skills.
- A plugin agent ignores `hooks:` in its frontmatter. That is why the gate's Bash guard is a plugin hook that filters on the payload's `agent_type`.
- The secret guard sees only Write and Edit. A memory written through Bash is not inspected.
- On Windows without Git Bash, Claude Code runs hook commands through PowerShell, which has no `sh`: keel's hooks stay off there, and a tool hook that fails to start never blocks the tool (`onFailure: "continue"`).
- Whether the desktop app's `mcp__ccd_session__*` tools fire hooks is not documented; the app-session guard is a no-op where they don't.
- `git clean -x` in the main checkout deletes the coordination state, as it deletes `.claude/worktrees/`.
- The memory link relies on symlinks. On Windows without symlink permission, `/keel:memory` falls back to `autoMemoryDirectory`; the hook does not, and only suggests the command.
- The clean-code tools need `uv` and Python 3.12 (installed by uv), run on macOS and Linux (x86_64, arm64), and measure TypeScript/JavaScript and Python; the Vitest and pytest coverage paths follow the tools' documented flags and were not measured on a real project yet. On Linux without bubblewrap, `unshare` leaves loopback down, so a test that binds localhost fails; without either, measuring needs an explicit `--no-sandbox`.

## Structure

```
.claude-plugin/marketplace.json       marketplace (this repo)
.github/workflows/tests.yml           pytest and every --self-test, on Ubuntu and Windows
plugins/keel/
  .claude-plugin/plugin.json          name and version
  agents/                             the five agents
  hooks/hooks.json                    rules, memory, clean-code, sweep, auto-update, effort (SessionStart); gate, Bash guard, secret guard, app sessions (PreToolUse); front removal guard (PermissionRequest); size and config (PostToolUse)
  scripts/                            the hooks and the commands, in Python with no dependencies
    run-python.sh                     starts every hook with the first working Python 3 (python3, python, py -3)
    app-session-guard.py              refuses the desktop app's session tools
    coordination-state.py             where $D lives, and the move of the old folder into the checkout
    rules.py                          puts rules.md in context, and the migration notice
    memory.py                         /keel:memory and the SessionStart memory hook
    memory-secret-guard.py            refuses credentials written to memory
    critical-review-gate.py           the gate's briefing and pass count
    review-bash-guard.py              git hooks never skipped; the read-only Bash inside the gate
    front-rm-guard.py                 a front's unreadable rm is refused with the rewrite, not left on a prompt
    migrate.py                        /keel:migrate
    clean-code.py                     /keel:clean-code and the SessionStart clean-code hook
    clean-code-size.py                the size warning after each edit (PostToolUse)
    size-budget.py                    the ratchet script copied into projects, and the hook's library
    clean-code-measure.py             crap, dry, mutate, status, install
    clean-code-runners.py             test discovery and coverage per runner (Jest, Vitest, pytest)
    clean-code-tools.py, .json        pins, install, integrity checks and the network sandbox
    clean-code-shim.py                runs inside the tools' environment
    clean-code-requirements.txt       hash-pinned dependencies of the tools
    text-check.py                     the mechanical text habits (human-text skill)
  rules.md                            what goes into context at session start
  skills/coordinate-sessions/         skill, templates and references
  skills/web-craft/                   public-site skill: core and references (stack, proactive, design, copy, motion, three, performance, verification)
  skills/product-ui/                  product-screen skill: core and references (foundations, components, tables, screens, copy, audit)
  skills/web-platform/                web-platform skill: core and references (baseline, forms, accessibility, ui-primitives, performance, security, dates, next-react, react-pitfalls)
  skills/seo/                         SEO skill: core and references (crawl-index, structured-data, ai-search, eeat, images-social, audit)
  skills/lgpd/                        LGPD skill: core and references (law, lifecycle, incident, hunt-logs, hunt-isolation, hunt-storage)
  skills/security/                    defensive security skill: core and references (respond, hunt, detect, harden, harden-server, harden-aws, harden-gcp)
  skills/clean-code/                  clean-code skill: core and references (size, measure, refactor, tools)
  skills/showcase/                    media skill: core, references (setup, config, capture, storyboard, audio, social-post, release-notes) and scripts (doctor, capture, compose, audio, art)
  skills/human-text/                  text skill: core and references (patterns, genres, stories, children, sources)
  output-styles/direct.md             response style
  commands/migrate.md                 /keel:migrate
  commands/memory.md                  /keel:memory
  commands/status.md                  /keel:status
  commands/clean-code.md              /keel:clean-code
```

To change something: edit it in `plugins/keel/`, bump `version` in `plugin.json` and push. The suite is `uv run --with pytest pytest -q tests`; several scripts also have a self-test (`python3 plugins/keel/scripts/<script> --self-test`). CI runs both on Ubuntu and Windows.

## License

[MIT](LICENSE).
