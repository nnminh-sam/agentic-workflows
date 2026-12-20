---
name: ship
description: Unified scripted workflow to commit, push, and/or open a GitHub PR with SHA-cached local checks and a single confirmation gate. Use FIRST whenever the user asks to commit, push, open a PR, or any combination (e.g. "commit and PR to develop/base") instead of reading commit, push, and pr skills separately.
argument-hint: "[repo-path] [--commit-only | --no-pr | --release] [--draft] [hint]"
allowed-tools: Bash(python3 *ship.py*), Bash(python3 *check_repo.py*), Bash(git -C * diff:*)
---

Run the scripted two-phase `ship.py` pipeline (`inspect` → `plan` → user confirmation → `apply`).
`<root>` is `${CLAUDE_PLUGIN_ROOT}` (the `my-git` plugin directory containing `scripts/ship.py`).

## Rules (Low-Token Fast Path)

- **Do NOT** read `commit`, `push`, or `pr` skills alongside this skill, and **do NOT** run exploratory `git status`, `git branch`, `git remote`, `rev-parse`, `setup_profile.py`, `check_message.py`, or `check_pr.py` commands—`ship.py` runs all of them in one process.
- **Do NOT** call step-tracking checklist tools (`update_steps`) for this 3-command flow.
- **No AI attribution:** never put `Co-Authored-By:`, `Generated with ...`, or 🤖 in commit messages or PR sections (rules CM016 / GH009).
- **Always confirm in plain text** before running `ship.py apply` (do not use multi-choice widget tools for a yes/no confirmation unless breaking a base-branch tie).

## 3-Call Procedure

1. **Inspect (1 call):**
   ```sh
   python3 "<root>/scripts/ship.py" inspect [repo-or-workspace-path] --json
   ```
   Auto-discovers the active worktree (even from an outer Kaneki workspace), branch, target base, `git-guard` profile, committable files, diff preview, open PR, and cached SHA check receipt. Only run `git -C "<repo>" diff -- <file>` if `diffTruncated` is `true` and you need more context to write the summary.

2. **Plan & Check Once (1 call, zero git mutations):**
   ```sh
   python3 "<root>/scripts/ship.py" plan --repo "<repo>" \
     [--files a,b | --all | --no-commit] \
     [-m "type(scope): imperative summary" --body "why this change was made"] \
     [--summary "..." --changes "- ..." --explanation "..."] \
     [--base <branch>] [--draft] [--commit-only | --no-pr | --release]
   ```
   - Validates all `git-guard` contracts (`ID`, `CM`, `GH`, `BR`), computes the post-commit Git `tree_sha`, reuses or runs path-scoped unit/lint checks **once** (binding the receipt to the tree/commit SHA), and saves `Plan <planId>`.
   - If checks or rules fail (exit `1`), fix the reported problem before asking the user (or ask if they want `--allow-failing-checks`).
   - Show the printed `Plan <planId>` confirmation block verbatim and ask the user in plain text: `Reply "yes" to apply plan <planId>.`

3. **Apply after explicit approval (1 call):**
   ```sh
   python3 "<root>/scripts/ship.py" apply <planId> --repo "<repo>"
   ```
   Commits with pinned profile identity, promotes the check receipt to the new `commit_sha`, pushes (`-u` when needed), and opens the PR (or prints the browser compare link when `pr_via=browser`). Report the short SHA, pushed branch, check outcome, and PR URL.
