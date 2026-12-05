"""Tests for kaneki-research/scripts/research.py. Run from the skill folder:

    python -m unittest discover -s tests -v

Needs kaneki-library and kaneki-doc installed beside this skill.
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))
import research as R  # noqa: E402

TEMPLATE = SKILL.parent / "kaneki-doc" / "assets" / "template.html"


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = R.main(list(argv))
    return code, out.getvalue()


def src(key, url, typ, title="T"):
    return {"key": key, "url": url, "title": title, "publisher": "P", "type": typ, "accessed": "2026-12-05"}


def claim(q, text, *evidence):
    return {"question": q, "text": text, "evidence": [{"source": k, "quote": f"quote for {text}", "locator": "§1"}
                                                     for k in evidence]}


class ResearchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.proj = Path(self.tmp.name) / "proj"
        (self.proj / ".claude").mkdir(parents=True)
        code, out = run("new-run", "--topic", "Rust hello world", "--question", "How to install?",
                        "--question", "How to run?", "--from", str(self.proj))
        self.assertEqual(code, 0, out)
        self.run_id = json.loads(out)["run"]
        self.inbox = Path(json.loads(out)["inbox"])

    def tearDown(self):
        self.tmp.cleanup()

    def frag(self, name, data):
        p = self.inbox / name
        p.write_text(json.dumps(data), encoding="utf-8")
        return str(p)

    def R(self, *argv):
        return run(*argv, "--from", str(self.proj))

    def kb(self):
        return R.KB.find(self.proj)

    def status(self, cid):
        return self.kb().claim(cid)["status"]

    def research(self, claims, sources, agent="R1"):
        self.R("packet", "research", "--run", self.run_id, "--agent", agent, "--questions", "Q1,Q2")
        code, out = self.R("ingest", "--run", self.run_id,
                           self.frag(f"{agent}.json", {"agent": agent, "sources": sources, "claims": claims}))
        self.assertEqual(code, 0, out)
        return out

    def review(self, verdicts, agent="V1", expect=0):
        code, out = self.R("apply-review", "--run", self.run_id,
                           self.frag(f"{agent}.review.json", {"agent": agent, "verdicts": verdicts}))
        self.assertEqual(code, expect, out)
        return out

    def ok(self, cid, sid, **kw):
        return {"claim": cid, "verdict": "confirmed", "reason": "",
                "checks": [{"source": sid, "quote_found": True, "supports": True}], **kw}

    def test_new_run_creates_library_and_store(self):
        self.assertTrue((self.proj / "docs" / "library.json").is_file())
        self.assertTrue((self.proj / "docs" / "kb" / "runs" / self.run_id / "run.json").is_file())

    def test_ingest_rejects_bad_fragments_whole(self):
        bad = {"agent": "R1", "sources": [src("a", "ftp://x", "blog")],
               "claims": [{"question": "Q9", "text": "x", "evidence": [{"source": "a", "quote": "", "locator": ""}]}]}
        code, out = self.R("ingest", "--run", self.run_id, self.frag("R1.json", bad))
        self.assertEqual(code, 1)
        for msg in ("url must start", "source type", "question 'Q9'", "verbatim quote missing", "locator missing"):
            self.assertIn(msg, out)
        self.assertEqual(self.kb().claims, [])

    def test_confirmation_rules(self):
        self.research([claim("Q1", "primary fact", "p"), claim("Q1", "one secondary", "s1"),
                       claim("Q1", "two secondaries", "s1", "s2"), claim("Q1", "same domain twice", "s1", "s1b"),
                       claim("Q2", "blog only", "t")],
                      [src("p", "https://doc.rust-lang.org/book/ch01-01.html", "primary"),
                       src("s1", "https://www.example-press.com/a", "secondary"),
                       src("s1b", "https://example-press.com/b", "secondary"),
                       src("s2", "https://other-press.org/c", "secondary"),
                       src("t", "https://someblog.dev/post", "tertiary")])
        kb = self.kb()
        ids = {c["text"]: c["id"] for c in kb.claims}
        ev = {c["text"]: [e["source"] for e in c["evidence"]] for c in kb.claims}

        def verdict(text):
            return {"claim": ids[text], "verdict": "confirmed", "reason": "",
                    "checks": [{"source": s, "quote_found": True, "supports": True} for s in ev[text]]}
        out = self.review([verdict(t) for t in ids])
        self.assertEqual(self.status(ids["primary fact"]), "confirmed")
        self.assertEqual(self.status(ids["two secondaries"]), "confirmed")
        for t in ("one secondary", "same domain twice", "blog only"):
            self.assertEqual(self.status(ids[t]), "unconfirmed", t)
            self.assertIn("confirmation rule not met", self.kb().claim(ids[t])["review"]["reason"])
        self.assertIn("downgraded by the rules", out)

    def test_quote_not_found_is_not_confirmed(self):
        self.research([claim("Q1", "fact", "p")], [src("p", "https://doc.rust-lang.org/x", "primary")])
        cid, sid = self.kb().claims[0]["id"], self.kb().claims[0]["evidence"][0]["source"]
        self.review([{"claim": cid, "verdict": "confirmed",
                      "checks": [{"source": sid, "quote_found": False, "supports": True}]}])
        self.assertEqual(self.status(cid), "unconfirmed")

    def test_reviewer_independence(self):
        self.research([claim("Q1", "fact", "p")], [src("p", "https://doc.rust-lang.org/x", "primary")])
        cid = self.kb().claims[0]["id"]
        code, out = self.R("packet", "review", "--run", self.run_id, "--agent", "R1")
        self.assertEqual(code, 2)
        self.assertIn("different, fresh agent", out)
        out = self.review([self.ok(cid, "S-0001")], agent="R1", expect=1)
        self.assertIn("cannot review", out)
        code, out = self.R("packet", "review", "--run", self.run_id, "--agent", "V1")
        self.assertEqual(code, 0, out)
        packet = json.loads((self.kb().run_dir(self.run_id) / "review" / "V1.input.json").read_text())
        self.assertNotIn("researcher", json.dumps(packet))

    def test_dispute_and_refute_need_counter_evidence_and_corrections_need_another_reviewer(self):
        self.research([claim("Q1", "rustc 1.0 shipped in 2014", "s1"), claim("Q1", "contested", "s1")],
                      [src("s1", "https://example-press.com/a", "secondary")])
        a, b = [c["id"] for c in self.kb().claims]
        counter = {"url": "https://blog.rust-lang.org/2015/05/15/Rust-1.0.html", "title": "Announcing Rust 1.0",
                   "publisher": "The Rust Project", "type": "primary", "quote": "Rust 1.0 is here",
                   "locator": "first paragraph", "role": "counter"}
        self.review([{"claim": a, "verdict": "refuted", "reason": "1.0 shipped on 2015-05-15",
                      "add_sources": [counter], "correction": "Rust 1.0 shipped on 2015-05-15."},
                     {"claim": b, "verdict": "disputed", "reason": "I doubt it"}])
        self.assertEqual(self.status(a), "refuted")
        self.assertEqual(self.status(b), "unconfirmed")             # disputed without counter-evidence
        corr = next(c for c in self.kb().claims if c.get("corrects") == a)
        self.assertEqual((corr["status"], corr["researcher"]), ("pending", "V1"))
        out = self.review([self.ok(corr["id"], corr["evidence"][0]["source"])], agent="V1", expect=1)
        self.assertIn("cannot review", out)
        self.review([self.ok(corr["id"], corr["evidence"][0]["source"])], agent="V2")
        self.assertEqual(self.status(corr["id"]), "confirmed")

    def test_brief_requires_reviews_and_excludes_refuted(self):
        self.research([claim("Q1", "fact", "p")], [src("p", "https://doc.rust-lang.org/x", "primary")])
        code, out = self.R("brief", "--run", self.run_id)
        self.assertEqual(code, 2)
        self.assertIn("pending claims must be reviewed", out)
        self.review([self.ok("C-0001", "S-0001")])
        code, out = self.R("brief", "--run", self.run_id)
        self.assertEqual(code, 0, out)
        brief = json.loads((self.kb().run_dir(self.run_id) / "brief.json").read_text())
        self.assertEqual(brief["questions"][0]["claims"][0]["status"], "confirmed")
        self.assertFalse(brief["questions"][1]["answered"])

    # ------------------------------------------------------------ check-doc

    def page(self, body):
        text = TEMPLATE.read_text(encoding="utf-8")
        for k, v in {"LANG": "en", "TITLE": "T", "DATE": "2026-12-05", "L_DATE": "Updated", "EYEBROW": "E",
                     "SUBTITLE": "S", "FOOTER": "F", "SECTIONS": body}.items():
            text = text.replace("{{" + k + "}}", v)
        p = self.proj / "docs" / "learn" / "page.html"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def setup_claims(self):
        self.research([claim("Q1", "good", "p"), claim("Q1", "weak", "s1"), claim("Q2", "wrong", "s1")],
                      [src("p", "https://doc.rust-lang.org/x", "primary"),
                       src("s1", "https://example-press.com/a", "secondary")])
        counter = {"url": "https://doc.rust-lang.org/y", "title": "Y", "type": "primary", "quote": "no",
                   "locator": "§2", "role": "counter"}
        self.review([self.ok("C-0001", "S-0001"),
                     {"claim": "C-0002", "verdict": "unconfirmed", "reason": "one secondary source only"},
                     {"claim": "C-0003", "verdict": "refuted", "reason": "the docs say otherwise",
                      "add_sources": [counter]}])

    def check(self, body):
        code, out = self.R("check-doc", str(self.page(body)))
        return code, out

    def test_check_doc_accepts_a_page_following_the_rules(self):
        self.setup_claims()
        code, out = self.check(
            '<section id="a"><h2>A</h2>'
            '<p>Good fact. <a class="cite" href="#src-1" data-claim="C-0001">S1</a></p>'
            '<p>Weak fact. <a class="cite" href="#src-2" data-claim="C-0002">S2</a> '
            '<span class="tag open">NOT CONFIRMED</span> only one secondary source.</p></section>'
            '<section id="not-confirmed"><h2>Not confirmed yet</h2><ul>'
            '<li data-claim="C-0002">Weak fact — needs the official changelog.</li></ul></section>')
        self.assertEqual(code, 0, out)

    def test_check_doc_catches_missing_label_section_and_bad_claims(self):
        self.setup_claims()
        code, out = self.check(
            '<section id="a"><h2>A</h2>'
            '<p>Weak fact. <a class="cite" href="#src-2" data-claim="C-0002">S2</a></p>'
            '<p>Wrong fact. <a class="cite" href="#src-2" data-claim="C-0003">S2</a></p>'
            '<p>Made up. <a class="cite" href="#src-9" data-claim="C-0999">S9</a></p></section>')
        self.assertEqual(code, 1)
        self.assertIn("has no \"NOT CONFIRMED\"", out)
        self.assertIn('no <section id="not-confirmed">', out)
        self.assertIn("C-0003, which is refuted", out)
        self.assertIn("'C-0999' is not a claim", out)

    def test_check_doc_requires_listing_and_flags_superseded_with_all(self):
        self.setup_claims()
        code, out = self.check(
            '<section id="a"><h2>A</h2>'
            '<p>Weak. <a class="cite" href="#src-2" data-claim="C-0002">S2</a> <span class="tag open">NOT CONFIRMED</span></p>'
            '<p>Good. <a class="cite" href="#src-1" data-claim="C-0001">S1</a></p></section>'
            '<section id="not-confirmed"><h2>Not confirmed yet</h2><p>None listed.</p></section>')
        self.assertEqual(code, 1)
        self.assertIn('C-0002 is not confirmed but is missing', out)
        # a newer confirmed claim supersedes C-0001 -> the registered page is reported as stale
        self.research([claim("Q1", "newer good", "p")], [src("p", "https://doc.rust-lang.org/x", "primary")], agent="R2")
        self.review([self.ok("C-0004", "S-0001")], agent="V2")
        code, out = self.R("supersede", "C-0001", "--by", "C-0004")
        self.assertEqual(code, 0, out)
        import library as L
        page = self.proj / "docs" / "learn" / "page.html"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(L.main(["add", str(page), "--kind", "learn", "--summary", "s"]), 0)
        code, out = self.R("check-doc", "--all")
        self.assertEqual(code, 1)
        self.assertIn("C-0001, which is superseded (superseded by C-0004)", out)


if __name__ == "__main__":
    unittest.main()
