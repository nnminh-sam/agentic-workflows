---
name: push
description: Push the current branch (optionally committing first) with the credential pinned in the git-guard profile, after a single plan confirmation. Use when the user runs /my-git:push or asks to push without opening a PR. (If also opening a PR, use the `ship` skill instead.)
argument-hint: "[repo-path] [--commit [hint]] [--upstream]"
allowed-tools: Bash(python3 *ship.py*), Bash(git -C * diff:*)
---

Push (and optionally commit) via `ship.py --no-pr`. `<root>` is `${CLAUDE_PLUGIN_ROOT}` (the `my-git` plugin folder). Never force-pushes.

- **Do NOT** run separate `git status`, `git remote`, `gh auth status`, or `setup_profile.py` probes, and **do NOT** use checklist tools (`update_steps`).

## Steps

1. **Inspect (1 call):** `python3 "<root>/scripts/ship.py" inspect [repo-or-workspace-path] --json`
2. **Plan (1 call, read-only):**
   - Existing commits only: `python3 "<root>/scripts/ship.py" plan --repo "<repo>" --no-commit --no-pr`
   - Commit + push (`--commit`): `python3 "<root>/scripts/ship.py" plan --repo "<repo>" --no-pr [--files a,b | --all] -m "type(scope): summary" --body "why"`
   Show the printed `Plan <planId>` summary (repo, branch → remote, credential, commands) and ask for confirmation in plain text.
3. **Apply (1 call, after approval):** `python3 "<root>/scripts/ship.py" apply <planId> --repo "<repo>"`
   Report the repo, pushed branch, and commit SHA(s).
