# Writing guide — kaneki doc (v4 Calm & High-Density Methodology)

The reader wants **maximum information in minimum reading time** without losing focus halfway down the page. Every document combines **zero-loss prose compression**, **working-memory anchors**, **90/10 monochrome-accent visual restraint**, and **exact source traceability**.

---

## 1. Core Methodology: Write Minimal, Deliver 100% of the Information

Long conversational prose overloads working memory and causes readers to drift in the second half and forget the first half. Compress **words by ~40–50%** while preserving **100% of facts, numbers, units, thresholds, identifiers, edge cases, trade-offs, and citations**.

1. **Strip filler, never strip data.** Delete throat-clearing intros, adjective padding, and restatements. Keep every concrete number, command, column/status code, time window, and failure condition.
2. **Use plain, zero-learning-curve micro-syntax (no invented symbol legends):**
   - `**Lead noun / condition:** concise fact → concrete action or outcome.`
   - Use `→` for causal chains, state transitions, and sequences (`input → mechanism → output`).
   - Use `Gain (+)` / `Sacrifice (−)` (or `Before` / `After`) columns for trade-offs.
3. **Hard length ceilings (chunking for working memory):**
   - **Paragraphs:** Max **2 short sentences** (`≤ 55` words). Convert 3+ sentence paragraphs into bullets or a table.
   - **Bullets:** Max **18–22 words**, led by a **bold anchor phrase**.
   - **Tables over prose:** Use a compact table whenever comparing ≥ 3 items across ≥ 2 attributes; never repeat the table's contents in paragraphs below it.
4. **Never double-explain a visual.** State the takeaway in one sentence; do not narrate every box or bar again in prose.

---

## 2. Working-Memory Anchors (Preventing Second-Half Drift)

1. **Pinned Core Summary (`"pin_summary"` / `<ul class="pin-summary">`):**
   For any doc with **≥ 3 content sections**, add 2–4 short lines (`≤ 10` words each) of core invariants. The shell automatically pins it above the left sidebar outline on desktop.
2. **Section One-Line Point + Sidebar Gist (`"point"` + `"gist"` / `.sec-point[data-gist]`):**
   Follow every `section > h2` (except `#sources`, `#glossary`, `#not-confirmed`) with a 1-sentence `.sec-point` and a `3–6` word `data-gist` shown under each sidebar TOC link.

---

## 3. Visual & Color Restraint: The 90/10 Rule (Tufte & Knaflic)

- **~90% Monochrome Foundation:** `--bg`, `--panel`, `--subtle`, `--ink`, `--ink-2`, `--muted`, `--line`, `--line-strong` for prose, tables, cards, routine tags (`VERIFIED`, `INFERRED`), baseline bars, routine schedule blocks, and architecture nodes.
- **~8% Primary Focus Accent (`--focus`, `==…==`):** Strictly the 1 lead verdict border, the 1 winning option bar/row, the 1–2 primary KPI tiles, or active leverage blocks.
- **~2% Critical Risk / Blocker (`--risk`, `!!…!!`):** Strictly real defects, broken steps, failure thresholds, or `OPEN` / `NOT CONFIRMED` blockers.
- **Never paint rainbow categories** across chips, days of the week, or normal diagram boxes.

---

## 4. Confidence Tags, Citations & `kaneki-research` Synthesis

| Tag | en | vi | Usage |
|---|---|---|---|
| Confirmed in source | `[VERIFIED]` | `[CHẮC CHẮN]` | Direct code, spec, query, or log evidence (default when cited) |
| Reasoned | `[INFERRED: why]` | `[SUY RA: lý do]` | Not verified end-to-end; always include 3–6 word reason |
| Blocker | `[OPEN]` | `[OPEN]` | Unresolved question needing an answer (`--risk` accent) |
| Unconfirmed research claim | `[NOT CONFIRMED]` | `[CHƯA XÁC NHẬN]` | Pages built from a `kaneki-research` `brief.json` (`--risk` accent) |

- **Pages synthesized from a `kaneki-research` `brief.json`** follow `kaneki-research/references/evidence-rules.md` §5: attach `[C-0001]` claim tags to every factual block/item, include `[NOT CONFIRMED]` / `[CHƯA XÁC NHẬN]` on every unconfirmed or disputed claim and list them again in `<section id="not-confirmed">`, and pass `research.py check-doc`.
- **Foreign keywords:** Use `[[translated term|ja:原語]]` at first mention per `h2` section (and add a `"glossary"` table); keep identifiers verbatim inside `` `code` ``.
- **Dates:** Always absolute (`2026-12-12`), never relative.
