"""SHA-bound local check receipts and path-scoped check runner.

Receipts live under `<git-common-dir>/mygit/checks/` so they are shared across
all worktrees of a repository and never dirty `git status`:
  - `by-tree/<tree_sha>.json`: canonical receipt for a 40-char Git tree SHA
  - `by-commit/<commit_sha>.json`: receipt bound to an exact commit SHA
  - `logs/<tree_sha>.log`: full raw stdout/stderr (kept out of LLM context)
"""
from __future__ import annotations

import datetime as dt
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Callable

SCHEMA_VERSION = 1
CONFIG_FILES = (".mygit.json", ".claude/git-guard/checks.json")
TAIL_LINES = 15


def _git(repo: str | Path, *args: str, env: dict[str, str] | None = None) -> tuple[int, str, str]:
    p = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    return p.returncode, p.stdout, p.stderr


def git_common_dir(repo: str | Path) -> Path:
    """Absolute `<git-common-dir>` for `repo` (works in base clones and linked worktrees)."""
    code, out, _ = _git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if code == 0 and out.strip():
        return Path(out.strip()).resolve()
    code, out, _ = _git(repo, "rev-parse", "--git-common-dir")
    if code != 0 or not out.strip():
        raise RuntimeError(f"not a git repository: {repo}")
    p = Path(out.strip())
    return (p if p.is_absolute() else (Path(repo) / p)).resolve()


def checks_dir(repo: str | Path) -> Path:
    return git_common_dir(repo) / "mygit" / "checks"


# --- status & tree SHA -----------------------------------------------------------------------

def parse_status(repo: str | Path) -> dict[str, list[str]]:
    """Return `{'staged': [...], 'unstaged': [...], 'untracked': [...], 'conflicts': [...]}`."""
    code, out, err = _git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    if code != 0:
        raise RuntimeError(f"git status failed in {repo}: {err.strip()}")
    staged, unstaged, untracked, conflicts = [], [], [], []
    entries = out.split("\0")
    i = 0
    while i < len(entries):
        rec = entries[i]
        i += 1
        if len(rec) < 4:
            continue
        xy, path = rec[:2], rec[3:]
        if xy[0] in ("R", "C") or xy[1] in ("R", "C"):
            # In porcelain v1 -z, renames/copies are followed by the original path token.
            if i < len(entries):
                i += 1
        if xy in ("DD", "AU", "UD", "UA", "DU", "AA", "UU"):
            conflicts.append(path)
            continue
        if xy == "??":
            untracked.append(path)
            continue
        if xy[0] != " ":
            staged.append(path)
        if xy[1] != " ":
            unstaged.append(path)
    return {
        "staged": sorted(set(staged)),
        "unstaged": sorted(set(unstaged)),
        "untracked": sorted(set(untracked)),
        "conflicts": sorted(set(conflicts)),
    }


def _covers(selected: list[str], candidate: str) -> bool:
    cand = candidate.strip("/")
    for raw in selected:
        s = raw.strip().strip("/")
        if not s or s == ".":
            return True
        if cand == s or cand.startswith(s + "/"):
            return True
    return False


def compute_target_tree(repo: str | Path, files: list[str] | None = None) -> dict:
    """Compute the Git `tree_sha` (and `commit_sha` when clean) without mutating the repo.

    When `files` is provided, stages `files` in a temporary copy of `.git/index` and
    runs `git write-tree` so the exact post-commit tree hash is known before committing.
    Also reports `partialDirty` if tracked files outside `files` are modified in the
    working tree (meaning working-tree tests would see uncommitted edits outside `files`).
    """
    repo_p = Path(repo).resolve()
    st = parse_status(repo_p)
    code_h, head_out, _ = _git(repo_p, "rev-parse", "--verify", "-q", "HEAD")
    head_sha = head_out.strip() if code_h == 0 and head_out.strip() else None
    head_tree = None
    if head_sha:
        ct, tout, _ = _git(repo_p, "rev-parse", "--verify", "-q", "HEAD^{tree}")
        head_tree = tout.strip() if ct == 0 and tout.strip() else None

    if not files:
        dirty_tracked = sorted(set(st["staged"]) | set(st["unstaged"]) | set(st["conflicts"]))
        return {
            "commitSha": head_sha if not dirty_tracked else None,
            "headSha": head_sha,
            "treeSha": head_tree,
            "dirtyTracked": dirty_tracked,
            "partialDirty": [],
        }

    norm_files = [f.strip() for f in files if f and f.strip()]
    code_idx, idx_out, err = _git(repo_p, "rev-parse", "--git-path", "index")
    if code_idx != 0:
        raise RuntimeError(f"cannot locate git index: {err.strip()}")
    real_idx = Path(idx_out.strip())
    if not real_idx.is_absolute():
        real_idx = (repo_p / real_idx).resolve()

    with tempfile.TemporaryDirectory(prefix="mygit-idx-") as td:
        tmp_idx = Path(td) / "index"
        if real_idx.is_file():
            shutil.copy2(real_idx, tmp_idx)
        env = dict(os.environ)
        env["GIT_INDEX_FILE"] = str(tmp_idx)
        # Reset any pre-staged paths outside `norm_files` if `HEAD` exists and caller picked a subset.
        pre_outside = [p for p in st["staged"] if not _covers(norm_files, p)]
        if pre_outside and head_sha:
            _git(repo_p, "reset", "-q", "HEAD", "--", *pre_outside, env=env)
        c_add, _, add_err = _git(repo_p, "add", "-A", "--", *norm_files, env=env)
        if c_add != 0:
            raise RuntimeError(f"staging preview failed: {add_err.strip()}")
        c_wt, wt_out, wt_err = _git(repo_p, "write-tree", env=env)
        if c_wt != 0 or not wt_out.strip():
            raise RuntimeError(f"git write-tree failed: {wt_err.strip()}")
        tree_sha = wt_out.strip()

    all_tracked_dirty = sorted(set(st["staged"]) | set(st["unstaged"]) | set(st["conflicts"]))
    partial_dirty = [p for p in all_tracked_dirty if not _covers(norm_files, p)]
    return {
        "commitSha": None,
        "headSha": head_sha,
        "treeSha": tree_sha,
        "dirtyTracked": all_tracked_dirty,
        "partialDirty": partial_dirty,
    }


# --- config & path-scoped suites -------------------------------------------------------------

def _detect_default_config(repo: Path) -> dict:
    """Auto-detect standard test/lint commands when no `.mygit.json` is present."""
    pkg_json = repo / "package.json"
    if pkg_json.is_file():
        try:
            scripts = (json.loads(pkg_json.read_text(encoding="utf-8")).get("scripts") or {})
        except ValueError:
            scripts = {}
        mgr = ("pnpm" if (repo / "pnpm-lock.yaml").is_file()
               else "yarn" if (repo / "yarn.lock").is_file()
               else "bun" if (repo / "bun.lockb").is_file() or (repo / "bun.lock").is_file()
               else "npm")
        run = f"{mgr} run" if mgr == "npm" else mgr
        test_cmd = (f"{run} test:unit" if "test:unit" in scripts
                    else f"{mgr} test" if "test" in scripts else "")
        lint_cmd = f"{run} lint" if "lint" in scripts else ""
        return {"test": test_cmd, "lint": lint_cmd, "suites": [], "source": "auto:package.json"}

    makefile = repo / "Makefile"
    if makefile.is_file():
        text = makefile.read_text(encoding="utf-8", errors="replace")
        targets = {m.group(1) for m in re.finditer(r"^([A-Za-z0-9_.-]+)\s*:", text, re.MULTILINE)}
        if "test" in targets or "lint" in targets:
            return {
                "test": "make test" if "test" in targets else "",
                "lint": "make lint" if "lint" in targets else "",
                "suites": [],
                "source": "auto:Makefile",
            }

    pyproject = repo / "pyproject.toml"
    if pyproject.is_file():
        text = pyproject.read_text(encoding="utf-8", errors="replace")
        has_pytest = "[tool.pytest" in text or "pytest" in text
        has_ruff = "[tool.ruff" in text
        test_cmd = ("python3 -m pytest" if has_pytest
                    else ("python3 -m unittest discover -s tests" if (repo / "tests").is_dir() else ""))
        lint_cmd = "python3 -m ruff check ." if has_ruff else ""
        return {"test": test_cmd, "lint": lint_cmd, "suites": [], "source": "auto:pyproject.toml"}

    if (repo / "go.mod").is_file():
        return {"test": "go test ./...", "lint": "go vet ./...", "suites": [], "source": "auto:go.mod"}

    if (repo / "Cargo.toml").is_file():
        return {"test": "cargo test", "lint": "cargo clippy", "suites": [], "source": "auto:Cargo.toml"}

    if (repo / "tests").is_dir():
        return {"test": "python3 -m unittest discover -s tests", "lint": "", "suites": [], "source": "auto:tests/"}

    return {"test": "", "lint": "", "suites": [], "source": "none"}


def load_config(repo: str | Path) -> dict:
    """Load check config from `.mygit.json` / `.claude/git-guard/checks.json`, or auto-detect."""
    repo_p = Path(repo).resolve()
    for rel in CONFIG_FILES:
        cfg_path = repo_p / rel
        if not cfg_path.is_file():
            continue
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        block = raw.get("checks")
        if block is None and isinstance(raw.get("pr"), dict):
            block = raw["pr"].get("checks")
        if not isinstance(block, dict):
            block = {}
        suites = []
        for i, s in enumerate(block.get("suites") or []):
            if not isinstance(s, dict):
                continue
            suites.append({
                "name": str(s.get("name") or s.get("dir") or f"suite-{i + 1}"),
                "match": [str(m) for m in (s.get("match") or [])],
                "dir": str(s.get("dir") or "."),
                "test": str(s.get("test") or "").strip(),
                "lint": str(s.get("lint") or "").strip(),
            })
        return {
            "test": str(block.get("test") or "").strip(),
            "lint": str(block.get("lint") or "").strip(),
            "suites": suites,
            "source": rel,
        }
    return _detect_default_config(repo_p)


def path_matches(path: str, pattern: str) -> bool:
    """Match a repo-relative POSIX path against a glob pattern (`dir/**`, `*.py`, etc.)."""
    p = path.replace("\\", "/").strip("/")
    pat = pattern.replace("\\", "/").strip("/")
    if not pat or pat in ("**", "*"):
        return True
    if pat.endswith("/**"):
        prefix = pat[:-3].rstrip("/")
        return p == prefix or p.startswith(prefix + "/")
    if "**" in pat:
        parts = [re.escape(seg).replace(r"\*", "[^/]*") for seg in pat.split("**")]
        rx = "^" + ".*".join(parts) + "$"
        return re.match(rx, p) is not None
    return fnmatch.fnmatchcase(p, pat)


def changed_paths_for_branch(repo: str | Path, base_ref: str | None = None,
                             extra_files: list[str] | None = None) -> list[str]:
    """Union of files changed in `base_ref...HEAD` and `extra_files` (expanded if directories)."""
    repo_p = Path(repo).resolve()
    paths: set[str] = set()
    if base_ref:
        c, out, _ = _git(repo_p, "diff", "--name-only", f"{base_ref}...HEAD")
        if c == 0:
            paths.update(ln.strip() for ln in out.splitlines() if ln.strip())
    st = parse_status(repo_p)
    all_dirty = set(st["staged"]) | set(st["unstaged"]) | set(st["untracked"])
    if extra_files:
        for f in extra_files:
            fn = f.replace("\\", "/").strip("/")
            if not fn or fn == ".":
                paths.update(all_dirty)
                continue
            matched = [d for d in all_dirty if d == fn or d.startswith(fn + "/")]
            paths.update(matched or [fn])
    elif not base_ref:
        paths.update(all_dirty)
    return sorted(paths)


def select_tasks(config: dict, changed_paths: list[str] | None = None,
                 all_checks: bool = False) -> tuple[list[dict], bool]:
    """Return `(tasks, path_filtered)` where each task is `{name, kind, dir, command}`."""
    tasks: list[dict] = []
    if config.get("test"):
        tasks.append({"name": "repo", "kind": "unit", "dir": ".", "command": config["test"]})
    if config.get("lint"):
        tasks.append({"name": "repo", "kind": "lint", "dir": ".", "command": config["lint"]})

    suites = config.get("suites") or []
    path_filtered = bool(suites) and not all_checks and changed_paths is not None
    for s in suites:
        patterns = s.get("match") or []
        if path_filtered and patterns:
            if not changed_paths or not any(path_matches(p, pat) for p in changed_paths for pat in patterns):
                continue
        if s.get("test"):
            tasks.append({"name": s["name"], "kind": "unit", "dir": s["dir"], "command": s["test"]})
        if s.get("lint"):
            tasks.append({"name": s["name"], "kind": "lint", "dir": s["dir"], "command": s["lint"]})
    return tasks, path_filtered


def compute_commands_hash(tasks: list[dict], config_source: str, path_filtered: bool) -> str:
    payload = json.dumps(
        {"source": config_source, "pathFiltered": path_filtered, "tasks": tasks},
        sort_keys=True,
        separators=(",", ":"),
    )
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


# --- execution, summarization & markdown -----------------------------------------------------

_UNITTEST_RAN = re.compile(r"Ran\s+(\d+)\s+tests?\s+in\s+([0-9.]+s)")
_UNITTEST_FAIL = re.compile(r"FAILED\s*\(([^)]+)\)")
_UNITTEST_OK = re.compile(r"^OK(?:\s*\(([^)]+)\))?\s*$", re.MULTILINE)
_PYTEST_SUM = re.compile(r"=+\s*([0-9]+\s+(?:passed|failed|skipped|error)[^=]*?)\s*=+")


def summarize_output(output: str, exit_code: int, kind: str) -> str:
    """Extract a compact 1-line summary from unit test or lint output."""
    m_py = _PYTEST_SUM.findall(output)
    if m_py:
        return m_py[-1].strip()
    m_ran = _UNITTEST_RAN.findall(output)
    if m_ran:
        count = sum(int(n) for n, _ in m_ran)
        dur = m_ran[-1][1] if len(m_ran) == 1 else f"{len(m_ran)} runs"
        m_fail = _UNITTEST_FAIL.search(output)
        if m_fail or exit_code != 0:
            detail = m_fail.group(1) if m_fail else f"exit {exit_code}"
            return f"{count} run, FAILED ({detail}) in {dur}"
        m_ok = _UNITTEST_OK.search(output)
        extra = f" ({m_ok.group(1)})" if (m_ok and m_ok.group(1)) else ""
        return f"{count} passed{extra} in {dur}"
    if exit_code == 0:
        return "clean" if kind == "lint" else "passed"
    return f"FAILED (exit {exit_code})"


def _tail(text: str, n: int = TAIL_LINES) -> str:
    lines = [ln.rstrip() for ln in text.replace("\r\n", "\n").splitlines() if ln.strip()]
    return "\n".join(lines[-n:]) if lines else ""


def render_markdown(runs: list[dict], config: dict, path_filtered: bool,
                    ref_tag: str, skipped: bool = False) -> str:
    """Render `## Test results` bullets guaranteed to satisfy rule GH008 (`unit` + `lint`)."""
    if skipped:
        return "- Unit tests: skipped (`--no-checks`)\n- Lint: skipped (`--no-checks`)"

    has_any_unit_cfg = bool(config.get("test")) or any(s.get("test") for s in (config.get("suites") or []))
    has_any_lint_cfg = bool(config.get("lint")) or any(s.get("lint") for s in (config.get("suites") or []))
    unit_runs = [r for r in runs if r["kind"] == "unit"]
    lint_runs = [r for r in runs if r["kind"] == "lint"]
    tag = f" (verified @ `{ref_tag}`)" if ref_tag else ""

    def fmt_group(label: str, group: list[dict], configured: bool) -> str:
        if not group:
            if configured and path_filtered:
                return f"- {label}: no configured suites affected by changed paths{tag}"
            return f"- {label}: none configured"
        if len(group) == 1:
            r = group[0]
            loc = f" in `{r['dir']}`" if r.get("dir") not in (None, "", ".") else ""
            return f"- {label}: `{r['command']}`{loc} → {r['summary']}{tag}"
        parts = [f"`{r['name']}` ({r['summary']})" for r in group]
        all_ok = all(r["exitCode"] == 0 for r in group)
        total_ms = sum(int(r.get("durationMs", 0)) for r in group)
        verdict = "all passed" if all_ok else "FAILED"
        return f"- {label}: {', '.join(parts)} → {verdict} in {total_ms / 1000:.2f}s{tag}"

    return "\n".join([
        fmt_group("Unit tests", unit_runs, has_any_unit_cfg),
        fmt_group("Lint", lint_runs, has_any_lint_cfg),
    ])


# --- receipt persistence ---------------------------------------------------------------------

def _read_receipt(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def lookup_receipt(repo: str | Path, tree_sha: str | None, commit_sha: str | None = None,
                   commands_hash: str | None = None) -> dict | None:
    """Return a cached passing receipt matching `commit_sha` or `tree_sha` (and `commands_hash` when given)."""
    root = checks_dir(repo)
    candidates = []
    if commit_sha:
        candidates.append(root / "by-commit" / f"{commit_sha}.json")
    if tree_sha:
        candidates.append(root / "by-tree" / f"{tree_sha}.json")
    for p in candidates:
        rec = _read_receipt(p)
        if not rec or not rec.get("passed"):
            continue
        if commands_hash and rec.get("commandsHash") != commands_hash:
            continue
        out = dict(rec)
        out["cached"] = True
        return out
    return None


def promote_receipt(repo: str | Path, tree_sha: str, commit_sha: str) -> dict | None:
    """Bind an existing `by-tree/<tree_sha>` receipt to `<commit_sha>` after `git commit`."""
    root = checks_dir(repo)
    tree_file = root / "by-tree" / f"{tree_sha}.json"
    rec = _read_receipt(tree_file)
    if not rec:
        return None
    short_commit = commit_sha[:7]
    prev_commit = rec.get("commitSha")
    rec = dict(rec)
    rec["commitSha"] = commit_sha
    if isinstance(rec.get("markdown"), str):
        rec["markdown"] = rec["markdown"].replace(f"tree:{tree_sha[:7]}", short_commit)
        if isinstance(prev_commit, str) and prev_commit and prev_commit != commit_sha:
            rec["markdown"] = rec["markdown"].replace(f"`{prev_commit[:7]}`", f"`{short_commit}`")
    _write_json(tree_file, rec)
    _write_json(root / "by-commit" / f"{commit_sha}.json", rec)
    return rec


Runner = Callable[[str, Path], tuple[int, str, str]]


def default_task_runner(command: str, workdir: Path) -> tuple[int, str, str]:
    p = subprocess.run(
        command,
        shell=True,
        cwd=str(workdir),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return p.returncode, p.stdout, p.stderr


def ensure_checks(
    repo: str | Path,
    *,
    files: list[str] | None = None,
    base_ref: str | None = None,
    all_checks: bool = False,
    recheck: bool = False,
    no_checks: bool = False,
    runner: Runner = default_task_runner,
) -> dict:
    """Return a check receipt for `repo` (reusing the SHA cache when valid, else running once)."""
    repo_p = Path(repo).resolve()
    target = compute_target_tree(repo_p, files=files)
    tree_sha = target["treeSha"]
    commit_sha = target["commitSha"]
    config = load_config(repo_p)

    if no_checks:
        ref_tag = (commit_sha[:7] if commit_sha else (f"tree:{tree_sha[:7]}" if tree_sha else ""))
        return {
            "schemaVersion": SCHEMA_VERSION,
            "commitSha": commit_sha,
            "treeSha": tree_sha,
            "commandsHash": "skipped",
            "configSource": config["source"],
            "pathFiltered": False,
            "skipped": True,
            "passed": True,
            "cached": False,
            "runs": [],
            "markdown": render_markdown([], config, False, ref_tag, skipped=True),
        }

    changed = changed_paths_for_branch(repo_p, base_ref=base_ref, extra_files=files)
    tasks, path_filtered = select_tasks(config, changed_paths=changed, all_checks=all_checks)
    cmd_hash = compute_commands_hash(tasks, config["source"], path_filtered)

    if not recheck and tree_sha and not target["partialDirty"]:
        cached = lookup_receipt(repo_p, tree_sha=tree_sha, commit_sha=commit_sha, commands_hash=cmd_hash)
        if cached:
            # If HEAD is now a clean commit (new or amended) with the same tree_sha, bind by-commit/<commit_sha>.
            if commit_sha and cached.get("commitSha") != commit_sha:
                promoted = promote_receipt(repo_p, tree_sha, commit_sha)
                if promoted:
                    promoted["cached"] = True
                    return promoted
            return cached

    if target["partialDirty"]:
        return {
            "schemaVersion": SCHEMA_VERSION,
            "commitSha": None,
            "treeSha": tree_sha,
            "commandsHash": cmd_hash,
            "configSource": config["source"],
            "pathFiltered": path_filtered,
            "deferred": True,
            "partialDirty": target["partialDirty"],
            "passed": True,
            "cached": False,
            "runs": [],
            "markdown": (
                "- Unit tests: deferred until post-commit (other tracked files have unstaged edits)\n"
                "- Lint: deferred until post-commit"
            ),
        }

    root = checks_dir(repo_p)
    log_path = root / "logs" / f"{tree_sha or 'working-tree'}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)

    runs: list[dict] = []
    log_chunks: list[str] = []
    all_passed = True

    for t in tasks:
        workdir = (repo_p / t["dir"]).resolve()
        t0 = time.monotonic()
        code, out, err = runner(t["command"], workdir)
        dur_ms = int((time.monotonic() - t0) * 1000)
        combined = (out or "") + ("\n" + err if err else "")
        log_chunks.append(f"=== [{t['kind'].upper()}] {t['name']} ({t['dir']}): {t['command']} (exit {code}) ===\n{combined}\n")
        summary = summarize_output(combined, code, t["kind"])
        entry = {
            "name": t["name"],
            "kind": t["kind"],
            "dir": t["dir"],
            "command": t["command"],
            "exitCode": code,
            "durationMs": dur_ms,
            "summary": summary,
        }
        if code != 0:
            all_passed = False
            entry["failureTail"] = _tail(combined)
        runs.append(entry)

    if log_chunks:
        log_path.write_text("\n".join(log_chunks), encoding="utf-8")

    ref_tag = commit_sha[:7] if commit_sha else (f"tree:{tree_sha[:7]}" if tree_sha else "working-tree")
    receipt = {
        "schemaVersion": SCHEMA_VERSION,
        "commitSha": commit_sha,
        "treeSha": tree_sha,
        "commandsHash": cmd_hash,
        "configSource": config["source"],
        "pathFiltered": path_filtered,
        "changedPaths": changed,
        "ranAt": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "passed": all_passed,
        "cached": False,
        "logFile": log_path.as_posix() if log_chunks else None,
        "runs": runs,
        "markdown": render_markdown(runs, config, path_filtered, ref_tag),
    }

    if tree_sha and not target["dirtyTracked"]:
        # Clean HEAD: persist under both tree and commit SHA.
        _write_json(root / "by-tree" / f"{tree_sha}.json", receipt)
        if commit_sha:
            _write_json(root / "by-commit" / f"{commit_sha}.json", receipt)
    elif tree_sha and files:
        # Staged preview with no partialDirty: working tree matches `tree_sha` for all tracked files.
        _write_json(root / "by-tree" / f"{tree_sha}.json", receipt)

    return receipt
