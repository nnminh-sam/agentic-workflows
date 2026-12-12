# Components — kaneki-doc v4 (Calm 90/10 Snippets)

Prefer `scripts/build_doc.py` (schema in `SKILL.md`) for one-pass compilation. Use the raw HTML/SVG snippets below only when editing an existing `.html` directly or adding a bespoke `"type":"svg"` figure. Never add a `<style>` block to a document.

## Color Tokens (90/10 Restraint)

- **Monochrome baseline (~90%):** `--bg`, `--panel`, `--subtle`, `--ink`, `--ink-2`, `--muted`, `--line`, `--line-strong`, `--code`
- **Primary focus (~8%):** `--focus`, `--focus-soft` — **only** for the primary recommendation, winning option, or active priority blocks
- **Critical risk (~2%):** `--risk`, `--risk-soft` — **only** for broken steps, failure traps, or `OPEN` / `NOT CONFIRMED` blockers

---

## 1. Document Header + Pinned Core Summary

For any doc with **≥ 3 content sections**, include a 2–4 line `<ul class="pin-summary">` inside `.doc-head`. The shell mounts it above the left sidebar outline on desktop.

```html
<header class="doc-head">
  <p class="eyebrow">Proposal · Architecture</p>
  <h1>Stacked AI-Era SWE Execution Plan</h1>
  <p class="sub">Protect 08:30–17:30 delivery while shipping CCAF and 1 product on 8.5h/week.</p>
  <ul class="meta">
    <li><b>Updated</b>2026-12-12</li>
    <li><b>After-Hours</b>8.5h/wk cap</li>
  </ul>
  <ul class="pin-summary">
    <li><b>08:30–17:30:</b> 36.25h delivery + <span class="hi">3.75h SysDesign &amp; PoCs</span></li>
    <li><b>After-hours:</b> <span class="hi">8.5h/wk</span> (4.5h CCAF + 4h App #1)</li>
    <li><b>Paused (M1–3):</b> AWS &amp; App #2 = <b>0h</b></li>
  </ul>
</header>
```

---

## 2. Section + Sidebar Gist + Verdict + Stats

```html
<section id="strategy">
  <h2>Core Strategy</h2>
  <p class="sec-point" data-gist="1 stacked loop, pause 2">Merge 6 competing tracks into 1 stacked loop; hold 2 tracks at 0h for 90 days.</p>

  <div class="verdict">
    <span class="label">Operating Rule</span>
    <p>Use <strong>08:30–17:30</strong> for DB/API SysDesign and internal AI PoCs; spend <strong class="hi">8.5h/wk after hours</strong> on <strong class="hi">CCAF + 1 active app</strong>. <a class="cite" href="#src-1">S1</a></p>
  </div>

  <div class="stats">
    <div class="stat primary"><span class="v">3.75 h/wk</span><span class="k">Paid R&amp;D inside 08:30–17:30</span></div>
    <div class="stat primary"><span class="v">8.5 h/wk</span><span class="k">After-hours cap (CCAF + App #1)</span></div>
    <div class="stat"><span class="v">0 hrs</span><span class="k">AWS &amp; App #2 paused in M1–3</span></div>
  </div>

  <ul>
    <li><strong>Lead noun:</strong> Concise mechanism → concrete action. <a class="cite" href="#src-1">S1</a> <span class="tag">VERIFIED</span></li>
    <li><strong>Second point:</strong> Evidence clause → implication. <a class="cite" href="#src-2">S2</a> <span class="tag">INFERRED · bench economics</span></li>
  </ul>
</section>
```

---

## 3. Callouts, Tags, Cards, Steps & Collapsible Details

```html
<div class="callout"><span class="kind">Note</span>Plain supporting context without loud color.</div>
<div class="callout focus"><span class="kind">Fix</span><strong>In one sentence:</strong> Update <code>sh_results.ins_qty</code> inside the same transaction.</div>
<div class="callout bad"><span class="kind">Trap</span><strong>Parallel overload:</strong> 6 simultaneous tracks = ~15% progress each and 0 shipped credentials.</div>

<span class="tag">VERIFIED</span>
<span class="tag">INFERRED · not load-tested</span>
<span class="tag open">OPEN</span>
<span class="tag open">NOT CONFIRMED</span>

<strong class="kw">transport-complete report</strong> <span class="orig" lang="ja">(搬送完了報告)</span>

<div class="grid2">
  <div class="card focus"><h4>Chosen path</h4>Concise 1–2 line rule.</div>
  <div class="card"><h4>Alternative</h4>When to pick this instead.</div>
</div>

<ol class="steps">
  <li><strong>Receive report</strong> — parses CSV row into memory.
    <div class="ex"><span class="k">Input</span><code>TRANS-REP,801,40</code></div></li>
  <li class="bad"><strong>Update result qty (skipped)</strong> — returns early on type <code>801</code>.</li>
  <li class="focus"><strong>Fix</strong> — include type <code>801</code> before commit.</li>
</ol>

<details class="more">
  <summary>Full 12-hop call chain &amp; raw SQL plan</summary>
  <div class="body"><pre><code>EXPLAIN (ANALYZE, BUFFERS) SELECT …</code></pre></div>
</details>
```

---

## 4. Custom Raw SVGs (When Built-In `chart:*` Types Don't Fit)

- Canvas width: `viewBox="0 0 880 H"`, font size `>= 11.5`.
- **90% neutral strokes/fills:** `fill="var(--panel)"` or `fill="var(--subtle)"`, `stroke="var(--line-strong)"`, labels in `var(--ink)` / `var(--muted)`.
- **Spotlight only what matters:**
  - Key target / winner → `fill="var(--focus-soft)" stroke="var(--focus)" stroke-width="1.8"` (or solid bar `fill="var(--focus)"`).
  - Broken hop / failure threshold → `fill="var(--risk-soft)" stroke="var(--risk)"` (or solid bar `fill="var(--risk)"`).
- Unique `<marker id="…">` per SVG in the document; never use hardcoded `#hex` colors.
