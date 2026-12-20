---
name: commit
description: Commit changes in a git repo as the identity in the git-guard profile with a validated Conventional Commits message, after a single plan confirmation. Use when the user runs /my-git:commit or asks only to commit locally. (If also pushing or opening a PR, use the `ship` skill instead.)
argument-hint: "[repo-path] [what to commit / message hint]"
allowed-tools: Bash(python3 *ship.py*), Bash(git -C * diff:*)
---

Commit via the scripted `ship.py` two-phase flow (`--commit-only`). `<root>` is `${CLAUDE_PLUGIN_ROOT}` (the `my-git` plugin folder).

- **Do NOT** run separate `git status`, `rev-parse`, `setup_profile.py`, `write_file`, or `check_message.py` commands, and **do NOT** use checklist tools (`update_steps`).
- **No AI attribution:** no `Co-Authored-By:`, `Generated with ...`, or 🤖 (rule CM016).

## Steps

1. **Inspect (1 call):** `python3 "<root>/scripts/ship.py" inspect [repo-or-workspace-path] --json`
   - Picks the active worktree, checks `branch`, `profile.author`, `files.committable`, and `diffPreview`.
   - If on `main` or `develop/base`, stop and suggest `git -C "<repo>" switch -c develop/<type>/<name> develop/base`.
2. **Plan (1 call, read-only):**
   ```sh
   python3 "<root>/scripts/ship.py" plan --repo "<repo>" --commit-only \
     [--files path1,path2 | --all] \
     -m "type(scope): imperative summary" --body "short explanation of why" [--check]
   ```
   Show the printed `Plan <planId>` summary and ask the user in plain text to confirm (`Reply "yes" to commit plan <planId>`).
3. **Apply (1 call, after approval):**
   ```sh
   python3 "<root>/scripts/ship.py" apply <planId> --repo "<repo>"
   ```
   Report the repo, commit SHA, author/signature status, committed files, and any files left uncommitted.
