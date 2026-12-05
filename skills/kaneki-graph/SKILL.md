---
name: kaneki-graph
description: "kaneki series (formerly haise-flow). Builds a NODE-AND-RELATIONSHIP diagram page in the archify blueprint style: the nodes of a system or process (services, components, layers, actors, steps, data stores) and how they connect and interact — architecture, workflows / pipelines with gates, service and component interactions, request and data flow. Swimlanes, coloured semantic node boxes with icons, labelled orthogonal arrows (gate, condition, payload, protocol), dashed loops and optional steps, legend, info cards below, plus the interactive shell (light/dark, visual-style switch, present mode, export PNG/SVG, node passport, search, route probe). One offline HTML generated from a JSON spec (<name>.flow.json kept next to it), so updates edit only the spec. USE THIS INSTEAD OF THE ARTIFACT SKILLS / mermaid pages whenever the deliverable is a page of nodes and their relationships or interactions; use kaneki-doc for prose documents. Not for ERD / data models, UML sequence, use-case, class or state diagrams. Every page is filed in the project's kaneki library (made at <project>/docs on first use) and listed on its hub page, so no output path is needed. Flags: --out <file.html> (optional override), --kind <k>, --series <id>, --supersedes <page-id>, --lang en|vi (default en), --from <notes/file/code path>, --title \"...\", --open. Triggers: \"/kaneki-graph\", \"/haise-flow\" (old name), \"node diagram\", \"interaction map\", \"vẽ flow\", \"vẽ sơ đồ kiến trúc\", \"workflow diagram\", \"architecture diagram\", \"flow như wms-ticket-workflow\", \"archify style\", \"sơ đồ step và gate\"."
argument-hint: "[subject] [--out <file.html>] [--kind <k>] [--series <id>] [--supersedes <id>] [--lang en|vi] [--from <path>] [--title \"...\"] [--open]"
---

# kaneki-graph

Produce a node-and-relationship page (architecture, workflow, interactions
between components) as a single offline HTML file, in the style of
`wms-ticket-workflow-1.22.4.html`. The **shell** (archify 2.17 CSS + viewer runtime:
toolbar, theme, style presets, present, export, passport, search, route probe) is
fixed and comes from `assets/shell.html`. The **content** — lanes, nodes, edges,
legend, cards — is a JSON spec that `scripts/build_flow.py` lays out and renders.
Never hand-write or hand-edit the SVG; change the spec and rebuild.

`SKILL_DIR` below = the directory containing this SKILL.md, resolved at run time.
Scripts need only Python 3.8+ standard library; `render_check.py` also needs a
local Chrome or Edge. `LIB` = `python "SKILL_DIR/../kaneki-library/scripts/library.py"`
(the kaneki-library skill beside this one); if it is missing, skip every library
step; `--out` is then required.

## Precedence

For any request whose deliverable is a page of nodes and their relationships or
interactions (workflow, pipeline, steps and gates, request flow, layered /
service architecture, component interactions, data flow), use this skill
instead of the Artifact tool, `artifact-design`, `artifact-diagramming`,
quickstart, or a mermaid HTML page. A prose document that merely contains a
diagram is `kaneki-doc`'s job. ERD / data models, UML sequence, use-case, class
and state diagrams are not this skill's job either: their notation is not
lanes and boxes. Publish online only if the user explicitly asks, after the
HTML exists.

## Flags

| Flag | Default | Meaning |
|---|---|---|
| `--out <path>` | the library decides | Override the path. The spec is written beside the page as `<stem>.flow.json`. |
| `--kind <k>` | `eng` | Library kind (`learn`, `research`, `eng`, `fde`, `analysis`, `reference`). |
| `--series <id>` | — | Put the page in a library reading path. |
| `--supersedes <id>` | — | The library page this diagram replaces (e.g. the diagram of the previous version). |
| `--lang en\|vi` | `en` | Language of every string you write (title, lanes, labels, cards) and of the default legend. Anything else → stop and say only `en`, `vi` are supported. |
| `--from <path>` | — | Source to diagram: notes, a doc, a skill / code directory, an existing diagram (mermaid, archify JSON, image description). Without it, diagram what this conversation established. |
| `--title "<t>"` | derived | Page title: a name ("Order API — Request Architecture"), not a sentence. |
| `--open` | off | Open the page when done (Windows `start "" "<path>"`, macOS `open`, Linux `xdg-open`). |

### Where the page goes

The library decides. Without `--out`, once the title is known run
`LIB place --title "<title>" --kind <k> --type graph [--series <id>] --lang <en|vi>`
and use its `path` (the spec goes beside it). When `created_library` is `true`,
the project had no library and one was made at `root` (`<project>/docs`): say so
in the report (rename with `LIB config --name "…"`; offer `/kaneki-library organize`
when `pages_outside_library` > 0). If `place` refuses (home folder, no project),
ask which project folder to use. A given `--out` is used as is (relative → cwd;
report the absolute path); outside every library the page is standalone, say so.
An existing file not created by this skill in this conversation → ask before
overwriting (the build refuses without `--force`). kaneki-library not installed →
`--out` is required: without it, reply with the usage line
`/kaneki-graph [subject] --out <file.html> [--lang en|vi] [--from <path>]` and stop.

## Workflow

0. **Check the flags** (`--lang`; a given `--out` ends in `.html`). The path is
   settled once the title is known ("Where the page goes").

1. **Collect the facts.** From `--from` and / or the conversation: the steps or
   components, their real names, who / what performs each, what each arrow
   carries (gate, condition, payload, protocol), loops, optional / conditional
   parts, and hand-offs. This skill diagrams; it does not widen the work — gaps
   become open questions in the report, not invented boxes.

2. **Verify against the source of truth.** Reopen the code / config / doc for every
   name, gate, model, count or condition you will draw (e.g. the trace function,
   the routing table, the controller). Prefer code over prose docs when they
   disagree, and mention the disagreement in the report. Facts you could not
   reopen are left out or marked "(chưa xác minh)" / "(unverified)" in the
   node `detail`.

3. **Design the layout** with `references/spec-format.md` §6: pick lanes (phases or
   layers, 3–5), put each step / component in a column so the main path reads
   left→right then lane to lane, give parallel variants their own row, mark
   conditional steps `optional`, loops `dashed`, and the one main path
   `emphasis`. Box text stays short (label ≤ 16, sublabel ≤ 24 chars); exact
   names and details go to `detail` and the cards. Plan 2–4 cards, one per lane.

4. **Write the spec** to `<out-stem>.flow.json` (format: `references/spec-format.md`;
   starting points: `examples/wms-ticket-workflow.flow.json` for a workflow,
   `examples/order-api-architecture.flow.json` for an architecture).

5. **Lint, then build:**
   ```
   python "SKILL_DIR/scripts/build_flow.py" --spec "<stem>.flow.json" --check
   python "SKILL_DIR/scripts/build_flow.py" --spec "<stem>.flow.json" --out "<out>" [--force]
   ```
   Fix every error. Fix every warning by changing the spec (shorter text, another
   column/row, `route`, `label_seg`) — not by ignoring it; a warning you keep needs
   a stated reason in the report.

6. **Look at it:**
   ```
   python "SKILL_DIR/scripts/render_check.py" "<out>" [--height <px>]
   ```
   It writes `<stem>.visual-check.<W>x<H>.light.png` / `.dark.png` and reports
   console errors. Open both PNGs (raise `--height` until the cards are in view)
   and check: no label covering a line or box, no two lines reading as one, legend
   not clipped, dark mode readable, every lane's story readable without the
   tooltips. Iterate steps 4–6 until clean.

6b. **Register** (skip only when a `--out` override put the page outside every
   library — `LIB where --from "<out>"` exits 2):
   `LIB add "<out>" --kind <k> --summary "<what the diagram shows, one line>" [--series <id>] [--supersedes <old-id>]`,
   then `LIB check`. The spec and visual-check images travel with the page
   when it is moved with `LIB move`.

7. **Report** in the output language: the absolute HTML path and spec path, one
   line on what the diagram shows, counts (lanes / nodes / edges / cards), what was
   grouped or left out, facts left unverified, and source disagreements found.
   In a library, add the hub page path and the page id. With `--open`, open the page.

## Updating

Edit the `.flow.json`, rebuild with `--force`, re-run `render_check.py`, and tell
the user to reload the page. Keep node ids stable so deep links (`#node-<id>`)
keep working. To refresh a diagram for a new version of the subject, re-verify
every node against the new source (step 2) rather than editing labels in place,
and write it to a new versioned file when the old one should stay as history
(in a library: register the new page with `--supersedes <old-id>`). In a library,
run `LIB sync` after a rebuild, and move or rename pages only with `LIB move`.

## Rules

- One shell for every page: shell changes happen only in `assets/shell.html`
  (bump `SHELL_VERSION` in `build_flow.py`); pages are never patched by hand.
- Use only the node kinds, edge variants and card dots listed in the spec format;
  colours come from the shell's tokens, which keeps light/dark/presets working.
- Keep identifiers verbatim (node names, endpoints, table names, gate letters);
  translate the meaning beside them.
- No external resources; the page must work from `file://` offline.
- The shell bundles the archify 2.17.0-dev.1 viewer runtime; keep its
  `<meta name="generator">` line and do not strip its licence comments.
