#!/usr/bin/env python3
"""Unified two-phase git workflow CLI (`inspect` -> `plan` -> user confirmation -> `apply`).

Combines repository/worktree discovery, git-guard contract validation, SHA-cached local
checks (unit tests + lint), guarded commit, credential-pinned push, and pull request creation
into three single-shot commands:

  python3 ship.py inspect [path] [--fetch] [--json]
  python3 ship.py plan [--repo PATH] [--all | --files a,b] -m "type(scope): subject" ... [--json]
  python3 ship.py apply <plan-id> [--repo PATH] [--json]

Exit codes: 0 = ok, 1 = rule/check failure (fixable), 2 = usage / stale plan / environment error.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import check_pr  # noqa: E402
import pr_base  # noqa: E402
import workspace_graph  # noqa: E402
from gitguard import (  # noqa: E402
    branching,
    checks,
    commit_message,
    contracts as contracts_mod,
    engine,
    paths as gg_paths,
)

SECRET_PATTERNS = (
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*id_rsa*",
    "*id_ed25519*",
    "*credentials*.json",
    "*client_secret*.json",
    "profile.local.json",
)
SAFE_ENV_NAMES = {".env.example", ".env.sample", ".env.template", ".env.test"}


# --- subprocess helpers ----------------------------------------------------------------------

def _run(argv: list[str], cwd: Path | None = None, env: dict[str, str] | None = None) -> tuple[int, str, str]:
    p = subprocess.run(
        argv,
        cwd=str(cwd) if cwd else None,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return p.returncode, p.stdout, p.stderr


def _git(repo: Path, *args: str) -> tuple[int, str, str]:
    return _run(["git", "-C", str(repo), *args])


def _quote_cmd(argv: list[str]) -> str:
    return " ".join(shlex.quote(a) for a in argv)


# --- secret filtering & repo discovery -------------------------------------------------------

def is_secret_path(rel_path: str) -> bool:
    p = rel_path.replace("\\", "/").strip("/")
    base = os.path.basename(p)
    if p.startswith(".claude/git-guard/") or p == ".claude/git-guard":
        return True
    if base in SAFE_ENV_NAMES:
        return False
    return any(fnmatch.fnmatchcase(base, pat) for pat in SECRET_PATTERNS)


def load_repo_contracts(repo: Path, workspace: Path | None = None) -> contracts_mod.Contracts:
    """Load contracts and profile prioritizing `<repo>`, then `<workspace>`, then user profile."""
    if gg_paths.is_vendored():
        return contracts_mod.load()
    candidates = [repo]
    if workspace and workspace.resolve() != repo.resolve():
        candidates.append(workspace.resolve())

    # Contract directory override if `<repo>/.claude/git-guard/contracts` has all 4, else per-file via env.
    proj_env = dict(os.environ)
    for cdir in candidates:
        if (cdir / ".claude" / "git-guard").is_dir():
            proj_env.setdefault("GIT_GUARD_PROJECT_DIR", str(cdir))
            break

    raw: dict[str, dict] = {}
    for name, fname in contracts_mod.CONTRACT_FILES.items():
        chosen = gg_paths.DEFAULT_CONTRACTS_DIR / fname
        for cdir in candidates:
            override = cdir / ".claude" / "git-guard" / "contracts" / fname
            if override.is_file():
                chosen = override
                break
        raw[name] = json.loads(chosen.read_text(encoding="utf-8"))

    errs = contracts_mod.validate_all(raw)
    if errs:
        raise contracts_mod.ContractError("invalid contracts:\n  " + "\n  ".join(errs))

    prof_files: list[Path] = []
    for cdir in candidates:
        pf = cdir / ".claude" / "git-guard" / "profile.local.json"
        if pf not in prof_files:
            prof_files.append(pf)
    if gg_paths.USER_PROFILE not in prof_files:
        prof_files.append(gg_paths.USER_PROFILE)

    from gitguard import profile as profile_mod
    prof = profile_mod.load(raw["identity"]["profile_variables"], proj_env, files=tuple(prof_files))
    return contracts_mod.build(raw, prof)


def resolve_repo(target: str | Path) -> tuple[Path, Path | None]:
    """Resolve `target` to `(worktree_root, workspace_root_or_None)`.

    If `target` is already inside a Git checkout, returns its `--show-toplevel` (unless `target`
    is a clean base clone on a protected branch inside a Kaneki workspace that has a single
    active worktree). If `target` is a non-git workspace directory, scans worktrees and picks
    the single active work-branch checkout.
    """
    start = Path(target).expanduser().resolve()
    ws, ws_profile = workspace_graph.find_workspace(start)
    has_ws = bool(ws_profile) or (ws / "worktrees").is_dir()

    code, top, _ = _git(start, "rev-parse", "--show-toplevel") if start.is_dir() else (1, "", "")
    if code == 0 and top.strip():
        repo_top = Path(top.strip()).resolve()
        return repo_top, (ws if has_ws else None)

    if not has_ws:
        raise RuntimeError(f"not a git repository (and no Kaneki workspace found): {start}")

    data = workspace_graph.collect(ws, remote=None, show_all=False, limit=5, fetch=False)
    dirty_work: list[tuple[str, str, Path]] = []
    ahead_work: list[tuple[str, str, Path]] = []
    all_checkouts: list[str] = []

    for repo in data["repos"]:
        bmap = {b.name: b for b in repo.branches}
        for co in repo.checkouts:
            if co.missing:
                continue
            b = bmap.get(co.branch or "")
            role = b.role if b else "work"
            summary = f"{co.rel} [{co.branch or 'detached'}] ({co.dirty} modified, {co.untracked} untracked)"
            all_checkouts.append(summary)
            if not co.branch or role in ("production", "staging"):
                continue
            if co.dirty > 0 or co.untracked > 0:
                dirty_work.append((co.rel, co.branch, Path(co.path)))
            elif b and ((b.vs_remote and b.vs_remote[0] > 0) or (b.vs_base and b.vs_base[0] > 0)):
                ahead_work.append((co.rel, co.branch, Path(co.path)))

    if len(dirty_work) == 1:
        return dirty_work[0][2].resolve(), ws
    if len(dirty_work) > 1:
        items = ", ".join(f"{rel} ({br})" for rel, br, _ in dirty_work)
        raise RuntimeError(f"multiple dirty worktrees found ({items}); pass --repo <worktree-path>")
    if len(ahead_work) == 1:
        return ahead_work[0][2].resolve(), ws
    if len(ahead_work) > 1:
        items = ", ".join(f"{rel} ({br})" for rel, br, _ in ahead_work)
        raise RuntimeError(f"multiple worktrees ahead of base ({items}); pass --repo <worktree-path>")
    listing = "; ".join(all_checkouts) or "no checkouts found"
    raise RuntimeError(f"no active work-branch worktree found in {ws} ({listing}); pass --repo <path>")


# --- context & profile resolution ------------------------------------------------------------

def _profile_dict(contracts: contracts_mod.Contracts) -> dict[str, object]:
    return {k: v.value for k, v in contracts.profile.items()}


def resolve_author(repo: Path, prof: dict[str, object]) -> tuple[str, str]:
    name = prof.get("git_name")
    emails = prof.get("git_email")
    email = emails[0] if isinstance(emails, list) and emails else (emails if isinstance(emails, str) else None)

    if not name:
        c, out, _ = _git(repo, "config", "--local", "user.name")
        if c == 0 and out.strip():
            name = out.strip()
    if not email:
        c, out, _ = _git(repo, "config", "--local", "user.email")
        if c == 0 and out.strip():
            email = out.strip()

    if prof.get("git_transport") == "gh":
        if not name:
            c, out, _ = _git(repo, "config", "user.name")
            if c == 0 and out.strip():
                name = out.strip()
        if not email:
            c, out, _ = _git(repo, "config", "user.email")
            if c == 0 and out.strip():
                email = out.strip()

    if not name or not email:
        raise RuntimeError(
            "git author identity is unset in git-guard profile; run: "
            f'python3 "{(SCRIPT_DIR / "setup_profile.py").as_posix()}" init --from-current'
        )
    return str(name), str(email)


def resolve_signing_args(prof: dict[str, object]) -> tuple[list[str], str]:
    """Return `(extra_git_args_before_commit_subcommand, commit_sub_flags_desc)`."""
    sk = prof.get("signing_key")
    if not sk:
        return [], "unsigned"
    sk_str = str(sk).strip()
    if sk_str == "default":
        return [], "default"
    expanded = os.path.expanduser(sk_str)
    return ["-c", "gpg.format=ssh", "-c", f"user.signingkey={expanded}"], f"ssh:{expanded}"


def resolve_base_branch(repo: Path, head: str, contracts: contracts_mod.Contracts,
                        explicit_base: str | None = None, release: bool = False) -> tuple[str, list[tuple[str, int]], bool]:
    prod, staging, remote = branching._settings(contracts.branch)
    remote = remote or "origin"
    if release:
        return prod, [(prod, 0)], False
    if explicit_base:
        return explicit_base, [(explicit_base, 0)], False
    rows = pr_base.ranked(str(repo), head, contracts.branch)
    if not rows:
        # Fresh branch before its first commit: check if HEAD equals an unmerged parent work branch, else staging.
        _, head_sha, _ = _git(repo, "rev-parse", "--verify", "-q", "HEAD")
        head_sha = head_sha.strip()
        _, stg_sha, _ = _git(repo, "rev-parse", "--verify", "-q", f"refs/remotes/{remote}/{staging}")
        if head_sha and stg_sha.strip() == head_sha:
            return staging, [(staging, 0)], False
        if head_sha and branching.nested(contracts.branch):
            no_m = [f"--no-merged=refs/remotes/{remote}/{staging}"] if stg_sha.strip() else []
            _, out, _ = _git(repo, "for-each-ref", "--format=%(refname)\x1f%(objectname)", *no_m, f"refs/remotes/{remote}/")
            exact = []
            for ln in out.splitlines():
                ref, _, sha = ln.partition("\x1f")
                name = branching.local_name(ref, remote)
                if sha.strip() == head_sha and name != head and branching.is_work_branch(name, contracts.branch):
                    exact.append(name)
            if len(exact) == 1:
                return exact[0], [(exact[0], 0)], False
        return staging, [(staging, 0)], False
    best = rows[0][1]
    closest = [n for n, d in rows if d == best]
    tie = len(closest) > 1 and staging not in closest
    return closest[0], rows, tie


def inspect_repo(repo: Path, workspace: Path | None, fetch: bool = False,
                 max_diff_bytes: int = 12000) -> dict:
    contracts = load_repo_contracts(repo, workspace)
    prof = _profile_dict(contracts)
    prod, staging, remote = branching._settings(contracts.branch)
    remote = remote or "origin"

    if fetch:
        _git(repo, *push_prefix_args(prof), "fetch", "--prune", remote)

    _, br_out, _ = _git(repo, "branch", "--show-current")
    branch = br_out.strip() or None
    _, head_out, _ = _git(repo, "rev-parse", "--verify", "-q", "HEAD")
    head_sha = head_out.strip() or None
    _, tree_out, _ = _git(repo, "rev-parse", "--verify", "-q", "HEAD^{tree}")
    head_tree = tree_out.strip() or None
    _, rem_out, _ = _git(repo, "remote", "get-url", remote)
    remote_url = rem_out.strip()

    role = ("production" if branch == prod
            else "staging" if branch == staging
            else ("work" if branch and branching.is_work_branch(branch, contracts.branch) else "other"))

    remote_branch_ref = f"refs/remotes/{remote}/{branch}" if branch else ""
    remote_branch_exists = bool(branch and _git(repo, "rev-parse", "--verify", "-q", remote_branch_ref)[0] == 0)
    _, merge_cfg, _ = _git(repo, "config", "--get", f"branch.{branch}.merge") if branch else (1, "", "")
    tracks_own_remote = merge_cfg.strip() == f"refs/heads/{branch}" if branch else False

    base, candidates, tie = (
        resolve_base_branch(repo, branch, contracts) if branch and role == "work"
        else (prod if role == "staging" else staging, [], False)
    )
    base_ref = f"{remote}/{base}" if _git(repo, "rev-parse", "--verify", "-q", f"refs/remotes/{remote}/{base}")[0] == 0 else base

    st = checks.parse_status(repo)
    all_candidates = sorted(set(st["staged"]) | set(st["unstaged"]) | set(st["untracked"]))
    excluded_secrets = [p for p in all_candidates if is_secret_path(p)]
    committable = [p for p in all_candidates if not is_secret_path(p)]

    commits_ahead = []
    if head_sha and base_ref:
        c_log, log_out, _ = _git(repo, "log", "--format=%h\x1f%s\x1f%b\x1e", f"{base_ref}..HEAD")
        if c_log == 0:
            for rec in log_out.split("\x1e"):
                rec = rec.strip()
                if not rec:
                    continue
                parts = (rec.split("\x1f", 2) + ["", ""])[:3]
                commits_ahead.append({"sha": parts[0], "subject": parts[1].strip(), "body": parts[2].strip()})

    ahead_remote = 0
    behind_remote = 0
    if remote_branch_exists and branch:
        ab = workspace_graph.ahead_behind(repo, branch, f"{remote}/{branch}")
        if ab:
            ahead_remote, behind_remote = ab

    _, stat_staged, _ = _git(repo, "diff", "--cached", "--stat")
    _, stat_unstaged, _ = _git(repo, "diff", "--stat")
    _, diff_staged, _ = _git(repo, "diff", "--cached")
    _, diff_unstaged, _ = _git(repo, "diff")
    combined_diff = ((f"--- staged ---\n{diff_staged}" if diff_staged.strip() else "")
                     + ("\n" if diff_staged.strip() and diff_unstaged.strip() else "")
                     + (f"--- unstaged ---\n{diff_unstaged}" if diff_unstaged.strip() else ""))
    diff_truncated = len(combined_diff.encode("utf-8")) > max_diff_bytes
    if diff_truncated:
        combined_diff = combined_diff.encode("utf-8")[:max_diff_bytes].decode("utf-8", errors="ignore") + "\n... [truncated]"

    existing_pr = None
    if prof.get("pr_via") != "browser" and branch and remote_branch_exists:
        c_pr, pr_out, _ = _run(
            ["gh", "pr", "list", "--head", branch, "--base", base, "--state", "open", "--json", "url"],
            cwd=repo,
        )
        if c_pr == 0 and pr_out.strip():
            try:
                arr = json.loads(pr_out)
                if arr and isinstance(arr, list):
                    existing_pr = arr[0].get("url")
            except ValueError:
                pass

    author_info = None
    author_err = None
    try:
        aname, aemail = resolve_author(repo, prof)
        _, sign_desc = resolve_signing_args(prof)
        author_info = {"name": aname, "email": aemail, "signing": sign_desc}
    except RuntimeError as e:
        author_err = str(e)

    cached_receipt = checks.lookup_receipt(
        repo,
        tree_sha=head_tree if not (st["staged"] or st["unstaged"]) else None,
        commit_sha=head_sha if not (st["staged"] or st["unstaged"]) else None,
    )

    return {
        "workspace": workspace.as_posix() if workspace else None,
        "repo": repo.as_posix(),
        "mainRepo": (workspace_graph.main_worktree(repo) or repo).as_posix(),
        "branch": branch,
        "role": role,
        "headSha": head_sha,
        "headTreeSha": head_tree,
        "base": base,
        "baseRef": base_ref,
        "baseCandidates": [{"branch": n, "commitsAhead": d} for n, d in candidates],
        "baseTie": tie,
        "remote": remote,
        "remoteUrl": remote_url,
        "remoteBranchExists": remote_branch_exists,
        "tracksOwnRemote": tracks_own_remote,
        "aheadRemote": ahead_remote,
        "behindRemote": behind_remote,
        "commitsAheadOfBase": commits_ahead,
        "profile": {
            "githubUser": prof.get("github_user"),
            "githubOrgs": prof.get("github_orgs"),
            "transport": prof.get("git_transport") or "ssh",
            "sshKeySet": bool(prof.get("ssh_key")),
            "signingKey": prof.get("signing_key"),
            "prVia": prof.get("pr_via") or "gh",
            "author": author_info,
            "authorError": author_err,
        },
        "files": {
            "staged": st["staged"],
            "unstaged": st["unstaged"],
            "untracked": st["untracked"],
            "conflicts": st["conflicts"],
            "committable": committable,
            "excludedSecrets": excluded_secrets,
        },
        "diffStat": {
            "staged": stat_staged.strip(),
            "unstaged": stat_unstaged.strip(),
        },
        "diffPreview": combined_diff,
        "diffTruncated": diff_truncated,
        "checkConfigSource": checks.load_config(repo)["source"],
        "cachedCheckReceipt": (
            {"commitSha": cached_receipt.get("commitSha"), "treeSha": cached_receipt.get("treeSha"),
             "passed": cached_receipt.get("passed"), "markdown": cached_receipt.get("markdown")}
            if cached_receipt else None
        ),
        "existingPr": existing_pr,
    }


# --- plan state digest & persistence ---------------------------------------------------------

def plans_dir(repo: Path) -> Path:
    return checks.git_common_dir(repo) / "mygit" / "plans"


def compute_repo_state(repo: Path, planned_files: list[str]) -> dict:
    _, br, _ = _git(repo, "branch", "--show-current")
    _, head, _ = _git(repo, "rev-parse", "--verify", "-q", "HEAD")
    _, st_raw, _ = _git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    file_hashes: dict[str, str] = {}
    for rel in sorted(planned_files):
        fp = repo / rel
        if fp.is_file() and not fp.is_symlink():
            h = hashlib.sha256(fp.read_bytes()).hexdigest()
            file_hashes[rel] = f"file:{h}"
        elif fp.is_symlink():
            file_hashes[rel] = f"link:{os.readlink(fp)}"
        elif fp.is_dir():
            sub_hashes = []
            for child in sorted(fp.rglob("*")):
                if child.is_file():
                    rel_c = child.relative_to(repo).as_posix()
                    sub_hashes.append(f"{rel_c}:{hashlib.sha256(child.read_bytes()).hexdigest()}")
            file_hashes[rel] = "dir:" + hashlib.sha256("\n".join(sub_hashes).encode("utf-8")).hexdigest()
        else:
            file_hashes[rel] = "deleted"
    status_sha = hashlib.sha256(st_raw.encode("utf-8")).hexdigest()
    return {
        "branch": br.strip(),
        "headSha": head.strip(),
        "statusHash": status_sha,
        "fileHashes": file_hashes,
    }


def push_prefix_args(prof: dict[str, object]) -> list[str]:
    transport = prof.get("git_transport") or "ssh"
    if transport == "ssh" and prof.get("ssh_key"):
        key = os.path.expanduser(str(prof["ssh_key"]))
        return ["-c", f'core.sshCommand=ssh -i "{key}" -o IdentitiesOnly=yes']
    return []


def build_commit_message(args: argparse.Namespace) -> str | None:
    if args.message_file:
        text = Path(args.message_file).read_text(encoding="utf-8")
        return "\n".join(ln for ln in text.splitlines() if not ln.startswith("#")).strip() + "\n"
    header = ""
    if args.message:
        header = args.message.strip()
    elif args.type and args.subject:
        scope = f"({args.scope.strip()})" if args.scope and args.scope.strip() else ""
        bang = "!" if args.breaking else ""
        header = f"{args.type.strip()}{scope}{bang}: {args.subject.strip()}"
    elif args.type or args.subject:
        raise RuntimeError("pass both --type and --subject (or pass --message)")
    if not header:
        return None
    if args.body and "\n\n" not in header:
        return f"{header}\n\n{args.body.strip()}\n"
    return header + "\n"


def build_pr_body(summary: str, changes: str, explanation: str, test_results_md: str) -> str:
    return (
        f"## Summary\n\n{summary.strip()}\n\n"
        f"## Detailed changes\n\n{changes.strip()}\n\n"
        f"## Explanation\n\n{explanation.strip()}\n\n"
        f"## Test results\n\n{test_results_md.strip()}\n"
    )


def _auto_pr_sections(commit_msg: str | None, commits_ahead: list[dict],
                      planned_files: list[str], release: bool, head: str, base: str,
                      version: str | None) -> tuple[str, str, str]:
    """Fallback PR section defaults when caller omits `--summary`/`--changes`/`--explanation`."""
    all_commits = list(commits_ahead)
    if commit_msg:
        parts = commit_msg.strip().split("\n\n", 1)
        all_commits = [{"sha": "planned", "subject": parts[0].strip(),
                        "body": parts[1].strip() if len(parts) > 1 else ""}] + all_commits

    if release:
        ver = version or dt.date.today().isoformat()
        summary = f"Release {ver}: promote `{head}` into `{base}` ({len(all_commits)} commit(s))."
    elif len(all_commits) == 1:
        summary = all_commits[0]["subject"]
    elif all_commits:
        summary = f"{len(all_commits)} commits on `{head}` targeting `{base}`."
    else:
        summary = ""

    bullets = [f"- `{f}`" for f in planned_files] if planned_files else []
    if not bullets and all_commits:
        bullets = [f"- {c['subject']}" for c in all_commits]
    changes = "\n".join(bullets)

    bodies = [c["body"] for c in all_commits if c.get("body")]
    explanation = "\n\n".join(bodies)
    return summary, changes, explanation


def _evaluate_cmd(argv: list[str], repo: Path, contracts: contracts_mod.Contracts,
                  virtual_files: dict[str, str] | None = None) -> list[str]:
    vfiles = {os.path.abspath(k): v for k, v in (virtual_files or {}).items()}

    def reader(path: str) -> str:
        ap = os.path.abspath(path)
        if ap in vfiles:
            return vfiles[ap]
        return Path(ap).read_text(encoding="utf-8")

    cmd_str = _quote_cmd(argv)
    verdict = engine.evaluate(cmd_str, "bash", str(repo), contracts, read_file=reader)
    problems = []
    for f in verdict.findings:
        if f.severity in ("deny", "ask"):
            problems.append(f"[{f.severity.upper()}] {f.render()}")
    return problems


def plan_ship(args: argparse.Namespace) -> tuple[int, dict]:
    repo, ws = resolve_repo(args.repo or ".")
    contracts = load_repo_contracts(repo, ws)
    prof = _profile_dict(contracts)
    info = inspect_repo(repo, ws, fetch=args.fetch)

    branch = info["branch"]
    if not branch:
        return 2, {"error": "HEAD is detached; switch to a work branch first"}
    if info["files"]["conflicts"]:
        return 2, {"error": f"unresolved merge conflicts: {info['files']['conflicts']}"}

    prod, staging, remote = branching._settings(contracts.branch)
    remote = info["remote"]

    do_release = bool(args.release)
    head = staging if do_release else branch
    base, base_rows, base_tie = resolve_base_branch(repo, head, contracts, args.base, release=do_release)
    if base_tie and not args.base and not args.commit_only and not args.no_pr:
        ties = [n for n, d in base_rows if d == base_rows[0][1]]
        return 1, {"error": f"ambiguous parent base branch ({', '.join(ties)}); re-run with --base <branch>"}
    base_ref = (f"{remote}/{base}"
                if _git(repo, "rev-parse", "--verify", "-q", f"refs/remotes/{remote}/{base}")[0] == 0
                else base)

    # 1. Decide whether a commit is part of this plan.
    commit_msg = build_commit_message(args)
    explicit_files = [p.strip() for raw in (args.files or []) for p in raw.split(",") if p.strip()]
    for ef in explicit_files:
        if is_secret_path(ef):
            return 1, {"error": f"refusing to stage secret/protected file: {ef}"}

    dirty_committable = info["files"]["committable"]
    do_commit = not args.no_commit and not do_release and bool(commit_msg or explicit_files or args.all)
    if not do_commit and dirty_committable and not args.no_commit and not do_release:
        if args.commit_only:
            return 2, {"error": "commit requested (--commit-only) without --message or --type/--subject"}
        # Dirty working tree without commit flags: tell caller so uncommitted files aren't silently left out.
        if not info["commitsAheadOfBase"]:
            return 2, {"error": "working tree has uncommitted changes and no commits ahead of base; pass -m/--all/--files to commit"}

    planned_files: list[str] = []
    if do_commit:
        if not commit_msg:
            return 2, {"error": "commit message required (-m 'type(scope): subject' or -t TYPE --subject SUBJECT)"}
        if explicit_files:
            planned_files = sorted(set(explicit_files))
        elif args.all:
            planned_files = dirty_committable
        elif info["files"]["staged"]:
            planned_files = [p for p in info["files"]["staged"] if not is_secret_path(p)]
        else:
            planned_files = dirty_committable
        if not planned_files:
            return 2, {"error": "nothing to commit (no non-secret modified or untracked files selected)"}

    do_push = not args.commit_only and not args.no_push and not do_release
    do_pr = not args.commit_only and not args.no_pr

    # 2. Build & contract-check exact git/gh commands.
    virtual_msg_path = str(repo / ".git" / "MYGIT_PLAN_COMMIT_MSG")
    virtual_pr_path = str(repo / ".git" / "MYGIT_PLAN_PR_BODY.md")
    virtual_files: dict[str, str] = {}
    rule_errors: list[str] = []
    notes: list[str] = []
    commands_preview: list[str] = []

    if info["files"]["excludedSecrets"]:
        notes.append(f"excluded secret/guard files: {', '.join(info['files']['excludedSecrets'])}")
    unselected = [p for p in dirty_committable if do_commit and not checks._covers(planned_files, p)]
    if unselected:
        notes.append(f"left uncommitted (not in --files): {', '.join(unselected)}")

    commit_argv: list[str] | None = None
    author_name, author_email, signing_desc = "", "", "unsigned"
    if do_commit:
        try:
            author_name, author_email = resolve_author(repo, prof)
        except RuntimeError as e:
            return 1, {"error": str(e)}
        sign_cfg_args, signing_desc = resolve_signing_args(prof)
        if signing_desc == "unsigned":
            notes.append("commit will be unsigned (signing_key is unset in git-guard profile)")
        virtual_files[virtual_msg_path] = commit_msg or ""
        commit_sub = ["commit"] + (["-S"] if signing_desc != "unsigned" else []) + ["-F", virtual_msg_path]
        commit_argv = [
            "git", "-C", str(repo),
            "-c", f"user.name={author_name}",
            "-c", f"user.email={author_email}",
            *sign_cfg_args,
            *commit_sub,
        ]
        rule_errors.extend(_evaluate_cmd(commit_argv, repo, contracts, virtual_files))
        commands_preview.append(_quote_cmd(["git", "-C", str(repo), "add", "-A", "--", *planned_files]))
        commands_preview.append(_quote_cmd(commit_argv))

    push_argv: list[str] | None = None
    needs_upstream = not info["remoteBranchExists"] or not info["tracksOwnRemote"]
    if do_push:
        if info["behindRemote"] > 0:
            return 1, {
                "error": f"branch '{branch}' is {info['behindRemote']} commit(s) behind {remote}/{branch}; pull/rebase first"
            }
        will_have_commits_to_push = do_commit or (
            info["aheadRemote"] > 0 if info["remoteBranchExists"] else len(info["commitsAheadOfBase"]) > 0
        )
        if will_have_commits_to_push:
            transport = prof.get("git_transport") or "ssh"
            if transport == "ssh" and not prof.get("ssh_key"):
                c_ssh, ssh_cmd, _ = _git(repo, "config", "--get", "core.sshCommand")
                if c_ssh != 0 or "-i " not in ssh_cmd:
                    return 1, {
                        "error": "ssh_key is unset in git-guard profile (set --ssh-key or use --transport gh)"
                    }
            push_sub = ["push"] + (["-u"] if needs_upstream else []) + [remote, branch]
            push_argv = ["git", "-C", str(repo), *push_prefix_args(prof), *push_sub]
            rule_errors.extend(_evaluate_cmd(push_argv, repo, contracts))
            commands_preview.append(_quote_cmd(push_argv))
        else:
            do_push = False
            notes.append(f"{branch} is already up to date with {remote}/{branch}; push skipped")

    if rule_errors:
        return 1, {"error": "blocked by git-guard contracts", "findings": rule_errors}

    # 3. Run or reuse SHA-bound checks before PR (or when --check requested).
    run_checks_now = do_pr or args.check
    receipt = None
    if run_checks_now:
        check_target = checks.compute_target_tree(repo, files=planned_files if do_commit else None)
        if check_target["partialDirty"] and not args.no_checks:
            return 1, {
                "error": (
                    "tracked files outside --files have uncommitted edits "
                    f"({', '.join(check_target['partialDirty'])}); stage them, stash them, or pass --no-checks "
                    "so unit tests run against the exact tree being committed"
                )
            }
        receipt = checks.ensure_checks(
            repo,
            files=planned_files if do_commit else None,
            base_ref=base_ref,
            all_checks=args.all_checks,
            recheck=args.recheck,
            no_checks=args.no_checks,
        )
        if not receipt.get("passed") and not args.allow_failing_checks:
            return 1, {
                "error": "local checks failed (fix them or pass --allow-failing-checks)",
                "checkReceipt": receipt,
            }

    # 4. Build & validate PR title + body if opening a PR.
    pr_title = ""
    pr_body = ""
    pr_argv: list[str] | None = None
    compare_url = None
    pr_via = str(prof.get("pr_via") or "gh")
    existing_pr = info["existingPr"]

    if do_pr:
        if not do_commit and not info["commitsAheadOfBase"] and not do_release:
            return 1, {"error": f"no commits between {base_ref} and {head} to open a PR for"}
        if existing_pr:
            notes.append(f"PR already open ({existing_pr}); push will update it and gh pr create will be skipped")
        else:
            if args.pr_title:
                pr_title = args.pr_title.strip()
            elif do_release:
                ver = args.version or dt.date.today().isoformat()
                pr_title = f"chore(release): {ver}"
            elif do_commit and not info["commitsAheadOfBase"] and commit_msg:
                pr_title = commit_msg.splitlines()[0].strip()
            elif len(info["commitsAheadOfBase"]) == 1 and not do_commit:
                pr_title = info["commitsAheadOfBase"][0]["subject"]
            else:
                segs = head.split("/")
                btype = segs[1] if len(segs) >= 3 else "chore"
                bname = segs[-1].replace("-", " ").replace("_", " ")
                pr_title = f"{btype}: {bname}"

            test_md = receipt["markdown"] if receipt else "- Unit tests: not run\n- Lint: not run"
            if args.pr_body_file:
                pr_body = Path(args.pr_body_file).read_text(encoding="utf-8")
            else:
                auto_sum, auto_chg, auto_exp = _auto_pr_sections(
                    commit_msg if do_commit else None,
                    info["commitsAheadOfBase"],
                    planned_files,
                    do_release,
                    head,
                    base,
                    args.version,
                )
                summary = args.summary or auto_sum
                changes = args.changes or auto_chg
                explanation = args.explanation or auto_exp
                if not explanation.strip():
                    return 2, {
                        "error": "PR body needs an Explanation (--explanation '...' or a multi-paragraph commit --body)"
                    }
                pr_body = build_pr_body(summary, changes, explanation, test_md)

            v_pr = check_pr.check(pr_title, pr_body, base, head, contracts)
            pr_problems = [f"[{f.severity.upper()}] {f.render()}" for f in v_pr.findings if f.severity in ("deny", "ask")]
            if pr_problems:
                return 1, {"error": "PR validation failed", "findings": pr_problems, "prTitle": pr_title, "prBody": pr_body}

            if pr_via == "browser":
                url, with_body = check_pr.compare_url(info["remoteUrl"], base, head, pr_title, pr_body)
                compare_url = url
                if not with_body:
                    notes.append("PR body exceeds GitHub URL limit; paste body from saved plan body file")
            else:
                virtual_files[virtual_pr_path] = pr_body
                pr_argv = [
                    "gh", "pr", "create",
                    "--base", base,
                    "--head", head,
                    "--title", pr_title,
                    "--body-file", virtual_pr_path,
                ] + (["--draft"] if args.draft else [])
                # Evaluate GH005/GH008/GH009/ID005/BR005 (GH002 may have ask on pr create in custom contracts).
                ev_v = engine.evaluate(_quote_cmd(pr_argv), "bash", str(repo), contracts,
                                       read_file=lambda p: virtual_files.get(os.path.abspath(p), ""))
                gh_denies = [f"[{f.severity.upper()}] {f.render()}" for f in ev_v.findings if f.severity == "deny"]
                if gh_denies:
                    return 1, {"error": "gh pr create blocked by git-guard", "findings": gh_denies}
                commands_preview.append(_quote_cmd(pr_argv))

    # 5. Compute tamper-proof plan ID and persist plan JSON.
    state = compute_repo_state(repo, planned_files)
    plan_core = {
        "repo": repo.as_posix(),
        "head": head,
        "base": base,
        "release": do_release,
        "stateDigest": state,
        "doCommit": do_commit,
        "plannedFiles": planned_files,
        "commitMessage": commit_msg,
        "author": {"name": author_name, "email": author_email, "signing": signing_desc} if do_commit else None,
        "signConfigArgs": resolve_signing_args(prof)[0] if do_commit else [],
        "doPush": do_push,
        "needsUpstream": needs_upstream,
        "remote": remote,
        "remoteUrl": info["remoteUrl"],
        "pushPrefixArgs": push_prefix_args(prof),
        "transport": prof.get("git_transport") or "ssh",
        "githubUser": prof.get("github_user"),
        "doPr": do_pr,
        "prVia": pr_via,
        "existingPr": existing_pr,
        "draft": bool(args.draft),
        "prTitle": pr_title,
        "prBody": pr_body,
        "compareUrl": compare_url,
        "treeSha": receipt.get("treeSha") if receipt else None,
    }
    digest_bytes = json.dumps(plan_core, sort_keys=True, separators=(",", ":")).encode("utf-8")
    plan_id = hashlib.sha256(digest_bytes).hexdigest()[:12]

    stored = {
        "planId": plan_id,
        "createdAt": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        **plan_core,
        "checkReceipt": (
            {
                "commitSha": receipt.get("commitSha"),
                "treeSha": receipt.get("treeSha"),
                "cached": receipt.get("cached"),
                "passed": receipt.get("passed"),
                "markdown": receipt.get("markdown"),
                "logFile": receipt.get("logFile"),
            }
            if receipt else None
        ),
        "commands": commands_preview,
        "notes": notes,
    }
    pfile = plans_dir(repo) / f"{plan_id}.json"
    pfile.parent.mkdir(parents=True, exist_ok=True)
    pfile.write_text(json.dumps(stored, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    stored["planFile"] = pfile.as_posix()
    stored["confirmationText"] = format_confirmation(stored)
    return 0, stored


def format_confirmation(plan: dict) -> str:
    lines = [f"Plan `{plan['planId']}` — `{plan['repo']}`"]
    if plan["doCommit"]:
        a = plan["author"]
        hdr = (plan["commitMessage"] or "").splitlines()[0]
        lines.append(f"• Commit: `{hdr}` ({len(plan['plannedFiles'])} file(s): {', '.join(plan['plannedFiles'][:8])}"
                     + (f", +{len(plan['plannedFiles']) - 8} more" if len(plan["plannedFiles"]) > 8 else "")
                     + f") as `{a['name']} <{a['email']}>` ({a['signing']})")
    if plan["doPush"]:
        up = " (new upstream `-u`)" if plan["needsUpstream"] else ""
        cred = (f"gh account `{plan['githubUser']}` over HTTPS"
                if plan["transport"] == "gh" else "pinned SSH key")
        lines.append(f"• Push: `{plan['head']}` → `{plan['remote']}/{plan['head']}`{up} via {cred}")
    if plan["doPr"]:
        if plan["existingPr"]:
            lines.append(f"• PR: update existing {plan['existingPr']} (`{plan['head']}` → `{plan['base']}`)")
        else:
            mode = " [draft]" if plan["draft"] else ""
            via = " (browser compare link)" if plan["prVia"] == "browser" else ""
            lines.append(f"• PR{mode}{via}: `{plan['head']}` → `{plan['base']}` — `{plan['prTitle']}`")
    if plan.get("checkReceipt"):
        cr = plan["checkReceipt"]
        tag = "cached" if cr.get("cached") else "executed"
        lines.append(f"• Checks ({tag}):\n  " + "\n  ".join((cr.get("markdown") or "").splitlines()))
    for n in plan.get("notes") or []:
        lines.append(f"• Note: {n}")
    if plan.get("commands"):
        lines.append("• Commands:\n  " + "\n  ".join(plan["commands"]))
    return "\n".join(lines)


# --- apply -----------------------------------------------------------------------------------

def _find_plan_file(plan_id: str, repo_arg: str | None) -> tuple[Path, Path]:
    if repo_arg:
        repo, _ = resolve_repo(repo_arg)
        pf = plans_dir(repo) / f"{plan_id}.json"
        if pf.is_file():
            return repo, pf
        raise RuntimeError(f"plan '{plan_id}' not found in {plans_dir(repo)}")

    start = Path.cwd().resolve()
    code, top, _ = _git(start, "rev-parse", "--show-toplevel")
    if code == 0 and top.strip():
        r = Path(top.strip()).resolve()
        pf = plans_dir(r) / f"{plan_id}.json"
        if pf.is_file():
            return r, pf

    ws, ws_profile = workspace_graph.find_workspace(start)
    for _, main_repo in workspace_graph.discover_repos(ws, ws_profile):
        pf = plans_dir(main_repo) / f"{plan_id}.json"
        if pf.is_file():
            saved = json.loads(pf.read_text(encoding="utf-8"))
            return Path(saved["repo"]).resolve(), pf
    raise RuntimeError(f"plan '{plan_id}' not found; run `ship.py plan` first")


def apply_ship(plan_id: str, repo_arg: str | None = None) -> tuple[int, dict]:
    repo, pf = _find_plan_file(plan_id, repo_arg)
    plan = json.loads(pf.read_text(encoding="utf-8"))
    if plan.get("appliedAt"):
        return 2, {"error": f"plan '{plan_id}' was already applied at {plan['appliedAt']}"}

    current_state = compute_repo_state(repo, plan.get("plannedFiles") or [])
    if current_state != plan.get("stateDigest"):
        return 2, {
            "error": f"plan '{plan_id}' is stale: repository state changed since planning; run `ship.py plan` again"
        }

    outcome: dict[str, object] = {"planId": plan_id, "repo": repo.as_posix(), "branch": plan["head"], "base": plan["base"]}
    new_commit_sha: str | None = None

    # 1. Stage & Commit
    if plan["doCommit"]:
        c_add, _, err_add = _git(repo, "add", "-A", "--", *plan["plannedFiles"])
        if c_add != 0:
            return 1, {**outcome, "error": f"git add failed: {err_add.strip()}"}

        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".msg", delete=False) as tf:
            tf.write(plan["commitMessage"])
            msg_path = tf.name
        try:
            a = plan["author"]
            sign_flag = ["-S"] if a["signing"] != "unsigned" else []
            c_com, out_com, err_com = _git(
                repo,
                "-c", f"user.name={a['name']}",
                "-c", f"user.email={a['email']}",
                *(plan.get("signConfigArgs") or []),
                "commit",
                *sign_flag,
                "-F", msg_path,
            )
        finally:
            try:
                os.unlink(msg_path)
            except OSError:
                pass
        if c_com != 0:
            return 1, {**outcome, "error": f"git commit failed: {(err_com or out_com).strip()}"}

        _, sha_out, _ = _git(repo, "rev-parse", "HEAD")
        _, tree_out, _ = _git(repo, "rev-parse", "HEAD^{tree}")
        _, sig_out, _ = _git(repo, "log", "-1", "--format=%G? %GK")
        new_commit_sha = sha_out.strip()
        new_tree_sha = tree_out.strip()
        outcome["commitSha"] = new_commit_sha
        outcome["shortSha"] = new_commit_sha[:7]
        outcome["signature"] = sig_out.strip()

        # Promote SHA check receipt from tree_sha -> commit_sha so future push/pr runs hit by commit SHA.
        if new_tree_sha:
            promoted = checks.promote_receipt(repo, new_tree_sha, new_commit_sha)
            if promoted and plan.get("prBody") and plan.get("treeSha"):
                old_tag = f"tree:{plan['treeSha'][:7]}"
                plan["prBody"] = plan["prBody"].replace(old_tag, new_commit_sha[:7])
                outcome["checkReceiptPromoted"] = new_commit_sha[:7]

    # 2. Push
    if plan["doPush"]:
        push_sub = ["push"] + (["-u"] if plan["needsUpstream"] else []) + [plan["remote"], plan["head"]]
        c_push, out_push, err_push = _git(repo, *(plan.get("pushPrefixArgs") or []), *push_sub)
        if c_push != 0:
            return 1, {
                **outcome,
                "error": f"git push failed (commit is recorded locally): {(err_push or out_push).strip()}",
            }
        outcome["pushed"] = f"{plan['remote']}/{plan['head']}"

    # 3. Pull Request
    if plan["doPr"]:
        if plan.get("existingPr"):
            outcome["prUrl"] = plan["existingPr"]
            outcome["prExisting"] = True
        elif plan.get("prVia") == "browser":
            body_out = plans_dir(repo) / f"{plan_id}-pr-body.md"
            body_out.write_text(plan["prBody"], encoding="utf-8")
            url, _ = check_pr.compare_url(plan["remoteUrl"], plan["base"], plan["head"], plan["prTitle"], plan["prBody"])
            outcome["compareUrl"] = url
            outcome["prBodyFile"] = body_out.as_posix()
        else:
            # Double-check no PR was opened concurrently.
            c_ls, ls_out, _ = _run(
                ["gh", "pr", "list", "--head", plan["head"], "--base", plan["base"], "--state", "open", "--json", "url"],
                cwd=repo,
            )
            existing = None
            if c_ls == 0 and ls_out.strip():
                try:
                    arr = json.loads(ls_out)
                    if arr:
                        existing = arr[0].get("url")
                except ValueError:
                    pass
            if existing:
                outcome["prUrl"] = existing
                outcome["prExisting"] = True
            else:
                with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix="-pr.md", delete=False) as tf:
                    tf.write(plan["prBody"])
                    body_path = tf.name
                try:
                    gh_argv = [
                        "gh", "pr", "create",
                        "--base", plan["base"],
                        "--head", plan["head"],
                        "--title", plan["prTitle"],
                        "--body-file", body_path,
                    ] + (["--draft"] if plan.get("draft") else [])
                    c_pr, out_pr, err_pr = _run(gh_argv, cwd=repo)
                finally:
                    try:
                        os.unlink(body_path)
                    except OSError:
                        pass
                if c_pr != 0:
                    return 1, {**outcome, "error": f"gh pr create failed: {(err_pr or out_pr).strip()}"}
                urls = [ln.strip() for ln in out_pr.splitlines() if ln.strip().startswith("http")]
                outcome["prUrl"] = urls[-1] if urls else out_pr.strip()

    plan["appliedAt"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    plan["outcome"] = outcome
    pf.write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0, outcome


# --- CLI parser ------------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="subcmd", required=True)

    p_ins = sub.add_parser("inspect", help="discover active repo/worktree and return status, diff, profile, and check cache")
    p_ins.add_argument("path", nargs="?", default=".", help="repo, worktree, or Kaneki workspace directory")
    p_ins.add_argument("--fetch", action="store_true", help="fetch --prune remote first")
    p_ins.add_argument("--max-diff-bytes", type=int, default=12000)
    p_ins.add_argument("--json", action="store_true")

    p_plan = sub.add_parser("plan", help="validate contracts, run/reuse SHA checks once, and save an executable plan")
    p_plan.add_argument("--repo", default=".", help="repo, worktree, or Kaneki workspace directory")
    p_plan.add_argument("--fetch", action="store_true", help="fetch --prune before resolving base/sync")
    p_plan.add_argument("--files", action="append", help="explicit repo-relative path(s) to stage (comma-separated or repeatable)")
    p_plan.add_argument("--all", "-a", action="store_true", help="stage all modified and untracked non-secret files")
    p_plan.add_argument("--no-commit", action="store_true", help="skip committing; push/PR existing commits only")
    p_plan.add_argument("--commit-only", action="store_true", help="plan commit only (no push, no PR)")
    p_plan.add_argument("--no-push", action="store_true", help="skip pushing")
    p_plan.add_argument("--no-pr", action="store_true", help="skip opening a PR (commit + push only)")
    p_plan.add_argument("--release", action="store_true", help="plan release PR (staging -> production)")
    p_plan.add_argument("--version", default=None, help="release version or date for --release")
    p_plan.add_argument("-m", "--message", default=None, help="Conventional Commits header (or full message)")
    p_plan.add_argument("--message-file", default=None, help="read commit message from file")
    p_plan.add_argument("-t", "--type", default=None, help="commit type (feat, fix, chore, ...)")
    p_plan.add_argument("-s", "--scope", default=None, help="optional commit scope")
    p_plan.add_argument("--breaking", action="store_true", help="add '!' breaking-change marker")
    p_plan.add_argument("--subject", default=None, help="imperative commit summary when using --type")
    p_plan.add_argument("--body", default=None, help="commit message body")
    p_plan.add_argument("--base", default=None, help="override target PR base branch")
    p_plan.add_argument("--pr-title", default=None, help="override PR title (default: commit header or branch summary)")
    p_plan.add_argument("--pr-body-file", default=None, help="use an explicit PR body markdown file")
    p_plan.add_argument("--summary", default=None, help="PR ## Summary text")
    p_plan.add_argument("--changes", default=None, help="PR ## Detailed changes bullets")
    p_plan.add_argument("--explanation", default=None, help="PR ## Explanation prose")
    p_plan.add_argument("--draft", action="store_true", help="open PR as draft")
    p_plan.add_argument("--check", action="store_true", help="run SHA checks even on --commit-only / --no-pr")
    p_plan.add_argument("--all-checks", action="store_true", help="run all configured suites regardless of changed paths")
    p_plan.add_argument("--recheck", action="store_true", help="ignore cached SHA check receipt and re-run")
    p_plan.add_argument("--no-checks", action="store_true", help="skip local unit/lint checks (reported in PR body)")
    p_plan.add_argument("--allow-failing-checks", action="store_true", help="allow PR plan even when checks fail")
    p_plan.add_argument("--json", action="store_true")

    p_app = sub.add_parser("apply", help="execute a previously saved and user-confirmed plan ID")
    p_app.add_argument("plan_id", help="12-char plan ID printed by `ship.py plan`")
    p_app.add_argument("--repo", default=None, help="optional repo/worktree path")
    p_app.add_argument("--json", action="store_true")

    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    try:
        if args.subcmd == "inspect":
            repo, ws = resolve_repo(args.path)
            info = inspect_repo(repo, ws, fetch=args.fetch, max_diff_bytes=args.max_diff_bytes)
            if args.json:
                print(json.dumps(info, indent=2, ensure_ascii=False))
            else:
                print(f"repo:     {info['repo']}")
                print(f"branch:   {info['branch']} ({info['role']}) -> base {info['base']}")
                print(f"files:    {len(info['files']['staged'])} staged, {len(info['files']['unstaged'])} unstaged, "
                      f"{len(info['files']['untracked'])} untracked")
                print(f"commits:  {len(info['commitsAheadOfBase'])} ahead of {info['baseRef']}, "
                      f"{info['aheadRemote']} ahead / {info['behindRemote']} behind remote")
                if info["existingPr"]:
                    print(f"open PR:  {info['existingPr']}")
            return 0

        if args.subcmd == "plan":
            code, res = plan_ship(args)
            if args.json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            elif code == 0:
                print(res["confirmationText"])
            else:
                print(f"ship plan error: {res.get('error')}", file=sys.stderr)
                for f in res.get("findings") or []:
                    print(f"  {f}", file=sys.stderr)
                cr = res.get("checkReceipt")
                if cr and not cr.get("passed"):
                    print(cr.get("markdown", ""), file=sys.stderr)
                    for r in cr.get("runs") or []:
                        if r.get("failureTail"):
                            print(f"--- {r['name']} ({r['kind']}) ---\n{r['failureTail']}", file=sys.stderr)
                    if cr.get("logFile"):
                        print(f"full log: {cr['logFile']}", file=sys.stderr)
            return code

        if args.subcmd == "apply":
            code, res = apply_ship(args.plan_id, args.repo)
            if args.json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            elif code == 0:
                parts = [f"applied plan {res['planId']} in {res['repo']}"]
                if res.get("shortSha"):
                    parts.append(f"  commit: {res['shortSha']} (receipt bound to {res.get('checkReceiptPromoted', res['shortSha'])})")
                if res.get("pushed"):
                    parts.append(f"  pushed: {res['pushed']}")
                if res.get("prUrl"):
                    parts.append(f"  PR:     {res['prUrl']}" + (" (existing)" if res.get("prExisting") else ""))
                if res.get("compareUrl"):
                    parts.append(f"  compare link: {res['compareUrl']} (body: {res.get('prBodyFile')})")
                print("\n".join(parts))
            else:
                print(f"ship apply error: {res.get('error')}", file=sys.stderr)
            return code
    except (RuntimeError, contracts_mod.ContractError) as e:
        if getattr(args, "json", False):
            print(json.dumps({"error": str(e)}, indent=2, ensure_ascii=False))
        else:
            print(f"ship: {e}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
