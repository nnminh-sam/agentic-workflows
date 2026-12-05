#!/usr/bin/env python3
"""kaneki-research: the evidence store of a project and the rules around it.

Claims and sources live in <library root>/kb/ (the project's kaneki library,
created at <project>/docs on first use). Agents never edit the store: they
write fragment files into a run's inbox and this script ingests them, so
every rule in references/evidence-rules.md that can be checked is checked here.

Usage:
  research.py new-run --topic "<t>" [--question "<q>"]... [--lang en|vi] [--id <slug>] [--from <path>]
  research.py question --run <id> "<question>"
  research.py packet research --run <id> --agent R1 --questions Q1,Q2 [--files a,b]
  research.py packet review   --run <id> --agent V1 [--claims C-0001,C-0002]   (default: every pending claim)
  research.py packet synthesis --run <id> --out <page.html>
  research.py ingest --run <id> <fragment.json>...          researcher fragments -> pending claims
  research.py apply-review --run <id> <review.json>...      reviewer verdicts -> statuses (rules enforced)
  research.py report --run <id>
  research.py brief --run <id>                              runs/<id>/brief.json for the synthesis agent
  research.py supersede <old-claim> --by <new-claim>
  research.py check-doc <page.html>... | --all              enforce the synthesis rules on documents

Python 3.8+ standard library. Needs kaneki-library installed beside this skill.
"""
import argparse
import datetime as dt
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
RULES = HERE.parent / "references" / "evidence-rules.md"
sys.path.insert(0, str(HERE.parent.parent / "kaneki-library" / "scripts"))
try:
    import library as LIB  # noqa: E402
except ImportError:  # pragma: no cover
    LIB = None

SCHEMA = "kaneki-kb/1"
TYPES = ("primary", "secondary", "tertiary")
VERDICTS = ("confirmed", "unconfirmed", "disputed", "refuted")
NOT_CONFIRMED = ("unconfirmed", "disputed")
UNUSABLE = ("pending", "refuted", "superseded")
LABELS = {"en": "NOT CONFIRMED", "vi": "CHƯA XÁC NHẬN"}
MAX_QUOTE = 500


class KBError(Exception):
    pass


def today() -> str:
    return dt.date.today().isoformat()


def read_json(p: Path):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def write_json(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def norm_url(u: str) -> str:
    p = urlparse(u.strip())
    path = p.path.rstrip("/") or "/"
    return f"{p.scheme.lower()}://{p.netloc.lower()}{path}" + (f"?{p.query}" if p.query else "")


def domain(src: dict) -> str:
    if src.get("url"):
        host = urlparse(src["url"]).netloc.lower()
        return host[4:] if host.startswith("www.") else host
    return "local:" + (src.get("publisher") or "")


def need_lib():
    if LIB is None:
        raise KBError("kaneki-library is not installed beside kaneki-research")
    return LIB


# ----------------------------------------------------------------- store

class KB:
    def __init__(self, root: Path):
        self.root = root
        self.dir = root / "kb"
        sp, cp = self.dir / "sources.json", self.dir / "claims.json"
        self.sources = read_json(sp)["sources"] if sp.is_file() else []
        self.claims = read_json(cp)["claims"] if cp.is_file() else []

    @classmethod
    def find(cls, start) -> "KB":
        try:
            return cls(need_lib().need_root(start or "."))
        except need_lib().LibError as e:
            raise KBError(str(e))

    def save(self):
        write_json(self.dir / "sources.json", {"schema": SCHEMA, "sources": self.sources})
        write_json(self.dir / "claims.json", {"schema": SCHEMA, "claims": self.claims})

    def source(self, sid):
        return next((s for s in self.sources if s["id"] == sid), None)

    def claim(self, cid):
        return next((c for c in self.claims if c["id"] == cid), None)

    def next_id(self, prefix, items):
        n = max([int(x["id"].split("-")[1]) for x in items if x["id"].startswith(prefix + "-")] or [0])
        return f"{prefix}-{n + 1:04d}"

    def add_source(self, obj: dict) -> str:
        key = ("url", norm_url(obj["url"])) if obj.get("url") else ("path", obj.get("path", ""))
        for s in self.sources:
            skey = ("url", norm_url(s["url"])) if s.get("url") else ("path", s.get("path", ""))
            if skey == key:
                return s["id"]
        s = {"id": self.next_id("S", self.sources)}
        for k in ("url", "path", "title", "publisher", "type", "published", "accessed"):
            if obj.get(k):
                s[k] = obj[k]
        s.setdefault("accessed", today())
        self.sources.append(s)
        return s["id"]

    # runs
    def run_dir(self, rid) -> Path:
        return self.dir / "runs" / rid

    def load_run(self, rid) -> dict:
        p = self.run_dir(rid) / "run.json"
        if not p.is_file():
            raise KBError(f"no run {rid!r} in {self.dir / 'runs'}")
        return read_json(p)

    def save_run(self, run):
        write_json(self.run_dir(run["id"]) / "run.json", run)

    def run_claims(self, rid):
        return [c for c in self.claims if c.get("run") == rid]


def validate_source(obj, where, errors, need_quote=False):
    if not (obj.get("url") or obj.get("path")):
        errors.append(f"{where}: a source needs \"url\" or \"path\"")
    if obj.get("url") and not re.match(r"https?://", obj["url"]):
        errors.append(f"{where}: url must start with http:// or https:// ({obj['url']!r})")
    if not obj.get("title"):
        errors.append(f"{where}: source title missing")
    if obj.get("type") not in TYPES:
        errors.append(f"{where}: source type must be one of {', '.join(TYPES)} (got {obj.get('type')!r})")
    if need_quote:
        validate_quote(obj, where, errors)


def validate_quote(ev, where, errors):
    q = (ev.get("quote") or "").strip()
    if not q:
        errors.append(f"{where}: verbatim quote missing")
    elif len(q) > MAX_QUOTE:
        errors.append(f"{where}: quote is {len(q)} characters; keep the shortest supporting span (≤ {MAX_QUOTE})")
    if not (ev.get("locator") or "").strip():
        errors.append(f"{where}: locator missing (section, heading, line, page…)")


# ----------------------------------------------------------------- confirmation rule

def confirmation(kb: KB, checks: list):
    """(ok, reason): one primary source, or two secondary sources from different
    domains, whose quote was found and supports the claim. Tertiary never counts."""
    good = []
    for c in checks:
        s = kb.source(c.get("source"))
        if s and c.get("quote_found") and c.get("supports"):
            good.append((c.get("type") or s.get("type"), domain(s)))
    if any(t == "primary" for t, _ in good):
        return True, ""
    secondary = {d for t, d in good if t == "secondary"}
    if len(secondary) >= 2:
        return True, ""
    have = ", ".join(f"{t}@{d}" for t, d in good) or "none"
    return False, ("confirmation rule not met: needs one primary source or two secondary sources "
                   f"from different domains with the quote found and supporting the claim (verified: {have})")


# ----------------------------------------------------------------- commands

def cmd_new_run(a):
    L = need_lib()
    try:
        root, created, outside = L.ensure_library(a.from_, lang=a.lang)
    except L.LibError as e:
        raise KBError(str(e))
    kb = KB(root)
    rid = a.id or f"{today()}-{L.slugify(a.topic, 40)}"
    base, n = rid, 2
    while kb.run_dir(rid).exists():
        rid, n = f"{base}-{n}", n + 1
    run = {"id": rid, "topic": a.topic, "lang": a.lang or "en", "created": today(),
           "questions": [{"id": f"Q{i + 1}", "text": q} for i, q in enumerate(a.question or [])],
           "agents": {}, "gaps": [], "files_checked": {}}
    (kb.run_dir(rid) / "inbox").mkdir(parents=True, exist_ok=True)
    kb.save_run(run)
    if not (kb.dir / "claims.json").is_file():
        kb.save()
    print(json.dumps({"run": rid, "dir": str(kb.run_dir(rid)), "inbox": str(kb.run_dir(rid) / "inbox"),
                      "library_root": str(root), "created_library": created,
                      "pages_outside_library": outside, "questions": run["questions"]},
                     indent=2, ensure_ascii=False))


def cmd_question(a):
    kb = KB.find(a.from_)
    run = kb.load_run(a.run)
    q = {"id": f"Q{len(run['questions']) + 1}", "text": a.text}
    run["questions"].append(q)
    kb.save_run(run)
    print(f"OK {q['id']}: {q['text']}")


def packet_research(kb, run, a):
    qids = [q.strip() for q in (a.questions or "").split(",") if q.strip()]
    qs = [q for q in run["questions"] if q["id"] in qids]
    if not qs or len(qs) != len(qids):
        raise KBError(f"--questions must name questions of the run: {', '.join(q['id'] for q in run['questions'])}")
    role = run["agents"].get(a.agent, {}).get("role")
    if role == "review":
        raise KBError(f"{a.agent} is a reviewer in this run; researchers and reviewers must be different agents")
    run["agents"][a.agent] = {"role": "research", "questions": qids}
    kb.save_run(run)
    out = kb.run_dir(run["id"]) / "inbox" / f"{a.agent}.json"
    files = [f.strip() for f in (a.files or "").split(",") if f.strip()]
    lines = [
        f"You are research agent {a.agent} in kaneki-research run `{run['id']}`.",
        f"Topic: {run['topic']}",
        "",
        "Your questions:",
        *[f"- {q['id']}: {q['text']}" for q in qs],
        "",
    ]
    if files:
        lines += ["Local files to cover (open each; list every one in files_checked):", *[f"- {f}" for f in files], ""]
    lines += [
        f"Rules: read `{RULES}` sections 1–3 and 6 before you start, and follow them exactly.",
        "Tools: WebSearch to find sources, WebFetch (or this environment's page-fetch tool) to read them; if they are",
        "deferred, load them first (ToolSearch \"select:WebSearch,WebFetch\"). If you cannot fetch pages, stop and say so:",
        "never fall back to search snippets or memory.",
        "- Use web search to find sources, then fetch and read the page itself; never claim from a snippet or memory.",
        "- Prefer primary sources (official docs, spec, repository, release notes). Tertiary sources never confirm anything.",
        "- Every claim: one fact, verbatim quote (≤ 500 chars) + locator, versions/dates kept, as_of for time-sensitive facts.",
        "- What you cannot find goes in not_found with the queries you tried. Do not guess.",
        "",
        f"Write ONE JSON file: `{out}` in the researcher fragment format (rules §6).",
        f"Reply with only: the file path, the number of claims, the number of sources, and the not_found count.",
    ]
    return "\n".join(lines)


def packet_review(kb, run, a):
    if run["agents"].get(a.agent, {}).get("role") == "research":
        raise KBError(f"{a.agent} researched in this run; a reviewer must be a different, fresh agent")
    if a.claims:
        ids = [c.strip() for c in a.claims.split(",") if c.strip()]
        claims = [kb.claim(c) for c in ids]
        missing = [i for i, c in zip(ids, claims) if c is None]
        if missing:
            raise KBError(f"unknown claims: {', '.join(missing)}")
    else:
        claims = [c for c in kb.run_claims(run["id"]) if c["status"] == "pending" and c.get("researcher") != a.agent]
    own = [c["id"] for c in claims if c.get("researcher") == a.agent]
    if own:
        raise KBError(f"{a.agent} wrote {', '.join(own)}; it cannot review them")
    if not claims:
        raise KBError("no claims to review (no pending claims in this run)")
    items = []
    for c in claims:
        ev = []
        for e in c["evidence"]:
            s = kb.source(e["source"]) or {}
            ev.append({"source": e["source"], "url": s.get("url"), "path": s.get("path"), "title": s.get("title"),
                       "publisher": s.get("publisher"), "type_claimed": s.get("type"),
                       "quote": e["quote"], "locator": e["locator"]})
        items.append({"claim": c["id"], "text": c["text"], "as_of": c.get("as_of", ""), "evidence": ev})
    inp = kb.run_dir(run["id"]) / "review" / f"{a.agent}.input.json"
    write_json(inp, {"run": run["id"], "topic": run["topic"], "claims": items})
    run["agents"][a.agent] = {"role": "review", "claims": [c["id"] for c in claims]}
    kb.save_run(run)
    out = kb.run_dir(run["id"]) / "inbox" / f"{a.agent}.review.json"
    return "\n".join([
        f"You are independent review agent {a.agent} in kaneki-research run `{run['id']}`.",
        f"Topic: {run['topic']}",
        "",
        f"Claims to check ({len(items)}): `{inp}` — each with its sources, quotes and locators.",
        f"Rules: read `{RULES}` sections 1, 2, 4 and 6, and follow them exactly.",
        "Tools: WebSearch to find sources, WebFetch (or this environment's page-fetch tool) to read them; if they are",
        "deferred, load them first (ToolSearch \"select:WebSearch,WebFetch\"). If you cannot fetch pages, stop and say so:",
        "never fall back to search snippets or memory.",
        "- Re-open every source yourself (fetch the URL / open the file). Do not trust the quote you were given.",
        "- Per source: quote_found (verbatim on the page), supports (same scope, version, number, date), type you confirm.",
        "- confirmed needs one primary source or two secondary sources from different domains; tertiary never counts.",
        "- disputed / refuted need the opposing source with a verbatim quote (add_sources, role counter).",
        "- Every non-confirmed verdict needs a reason: what is missing and what would settle it.",
        "- Do not add claims or change claim text; for a refuted claim you may write the corrected statement in `correction`.",
        "",
        f"Write ONE JSON file: `{out}` in the reviewer fragment format (rules §6), one verdict per claim.",
        "Reply with only: the file path and the count per verdict.",
    ])


def packet_synthesis(kb, run, a):
    brief = kb.run_dir(run["id"]) / "brief.json"
    if not brief.is_file():
        raise KBError("no brief yet: run `research.py brief --run …` first")
    doc_skill = HERE.parent.parent / "kaneki-doc" / "SKILL.md"
    label = LABELS.get(run.get("lang", "en"), LABELS["en"])
    return "\n".join([
        f"You are the synthesis agent of kaneki-research run `{run['id']}`. Write one document.",
        f"Topic: {run['topic']}",
        "",
        f"Your only source of facts: `{brief}`. The conversation, your memory and new searches are not sources.",
        f"Rules: read `{RULES}` section 5 and follow every rule.",
        f"Document format: follow `{doc_skill}` steps 3–6 (outline, scaffold, write, validate) and its",
        "references (writing-guide.md, components.md). Skip its library steps: the orchestrator registers the page.",
        f"Write the page at: `{a.out}` (scaffold it with kaneki-doc's new_doc.py, --lang {run.get('lang', 'en')}).",
        "",
        "Non-negotiable:",
        '- every factual statement cites its claim: <a class="cite" href="#src-N" data-claim="C-0001">SN</a>;',
        f'- unconfirmed / disputed claims carry <span class="tag open">{label}</span> in the same paragraph or list item,',
        '  with the reason, and are listed again in <section id="not-confirmed"> (what would settle each);',
        "- refuted / superseded claims are never stated as true; gaps go to Open questions as OPEN;",
        "- your own conclusions are INFERRED and name the claims they rest on.",
        "",
        f"Before you reply, run: python \"{Path(__file__).resolve()}\" check-doc \"{a.out}\" and fix every error,",
        "and kaneki-doc's check_doc.py. Reply with only: the file path and both checks' summary lines.",
    ])


def cmd_packet(a):
    kb = KB.find(a.from_)
    run = kb.load_run(a.run)
    if a.role == "research":
        print(packet_research(kb, run, a))
    elif a.role == "review":
        print(packet_review(kb, run, a))
    else:
        if not a.out:
            raise KBError("packet synthesis needs --out <page.html>")
        print(packet_synthesis(kb, run, a))


def cmd_ingest(a):
    kb = KB.find(a.from_)
    run = kb.load_run(a.run)
    qids = {q["id"] for q in run["questions"]}
    total_errors = 0
    for path in a.files:
        frag = read_json(Path(path))
        errors, where = [], Path(path).name
        agent = frag.get("agent")
        if not agent:
            errors.append(f"{where}: \"agent\" missing")
        elif run["agents"].get(agent, {}).get("role") == "review":
            errors.append(f"{where}: {agent} is a reviewer in this run and cannot submit research")
        keys = {}
        for i, s in enumerate(frag.get("sources", [])):
            validate_source(s, f"{where} sources[{i}]", errors)
            if not s.get("key"):
                errors.append(f"{where} sources[{i}]: \"key\" missing")
            elif s["key"] in keys:
                errors.append(f"{where} sources[{i}]: duplicate key {s['key']!r}")
            keys[s.get("key")] = s
        for i, c in enumerate(frag.get("claims", [])):
            w = f"{where} claims[{i}]"
            if c.get("question") not in qids:
                errors.append(f"{w}: question {c.get('question')!r} is not in the run ({', '.join(sorted(qids))})")
            if not (c.get("text") or "").strip():
                errors.append(f"{w}: text missing")
            if not c.get("evidence"):
                errors.append(f"{w}: no evidence; a claim needs at least one source + quote")
            for j, e in enumerate(c.get("evidence", [])):
                if e.get("source") not in keys and not kb.source(e.get("source")):
                    errors.append(f"{w} evidence[{j}]: source {e.get('source')!r} is not in the fragment's sources")
                validate_quote(e, f"{w} evidence[{j}]", errors)
        for g in frag.get("not_found", []):
            if g.get("question") not in qids:
                errors.append(f"{where} not_found: question {g.get('question')!r} is not in the run")
        if errors:
            total_errors += len(errors)
            print(f"REJECTED {where} (nothing ingested):")
            for e in errors:
                print("  ERROR  " + e)
            continue
        sid = {k: kb.add_source(s) for k, s in keys.items()}
        added, skipped = [], 0
        existing = {(c["question"], c["text"].strip().lower()) for c in kb.run_claims(run["id"])}
        for c in frag.get("claims", []):
            if (c["question"], c["text"].strip().lower()) in existing:
                skipped += 1
                continue
            cid = kb.next_id("C", kb.claims)
            kb.claims.append({
                "id": cid, "run": run["id"], "question": c["question"], "text": c["text"].strip(),
                "as_of": c.get("as_of", ""), "researcher": agent, "status": "pending", "created": today(),
                "evidence": [{"source": sid.get(e["source"], e["source"]), "quote": e["quote"].strip(),
                              "locator": e["locator"].strip(), "added_by": agent} for e in c["evidence"]],
            })
            added.append(cid)
        for g in frag.get("not_found", []):
            run["gaps"].append({**g, "agent": agent})
        run["files_checked"][agent] = frag.get("files_checked", [])
        run["agents"].setdefault(agent, {"role": "research"})
        kb.save()
        kb.save_run(run)
        rng = f"{added[0]}…{added[-1]}" if added else "none"
        print(f"OK {where}: {len(added)} claim(s) ({rng}), {len(keys)} source(s), "
              f"{len(frag.get('not_found', []))} gap(s)" + (f", {skipped} duplicate(s) skipped" if skipped else ""))
    return 1 if total_errors else 0


def cmd_apply_review(a):
    kb = KB.find(a.from_)
    run = kb.load_run(a.run)
    total_errors = 0
    for path in a.files:
        frag = read_json(Path(path))
        errors, where = [], Path(path).name
        agent = frag.get("agent")
        if not agent:
            errors.append(f"{where}: \"agent\" missing")
        if run["agents"].get(agent, {}).get("role") == "research":
            errors.append(f"{where}: {agent} researched in this run and cannot review")
        for i, v in enumerate(frag.get("verdicts", [])):
            w = f"{where} verdicts[{i}]"
            c = kb.claim(v.get("claim"))
            if c is None:
                errors.append(f"{w}: unknown claim {v.get('claim')!r}")
                continue
            if c.get("researcher") == agent:
                errors.append(f"{w}: {agent} wrote {c['id']} and cannot review it")
            if c["status"] != "pending" and not a.force:
                errors.append(f"{w}: {c['id']} is already {c['status']} (use --force to review it again)")
            if v.get("verdict") not in VERDICTS:
                errors.append(f"{w}: verdict must be one of {', '.join(VERDICTS)}")
            if v.get("verdict") != "confirmed" and not (v.get("reason") or "").strip():
                errors.append(f"{w}: a {v.get('verdict')} verdict needs a reason (what is missing, what would settle it)")
            ev_ids = {e["source"] for e in c["evidence"]}
            for j, ch in enumerate(v.get("checks", [])):
                if ch.get("source") not in ev_ids:
                    errors.append(f"{w} checks[{j}]: {ch.get('source')!r} is not evidence of {c['id']}")
                if ch.get("type") and ch["type"] not in TYPES:
                    errors.append(f"{w} checks[{j}]: type must be one of {', '.join(TYPES)}")
            for j, s in enumerate(v.get("add_sources", [])):
                validate_source(s, f"{w} add_sources[{j}]", errors, need_quote=True)
                if s.get("role") not in ("support", "counter"):
                    errors.append(f"{w} add_sources[{j}]: role must be support or counter")
        if errors:
            total_errors += len(errors)
            print(f"REJECTED {where} (nothing applied):")
            for e in errors:
                print("  ERROR  " + e)
            continue
        counts, downgraded, corrections = {}, [], []
        for v in frag.get("verdicts", []):
            c = kb.claim(v["claim"])
            checks = [dict(ch) for ch in v.get("checks", [])]
            counter = list(c.get("counter", []))
            for s in v.get("add_sources", []):
                sid = kb.add_source(s)
                item = {"source": sid, "quote": s["quote"].strip(), "locator": s["locator"].strip(), "added_by": agent}
                if s["role"] == "support":
                    c["evidence"].append(item)
                    checks.append({"source": sid, "quote_found": True, "supports": True, "type": s["type"],
                                   "note": "added by the reviewer"})
                else:
                    counter.append(item)
            verdict, reason, status = v["verdict"], (v.get("reason") or "").strip(), v["verdict"]
            if verdict == "confirmed":
                ok, why = confirmation(kb, checks)
                if not ok:
                    status, reason = "unconfirmed", why
            elif verdict in ("disputed", "refuted"):
                usable = [x for x in counter if (kb.source(x["source"]) or {}).get("type") in ("primary", "secondary")]
                if not usable:
                    status = "unconfirmed"
                    reason = (reason + " — " if reason else "") + \
                        f"downgraded from {verdict}: no counter-evidence with a verbatim quote from a primary or secondary source"
            if status != verdict:
                downgraded.append(f"{c['id']} {verdict}→{status}")
            c["counter"] = counter
            c["status"] = status
            c["review"] = {"reviewer": agent, "verdict": verdict, "reason": reason, "checks": checks,
                           "reviewed_on": today()}
            counts[status] = counts.get(status, 0) + 1
            if (v.get("correction") or "").strip() and status in ("refuted", "disputed") and counter:
                nid = kb.next_id("C", kb.claims)
                kb.claims.append({"id": nid, "run": run["id"], "question": c["question"],
                                  "text": v["correction"].strip(), "as_of": c.get("as_of", ""),
                                  "researcher": agent, "status": "pending", "created": today(),
                                  "corrects": c["id"], "evidence": [dict(x) for x in counter]})
                corrections.append(nid)
        kb.save()
        print(f"OK {where}: " + ", ".join(f"{k} {n}" for k, n in sorted(counts.items())))
        for d in downgraded:
            print(f"   downgraded by the rules: {d}")
        if corrections:
            print(f"   correction claim(s) {', '.join(corrections)} are pending: a different reviewer must check them")
    return 1 if total_errors else 0


def cmd_report(a):
    kb = KB.find(a.from_)
    run = kb.load_run(a.run)
    cs = kb.run_claims(run["id"])
    by = {}
    for c in cs:
        by.setdefault(c["status"], []).append(c)
    print(f"Run {run['id']} — {run['topic']}")
    print(f"claims: {len(cs)} (" + ", ".join(f"{s} {len(by.get(s, []))}" for s in
          ("confirmed", "unconfirmed", "disputed", "refuted", "superseded", "pending")) + ")")
    for q in run["questions"]:
        qc = [c for c in cs if c["question"] == q["id"]]
        conf = sum(1 for c in qc if c["status"] == "confirmed")
        flag = "" if conf else "   <- no confirmed claim"
        print(f"  {q['id']} {q['text']}: {conf} confirmed / {len(qc)} claims{flag}")
    for g in run["gaps"]:
        print(f"  gap {g.get('question')} ({g.get('agent')}): {g.get('note', '')}")
    for s in NOT_CONFIRMED + ("refuted",):
        for c in by.get(s, []):
            print(f"  [{s}] {c['id']} {c['text']}\n        reason: {c.get('review', {}).get('reason', '')}")
    pend = by.get("pending", [])
    if pend:
        print(f"pending ({len(pend)}): {', '.join(c['id'] for c in pend)} -> review them before the brief")
    else:
        print("no pending claims: ready for `research.py brief`")


def cmd_brief(a):
    kb = KB.find(a.from_)
    run = kb.load_run(a.run)
    cs = kb.run_claims(run["id"])
    pend = [c["id"] for c in cs if c["status"] == "pending"]
    if pend:
        raise KBError(f"pending claims must be reviewed first: {', '.join(pend)}")
    used_sources = set()

    def view(c):
        for e in c["evidence"] + c.get("counter", []):
            used_sources.add(e["source"])
        return {"id": c["id"], "text": c["text"], "status": c["status"], "as_of": c.get("as_of", ""),
                "reason": c.get("review", {}).get("reason", ""),
                "evidence": [{k: e[k] for k in ("source", "quote", "locator")} for e in c["evidence"]],
                "counter": [{k: e[k] for k in ("source", "quote", "locator")} for e in c.get("counter", [])]}

    questions = []
    for q in run["questions"]:
        usable = [view(c) for c in cs if c["question"] == q["id"] and c["status"] not in UNUSABLE]
        gaps = [g for g in run["gaps"] if g.get("question") == q["id"]]
        questions.append({"id": q["id"], "text": q["text"], "claims": usable,
                          "gaps": [{"note": g.get("note", ""), "searched": g.get("searched", [])} for g in gaps],
                          "answered": any(c["status"] == "confirmed" for c in usable)})
    excluded = [{"id": c["id"], "status": c["status"], "text": c["text"],
                 "reason": c.get("review", {}).get("reason", ""), "superseded_by": c.get("superseded_by", "")}
                for c in cs if c["status"] in ("refuted", "superseded")]
    brief = {"schema": "kaneki-brief/1", "run": run["id"], "topic": run["topic"], "lang": run.get("lang", "en"),
             "generated": today(), "rules": str(RULES),
             "labels": {"not_confirmed": LABELS.get(run.get("lang", "en"), LABELS["en"])},
             "questions": questions, "excluded": excluded,
             "sources": {sid: kb.source(sid) for sid in sorted(used_sources)}}
    out = kb.run_dir(run["id"]) / "brief.json"
    write_json(out, brief)
    n = sum(len(q["claims"]) for q in questions)
    print(f"OK {out}: {n} usable claim(s), {len(excluded)} excluded, "
          f"{sum(1 for q in questions if not q['answered'])} question(s) without a confirmed claim")


def cmd_supersede(a):
    kb = KB.find(a.from_)
    old, new = kb.claim(a.old), kb.claim(a.by)
    if not old or not new:
        raise KBError(f"unknown claim: {a.old if not old else a.by}")
    if new["status"] != "confirmed":
        raise KBError(f"{new['id']} is {new['status']}; only a confirmed claim can supersede another")
    old.update({"status": "superseded", "superseded_by": new["id"], "superseded_on": today()})
    kb.save()
    print(f"OK {old['id']} is superseded by {new['id']}; run `research.py check-doc --all` to find pages citing it")


# ----------------------------------------------------------------- check-doc

BLOCKS = {"p", "li", "td", "th", "figcaption", "caption", "h1", "h2", "h3", "h4", "h5", "h6",
          "blockquote", "dd", "dt", "summary"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class ClaimScan(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.blocks = []
        self.root = {"claims": [], "tags": [], "cites": 0, "line": 0, "section": None}
        self.sections = set()

    def _block(self):
        for e in reversed(self.stack):
            if e["block"] is not None:
                return e["block"]
        return self.root

    def _section(self):
        for e in reversed(self.stack):
            if e["sec"]:
                return e["sec"]
        return None

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        cls = set(a.get("class", "").split())
        e = {"tag": tag, "block": None, "cap": None, "sec": a.get("id") if tag == "section" else None}
        if e["sec"]:
            self.sections.add(e["sec"])
        if tag in BLOCKS or (tag == "div" and "callout" in cls):
            e["block"] = {"claims": [], "tags": [], "cites": 0, "line": self.getpos()[0],
                          "section": e["sec"] or self._section()}
        if tag not in VOID:
            self.stack.append(e)
        target = e["block"] or self._block()
        if a.get("data-claim"):
            target["claims"] += [c for c in re.split(r"[\s,]+", a["data-claim"]) if c]
        if tag == "a" and "cite" in cls:
            target["cites"] += 1
        if "tag" in cls and tag not in VOID:
            e["cap"] = []

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID and self.stack and self.stack[-1]["tag"] == tag:
            self._pop()

    def handle_data(self, data):
        for e in self.stack:
            if e["cap"] is not None:
                e["cap"].append(data)

    def _pop(self):
        e = self.stack.pop()
        if e["cap"] is not None:
            self._block()["tags"].append(" ".join("".join(e["cap"]).split()).upper())
        if e["block"] is not None:
            self.blocks.append(e["block"])

    def handle_endtag(self, tag):
        if not any(e["tag"] == tag for e in self.stack):
            return
        while self.stack:
            if self.stack[-1]["tag"] == tag:
                self._pop()
                break
            self._pop()

    def finish(self):
        self.close()
        while self.stack:
            self._pop()
        self.blocks.append(self.root)
        return self.blocks


def check_doc(kb: KB, path: Path):
    text = path.read_text(encoding="utf-8")
    scan = ClaimScan()
    scan.feed(text)
    blocks = scan.finish()
    errors, warns = [], []
    cited_nc, listed_nc, total = set(), set(), 0
    labels = tuple(LABELS.values())
    for b in blocks:
        in_list = b["section"] == "not-confirmed"
        has_label = any(any(lbl in t for lbl in labels) for t in b["tags"])
        for cid in b["claims"]:
            total += 1
            c = kb.claim(cid)
            where = f"line {b['line']}"
            if c is None:
                errors.append(f"{where}: data-claim {cid!r} is not a claim in {kb.dir / 'claims.json'}")
                continue
            if c["status"] in UNUSABLE:
                extra = f" (superseded by {c.get('superseded_by')})" if c["status"] == "superseded" else ""
                errors.append(f"{where}: cites {cid}, which is {c['status']}{extra}: it must not be used as support")
                continue
            if c["status"] in NOT_CONFIRMED:
                if in_list:
                    listed_nc.add(cid)
                else:
                    cited_nc.add(cid)
                    if not has_label:
                        errors.append(f"{where}: {cid} is {c['status']} but the paragraph / list item has no "
                                      f"\"{LABELS['en']}\" / \"{LABELS['vi']}\" label")
            if not in_list and b["cites"] == 0:
                warns.append(f"{where}: {cid} has no citation link (<a class=\"cite\">) in its paragraph / list item")
    if cited_nc and "not-confirmed" not in scan.sections:
        errors.append('the page uses not-confirmed claims but has no <section id="not-confirmed">')
    for cid in sorted(cited_nc - listed_nc):
        if "not-confirmed" in scan.sections:
            errors.append(f'{cid} is not confirmed but is missing from <section id="not-confirmed">')
    return errors, warns, total


def cmd_check_doc(a):
    kb = KB.find(a.from_ if not a.files else a.files[0])
    files = [Path(f) for f in a.files]
    if a.all:
        L = need_lib()
        root = L.need_root(a.from_ or ".")
        lib = L.load(root)
        files += [root / p["file"] for p in lib["pages"] if p.get("type") == "doc" and (root / p["file"]).is_file()]
    if not files:
        raise KBError("name the page(s) to check, or pass --all")
    failed = 0
    for f in files:
        errors, warns, total = check_doc(kb, f)
        if total == 0 and a.all:
            continue
        for e in errors:
            print(f"ERROR  {f.name}: {e}")
        for w in warns:
            print(f"WARN   {f.name}: {w}")
        print(f"{f}: {len(errors)} error(s), {len(warns)} warning(s); {total} claim reference(s)")
        failed += bool(errors)
    return 1 if failed else 0


# ----------------------------------------------------------------- main

def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="research.py", description="kaneki-research evidence store")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def F(p):
        p.add_argument("--from", dest="from_", default=".", help="a path inside the project (default: cwd)")
        return p

    p = F(sub.add_parser("new-run")); p.add_argument("--topic", required=True)
    p.add_argument("--question", action="append"); p.add_argument("--lang", default="en", choices=sorted(LABELS))
    p.add_argument("--id"); p.set_defaults(fn=cmd_new_run)
    p = F(sub.add_parser("question")); p.add_argument("--run", required=True); p.add_argument("text")
    p.set_defaults(fn=cmd_question)
    p = F(sub.add_parser("packet")); p.add_argument("role", choices=["research", "review", "synthesis"])
    p.add_argument("--run", required=True); p.add_argument("--agent"); p.add_argument("--questions")
    p.add_argument("--files"); p.add_argument("--claims"); p.add_argument("--out"); p.set_defaults(fn=cmd_packet)
    p = F(sub.add_parser("ingest")); p.add_argument("--run", required=True); p.add_argument("files", nargs="+")
    p.set_defaults(fn=cmd_ingest)
    p = F(sub.add_parser("apply-review")); p.add_argument("--run", required=True); p.add_argument("files", nargs="+")
    p.add_argument("--force", action="store_true"); p.set_defaults(fn=cmd_apply_review)
    p = F(sub.add_parser("report")); p.add_argument("--run", required=True); p.set_defaults(fn=cmd_report)
    p = F(sub.add_parser("brief")); p.add_argument("--run", required=True); p.set_defaults(fn=cmd_brief)
    p = F(sub.add_parser("supersede")); p.add_argument("old"); p.add_argument("--by", required=True)
    p.set_defaults(fn=cmd_supersede)
    p = F(sub.add_parser("check-doc")); p.add_argument("files", nargs="*"); p.add_argument("--all", action="store_true")
    p.set_defaults(fn=cmd_check_doc)
    a = ap.parse_args(argv)
    if a.cmd == "packet" and a.role in ("research", "review") and not a.agent:
        ap.error("packet research/review needs --agent")
    try:
        return a.fn(a) or 0
    except KBError as e:
        print(f"ERROR  {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
