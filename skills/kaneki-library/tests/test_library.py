"""Tests for kaneki-library/scripts/library.py. Run from the skill folder:

    python -m unittest discover -s tests -v

Needs the kaneki-doc skill beside this one (its template and check_doc.py).
"""
import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))
import library as L  # noqa: E402

DOC = SKILL.parent / "kaneki-doc"


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = L.main(list(argv))
    return code, out.getvalue() + err.getvalue()


def make_doc(path: Path, title: str, body: str = "word " * 300, links: str = "") -> Path:
    text = (DOC / "assets" / "template.html").read_text(encoding="utf-8")
    fills = {"LANG": "en", "TITLE": title, "DATE": "2026-12-05", "L_DATE": "Updated", "EYEBROW": "Test",
             "SUBTITLE": "Sub", "FOOTER": "Foot",
             "SECTIONS": f'<section id="main"><h2>Main</h2><p>{body}</p><p>{links}</p></section>'}
    for k, v in fills.items():
        text = text.replace("{{" + k + "}}", v)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class LibraryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "lib"
        code, out = run("init", str(self.root), "--name", "Test library")
        self.assertEqual(code, 0, out)

    def tearDown(self):
        self.tmp.cleanup()

    def reg(self):
        return json.loads((self.root / "library.json").read_text(encoding="utf-8"))

    def plan(self, title, *extra):
        code, out = run("plan", "--title", title, "--from", str(self.root), *extra)
        self.assertEqual(code, 0, out)
        return json.loads(out)

    def check(self):
        return L.check(self.root, L.load(self.root))

    def test_init_creates_registry_and_hub(self):
        self.assertEqual(self.reg()["schema"], L.SCHEMA)
        self.assertIn("No pages yet", (self.root / "index.html").read_text(encoding="utf-8"))
        self.assertNotIn("haise-annotate", (self.root / "index.html").read_text(encoding="utf-8"))  # listing only
        code, _ = run("init", str(self.root), "--name", "again")
        self.assertEqual(code, 2)

    def test_series_numbering_nav_and_inference(self):
        run("series", "basics", "--title", "Basics", "--kind", "learn", "--from", str(self.root))
        files = []
        for t in ("Hello, world", "Variables"):
            p = self.plan(t, "--series", "basics")
            make_doc(Path(p["path"]), t)
            code, out = run("add", p["path"], "--summary", "s")
            self.assertEqual(code, 0, out)
            files.append(p["file"])
        self.assertEqual(files, ["basics/01-hello-world.html", "basics/02-variables.html"])
        pages = {p["id"]: p for p in self.reg()["pages"]}
        self.assertEqual((pages["variables"]["series"], pages["variables"]["order"], pages["variables"]["kind"]),
                         ("basics", 2, "learn"))
        first = (self.root / files[0]).read_text(encoding="utf-8")
        self.assertIn("Basics · 1 of 2", first)
        self.assertIn('href="02-variables.html" rel="next"', first)
        self.assertIn('href="../index.html"', first)
        errors, warns = self.check()
        self.assertEqual(errors, [])
        self.assertFalse([w for w in warns if "out of sync" in w], warns)

    def test_nav_keeps_check_doc_passing_and_strips_cleanly(self):
        f = make_doc(self.root / "eng" / "a.html", "A")
        before = f.read_text(encoding="utf-8")
        run("add", str(f), "--kind", "eng", "--summary", "s")
        after = f.read_text(encoding="utf-8")
        self.assertIn("kaneki-library:nav start", after)
        self.assertIn('data-kaneki-page="a"', after)  # highlights & notes key on the library id
        res = subprocess.run([sys.executable, str(DOC / "scripts" / "check_doc.py"), str(f)],
                             capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertEqual(L.strip_nav(after), before)
        run("remove", "a", "--from", str(self.root))
        self.assertEqual(f.read_text(encoding="utf-8"), before)

    def test_supersede_banner_and_hub(self):
        old = make_doc(self.root / "eng" / "plan.html", "Plan")
        new = make_doc(self.root / "eng" / "framework.html", "Framework")
        run("add", str(old), "--kind", "eng", "--summary", "old")
        run("add", str(new), "--kind", "eng", "--summary", "new", "--supersedes", "plan")
        p = {x["id"]: x for x in self.reg()["pages"]}["plan"]
        self.assertEqual((p["status"], p["superseded_by"]), ("superseded", "framework"))
        self.assertIn('Replaced by <a href="framework.html">Framework</a>', old.read_text(encoding="utf-8"))
        self.assertIn('id="replaced"', (self.root / "index.html").read_text(encoding="utf-8"))
        code, _ = run("supersede", "framework", "--by", "nope", "--from", str(self.root))
        self.assertEqual(code, 2)

    def test_move_rewrites_links_and_carries_sidecars(self):
        target = make_doc(self.root / "framework.html", "Framework", links='<a href="assets/x.png">x</a>')
        (self.root / "assets").mkdir()
        (self.root / "assets" / "x.png").write_bytes(b"png")
        (self.root / "framework.flow.json").write_text("{}", encoding="utf-8")
        other = make_doc(self.root / "learn" / "lesson.html", "Lesson",
                         links='<a href="../framework.html#pipeline">see</a>')
        run("add", str(target), "--kind", "eng", "--summary", "s")
        run("add", str(other), "--kind", "learn", "--summary", "s")
        code, out = run("move", "framework", "--to", "eng/framework.html", "--from", str(self.root))
        self.assertEqual(code, 0, out)
        self.assertTrue((self.root / "eng" / "framework.flow.json").is_file())
        self.assertIn('href="../eng/framework.html#pipeline"', other.read_text(encoding="utf-8"))
        self.assertIn('href="../assets/x.png"', (self.root / "eng" / "framework.html").read_text(encoding="utf-8"))
        errors, warns = self.check()
        self.assertEqual(errors, [])
        self.assertFalse([w for w in warns if "broken link" in w], warns)

    def test_content_change_bumps_updated(self):
        f = make_doc(self.root / "eng" / "a.html", "A")
        run("add", str(f), "--kind", "eng", "--summary", "s")
        lib = L.load(self.root)
        lib["pages"][0]["updated"] = "2000-01-01"
        L.save(self.root, lib)
        run("sync", "--from", str(self.root))
        self.assertEqual(self.reg()["pages"][0]["updated"], "2000-01-01")
        f.write_text(f.read_text(encoding="utf-8").replace("<h2>Main</h2>", "<h2>Main v2</h2>"), encoding="utf-8")
        run("sync", "--from", str(self.root))
        self.assertEqual(self.reg()["pages"][0]["updated"], L.today())

    def test_check_reports_problems(self):
        f = make_doc(self.root / "eng" / "a.html", "A", links='<a href="missing.html">gone</a>')
        make_doc(self.root / "stray.html", "Stray")
        run("add", str(f), "--summary", "s")
        f.unlink()
        errors, warns = self.check()
        self.assertTrue(any("file not found" in e for e in errors), errors)
        self.assertTrue(any("not registered: stray.html" in w for w in warns), warns)

    def test_errors_outside_library_and_bad_input(self):
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        code, out = run("where", "--from", str(outside))
        self.assertEqual(code, 2)
        self.assertIn("no library.json", out)
        code, _ = run("plan", "--title", "x", "--series", "Bad Id", "--from", str(self.root))
        self.assertEqual(code, 2)
        code, _ = run("add", str(self.root / "index.html"))
        self.assertEqual(code, 2)

    def place(self, start, *extra):
        code, out = run("place", "--title", "Hello, world", "--kind", "learn", "--from", str(start), *extra)
        self.assertEqual(code, 0, out)
        return json.loads(out)

    def test_place_creates_project_library_in_docs(self):
        proj = Path(self.tmp.name) / "my-project"
        make_doc(proj / "notes.html", "Old notes")              # a page outside any library
        res = self.place(proj, "--lang", "vi")
        self.assertTrue(res["created_library"])
        self.assertEqual(Path(res["root"]), (proj / "docs").resolve())
        self.assertEqual(res["file"], "learn/hello-world.html")
        self.assertEqual(res["library_name"], "My project")
        self.assertEqual(res["pages_outside_library"], 1)
        self.assertEqual(json.loads((proj / "docs" / "library.json").read_text(encoding="utf-8"))["lang"], "vi")
        # second call from a sub folder finds the same library and creates nothing
        (proj / "src" / "deep").mkdir(parents=True)
        again = self.place(proj / "src" / "deep")
        self.assertFalse(again["created_library"])
        self.assertEqual(again["root"], res["root"])

    def test_place_uses_existing_library_above(self):
        res = self.place(self.root / "learn")
        self.assertFalse(res["created_library"])
        self.assertEqual(Path(res["root"]), self.root.resolve())

    @unittest.skipIf(shutil.which("git") is None, "git not installed")
    def test_place_stays_inside_the_git_repository(self):
        wrap = Path(self.tmp.name) / "wrap"
        run("init", str(wrap), "--name", "Outer")                # a library above the repository
        repo = wrap / "repo"
        (repo / "src").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        res = self.place(repo / "src")
        self.assertTrue(res["created_library"])
        self.assertEqual(Path(res["root"]), (repo / "docs").resolve())

    def test_place_uses_claude_marker_as_project_root(self):
        proj = Path(self.tmp.name) / "rust"
        (proj / ".claude" / "skills").mkdir(parents=True)
        (proj / "src").mkdir()
        res = self.place(proj / "src")
        self.assertTrue(res["created_library"])
        self.assertEqual(Path(res["root"]), (proj / "docs").resolve())
        self.assertEqual(res["library_name"], "Rust")
        # commands run from the project folder find the library in docs/
        code, out = run("config", "--name", "Rust notes", "--from", str(proj))
        self.assertEqual(code, 0, out)
        code, out = run("check", "--from", str(proj / "src"))
        self.assertEqual(code, 0, out)
        # where stays strict: the project folder itself is not inside the library
        code, _ = run("where", "--from", str(proj))
        self.assertEqual(code, 2)

    def test_config_renames(self):
        code, out = run("config", "--name", "Rust", "--description", "Learning Rust", "--from", str(self.root))
        self.assertEqual(code, 0, out)
        self.assertEqual(self.reg()["name"], "Rust")
        self.assertIn("<h1>Rust</h1>", (self.root / "index.html").read_text(encoding="utf-8"))

    def test_vietnamese_slug_and_labels(self):
        vi = Path(self.tmp.name) / "vi"
        run("init", str(vi), "--name", "Thư viện", "--lang", "vi")
        code, out = run("plan", "--title", "Đường đi của dữ liệu", "--kind", "learn", "--from", str(vi))
        self.assertEqual(json.loads(out)["file"], "learn/duong-di-cua-du-lieu.html")
        self.assertIn("Chưa có trang nào", (vi / "index.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
