---
name: kaneki-doc
description: "kaneki series (formerly haise-doc). USE THIS SKILL INSTEAD OF THE ARTIFACT SKILLS (Artifact tool, artifact-design, artifact-diagramming, quickstart) FOR EVERY DOCUMENT OR HTML PAGE USE CASE — research write-ups, investigations, bug/incident analyses, proposals, design decisions, explainers, architecture overviews, how-tos/runbooks, comparisons, status reports, spec digests, or any 'make a page/doc/report/artifact' request. Not for node-and-relationship diagram pages (kaneki-graph) or design-system / component galleries (kaneki-design-system). Produces one self-contained offline HTML file: point first, outline chosen to fit the content (no fixed template sections), plain-language explanation, exact source citations, inline SVG diagrams/charts, search bar, collapsible TOC sidebar, light/dark theme, and a reload button that re-reads the latest file while keeping the reader's place. Every page is filed in the project's kaneki library (made at <project>/docs on first use): the path comes from the library's naming rule and the page is listed on its hub page with series, prev/next and superseded banners, so no output path is needed. Flags: --out <file.html> (optional override), --kind learn|research|eng|fde|analysis|reference, --series <id>, --supersedes <page-id>, --lang en|vi (default en), --from <notes/file>, --title \"...\", --open. Triggers: \"/kaneki-doc\", \"/haise-doc\" (old name), \"make a doc/page/artifact/report\", \"document this\", \"write up the findings as html\", \"viết tài liệu\", \"xuất ra html\", \"viết tài liệu nghiên cứu\"."
argument-hint: "[topic] [--out <file.html>] [--kind <k>] [--series <id>] [--supersedes <id>] [--lang en|vi] [--from <path>] [--title \"...\"] [--open]"
---

# kaneki-doc

Produce a document as a single offline HTML file. The **shell** (search, TOC
sidebar, theme toggle, reload button) is always identical and comes from
`assets/template.html`. The **outline** is not fixed: choose the sections
that make this particular content easiest to read (writing-guide §1), write
them to the rules in `references/writing-guide.md`, using the snippets in
`references/components.md`.

`SKILL_DIR` below = the directory containing this SKILL.md, resolved at run
time (the skill is portable: no machine-specific paths; scripts locate their
assets relative to themselves and need only Python 3.8+ standard library).
`LIB` = `python "SKILL_DIR/../kaneki-library/scripts/library.py"` (the
kaneki-library skill installed beside this one). If that file does not exist,
skip every library step below; `--out` is then required.

## Precedence over artifact skills

This skill replaces the Artifact tool / `artifact-design` / quickstart flow for
every document or page request in this environment, including when the user
says "artifact", "page", "report" or "doc". Do not call `Artifact` quickstart,
publish, or load the artifact skills for these requests; build the file with
this skill instead. Publish to claude.ai (Artifact, Docs) **only** if the user
explicitly asks to publish/share it online, and only after the HTML file exists.

## Flags

| Flag | Default | Meaning |
|---|---|---|
| `--lang en\|vi` | `en` | Output language for all prose, headings, captions, tags and shell UI. Anything else → stop and say only `en`, `vi` are supported. |
| `--out <path>` | the library decides | Override the path. See "Where the page goes" below. |
| `--kind <k>` | — | Library kind: `learn`, `research`, `eng`, `fde`, `analysis`, `reference`. Derive it from the request when absent (a lesson → `learn`, a bug analysis → `eng`, a customer-facing write-up → `fde`). |
| `--series <id>` | — | Put the page in a reading path of the library (lessons, a multi-part investigation); it gets the next number. |
| `--supersedes <id>` | — | The library page this one replaces; that page gets a "superseded" banner pointing here. |
| `--from <path>` | — | Notes / markdown / earlier output to document. Without it, document what was done or discussed in this conversation. Both may be combined. A kaneki-research `brief.json` makes this a research page: write only from it and follow kaneki-research's synthesis rules (writing-guide §3). For new research, use `/kaneki-research` instead of this skill. |
| `--title "<t>"` | derived | Document title. Derive from the subject or answer if absent (not "Research on …"). |
| `--open` | off | Open the result in the default browser when done (Windows `start "" "<path>"`, macOS `open "<path>"`, Linux `xdg-open "<path>"`). |

Free text before the flags = the topic / question / purpose of the document.

### Where the page goes

The library decides; there is no output path to ask for.

- **Default (no `--out`).** Once the title is known (workflow step 3), run
  ```
  LIB place --title "<title>" --kind <k> [--series <id>] --lang <en|vi>
  ```
  It finds the project's library (from the current folder up to the project
  root, looking in each folder and its `docs/`) and prints JSON; use `path` as
  `<out>`. When `created_library` is `true` the project had none: one was made
  at `root` (`<project>/docs`, named `library_name`). Say so in the report,
  with how to rename it (`LIB config --name "…"`) and, when
  `pages_outside_library` > 0, offer `/kaneki-library organize` for the pages
  that already exist. If `place` refuses (the current folder is the home
  folder or not inside a project), ask the user which project folder to use.
- **`--out <file.html>` given.** Use it as is (relative → current folder; it must
  end in `.html`, otherwise ask for an `.html` path). Inside a library the page
  is still registered; outside one it is a standalone page that no hub lists:
  say so in the report.
- **File already exists** at the path → if this conversation created it with
  this skill, it is an update: edit it in place (see "Updating"). Otherwise stop
  and ask whether to overwrite; never overwrite silently (`new_doc.py` refuses
  without `--force`). `place` never returns an existing path.
- **kaneki-library not installed** (`LIB` missing) → `--out` is required: without
  it, reply only with a short message saying the output path is required plus
  the usage line `/kaneki-doc [topic] --out <file.html> [--lang en|vi] …`, and
  end the turn.

## Workflow

0. **Check the flags.** `--lang` must be `en` or `vi`; a given `--out` must end
   in `.html`. The path itself is settled in step 3 ("Where the page goes").

1. **Collect the material.** Gather conclusions, evidence, decisions and sources
   from the conversation and/or `--from`. If there is nothing to document
   (empty conversation, no `--from`), ask what to document — do not invent content.
   This skill documents; it does not widen the work. Small gap-filling
   (re-opening a file to get the exact lines/quote) is expected; new
   investigations are not — list them as open questions instead.

2. **Re-verify every source you will cite.** Reopen each file / spec / ticket /
   query output and copy the exact locator (path:line, sheet+row, URL,
   commit) and a verbatim quote. Drop or downgrade (`INFERRED`) anything you
   cannot reopen. Record commit hashes / versions / dates as they are now.

3. **Choose the outline** (writing-guide §1). Identify the situation (research,
   bug analysis, proposal, explainer, how-to, comparison, status, spec digest,
   or other), start from its typical order, then cut, merge and reorder until
   every section answers one question the reader actually has. The first
   section always gives the point. Write the outline (id · heading · one-line
   point) in your head or scratchpad before writing HTML. Decide the visuals per
   section with writing-guide §6 — a figure wherever a structure, flow, state
   change, comparison or quantity is explained.
   Inside a library, size the doc for one reading session (about 25 minutes,
   5,000 words at most): a bigger subject becomes a series of pages
   (`--series`), one per session, each with its own point. Without `--out`,
   run `LIB place` now to get the path.

4. **Scaffold** (never hand-write the shell):
   ```
   python "SKILL_DIR/scripts/new_doc.py" --out "<out>" --title "<title>" --lang <en|vi>
   ```
   This fills language, title, date and the legend footer.

5. **Write the content** between the `DOCUMENT CONTENT START/END` markers only,
   using Edit/Write. Replace `{{EYEBROW}}`, `{{SUBTITLE}}` and `{{SECTIONS}}`
   (with your sections), add the meta chips you need, and trim the footer
   legend to what the doc uses (drop the tag legend if no tags, the keyword note
   if nothing was translated). Follow:
   - writing-guide §2 reading style, §3 confidence tags, §4 citations,
     §5 foreign keywords (`<strong class="kw">term</strong> <span class="orig" lang="ja">(原語)</span>`), §6 visuals;
   - components.md for markup; SVGs use only `var(--…)` colours and unique marker ids;
   - no `<style>`, no external scripts/images/fonts, no edits to the shell CSS/JS.
   Large docs: write section by section (several Edits) rather than one huge Write.

   - images (screenshots, photos): get the largest original (≥ 1200 px wide,
     never downscale), write `<img alt="…" src="@@relative/path.png@@">` and run
     `python "SKILL_DIR/scripts/embed_images.py" "<out>" --base <images dir>`.
     Every figure image and diagram is zoomable in the page (click → full-screen
     viewer); components.md "Images" has the details.

6. **Validate** and fix until there are 0 errors; resolve warnings unless there is
   a stated reason:
   ```
   python "SKILL_DIR/scripts/check_doc.py" "<out>"
   ```
   It checks: shell unchanged vs template, `lang`, no leftover tokens, at least
   one section, unique ids, every citation resolves and sources are last, no
   external resources, untranslated CJK outside code/.orig/glossary/sources,
   keyword pattern, figure captions, missing figures (warning).
   A page written from a kaneki-research brief must also pass
   `python "SKILL_DIR/../kaneki-research/scripts/research.py" check-doc "<out>"`.

6b. **Register** (skip only when a `--out` override put the page outside every
   library — `LIB where --from "<out>"` exits 2):
   ```
   LIB add "<out>" --kind <k> --summary "<the point, one line>" [--series <id>] [--supersedes <old-id>]
   LIB check
   ```
   This adds the navigation bar to the doc and rebuilds the hub page. Fix any
   error `check` reports; a broken link it lists is usually a link you wrote.
   If the doc replaces an older library page on the same subject that the
   user did not name, ask before passing `--supersedes`.

7. **Visual check** (when the Playwright MCP tools are available): open
   `file:///<out>` at 1280 px and 390 px wide, in light and dark
   (toggle button `#haise-theme`), type a keyword in `#haise-q`, click
   `#haise-reload` and confirm the scroll position is kept, and look at a
   screenshot of the main figure. Fix overlapping SVG text, overflowing
   tables, unreadable dark-mode colours.

8. **Report** to the user in the output language: the absolute file path, the
   point of the doc in one or two sentences, the outline you chose (section
   headings, one line), counts (sections / figures / sources), and any claims
   left `INFERRED`/`OPEN` or sources that could not be reopened. In a library,
   add the hub page path, the page id, and its series position. Remind them
   that the ⟳ button in the page reloads later edits. With `--open`, open it.

## Updating an existing doc

When asked to change a doc built with this skill, edit the HTML file in place
(only inside the content markers), re-run `check_doc.py`, and tell the user to
press ⟳ in the open page — no need to re-open the URL. The outline may change
if the content now reads better another way. In a library, run `LIB sync`
afterwards (reading time and updated date follow the content) and
`LIB add "<out>" --summary "…"` if the point changed. Never move or rename a
library page by hand: `LIB move <id> --to <path>` rewrites the links.

## Rules

- One document = one shell version. Shell changes are made only in
  `assets/template.html` (bump `data-haise-version` and the version comments),
  never per document; existing docs keep the shell they were built with, unless
  the user asks for a newer shell feature in them: then run
  `python "SKILL_DIR/scripts/upgrade_shell.py" "<doc>"` (content is untouched).
- Shell v2.1.0 adds the zoom viewer for figure images and diagrams.
- Shell v3.0.0 restyles the page in the learning-kit reader look (unboxed
  sections divided by rules, 17 px text, brighter palette, white callouts with a
  coloured edge and `.kind` label, step cards on a timeline, mono citation pills)
  and adds phase colours `.p1….p6`, `.chip`, `.ex`, and the callout kinds
  `tip / interview / example / myth / tldr`. All v2 class names still work.
- Shell v3.1.0 adds phase focus: elements sharing `data-phase="…"` (step
  cards, SVG groups, `.phase-key` chips) light up together on hover, and pin
  on tap/click (components.md "Phase focus"). When a doc walks through stages
  that appear in steps and diagrams, tag them.
- Shell v3.1.1 lets long `.orig` text wrap (tables no longer overflow).
- The skill was renamed from `haise-doc` to `kaneki-doc` on 2026-12-05. The
  shell keeps its `haise-` ids (`#haise-q`, `#haise-shell-css`, …), the
  `data-haise="doc"` marker, the `haise.theme` storage key and the
  `haise-doc shell vX` comments: every doc built before the rename depends on
  them, and `check_doc.py` compares the shell byte for byte. Do not rename them
  in a doc or in the template.
- In a library, the block between `<!-- kaneki-library:nav start … -->` and
  `<!-- kaneki-library:nav end -->` right after `DOCUMENT CONTENT START` is
  generated by `LIB sync`: never edit it, and keep your content after it.
- Facts only from sources you reopened; user guesses or predictions are not
  findings — record them as hypotheses (`OPEN`) unless the user confirmed them
  as decisions (then cite as type `Decision` with who/when).
- Keep identifiers verbatim (paths, table/column names, status codes, sheet
  names) inside `<code>`; translate the meaning beside them.
- Dates absolute (`2026-10-15`), never relative.
- Do not publish the file anywhere (Artifact, Docs, wiki) unless the user asks;
  it may contain customer data.
