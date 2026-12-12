# agentic-workflows

Claude Code tooling: an SDLC ticket harness, a learning loop, a git-guard plugin, a notification hook and a few
skills. Each folder is self-contained, has its own README, and is installed on each machine with its own
installer (nothing machine-specific is committed).

| Folder | What it is | Install | Tests |
| --- | --- | --- | --- |
| [`harness/kaneki-harness`](harness/kaneki-harness/README.md) | Gated SDLC ticket harness (`/kaneki-flow`, `/kaneki-onboarding`, `/kaneki-ship`): one bug or feature from intake through plan, coding, review, evidence and delivery, driven by a project profile; git goes through `plugins/my-git`, which the install also registers | `sh harness/kaneki-harness/skills/kaneki-flow/scripts/sdlc install --target <workspace>` | `python -m unittest discover -s tests -v` |
| [`harness/learning-kit`](harness/learning-kit/README.md) | Retrieval-first learning loop (`/learn`, `/path`, `/quiz`, `/note`, `/recall`) with a local quiz app and spaced recall | `python lk.py install --home ~/learning` | `python -m unittest discover -s tests` |
| [`plugins/my-git`](plugins/my-git/README.md) | Plugin: git-guard hooks that check identity, Conventional Commits and `gh` usage, and the `main` / `develop/base` branching model, plus `/my-git:commit`, `/my-git:push`, `/my-git:pr` and `/my-git:graph` (workspace map of repos, worktrees and ahead/behind) | `python plugins/my-git/install.py <project>` or `--scope user` | `python -m unittest` (in `tests/`) |
| [`hooks/notify-hook`](hooks/notify-hook/README.md) | `Notification` hook: native desktop toast when Claude waits on you | `python install.py` | `python -m unittest discover -s tests` |
| [`skills/kaneki-doc`](skills/kaneki-doc/SKILL.md) | Skill (formerly `haise-doc`): calm, high-density self-contained offline HTML documents compiled in one pass | copy to `~/.claude/skills/` | `python -m unittest discover -s tests -v` |
| [`skills/kaneki-graph`](skills/kaneki-graph/SKILL.md) | Skill (formerly `haise-flow`): node-and-relationship pages (architecture, workflows, interactions between components) from a JSON spec | copy to `~/.claude/skills/` | |
| [`skills/kaneki-design-system`](skills/kaneki-design-system/SKILL.md) | Skill: design-system gallery of a product (tokens, components with live examples, contrast checks, CSS/JSON export) from a JSON + CSS source | copy to `~/.claude/skills/` | |
| [`skills/kaneki-library`](skills/kaneki-library/SKILL.md) | Skill: organizes kaneki pages into a library (registry, generated hub page, series with prev/next, superseded banners, link-safe moves, checks); the other kaneki skills file their pages through it | copy to `~/.claude/skills/` together with the other `kaneki-*` skills | `python -m unittest discover -s tests -v` |
| [`skills/kaneki-research`](skills/kaneki-research/SKILL.md) | Skill: research with a team of agents (Sonnet researchers with web search, independent Opus reviewers, an Opus writer); a script enforces the evidence rules, so every unconfirmed point is labelled NOT CONFIRMED and the page fails its check otherwise; claims are kept in the library's `kb/` so later research can supersede them | copy to `~/.claude/skills/` together with the other `kaneki-*` skills | `python -m unittest discover -s tests -v` |
| [`harness/kaneki-harness/app`](harness/kaneki-harness/app/doc/build-plan/00-build-plan.md) | Kaneki desktop app: build plan and design system (not built yet) | | `python design-system/build_tokens.py --check` |
| `archives/` | Retired work kept for reference | | |

Run each test command from inside its folder.

## Kaneki workspace layout

Run the harness from a workspace folder that holds this repository, not from inside it:

```
<workspace>/
├─ .claude/              kaneki skills + agents (sdlc install --target .)
├─ sdlc.profile.json     repositories: [{id: "agentic-workflows", path: "agentic-workflows"}]
├─ .sdlc/                adapters + ticket folders
├─ tickets/              local tracker files
├─ worktrees/            one worktree per work branch
└─ agentic-workflows/    this repository, kept on main
```

## Branches

Work goes on `develop/<type>/<name>` branches (feat, fix, chore, docs, refactor, perf, test, build, ci) started from
`develop/base`, and reaches `develop/base` through a PR (`/my-git:pr`); `develop/base` reaches `main` through a release
PR (`/my-git:pr --release`). Neither `main` nor `develop/base` takes direct commits or pushes.

Test locally before pushing (`/my-git:pr` runs the tests and lint); CI runs the learning-kit tests only.
