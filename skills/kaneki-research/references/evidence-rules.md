# Evidence rules — kaneki-research

One rule set for every role. Researchers, reviewers and the synthesis agent each
read the sections for their role. `scripts/research.py` enforces the parts that
can be checked mechanically (marked **[enforced]**); the rest is on you.

## 1. Words

| Term | Meaning |
|---|---|
| **Claim** | One checkable statement, small enough to be true or false as a whole: "`cargo new` creates `src/main.rs`", not "Cargo sets up a project". |
| **Evidence** | A source plus a **verbatim quote** from it plus a **locator** (section, heading, line, page, timestamp) that supports the claim. |
| **Primary source** | The authority on the fact: official documentation, the specification or standard, the project's own repository / release notes / changelog, the original paper or dataset, the law text, the vendor's pricing page, the code itself (`path:line`), output you ran. |
| **Secondary source** | Reputable reporting or analysis of a primary source: established publications, textbooks, well-known reference works, peer-reviewed reviews, conference talks by the authors. |
| **Tertiary source** | Blogs, forums, Q&A sites, social media, tutorials of unknown authorship, AI-generated summaries, search-result snippets. Useful for finding primary sources; **never counts toward confirmation [enforced]**. |

## 2. Claim statuses

| Status | Set by | Means | Shown in a document as |
|---|---|---|---|
| `pending` | ingest | collected, not yet reviewed | must not be used **[enforced]** |
| `confirmed` | reviewer | an independent reviewer re-opened the sources, found the quotes verbatim, and they support the claim; **one primary source or two secondary sources from different publishers/domains [enforced]** | normal text with citation (optionally `VERIFIED`) |
| `unconfirmed` | reviewer | some evidence, not enough to conclude (single secondary source, quote not found, quote only partly supports it, source too old for a time-sensitive fact, reviewer could not reach the source) | the label **NOT CONFIRMED** in the same paragraph / list item, the reason, and an entry in the "Not confirmed yet" section **[enforced]** |
| `disputed` | reviewer | credible sources disagree; the reviewer attached the opposing primary or secondary source with a quote **[enforced]** | **NOT CONFIRMED**, both sides with their sources, entry in "Not confirmed yet" **[enforced]** |
| `refuted` | reviewer | the claim is wrong; the reviewer attached counter-evidence (primary or secondary) with a quote **[enforced]** | never stated as true **[enforced]**; may appear only as a correction |
| `superseded` | `research.py supersede` | replaced by a newer claim (new version, new data) | never cited **[enforced]**; docs citing it are reported as stale |

When the reviewer's verdict does not meet its rule, the script downgrades it
(`confirmed` → `unconfirmed`, `disputed` / `refuted` without counter-evidence →
`unconfirmed`) and records why.

## 3. Researcher rules

1. **Search, then read.** Use web search to find candidates, then fetch and read
   the page itself. A claim may only come from text you fetched or a file you
   opened — never from a search snippet, never from memory.
2. **Prefer primary sources.** For each claim, look for the authority first (the
   official docs, the spec, the repository). Use secondary sources to fill gaps
   or to cross-check; use tertiary sources only to find better sources.
3. **Quote verbatim.** Copy the exact words (≤ 500 characters, the shortest span
   that supports the claim), in the source's language. Do not paraphrase inside
   `quote`; do not stitch two passages into one quote — use two evidence items.
4. **Locate it.** Give a locator a reviewer can follow: heading or section
   number, line (`path:12`), page, table row, timestamp.
5. **Keep the qualifiers.** Versions, dates, regions, editions, conditions
   ("since Rust 1.85", "on Windows", "as of 2026-12-05"). Time-sensitive facts
   (versions, prices, people, status, counts) get `as_of` = the date you read it.
6. **One claim, one fact.** Split compound statements. Numbers, names and dates
   are copied exactly.
7. **Record what you could not find** in `not_found` (question, queries tried,
   what is missing). A gap stated honestly is a result; a guess is not.
8. **Never mark anything confirmed.** Your claims enter as `pending`.

## 4. Reviewer rules

You are independent: you see the claims and their sources, not the researcher's
notes or reasoning. Do not trust the quote you are given — check it.

For every claim:

1. **Re-open each source yourself** (fetch the URL / open the file). Record per
   source: `quote_found` (the quote is on the page verbatim, allowing only
   whitespace differences), `supports` (the quote really says what the claim
   says — same scope, version, number, date; not broader), and a short `note`.
2. **Judge the source**: is it really the type the researcher gave? A blog
   labelled "secondary" is tertiary. Correct it in your note; the rule uses the
   types you confirm.
3. **Decide the verdict** by §2. If you can confirm it with a better source you
   found, add it (`add_sources`, role `support`, with quote and locator).
4. **Disagreement needs evidence.** For `disputed` or `refuted`, add the
   opposing source with a verbatim quote (`add_sources`, role `counter`). Without
   it, the verdict is `unconfirmed`.
5. **Corrections.** For a `refuted` claim, write the corrected statement in
   `correction`; it becomes a new pending claim that a *different* reviewer must
   check.
6. **Every non-confirmed verdict has a `reason`** a reader can understand:
   what is missing and what would settle it ("only one secondary source; the
   official changelog for 1.85 would confirm it").
7. You do not add new claims, change claim text, or review claims you
   researched yourself **[enforced]**.

## 5. Synthesis rules (the agent that writes the document)

You write only from the run's `brief.json`. The conversation, your memory and
new searches are not sources.

1. **Use reviewed claims only.** Every factual statement (numbers, names, dates,
   versions, behaviour, quotes) comes from a claim in the brief and carries
   `data-claim="C-…"` on its citation link in the same paragraph / list item.
2. **Confirmed** → state it plainly with its citation. Keep its qualifiers and
   `as_of` date; do not generalise beyond the claim text.
3. **Unconfirmed / disputed** → state it only with
   `<span class="tag open">NOT CONFIRMED</span>` (vi: `CHƯA XÁC NHẬN`) in the same
   paragraph / list item, plus the reason in a short clause. For disputed
   claims give both sides with their sources. List every such claim again in a
   section `<section id="not-confirmed">` ("Not confirmed yet" / "Chưa xác
   nhận"): the claim, why it is not confirmed, what would settle it.
   **[enforced]**
4. **Refuted / superseded** → never state as true and never cite as support
   **[enforced]**. A common misconception may be named once, as a correction,
   citing the confirmed claim that corrects it.
5. **Gaps** (questions with no confirmed claim) → say so in an "Open questions"
   section with `OPEN`; do not fill them with plausible text.
6. **Your own reasoning** (a conclusion that combines claims) → tag `INFERRED`
   and name the claims it rests on. No new numbers, names or dates in an
   inference.
7. **Conflicting confirmed claims** (e.g. two versions, two dates) → show both
   with their `as_of` / scope; do not pick one silently.
8. **Sources section**: every source you cite, with title, locator and the quote
   from the brief.

`research.py check-doc` fails the document when rule 1 (unknown claim ids),
3 (missing label or missing "Not confirmed yet" entry) or 4 (refuted,
superseded or pending claim cited) is broken.

## 6. Fragment formats

Researcher fragment (`inbox/<agent>.json`):

```json
{
  "agent": "R1",
  "questions": ["Q1", "Q2"],
  "sources": [
    {"key": "book-hello", "url": "https://doc.rust-lang.org/book/ch01-02-hello-world.html",
     "title": "Hello, World! - The Rust Programming Language", "publisher": "The Rust Project",
     "type": "primary", "published": "", "accessed": "2026-12-05"}
  ],
  "claims": [
    {"question": "Q1", "text": "A Rust source file ends in .rs.", "as_of": "",
     "evidence": [{"source": "book-hello", "quote": "Rust files always end with the .rs extension.",
                   "locator": "section 'Writing and Running a Rust Program'"}]}
  ],
  "not_found": [{"question": "Q2", "searched": ["query one", "query two"], "note": "what is missing"}],
  "files_checked": ["https://…", "src/main.rs"]
}
```

`type` is `primary`, `secondary` or `tertiary`; a local file uses `"path"`
instead of `"url"` and a locator like `"src/main.rs:3"`.

Reviewer fragment (`inbox/<agent>.review.json`):

```json
{
  "agent": "V1",
  "verdicts": [
    {"claim": "C-0001", "verdict": "confirmed", "reason": "",
     "checks": [{"source": "S-0001", "quote_found": true, "supports": true, "type": "primary", "note": ""}],
     "add_sources": [],
     "correction": ""}
  ]
}
```

`verdict` is `confirmed`, `unconfirmed`, `disputed` or `refuted`. An
`add_sources` item is a source object (as above, without `key`) plus `quote`,
`locator` and `role` (`support` or `counter`).
