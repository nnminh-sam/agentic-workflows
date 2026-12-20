"""Tests for SHA-bound check receipts (`gitguard.checks`) and `ship.py` (`inspect` / `plan` / `apply`)."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import SCRIPTS, CWD, FakeRunner, contracts  # noqa: F401
import pre_tool_use
import ship
from gitguard import checks, gh_policy


def _git(cwd: Path, *args: str) -> str:
    p = subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return p.stdout.strip()


def _init_repo_with_remote(root: Path) -> tuple[Path, Path]:
    """Create a bare origin (`main` + `develop/base`) and a clone on `develop/feat/demo`."""
    bare = root / "origin.git"
    bare.mkdir()
    _git(bare, "init", "--bare", "-b", "main")

    clone = root / "repo"
    clone.mkdir()
    _git(clone, "init", "-b", "main")
    _git(clone, "config", "user.name", "Octo Cat")
    _git(clone, "config", "user.email", "octo@example.com")
    _git(clone, "remote", "add", "origin", bare.as_posix())

    (clone / "README.md").write_text("# demo\n", encoding="utf-8")
    _git(clone, "add", "README.md")
    _git(clone, "commit", "-m", "chore: initial commit")
    _git(clone, "push", "-u", "origin", "main")

    _git(clone, "checkout", "-b", "develop/base")
    _git(clone, "push", "-u", "origin", "develop/base")

    # Simulate `git checkout -b develop/feat/demo origin/develop/base` (inherits develop/base upstream!)
    _git(clone, "checkout", "-b", "develop/feat/demo", "origin/develop/base")
    return clone, bare


class ShaCheckReceiptsTest(unittest.TestCase):
    def test_precommit_tree_sha_matches_postcommit_and_caches_once(self):
        with tempfile.TemporaryDirectory() as td:
            repo, _ = _init_repo_with_remote(Path(td))
            (repo / ".mygit.json").write_text(json.dumps({
                "checks": {
                    "suites": [
                        {"name": "pkg-a", "match": ["pkg_a/**"], "dir": ".", "test": "echo 'Ran 5 tests in 0.01s\n\nOK'"},
                        {"name": "pkg-b", "match": ["pkg_b/**"], "dir": ".", "test": "echo 'Ran 9 tests in 0.02s\n\nOK'"},
                    ]
                }
            }), encoding="utf-8")

            (repo / "pkg_a").mkdir()
            (repo / "pkg_a" / "mod.py").write_text("X = 1\n", encoding="utf-8")

            calls: list[str] = []

            def fake_runner(cmd: str, workdir: Path) -> tuple[int, str, str]:
                calls.append(cmd)
                return 0, "Ran 5 tests in 0.01s\n\nOK\n", ""

            # 1. Pre-commit run: executes pkg-a ONLY (skips pkg-b), does not mutate real git index.
            rec1 = checks.ensure_checks(repo, files=["pkg_a/mod.py"], base_ref="origin/develop/base", runner=fake_runner)
            self.assertTrue(rec1["passed"])
            self.assertFalse(rec1["cached"])
            self.assertEqual(len(calls), 1)
            self.assertEqual([r["name"] for r in rec1["runs"]], ["pkg-a"])
            self.assertEqual(checks.parse_status(repo)["staged"], [])  # real index untouched!

            # 2. Second pre-commit check on identical tree: 0 runner calls (cache hit!).
            rec2 = checks.ensure_checks(repo, files=["pkg_a/mod.py"], base_ref="origin/develop/base", runner=fake_runner)
            self.assertTrue(rec2["cached"])
            self.assertEqual(len(calls), 1)

            # 3. Commit the file -> HEAD^{tree} equals pre-commit treeSha!
            _git(repo, "add", "pkg_a/mod.py")
            _git(repo, "commit", "-m", "feat(pkg-a): add mod")
            commit_sha = _git(repo, "rev-parse", "HEAD")
            head_tree = _git(repo, "rev-parse", "HEAD^{tree}")
            self.assertEqual(head_tree, rec1["treeSha"])

            promoted = checks.promote_receipt(repo, head_tree, commit_sha)
            self.assertIsNotNone(promoted)
            self.assertIn(commit_sha[:7], promoted["markdown"])

            # 4. Checking clean HEAD hits by-commit/<commit_sha>.json with 0 runner calls.
            rec3 = checks.ensure_checks(repo, base_ref="origin/develop/base", runner=fake_runner)
            self.assertTrue(rec3["cached"])
            self.assertEqual(rec3["commitSha"], commit_sha)
            self.assertEqual(len(calls), 1)

            # 5. Message-only `--amend` changes commit_sha, keeps tree_sha -> STILL 0 runner calls!
            _git(repo, "commit", "--amend", "-m", "feat(pkg-a): add module constant")
            amended_sha = _git(repo, "rev-parse", "HEAD")
            self.assertNotEqual(amended_sha, commit_sha)
            rec4 = checks.ensure_checks(repo, base_ref="origin/develop/base", runner=fake_runner)
            self.assertTrue(rec4["cached"])
            self.assertEqual(rec4["commitSha"], amended_sha)
            self.assertEqual(len(calls), 1)

            # 6. Editing code changes tree_sha -> runs checks fresh.
            (repo / "pkg_a" / "mod.py").write_text("X = 2\n", encoding="utf-8")
            rec5 = checks.ensure_checks(repo, files=["pkg_a/mod.py"], base_ref="origin/develop/base", runner=fake_runner)
            self.assertFalse(rec5["cached"])
            self.assertEqual(len(calls), 2)

    def test_unmatched_paths_skip_suites_and_satisfy_gh008(self):
        with tempfile.TemporaryDirectory() as td:
            repo, _ = _init_repo_with_remote(Path(td))
            (repo / ".mygit.json").write_text(json.dumps({
                "checks": {
                    "suites": [
                        {"name": "pkg-a", "match": ["pkg_a/**"], "dir": ".", "test": "exit 1"},
                    ]
                }
            }), encoding="utf-8")
            (repo / "README.md").write_text("# updated docs only\n", encoding="utf-8")

            rec = checks.ensure_checks(repo, files=["README.md"], base_ref="origin/develop/base")
            self.assertTrue(rec["passed"])
            self.assertEqual(rec["runs"], [])
            # Verify generated markdown satisfies GH008 (`unit` and `lint` mentions).
            body = (
                "## Summary\n\nUpdate docs.\n\n"
                "## Detailed changes\n\n- `README.md`: update.\n\n"
                "## Explanation\n\nDocs cleanup.\n\n"
                f"## Test results\n\n{rec['markdown']}\n"
            )
            gh008 = contracts().gh.rule("GH008").params
            self.assertEqual(gh_policy.body_section_problems(body, gh008), [])

    def test_partial_dirty_flagged(self):
        with tempfile.TemporaryDirectory() as td:
            repo, _ = _init_repo_with_remote(Path(td))
            (repo / "README.md").write_text("# dirty unstaged\n", encoding="utf-8")
            (repo / "other.txt").write_text("planned\n", encoding="utf-8")
            target = checks.compute_target_tree(repo, files=["other.txt"])
            self.assertEqual(target["partialDirty"], ["README.md"])


class ShipWorkflowTest(unittest.TestCase):
    def _write_local_profile(self, repo: Path, **overrides) -> None:
        prof_dir = repo / ".claude" / "git-guard"
        prof_dir.mkdir(parents=True, exist_ok=True)
        data = {
            "github_user": "octocat",
            "git_name": "Octo Cat",
            "git_email": ["octo@example.com"],
            "git_transport": "gh",
            "pr_via": "browser",
            **overrides,
        }
        (prof_dir / "profile.local.json").write_text(json.dumps(data), encoding="utf-8")

    def test_workspace_auto_discovery_finds_active_worktree(self):
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td) / "workspace"
            ws.mkdir()
            base_repo, _ = _init_repo_with_remote(ws)
            # Put base clone back on main (clean), create linked worktree under worktrees/cleanup
            _git(base_repo, "checkout", "main")
            _git(base_repo, "branch", "-D", "develop/feat/demo")
            wt = ws / "worktrees" / "cleanup"
            _git(base_repo, "worktree", "add", "--no-track", "-b", "develop/chore/cleanup", str(wt), "origin/develop/base")
            (ws / "sdlc.profile.json").write_text(json.dumps({
                "repositories": [{"id": "repo", "path": "repo"}],
                "paths": {"worktreeRoot": "worktrees"},
            }), encoding="utf-8")
            (wt / "README.md").write_text("# changed in worktree\n", encoding="utf-8")

            resolved, resolved_ws = ship.resolve_repo(ws)
            self.assertEqual(resolved, wt.resolve())
            self.assertEqual(resolved_ws, ws.resolve())

    def test_plan_and_apply_commit_push_and_browser_pr_with_stale_protection(self):
        with tempfile.TemporaryDirectory() as td:
            repo, bare = _init_repo_with_remote(Path(td))
            self._write_local_profile(repo)
            # Disable ID003/ID004 host check so we can push to our local file:// bare repo in tests.
            contracts_dir = repo / ".claude" / "git-guard" / "contracts"
            contracts_dir.mkdir(parents=True, exist_ok=True)
            id_raw = json.loads((Path(SCRIPTS).parent / "contracts" / "identity.json").read_text(encoding="utf-8"))
            for r in id_raw["rules"]:
                if r["id"] in ("ID003", "ID004"):
                    r["severity"] = "off"
            (contracts_dir / "identity.json").write_text(json.dumps(id_raw), encoding="utf-8")
            _git(repo, "remote", "set-url", "origin", "https://github.com/octocat/demo.git")

            (repo / ".mygit.json").write_text(json.dumps({
                "checks": {"test": "python3 -c \"print('Ran 3 tests in 0.01s\\n\\nOK')\""}
            }), encoding="utf-8")
            (repo / "feature.py").write_text("VALUE = 42\n", encoding="utf-8")
            (repo / ".env").write_text("SECRET=1\n", encoding="utf-8")  # must be auto-excluded!

            info = ship.inspect_repo(repo, None)
            self.assertIn("feature.py", info["files"]["committable"])
            self.assertIn(".env", info["files"]["excludedSecrets"])

            # 1. AI attribution in commit message is rejected by plan!
            bad_args = ship.build_parser().parse_args([
                "plan", "--repo", str(repo), "--commit-only", "--all",
                "-m", "feat: add value", "--body", "Co-Authored-By: Claude <noreply@anthropic.com>",
            ])
            code_bad, res_bad = ship.plan_ship(bad_args)
            self.assertEqual(code_bad, 1)
            self.assertTrue(any("CM016" in f for f in res_bad.get("findings", [])))

            # 2. Stale plan detection: plan, mutate file, apply -> refused (exit 2)!
            plan_args = ship.build_parser().parse_args([
                "plan", "--repo", str(repo), "--commit-only", "--check", "--all",
                "-m", "feat(core): add feature constant",
                "--body", "Needed by downstream callers.",
            ])
            code_p, planned = ship.plan_ship(plan_args)
            self.assertEqual(code_p, 0, msg=str(planned))
            (repo / "feature.py").write_text("VALUE = 99\n", encoding="utf-8")
            code_stale, res_stale = ship.apply_ship(planned["planId"], str(repo))
            self.assertEqual(code_stale, 2)
            self.assertIn("stale", res_stale["error"])

            # 3. Re-plan on updated file, push to local bare remote + generate browser PR link:
            _git(repo, "remote", "set-url", "origin", bare.as_posix())
            # Keep a compare-capable URL check via --no-pr for bare push, then test browser PR on clean commit!
            push_plan_args = ship.build_parser().parse_args([
                "plan", "--repo", str(repo), "--no-pr", "--check", "--all",
                "-m", "feat(core): add feature constant",
                "--body", "Needed by downstream callers.",
            ])
            code_p2, planned2 = ship.plan_ship(push_plan_args)
            self.assertEqual(code_p2, 0, msg=str(planned2))
            self.assertFalse(planned2["checkReceipt"]["cached"])  # ran once for VALUE = 99 tree

            code_app, out_app = ship.apply_ship(planned2["planId"], str(repo))
            self.assertEqual(code_app, 0, msg=str(out_app))
            self.assertIn("commitSha", out_app)
            self.assertEqual(out_app["pushed"], "origin/develop/feat/demo")
            self.assertTrue((repo / ".env").is_file())  # left untouched, never committed
            # Upstream tracking was corrected from origin/develop/base -> origin/develop/feat/demo!
            self.assertEqual(_git(repo, "config", "--get", "branch.develop/feat/demo.merge"),
                             "refs/heads/develop/feat/demo")

            # 4. Now plan PR on the committed SHA -> checkReceipt is CACHED (0 re-runs)!
            _git(repo, "remote", "set-url", "origin", "https://github.com/octocat/demo.git")
            pr_args = ship.build_parser().parse_args([
                "plan", "--repo", str(repo), "--no-commit", "--no-push",
                "--summary", "Add `VALUE` constant.",
                "--changes", "- `feature.py`: add `VALUE = 99`.",
                "--explanation", "Centralizes the constant so callers share one definition.",
            ])
            code_pr, planned_pr = ship.plan_ship(pr_args)
            self.assertEqual(code_pr, 0, msg=str(planned_pr))
            self.assertTrue(planned_pr["checkReceipt"]["cached"])
            self.assertIn(out_app["shortSha"], planned_pr["checkReceipt"]["markdown"])

            code_pr_app, out_pr_app = ship.apply_ship(planned_pr["planId"], str(repo))
            self.assertEqual(code_pr_app, 0, msg=str(out_pr_app))
            self.assertIn("https://github.com/octocat/demo/compare/develop/base...develop/feat/demo?",
                          out_pr_app["compareUrl"])


class AntigravityHookCompatTest(unittest.TestCase):
    def test_run_command_payload_checked(self):
        out = pre_tool_use.decide(
            {
                "tool_name": "run_command",
                "tool_input": {"CommandLine": "git commit -m 'bad message'"},
                "cwd": CWD,
            },
            contracts=contracts(),
            run=FakeRunner(),
            process_env={"GH_CONFIG_DIR": os.path.join(CWD, "no-gh")},
        )
        self.assertIsNotNone(out)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")


if __name__ == "__main__":
    unittest.main()
