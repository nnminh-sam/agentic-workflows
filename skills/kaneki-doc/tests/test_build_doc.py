"""Tests for kaneki-doc/scripts/build_doc.py & check_doc.py. Run from the skill folder:

    python -m unittest discover -s tests -v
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
import build_doc as B  # noqa: E402
import check_doc as C  # noqa: E402


def run_build(spec_dict: dict, *extra):
    out_buf, err_buf = io.StringIO(), io.StringIO()
    with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as tf:
        json.dump(spec_dict, tf, ensure_ascii=False)
        spec_path = Path(tf.name)
    try:
        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            rc = B.main(["--spec", str(spec_path), *extra])
        return rc, out_buf.getvalue() + err_buf.getvalue()
    finally:
        if spec_path.exists():
            spec_path.unlink()


class BuildDocTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def sample_spec(self):
        return {
            "lang": "en",
            "title": "Pallet Order Fix",
            "kind": "eng",
            "summary": "Include type 801 in result qty updates.",
            "date": "2026-12-12",
            "eyebrow": "Bug Analysis · WMS",
            "subtitle": "Why pallet shipments stay stuck at status 80.",
            "meta": [["Scope", "wms@c0c6271"]],
            "pin_summary": [
                "**Cause:** `ins_qty` skipped on `801`",
                "**Fix:** ==Update inside same txn==",
            ],
            "sections": [
                {
                    "id": "answer",
                    "title": "Root Cause",
                    "gist": "ins_qty skipped on 801",
                    "point": "Type 801 flips box status to 810 without adding qty.",
                    "blocks": [
                        {"type": "verdict", "label": "Short Answer", "text": "Update ==sh_results.ins_qty== for `801`. [S1]"},
                        {"type": "stats", "items": [
                            {"v": "0 / 40", "k": "Before fix", "tone": "bad"},
                            {"v": "40 / 40", "k": "After fix", "tone": "primary"},
                        ]},
                        {"type": "bullets", "items": [
                            "**Box side:** [[transport report|ja:搬送完了報告]] flips `810`. [S1] [VERIFIED]",
                            "**Impact:** Batch skips order. [S1] [INFERRED: staging dump]",
                        ]},
                        {"type": "chart:sequence", "actors": ["WCS", "W3", "DB"], "caption": "Step 2 is missing. [S1]", "messages": [
                            {"from": 0, "to": 1, "label": "1. CSV 801"},
                            {"from": 1, "to": 2, "label": "2. ins_qty skipped", "tone": "risk", "dashed": True},
                        ]},
                    ],
                },
                {
                    "id": "options",
                    "title": "Options & Schedule",
                    "gist": "In-txn fix wins",
                    "point": "Fixing inside the import transaction avoids batch lag.",
                    "blocks": [
                        {"type": "chart:bars", "max": 100, "caption": "In-txn fix scores highest. [S1]", "items": [
                            {"label": "Cron backfill", "value": 55, "display": "55"},
                            {"label": "In-txn update", "value": 95, "display": "95", "tone": "focus"},
                        ]},
                        {"type": "chart:flow", "caption": "Validated flow. [S1]", "columns": [
                            {"header": "IN", "nodes": [{"id": "a", "title": "CSV"}]},
                            {"header": "CORE", "nodes": [{"id": "b", "title": "Service", "tone": "focus", "bullets": ["Add qty"]}]},
                        ]},
                        {"type": "table", "caption": "Comparison [S1]", "headers": ["Option", "Latency"], "rows": [
                            {"cells": ["**In-txn**", "==0 ms=="], "tone": "key"},
                            ["Cron", "15 min"],
                        ]},
                    ],
                },
                {
                    "id": "rollout",
                    "title": "Rollout Plan",
                    "gist": "Deploy & verify staging",
                    "point": "Ship in one migration-free PR.",
                    "blocks": [
                        {"type": "chart:timeline", "start": "09:00", "end": "12:00", "caption": "3h window. [S1]", "slots": [
                            {"from": "09:00", "to": "10:00", "label": "Deploy", "tone": "focus"},
                            {"from": "10:00", "to": "12:00", "label": "Verify"},
                        ]},
                        {"type": "chart:gantt", "caption": "Phases. [S1]", "horizons": [{"label": "W1", "tone": "focus"}, "W2"], "lanes": [
                            {"label": "WMS", "spans": [{"col": 0, "span": 1, "text": "Fix", "tone": "focus"}, {"col": 1, "span": 1, "text": "Monitor"}]},
                        ]},
                        {"type": "chart:week", "caption": "On-call. [S1]", "blocks": [
                            {"days": [0, 4], "from": "09:00", "to": "17:00", "label": "Watch", "tone": "default"},
                            {"days": [5, 5], "from": "09:00", "to": "11:00", "label": "Audit", "tone": "focus"},
                        ]},
                    ],
                },
            ],
            "glossary": [["transport report", "搬送完了報告", "SLC pallet completion IF"]],
            "sources": [
                {
                    "id": "S1",
                    "type": "Code",
                    "title": "KaiTransportCompleteReportService",
                    "loc": "`app/Services/KaiTransportCompleteReportService.php:653`",
                    "quote": "$group->pallet_pass_st_codes_id = 810;",
                }
            ],
        }

    def test_one_pass_compile_and_zero_warnings(self):
        out = self.dir / "standalone.html"
        rc, log = run_build(self.sample_spec(), "--out", str(out), "--no-lib")
        self.assertEqual(rc, 0, log)
        self.assertIn("0 error(s), 0 warning(s)", log)
        html_text = out.read_text(encoding="utf-8")
        self.assertIn('data-haise-version="4.1.0"', html_text)
        self.assertEqual(html_text.count('<style id="haise-annotate-css">'), 1)
        self.assertEqual(html_text.count('<script id="haise-annotate-js">'), 1)
        self.assertIn('class="pin-summary"', html_text)
        self.assertIn('data-gist="ins_qty skipped on 801"', html_text)
        self.assertEqual(html_text.count('<figure class="fig">'), 6)
        self.assertEqual(html_text.count("<svg "), 9)  # 3 topbar icons + 6 charts

    def test_upgrade_shell_adds_highlights_and_drops_injected_copy(self):
        import re
        import subprocess
        out = self.dir / "old.html"
        rc, log = run_build(self.sample_spec(), "--out", str(out), "--no-lib")
        self.assertEqual(rc, 0, log)
        text = out.read_text(encoding="utf-8")
        # turn it into a 4.0.0 doc that carries a hand-injected annotate block
        text = re.sub(r'<style id="haise-annotate-css">.*?</style>\n<script id="haise-annotate-js">.*?</script>\n',
                      "", text, flags=re.S)
        text = text.replace('data-haise-version="4.1.0"', 'data-haise-version="4.0.0"')
        legacy = ('<!-- kaneki-annotate:start v1.0.0 (generated) -->\n<style id="kanno-css">x{}</style>\n'
                  '<script id="kanno-js">var x;</script>\n<!-- kaneki-annotate:end -->\n')
        text = text.replace("</body>", legacy + "</body>")
        out.write_text(text, encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            C.validate(out)
        self.assertIn("haise-annotate-js missing", buf.getvalue())
        self.assertIn("legacy injected kaneki-annotate block", buf.getvalue())

        r = subprocess.run([sys.executable, str(SKILL / "scripts" / "upgrade_shell.py"), str(out)],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("4.0.0 -> 4.1.0", r.stdout)
        text = out.read_text(encoding="utf-8")
        self.assertNotIn("kaneki-annotate:start", text)
        self.assertEqual(text.count('<script id="haise-annotate-js">'), 1)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            C.validate(out)
        self.assertIn("0 error(s), 0 warning(s)", buf.getvalue())
        # running it again changes nothing
        subprocess.run([sys.executable, str(SKILL / "scripts" / "upgrade_shell.py"), str(out)],
                       capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(out.read_text(encoding="utf-8"), text)

    def test_density_and_hex_warnings_caught_by_check_doc(self):
        spec = self.sample_spec()
        spec["pin_summary"] = []
        spec["sections"][0]["blocks"].append("word " * 60 + "[S1]")
        spec["sections"][0]["blocks"].append({
            "type": "svg",
            "caption": "Bad hex [S1]",
            "svg": '<svg viewBox="0 0 100 40"><rect x="0" y="0" width="50" height="20" fill="#ff00aa"/></svg>',
        })
        out = self.dir / "warn.html"
        rc, log = run_build(spec, "--out", str(out), "--no-lib")
        self.assertEqual(rc, 0, log)
        self.assertIn("pin-summary", log)
        self.assertIn("> 55", log)
        self.assertIn("#ff00aa", log)

    def test_auto_library_placement_and_registration(self):
        if B.LIB is None:
            self.skipTest("kaneki-library not present")
        proj = self.dir / "demo-proj"
        (proj / ".claude").mkdir(parents=True)
        rc, log = run_build(self.sample_spec(), "--from", str(proj))
        self.assertEqual(rc, 0, log)
        placed = proj / "docs" / "eng" / "pallet-order-fix.html"
        self.assertTrue(placed.is_file(), log)
        self.assertIn("kaneki-library:nav start", placed.read_text(encoding="utf-8"))
        self.assertTrue((proj / "docs" / "index.html").is_file())

    def test_research_claim_and_not_confirmed_tags(self):
        spec = {
            "lang": "en",
            "title": "Claim Check",
            "sections": [
                {
                    "id": "findings",
                    "title": "Findings",
                    "blocks": [
                        {"type": "bullets", "items": [
                            "**Latency:** Unverified vendor claim. [S1] [C-0001] [NOT CONFIRMED]"
                        ]}
                    ],
                },
                {
                    "id": "not-confirmed",
                    "title": "Not confirmed yet",
                    "blocks": [
                        {"type": "bullets", "items": ["Vendor latency benchmark [C-0001]"]}
                    ],
                },
            ],
            "sources": [{"id": "S1", "type": "Web", "title": "Blog", "loc": "https://example.com", "quote": "fast"}],
        }
        out = self.dir / "research.html"
        rc, log = run_build(spec, "--out", str(out), "--no-lib")
        self.assertEqual(rc, 0, log)
        text = out.read_text(encoding="utf-8")
        self.assertIn('data-claim="C-0001"', text)
        self.assertIn('<span class="tag open">NOT CONFIRMED</span>', text)


if __name__ == "__main__":
    unittest.main()
