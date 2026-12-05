---
name: kaneki-research
description: "kaneki series. Researches a topic with a TEAM OF AGENTS and turns the result into a kaneki document whose every fact is checked: research agents (Sonnet) search the web and local files and record one-fact claims with verbatim quotes and locators; INDEPENDENT review agents (Opus, fresh, never the researchers) re-open every source and give each claim a verdict; a script enforces the evidence rules (confirmed = one primary source or two secondary sources from different domains; disputed / refuted need counter-evidence; anything short of that is NOT CONFIRMED); a synthesis agent writes the page only from the reviewed claims, with every unconfirmed point labelled NOT CONFIRMED and listed in a 'Not confirmed yet' section, and a checker fails the page otherwise. Claims live in the project's knowledge store (<library>/kb), so later research can supersede old facts and find the pages that cite them. Use for any research, investigation, fact-finding, literature or market scan, technology comparison or learning topic that needs sources. Flags: --lang en|vi, --kind <k>, --series <id>, --from <files/dirs to cover>, --rounds N, --no-doc. Triggers: \"/kaneki-research\", \"research this\", \"investigate\", \"find out and write up\", \"deep research\", \"nghiên cứu\", \"tìm hiểu và viết tài liệu\"."
argument-hint: "<topic or question> [--lang en|vi] [--kind <k>] [--series <id>] [--from <path,...>] [--rounds N] [--no-doc]"
---

# kaneki-research

Research with separate agents for finding, checking and writing, so that what
reaches the page has been checked by someone who did not find it, and what could
not be checked says so.

```
orchestrator (this session) ── plans, runs research.py, never decides what is true
  ├─ research agents R1…  (Sonnet)  web + files → claims with verbatim quotes → inbox/R*.json
  ├─ review agents  V1…   (Opus)    fresh; re-open every source → verdicts → inbox/V*.review.json
  │        research.py applies the evidence rules and downgrades what does not meet them
  └─ synthesis agent      (Opus)    fresh; brief.json only → kaneki-doc page → check-doc must pass
```

`SKILL_DIR` = the directory holding this SKILL.md. `RS` = `python "SKILL_DIR/scripts/research.py"`,
`LIB` = `python "SKILL_DIR/../kaneki-library/scripts/library.py"`. Both need
Python 3.8+ only; kaneki-library and kaneki-doc must be installed beside this
skill. The rules every agent follows are in `references/evidence-rules.md`:
read §1–§2 and §5 yourself before step 5.

## Flags

| Flag | Default | Meaning |
|---|---|---|
| topic (free text) | required | The subject or question. |
| `--lang en\|vi` | `en` | Language of the questions, the page and its labels. |
| `--kind <k>`, `--series <id>` | `research` | Where the page goes in the library (as in kaneki-doc). |
| `--from <path,...>` | — | Local files / folders the research must cover; each is assigned to a research agent and must appear in its `files_checked`. |
| `--rounds N` | `2` | Research → review rounds at most (round 2+ only chases gaps and unconfirmed points). |
| `--no-doc` | off | Stop after the report: answer in chat, with the same labels (NOT CONFIRMED / OPEN) and sources. |

## Agents

| Role | How to launch | Why |
|---|---|---|
| research | `Agent({subagent_type: "general-purpose", model: "sonnet", effort: "medium", prompt: <packet>})` | many searches and fetches; cheap model |
| review | `Agent({subagent_type: "general-purpose", model: "opus", prompt: <packet>})` | judging evidence needs the stronger model |
| synthesis | `Agent({subagent_type: "general-purpose", model: "opus", prompt: <packet>})` | writes from the brief only |

- **Never `subagent_type: "fork"`** for any role: a fork inherits this
  conversation, so a reviewer would see the researchers' reasoning and the
  synthesis agent would see unreviewed chat. Independence is the point.
- A reviewer is never an agent that researched in the same run, and a
  correction is reviewed by a different reviewer than the one who wrote it —
  `research.py` refuses otherwise.
- At most 4 agents in parallel. Prompts are the packets `RS packet …` prints;
  add nothing that states facts about the topic.
- Note each agent's token use from its completion notice for the report.

## Workflow

1. **Plan.** Turn the topic into 3–8 questions a reader needs answered (one
   checkable subject each; for a learning topic: what it is, how to do it step by
   step, prerequisites, common mistakes, versions). Group them 1–3 per research
   agent; assign `--from` files. Show the user the questions and the team
   ("4 questions, 2 research agents on Sonnet, 1–2 reviewers on Opus, 1 writer on
   Opus, up to N rounds") and wait for an OK — agents cost quota.

2. **Start the run.**
   `RS new-run --topic "<topic>" --question "<q1>" --question "<q2>" … --lang <l>`
   It finds or creates the project's library (`<project>/docs`) and prints the
   run id and inbox.

3. **Research.** For each agent: `RS packet research --run <id> --agent R1 --questions Q1,Q2 [--files a,b]`
   → launch it with that packet. When the agents finish:
   `RS ingest --run <id> <inbox>/R1.json …`. A rejected fragment lists its
   errors; send them back to the same agent once (SendMessage) and ingest again.
   Do not edit a fragment's content yourself.

4. **Review.** Split the pending claims into batches of at most 25, grouped by
   question; one fresh reviewer per batch:
   `RS packet review --run <id> --agent V1 --claims C-0001,…` → launch. Then
   `RS apply-review --run <id> <inbox>/V1.review.json …`. The script downgrades
   verdicts that do not meet the rules and prints them. Correction claims it
   creates are pending: review them with a different reviewer (V2…).

5. **Decide on another round.** `RS report --run <id>`. If rounds remain and
   there are gaps, questions without a confirmed claim, or unconfirmed claims a
   targeted search could settle (a primary source probably exists), add the
   questions (`RS question --run <id> "…"`) and repeat steps 3–4 with new agents
   (R3…, V3…). Otherwise stop: what is left stays NOT CONFIRMED. Never upgrade a
   status by hand.

6. **Brief.** `RS brief --run <id>` (refuses while claims are pending) →
   `<kb>/runs/<id>/brief.json`.

7. **Write** (skip with `--no-doc`). Get the path:
   `LIB place --title "<title>" --kind <k> [--series <id>] --lang <l>`, then
   `RS packet synthesis --run <id> --out "<path>"` → launch the synthesis agent.
   When it returns, check its work yourself:
   ```
   RS check-doc "<path>"
   python "SKILL_DIR/../kaneki-doc/scripts/check_doc.py" "<path>"
   ```
   Errors → send them to the same synthesis agent (SendMessage) and check
   again. Then register: `LIB add "<path>" --kind <k> --summary "<the point>" [--series <id>]`
   and `LIB check`.

8. **Report** in the output language: the page path and the library hub; counts
   (questions, claims by status, sources by type, rounds); every NOT CONFIRMED
   point with its reason; questions left open; claims refuted and their
   corrections; disagreements between sources; agent token use. With
   `--no-doc`, the answer itself goes here, following synthesis rules §5.

## Later: when facts change

New research on the same subject makes new claims. When a new confirmed claim
replaces an old one: `RS supersede C-old --by C-new`, then
`RS check-doc --all` lists every library page that still cites the old claim —
update those pages (kaneki-doc "Updating") so nothing stale stays published.

## Rules

- The orchestrator plans, runs the script and checks the page; it never writes
  claims, sets statuses, or adds facts to the page itself.
- Only `research.py` writes `kb/claims.json` and `kb/sources.json`.
- A page built from a run must pass `RS check-doc` with 0 errors.
- Dates absolute (`2026-12-05`). Keep verbatim quotes in the source's language.
- Do not publish the page or the store anywhere unless the user asks.
