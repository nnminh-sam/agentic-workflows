---
name: kaneki-doc
description: "kaneki series (formerly haise-doc). Use INSTEAD of Artifact / artifact-design / quickstart skills for every document, report, investigation, bug analysis, proposal, explainer, comparison, runbook, or HTML page request (not for node-relationship blueprint pages -> kaneki-graph, or component galleries -> kaneki-design-system). Compiles one calm, high-density offline HTML file in a single pass (~40-50% fewer prose words, 100% facts kept, 90/10 monochrome + single focus accent, pinned sidebar summary + section gists, grey-baseline SVG charts, citations, search, zoom) and auto-files into the project's kaneki library (<project>/docs). Flags: --out <file.html> (optional override), --kind learn|research|eng|fde|analysis|reference, --series <id>, --supersedes <page-id>, --lang en|vi (default en), --from <path>, --title \"...\", --open. Triggers: \"/kaneki-doc\", \"/haise-doc\", \"make a doc/page/artifact/report\", \"document this\", \"viết tài liệu\", \"xuất ra html\"."
argument-hint: "[topic] [--out <file.html>] [--kind <k>] [--series <id>] [--supersedes <id>] [--lang en|vi] [--from <path>] [--title \"...\"] [--open]"
---

# kaneki-doc (v4 Fast Declarative Compiler)

Build a calm, high-density offline HTML document in **one `<40ms` pass** via `scripts/build_doc.py` (Python 3.8+ stdlib).
`SKILL_DIR` = folder containing this `SKILL.md`. Replaces Artifact / `artifact-design` / quickstart skills; never publish online unless explicitly asked.

## Token & Speed Discipline (Mandatory)

- **Do NOT read `assets/template.html` or `references/`** for normal docs—this file contains the complete schema. Read `references/components.md` only if writing a custom raw `"type":"svg"` escape hatch.
- **Do NOT re-read files already in context.** Use facts, locators, and quotes already established in the conversation. Read `--from` or missing lines once via targeted line ranges / `rg`—never full-repo dumps.
- **Do NOT launch browser / Playwright tools** or take visual-check screenshots unless the user explicitly asks for browser verification.
- **Do NOT hand-write HTML boilerplate or raw `<svg>` coordinates.** `build_doc.py` compiles HTML, 90/10 grey-baseline SVGs, base64 images, `check_doc` validation, and `kaneki-library` placement/registration in one command.

## Flags & Library Placement

| Flag | Default | Rule |
|---|---|---|
| `--out <path>` | library decides | Omitted → `build_doc.py` auto-places in `<project>/docs` via `kaneki-library` (creates `<project>/docs` on first use). Given → must end in `.html`. If `kaneki-library` is not installed beside this skill, `--out` is required (stop and ask if missing). Existing file not created in this chat → ask before `--force`. |
| `--kind <k>` | derived | `learn`, `research`, `eng`, `fde`, `analysis`, `reference`. Derive from topic when omitted. |
| `--series <id>` | — | Adds page to a numbered library reading path (keep each page ≤ ~25 min / 5,000 words). |
| `--supersedes <id>` | — | Marks an older library page superseded with a banner linking here (confirm with user if not named). |
| `--lang en\|vi` | `en` | Output language for all prose, headings, gists, captions, and UI. Other values → stop (`en` or `vi` only). |
| `--from <path>` | — | Input notes/file (combines with chat context). A `kaneki-research` `brief.json` makes this a research synthesis page (write only from reviewed claims; run `research.py check-doc` after). For new multi-agent research, use `/kaneki-research`. |
| `--title "<t>"` | derived | Concrete subject/answer title (never `"Research on …"`). |
| `--open` | off | Open finished `.html` (`open` macOS, `start ""` Win, `xdg-open` Linux). |

## Three Writing & Visual Laws

1. **Minimal Words, 100% Information:** Cut conversational filler by ~40–50%; keep **100% of numbers, units, identifiers, commands, thresholds, trade-offs, and sources**. Paragraphs ≤ 2 sentences (`≤ 55` words); bullets ≤ 20 words (`**Lead noun:** fact → action`); tables for ≥ 3 items × ≥ 2 attributes; never repeat chart/table data in paragraphs; no custom symbol legends.
2. **Working-Memory Anchors:** When `sections >= 3`, set `"pin_summary"` (2–4 short lines, auto-pinned above sidebar TOC) and `"gist"` (`3–6` words) + `"point"` (1 sentence) on every section so §1 stays visible while reading §4–§6.
3. **90/10 Color Restraint:** ~90% stays monochrome (`default`/`panel`/`paused`). Use `"focus"` (`==…==` / blue) **only** on the winning choice or active leverage items; use `"risk"` (`!!…!!` / red) **only** on real defects, failure traps, or `[OPEN]` / `[NOT CONFIRMED]` items.

## Fast One-Pass Execution

1. **Compile, validate & register in one shot:**
   ```bash
   python3 "SKILL_DIR/scripts/build_doc.py" [--out "<out.html>"] [--kind <k>] [--series <id>] [--supersedes <old>] [--force] [--base "<img_dir>"] --spec - <<'EOF'
   { ... JSON spec ... }
   EOF
   ```
   *(Or write a temp spec file and pass `--spec <tmp.json> --rm-spec`.)*
   If `--from` was a `kaneki-research` `brief.json`, also run `python3 "SKILL_DIR/../kaneki-research/scripts/research.py" check-doc "<out>"`.
2. **Report concisely** (output language): absolute `.html` path (plus library hub path, page id, and series position if in a library; mention if a new `<project>/docs` library was created), 1–2 sentence takeaway, section list, counts, any `INFERRED`/`OPEN`/`NOT CONFIRMED` items, and remind the user `⟳` reloads edits in place.
   *(For tiny edits to an existing `.html`, edit inside `DOCUMENT CONTENT START/END` — keeping any `<!-- kaneki-library:nav ... -->` block untouched — then run `check_doc.py` and `library.py sync`.)*

## Highlights & Notes (Shell 4.1.0)

Every page carries a reader tool in two shell blocks, `#haise-annotate-css` and `#haise-annotate-js`; never edit them per document.

- **Use:** select text, pick one of 4 colours (or the note button, `N`); click a highlight to edit its note, recolour or delete it; the pen button in the topbar or `Alt+N` opens the panel (list, filter, copy as Markdown, export / import JSON, hide, clear). Labels follow the page language (`en`/`vi`).
- **Storage:** this browser's `localStorage`, key `kanno:v1:<page-id>`. The page id is the kaneki-library id (`data-kaneki-page` on the nav block), else the last two path segments, so notes survive rebuilds and moves inside a library. Anchoring is by quote + 32-char context, so small edits keep notes attached; notes whose text is gone show as detached. Tell readers to export to back up or move notes; clearing site data deletes them.
- **Older pages:** `check_doc.py` warns when the blocks are missing or a hand-injected `kaneki-annotate` block is present; `python3 "SKILL_DIR/scripts/upgrade_shell.py" "<doc>"` adds the blocks and removes the injected copy, keeping existing notes (same key). The library hub page leaves the tool out.

## Inline Micro-Markdown (Inside Any Text/Cell/Caption String)

- `` `id` `` → `<code>` · `**bold**` · `*italic*` · `==key target==` (blue focus) · `!!defect/trap!!` (red risk)
- `[S1]` or `[S1,S2]` → `<a class="cite" href="#src-1">S1</a>…`
- `[C-0001]` or `[C-0001,C-0002]` → `<span data-claim="…"></span>` (for `kaneki-research` brief claims)
- `[VERIFIED]`, `[INFERRED: short reason]`, `[OPEN]`, `[NOT CONFIRMED]` (or `CHẮC CHẮN` / `SUY RA: …` / `CHƯA XÁC NHẬN`) → confidence tags
- `[[translated term|ja:原語]]` → bold translated keyword + `(原語)` (add `"glossary": [["term","原語","meaning"]]` when used)

## JSON Spec Schema

```json
{
  "lang": "en",
  "title": "Concrete Title",
  "kind": "eng",
  "summary": "One-line point for the library hub.",
  "date": "2026-12-12",
  "eyebrow": "Proposal · Architecture",
  "subtitle": "One-sentence scope & outcome.",
  "meta": [["Scope", "repo@abc123"], ["Budget", "8.5h/wk"]],
  "pin_label": "Core Rule",
  "pin_summary": ["**Work:** 36.25h + ==3.75h R&D==", "**After-hours:** ==8.5h/wk cap=="],
  "sections": [
    {
      "id": "overview",
      "title": "Section Heading (no manual numbers)",
      "gist": "3-6 word sidebar gist",
      "point": "One-sentence conclusion of this section.",
      "blocks": [ /* see Block Types below */ ]
    }
  ],
  "sources": [
    {"id": "S1", "type": "Code|Spec|Ticket|DB|Command|Log|Test|Web|Decision|Doc", "title": "Source Name", "loc": "`path/file.py:10-25` @ `a1b2c3d` · 2026-12-12", "quote": "verbatim excerpt", "translation": "optional", "note": "optional"}
  ]
}
```

### Block Types (`sections[].blocks[]`)

- **Paragraph / Subheading:** `"Plain text [S1]"` or `{"type":"h3", "id":"sub1", "title":"Subheading"}`
- **Verdict / Callout:**
  - `{"type":"verdict", "label":"Short Answer", "text":"Point first ==key action==. [S1]"}`
  - `{"type":"callout", "tone":"note|focus|bad", "kind":"Trap", "text":"**In one sentence:** … [S1]"}`
- **Stats:** `{"type":"stats", "items":[{"v":"8.5h", "k":"After-hours cap", "tone":"primary"}, {"v":"0h", "k":"Paused"}]}` (`tone`: omit, `"primary"`, or `"bad"`)
- **Lists & Steps:**
  - `{"type":"bullets", "items":["**Lead noun:** fact → action. [S1] [VERIFIED]"]}` (or `"type":"findings"` for numbered)
  - `{"type":"steps", "items":[{"title":"Parse CSV", "text":"…", "ex":["Input","801,40"], "tone":"default|focus|bad"}]}`
- **Cards & Collapsible:**
  - `{"type":"cards", "cols":2, "items":[{"title":"Chosen", "text":"…", "tone":"focus"}, {"title":"Alt", "text":"…"}]}`
  - `{"type":"details", "summary":"Raw SQL / edge cases", "code":"SELECT …", "items":["…"]}`
- **Table:** `{"type":"table", "caption":"Matrix [S1]", "headers":["Col1","Col2"], "num_cols":[1], "rows":[{"cells":["**Pick**","==93=="], "tone":"key"}, ["Baseline","62"]]}` (`tone`: `"key"` or `"risk"`)
- **Image (≥1200px):** `{"type":"image", "src":"rel/shot.png", "alt":"UI view", "caption":"Takeaway [S1]"}`
- **Built-in Grey-Baseline 90/10 SVG Charts** (always include `"caption":"Takeaway [S1]"`):
  - **Horizontal Bars:** `{"type":"chart:bars", "title":"…", "max":100, "items":[{"label":"Base", "value":62, "display":"62"}, {"label":"Chosen", "value":93, "display":"93", "tone":"focus"}]}` *(or grouped: `{"label":"Opt D", "sub":"…", "highlight":true, "bars":[{"value":90, "display":"90 Safety", "tone":"focus"}]}`)*
  - **Architecture / Column Flow:** `{"type":"chart:flow", "columns":[{"header":"INPUTS", "nodes":[{"id":"a", "title":"API", "sub":"REST"}]}, {"header":"CORE", "nodes":[{"id":"b", "title":"Validator", "bullets":["Schema check"], "tone":"focus"}]}], "edges":[["a","b"]]}` *(omit `edges` to auto-connect adjacent columns)*
  - **Sequence:** `{"type":"chart:sequence", "actors":["WCS","App","DB"], "messages":[{"from":0, "to":1, "label":"1. Event"}, {"from":1, "to":2, "label":"2. Skipped", "tone":"risk", "dashed":true}]}`
  - **Day Timeline:** `{"type":"chart:timeline", "start":"08:30", "end":"17:30", "ticks":["08:30","12:00","17:30"], "focus_end":true, "slots":[{"from":"08:30","to":"11:30","label":"Delivery"},{"from":"11:30","to":"12:00","label":"DB","sub":"30m","tone":"focus"}]}` *(optional `"curve":{"label":"Energy", "points":[["08:30",65],["10:00",90],["17:30",40]]}`)*
  - **Multi-Horizon Gantt:** `{"type":"chart:gantt", "horizons":[{"label":"M1–3","tone":"focus"},"M4–6","M7–12"], "lanes":[{"label":"1. Certs", "spans":[{"col":0,"span":1,"text":"★ Pass CCAF","tone":"focus"},{"col":1,"span":2,"text":"Prod Ops"}]}]}` (`tone`: `"panel"`, `"focus"`, `"risk"`, `"paused"`)
  - **7-Day Week Grid:** `{"type":"chart:week", "start":"08:30", "end":"22:00", "focus_days":[5], "ticks":["08:30","17:30",{"time":"19:45","tone":"focus"}], "blocks":[{"days":[0,4],"from":"08:30","to":"17:30","label":"Mon–Fri Work","tone":"default"},{"days":[0,0],"from":"19:45","to":"21:00","label":"CCAF 1.25h","sub":"Agents","tone":"focus"}]}`
