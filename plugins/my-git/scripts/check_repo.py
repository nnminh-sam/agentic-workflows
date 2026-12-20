#!/usr/bin/env python3
"""Run or reuse SHA-bound local checks (unit tests + lint) for a repository.

  python3 check_repo.py [repo] [--base develop/base] [--files a.py,b.py] [--all-checks] [--recheck] [--json]

Exit code: 0 = checks passed (or cached pass), 1 = a check failed, 2 = usage / repo error.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gitguard import checks  # noqa: E402


def _split_files(items: list[str] | None) -> list[str] | None:
    if not items:
        return None
    out = [p.strip() for raw in items for p in raw.split(",") if p.strip()]
    return out or None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo", nargs="?", default=".", help="repository or worktree path (default: cwd)")
    ap.add_argument("--base", default=None, help="base ref for path-scoped check selection (e.g. origin/develop/base)")
    ap.add_argument("--files", action="append", help="files being committed (comma-separated or repeatable)")
    ap.add_argument("--all-checks", action="store_true", help="run every configured suite regardless of changed paths")
    ap.add_argument("--recheck", action="store_true", help="ignore any cached SHA receipt and run checks fresh")
    ap.add_argument("--json", action="store_true", help="emit JSON receipt on stdout")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    try:
        rec = checks.ensure_checks(
            args.repo,
            files=_split_files(args.files),
            base_ref=args.base,
            all_checks=args.all_checks,
            recheck=args.recheck,
        )
    except RuntimeError as e:
        print(f"check_repo: {e}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(rec, indent=2, ensure_ascii=False))
    else:
        src = "cached" if rec.get("cached") else ("deferred" if rec.get("deferred") else "executed")
        sha = rec.get("commitSha") or (f"tree:{rec['treeSha'][:12]}" if rec.get("treeSha") else "working-tree")
        print(f"checks ({src} @ {sha}, config: {rec.get('configSource')}):")
        print(rec["markdown"])
        for r in rec.get("runs", []):
            if r.get("failureTail"):
                print(f"\n--- {r['name']} ({r['kind']}) failure tail ---\n{r['failureTail']}")
        if rec.get("logFile") and not rec.get("passed"):
            print(f"\nfull log: {rec['logFile']}")
    return 0 if rec.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
