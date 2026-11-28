# Design

## One rule

**The graph is generic; the project is data.** Nothing under `graph/`, `harness/` or
`skills/kaneki-flow/references/nodes/` names a stack, platform, tracker, language or customer.
Those come from one project profile and the adapters it selects.

```
sdlc.profile.json ──► tracker adapter      (where tickets come from, how to reply)
                  ──► stack adapter × repo (commands: doctor/format/lint/build/test, worktree, conventions)
                  ──► surface adapter × surface (how a case is executed and what evidence is captured)
                  ──► delivery adapter     (drafts + templates, PR review fetch, ship/reship steps)
                  ──► rulepacks            (review rules as data, by phase)
                  ──► families             (optional extra nodes at graph slots + extra rules)
```

## Layers and nodes

```
prepare
 ├─ bug:     investigate → fix-plan ─────────────────────────────┐   (deep plan reviewer; user approves the plan)
 └─ feature: requirement-analysis → impact-analysis → feature-plan ┘   (standard lane: feature-plan only)
testcase ⇄ testcase-review              (from the plan, not the code; deep judge; needs-changes loops, cap → G4)
coding ⇄ code-review                    (coding requires reviewed-testcases; cap → G4)
        technical-review (routine) ∥ semantic-review (deep), judged by the controller
  [@slot after-code-review: family nodes, e.g. IF registration]
execute-and-evidence                    (runs the repo tests and step files; judge A deep + judge B routine)
  [@slot after-evidence: family nodes]
final-review → delivery-drafts → deliverable-ready      (receipts; user approves drafts)
── handback (PR review arrives) ──
read-review → triage-review ─(reopen X)→ X … deliverable-ready → respond-review
reflect                                 (learning layer; closes every trace, ship never waits on it)
```

Test cases come before code: `coding` requires the token `reviewed-testcases`, which only `testcase-review`
produces. Coding then writes each `repo-test` case as a repository test, so the evidence node only runs tests and
never writes scripts, and `sdlc mutate` can prove a critical test fails when the product line behind it breaks.

The after-PR layer adds no fix/rerun nodes: `triage-review` reopens the earliest invalidated node and the
driver's token walk stales only the nodes that consume its output. Their trace order makes them the next
pending nodes, so the normal graph reruns that part, then `respond-review` runs.

## Model tiers

Units name a tier, never a model. The profile maps `models.light|routine|deep` to models (`light` is optional and
falls back to `routine`). The default graph puts coding, intake and drafts on `light`; analysis, test cases, the
technical review, evidence and the final rule pass on `routine`; diagnosis, both plans and their reviewers, the
requirement review, the test-case judge, the semantic review, evidence judge A and triage on `deep`.

- **Parallel units.** `code-review` runs its technical and semantic units side by side
  (`parallel-units-controller-judged`); either FAIL reopens coding, and a fix round reviews only the fix.
- **Staged units.** A unit with `after: <unit>` runs only once that unit recorded PASS at the current generation:
  `packet` and `record` refuse it otherwise. The default graph no longer uses it; families may.
- **Escalation.** A unit with `escalate: {tier, afterFails, reviewNode}` runs on the stronger tier once the review
  node has failed `afterFails` generations (any FAIL / NEEDS CHANGES record). `coding` moves from `light` to
  `routine` after two failed code-review rounds; `plan`, `packet` and `record` all use the effective tier.
- **Context.** `packet` estimates what it hands over (packet, rules, card, inputs; ~4 chars per token) and warns
  over a quarter of the profile's `contextWindow.<tier>` (default 200k). Inputs that carry superseded rounds or a
  token-usage block are handed over as live-only copies under `packets/<dispatch>.inputs/`. The packet tells units
  to send long command output to `<ticket>/logs/` and search it.

## Lanes

`graph.lanes` names alternative traces. A lane with `order` replaces the main order (no extension slots);
`inline` names nodes the controller does itself in that lane (the driver drops their units and reviewer);
`skip` drops nodes from the main order; `inPlace` binds every repository to its own checkout instead of a
worktree. `standard` (the controller's default) skips `requirement-analysis` and `impact-analysis` and inlines the
drafts and the review read. `lite` uses three lite-only nodes (`scope`, `change`, `check`) plus the shared delivery
and after-PR nodes, so receipts, drafts, the user approval and `kaneki-ship` work unchanged. The context records the
lane; a ticket without one is `full` (also the driver's `init` default).

## Driver (`harness/`, stdlib Python)

| Command | Does |
| --- | --- |
| `validate` | profile + adapters + rulepacks + extensions resolve (fail-closed) |
| `init` | context (kind, repos, surfaces, families) + trace + state |
| `status` | node states, next pending, missing prerequisites, tokens |
| `plan` | units (model, agent type), boundary, gates, artifacts, card, adapters, rules |
| `packet` | renders the dispatch packet + the node's rules file, prints path + sha256 |
| `record` | appends a unit result (digest, model check, tokens, verdict); refreshes `token-usage.md` |
| `gate` | closes a node: readiness, units, reviewer verdict, artifacts, user boundary, subject digest, receipts, loop-back, reopen; on approval appends the `## Token usage` block (per agent, node total) to the node's artifacts, except drafts and the PR reply |
| `invalidate` | stales a node and its token dependents, keeps the rest |
| `worktree` | binds a repo to the ticket worktree; only `<paths.worktreeRoot>/<repoId>-<ticket>` (or the repo itself) is accepted |
| `handback` | starts a review round |
| `receipts` | shows / re-issues receipts |
| `lane` | shows the lane, or moves a ticket to another lane (`--set full --reason`) |
| `tickets` / `status-of` | board summaries (all tickets / the ticket a file belongs to) |
| `web` | local read-only live board (127.0.0.1), artifact preview, open-in-editor |
| `zed-setup` | adds kaneki tasks to `<workspace>/.zed/tasks.json` |
| `digest` | sha256 of a file |
| `check` | a node's gate content checks as a read-only dry run, before a unit hands back |
| `env` / `baseline` | the harness-owned evidence environment and the pre-change baseline |
| `evidence` / `judge-facts` / `mutate` | runs testcases.json, writes the facts the judges cannot overrule, mutation proof (`--sweep` for a tool) |
| `report` | read-only tester notebook from the ticket's data |
| `ask` / `questions` / `answer` | the ticket's one batch of questions for the user |
| `cost` / `budget` | measured usage from the agents' logs; caps (G8) |
| `run` / `tick` / `recover` / `schedule` | unattended runs |

The full command list, grouped, is in the guide (`docs/guide/usage.html`).

State: `<ticketRoot>/<ticket>/state.json` (current view) and `decisions.jsonl` (append-only log).

## Onboarding (`/kaneki-onboarding`)

The profile is produced, not hand-written: deterministic detectors (`harness/onboard.py`) propose every value
with evidence and confidence, the read-only commands found in CI and scripts are run, agents look only at
repositories where detection is weak, and the user answers only what is left. Output:

- `sdlc.profile.json` with a `meta` block;
- `sdlc.profile.evidence.json` (`contracts/profile-evidence.schema.json`): per field, evidence, confidence,
  status (`detected` / `default` / `user`) and the value written, plus the command results and open fields;
- `.sdlc/adapters/stack/<repo>.json`: a project stack adapter that `extends` the bundled one with the commands
  verified in this repo (a `draft` adapter when no bundled stack fits).

Ownership rule on `--refresh`: a field is yours if you answered it, added it by hand, or changed it since it was
written. Yours is never overwritten; the diff reports it as `kept-yours`. Generated adapters follow the same rule
by digest.

## Adding things

- **New stack:** `adapters/stack/<id>.json` (+ optional `rulepacks/stack/<id>.json`, loaded automatically).
- **New platform / verification surface:** `adapters/surface/<id>.json`, then map it in `profile.evidence.surfaces`.
- **New tracker or code host:** `adapters/tracker/<id>.json` / `adapters/delivery/<id>.json`.
- **Project rules:** a rulepack file next to the profile, listed in `profile.rulepacks`.
- **Capability that needs its own steps** (interfaces, migrations, ML model retrain, mobile store release):
  a family with an extension file (`contracts/extension.schema.json`). Use `feeds` so core nodes wait for it.
- **New core node:** only if every project needs it. Otherwise it is a family.

## Open decisions

1. Resume-vs-fresh agent policy for second rounds (token savings measured in wms-flow).
2. Finished-ticket trace (audit existing code, no change).
3. A pilot ticket for the redesigned flow against the targets in `docs/plans/HANDOFF-harness-fixes.md`.
