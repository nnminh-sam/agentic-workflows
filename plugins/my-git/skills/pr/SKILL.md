---
name: pr
description: Open a GitHub pull request (with SHA-cached unit/lint checks, optional commit + push, and validated Summary / Detailed changes / Explanation / Test results sections) after a single plan confirmation. Use when the user runs /my-git:pr or asks to open/create a PR.
argument-hint: "[repo-path] [--release] [--draft] [--base <branch>] [hint]"
allowed-tools: Bash(python3 *ship.py*), Bash(python3 *check_repo.py*), Bash(git -C * diff:*)
---

Open a pull request via the scripted `ship.py` two-phase flow. `<root>` is `${CLAUDE_PLUGIN_ROOT}` (the `my-git` plugin folder).

- **Do NOT** manually probe `Makefile`/`pyproject.toml`/`gh pr list`, write scratch body files, or run `check_pr.py` separately—`ship.py plan` runs (or reuses by commit/tree SHA) the repo's checks once, formats `## Test results`, and validates all `GH`/`BR`/`CM`/`ID` contracts automatically.
- **Do NOT** call checklist tools (`update_steps`), and **never** include AI attribution (`Co-Authored-By:`, `Generated with`, 🤖).

## Steps

1. **Inspect (1 call):** `python3 "<root>/scripts/ship.py" inspect [repo-or-workspace-path] --fetch --json`
   - Reads active worktree, `branch` → `base`, `commitsAheadOfBase`, dirty files, `diffPreview`, and `cachedCheckReceipt`.
2. **Plan & Check Once (1 call, read-only):**
   - Already committed branch:
     ```sh
     python3 "<root>/scripts/ship.py" plan --repo "<repo>" --no-commit \
       --summary "1-3 sentence outcome" \
       --changes "- area/file: concrete change" \
       --explanation "why: problem, approach, trade-offs" \
       [--pr-title "type(scope): subject"] [--base <branch>] [--draft]
     ```
   - Uncommitted changes (commit + push + PR in one plan): omit `--no-commit` and pass `[--files a,b | --all] -m "type(scope): subject" --body "why"`.
   - Release PR (`develop/base` → `main`): pass `--release [--version <ver-or-date>] --summary "..." --changes "..." --explanation "..."`.
   - Show the printed `Plan <planId>` block (including the SHA-verified check summary and exact commands) and ask the user in plain text to confirm (`Reply "yes" to apply plan <planId>`).
3. **Apply (1 call, after approval):** `python3 "<root>/scripts/ship.py" apply <planId> --repo "<repo>"`
   Report the PR URL (or browser compare link when `pr_via=browser`), `head → base`, and check receipt status.
