#!/usr/bin/env python3
"""Install my-git (the git-guard hooks plus the commit/push/pr/graph skills) into a Claude Code project
(or for your user account).

  python install.py D:/work/my-project                 # plugin mode (default)
  python install.py D:/work/my-project --mode vendor   # copy the hook into the project
  python install.py --scope user                       # plugin mode for every project
  python install.py D:/work/my-project --uninstall     # undo either mode
  python install.py D:/work/my-project --repo-setup    # also apply the branching-model repo template
                                                       # (PR template + .githooks; see scripts/setup_repo.py)

plugin  Registers this folder as the local marketplace "my-git-local" and enables
        "my-git@my-git-local" in <project>/.claude/settings.json (or ~/.claude/settings.json
        with --scope user). The code stays here, so updating this folder updates every project
        (run `/plugin marketplace update my-git-local` in Claude Code to pick it up). The old
        "git-guard@git-guard-local" entries are removed.
        Claude Code asks you to trust the marketplace the first time it opens the project.
vendor  Copies scripts/, contracts/, viewer/ to <project>/.claude/hooks/git-guard/, the skills to
        <project>/.claude/skills/{git-guard,my-git-commit,my-git-push,my-git-pr,my-git-graph}/, and adds the hooks to
        <project>/.claude/settings.json.
        The project is then self-contained (commit it); re-run to upgrade. Existing contracts and
        profile.local.json are kept unless --force.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

PKG = Path(__file__).resolve().parent
MARKETPLACE = "my-git-local"
PLUGIN_ID = f"my-git@{MARKETPLACE}"
LEGACY_MARKETPLACE = "git-guard-local"
LEGACY_PLUGIN_ID = f"git-guard@{LEGACY_MARKETPLACE}"
VENDOR_REL = Path(".claude") / "hooks" / "git-guard"
SKILLS_REL = Path(".claude") / "skills"
# shipped skill dir -> vendored skill dir (commit/push get a prefix so they can't clash with a project's own skills)
VENDOR_SKILLS = {"git-guard": "git-guard", "ship": "my-git-ship", "commit": "my-git-commit",
                 "push": "my-git-push", "pr": "my-git-pr", "graph": "my-git-graph"}
AGY_DEFAULT_DIR = Path.home() / ".gemini" / "config" / "plugins" / "my-git"
SKILL_REL = SKILLS_REL / "git-guard"
HOOK_MARK = "/.claude/hooks/git-guard/scripts/"
VENDOR_HOOKS = {
    "PreToolUse": {"matcher": "Bash|PowerShell", "script": "pre_tool_use.py"},
    "SessionStart": {"matcher": "startup|resume|clear", "script": "session_start.py"},
}


def read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8").strip()
    data = json.loads(text) if text else {}
    if not isinstance(data, dict):
        raise SystemExit(f"{path}: expected a JSON object")
    return data


def write_json(path: Path, data: dict, dry: bool) -> None:
    if dry:
        print(f"[dry-run] would write {path}:\n{json.dumps(data, indent=2)}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"updated {path}")


def is_vendored_hook(entry: dict) -> bool:
    return any(HOOK_MARK in h.get("command", "").replace("\\", "/") for h in entry.get("hooks", []))


def strip_vendored_hooks(settings: dict) -> bool:
    hooks = settings.get("hooks", {})
    changed = False
    for event in list(hooks):
        kept = [e for e in hooks[event] if not is_vendored_hook(e)]
        if len(kept) != len(hooks[event]):
            changed = True
            if kept:
                hooks[event] = kept
            else:
                del hooks[event]
    if not hooks and "hooks" in settings:
        del settings["hooks"]
    return changed


# --- plugin mode ---------------------------------------------------------------------------

def drop_legacy_plugin(s: dict) -> bool:
    """Remove the pre-rename git-guard@git-guard-local entries so the hooks don't run twice."""
    changed = s.get("enabledPlugins", {}).pop(LEGACY_PLUGIN_ID, None) is not None
    changed |= s.get("extraKnownMarketplaces", {}).pop(LEGACY_MARKETPLACE, None) is not None
    return changed


def install_plugin(settings_path: Path, dry: bool) -> None:
    s = read_json(settings_path)
    if drop_legacy_plugin(s):
        print(f"removed the old {LEGACY_PLUGIN_ID} plugin (renamed to {PLUGIN_ID})")
    s.setdefault("extraKnownMarketplaces", {})[MARKETPLACE] = {
        "source": {"source": "directory", "path": PKG.as_posix()}}
    s.setdefault("enabledPlugins", {})[PLUGIN_ID] = True
    if strip_vendored_hooks(s):
        print("removed vendored git-guard hooks from settings (the plugin replaces them)")
    write_json(settings_path, s, dry)


def uninstall_plugin(settings_path: Path, dry: bool) -> None:
    s = read_json(settings_path)
    s.get("enabledPlugins", {}).pop(PLUGIN_ID, None)
    s.get("extraKnownMarketplaces", {}).pop(MARKETPLACE, None)
    drop_legacy_plugin(s)
    for key in ("enabledPlugins", "extraKnownMarketplaces"):
        if key in s and not s[key]:
            del s[key]
    write_json(settings_path, s, dry)


# --- vendor mode ---------------------------------------------------------------------------

def copy_tree(src: Path, dst: Path, keep_existing: bool, dry: bool) -> None:
    for f in src.rglob("*"):
        if f.is_dir() or "__pycache__" in f.parts:
            continue
        out = dst / f.relative_to(src)
        if keep_existing and out.exists():
            print(f"kept {out}")
            continue
        if dry:
            print(f"[dry-run] copy {f} -> {out}")
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, out)


def vendor_skill(src: Path, dst: Path, name: str, dry: bool) -> None:
    """Copy a skill, pointing ${CLAUDE_PLUGIN_ROOT} at the vendored hook folder and renaming it."""
    text = (src / "SKILL.md").read_text(encoding="utf-8")
    text = text.replace("${CLAUDE_PLUGIN_ROOT}", VENDOR_REL.as_posix())
    text = (text.replace("my-git:ship", "my-git-ship").replace("my-git:commit", "my-git-commit")
            .replace("/my-git:push", "/my-git-push").replace("/my-git:pr", "/my-git-pr")
            .replace("/my-git:graph", "/my-git-graph"))
    text = text.replace("<root>/skills/commit/SKILL.md", f"{(SKILLS_REL / VENDOR_SKILLS['commit']).as_posix()}/SKILL.md")
    lines = text.split("\n")
    lines = [f"name: {name}" if ln.startswith("name: ") else ln for ln in lines]
    if dry:
        print(f"[dry-run] copy skill {src} -> {dst}")
        return
    dst.mkdir(parents=True, exist_ok=True)
    (dst / "SKILL.md").write_text("\n".join(lines), encoding="utf-8")


def install_vendor(project: Path, force: bool, dry: bool) -> None:
    target = project / VENDOR_REL
    for sub in ("scripts", "viewer", "templates"):
        copy_tree(PKG / sub, target / sub, keep_existing=False, dry=dry)
    copy_tree(PKG / "contracts", target / "contracts", keep_existing=not force, dry=dry)
    copy_tree(PKG / "tests", target / "tests", keep_existing=False, dry=dry)
    for name in ("README.md", ".gitignore"):
        if not dry:
            shutil.copy2(PKG / name, target / name)
    for src_name, dst_name in VENDOR_SKILLS.items():
        vendor_skill(PKG / "skills" / src_name, project / SKILLS_REL / dst_name, dst_name, dry)
    print(f"{'[dry-run] ' if dry else ''}copied git-guard to {target}")

    settings_path = project / ".claude" / "settings.json"
    s = read_json(settings_path)
    strip_vendored_hooks(s)
    hooks = s.setdefault("hooks", {})
    for event, spec in VENDOR_HOOKS.items():
        hooks.setdefault(event, []).append({
            "matcher": spec["matcher"],
            "hooks": [{"type": "command", "timeout": 30,
                       "command": f'python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/git-guard/scripts/{spec["script"]}"'}],
        })
    for pid in (PLUGIN_ID, LEGACY_PLUGIN_ID):
        if s.get("enabledPlugins", {}).get(pid):
            s["enabledPlugins"][pid] = False
            print(f"disabled the {pid} plugin in this project (the vendored copy replaces it)")
    write_json(settings_path, s, dry)


def uninstall_vendor(project: Path, dry: bool) -> None:
    settings_path = project / ".claude" / "settings.json"
    s = read_json(settings_path)
    if strip_vendored_hooks(s):
        write_json(settings_path, s, dry)
    for d in (project / VENDOR_REL, *(project / SKILLS_REL / n for n in VENDOR_SKILLS.values())):
        if d.exists():
            print(f"{'[dry-run] would remove' if dry else 'removing'} {d}")
            if not dry:
                shutil.rmtree(d)


def install_agy(target: Path, force: bool, dry: bool) -> None:
    """Sync the Python plugin (scripts, skills, contracts, hooks) into an Antigravity plugin dir."""
    for sub in ("scripts", "skills", "viewer", "templates", "tests", ".claude-plugin", "hooks"):
        dst_sub = target / sub
        if not dry and dst_sub.exists() and sub in ("scripts", "skills"):
            shutil.rmtree(dst_sub)
        copy_tree(PKG / sub, dst_sub, keep_existing=False, dry=dry)
    copy_tree(PKG / "contracts", target / "contracts", keep_existing=not force, dry=dry)
    for name in ("README.md", ".gitignore", "install.py"):
        if dry:
            print(f"[dry-run] copy {PKG / name} -> {target / name}")
        else:
            target.mkdir(parents=True, exist_ok=True)
            shutil.copy2(PKG / name, target / name)

    c_meta = read_json(PKG / ".claude-plugin" / "plugin.json")
    author = c_meta.get("author", "")
    if isinstance(author, dict):
        author = author.get("name", "")
    agy_plugin = {
        "author": author or "MINHNN4",
        "description": c_meta.get("description", ""),
        "name": c_meta.get("name", "my-git"),
        "version": c_meta.get("version", "2.5.0"),
    }
    agy_hooks = {
        "my-git": {
            "PreToolUse": [
                {
                    "matcher": "run_command",
                    "hooks": [{"type": "command", "command": 'python3 "./scripts/pre_tool_use.py"', "timeout": 30}],
                }
            ],
            "SessionStart": [
                {"type": "command", "command": 'python3 "./scripts/session_start.py"', "timeout": 30}
            ],
        }
    }
    write_json(target / "plugin.json", agy_plugin, dry)
    write_json(target / "hooks.json", agy_hooks, dry)
    # Rewrite `${CLAUDE_PLUGIN_ROOT}` in Antigravity copies of SKILL.md to the concrete plugin path so commands need zero guesswork.
    if not dry:
        root_posix = target.resolve().as_posix()
        for sk in (target / "skills").glob("*/SKILL.md"):
            txt = sk.read_text(encoding="utf-8").replace("${CLAUDE_PLUGIN_ROOT}", root_posix)
            sk.write_text(txt, encoding="utf-8")
    print(f"{'[dry-run] ' if dry else ''}synced my-git Antigravity plugin to {target}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project", nargs="?", help="project root (default: current directory)")
    ap.add_argument("--mode", choices=("plugin", "vendor"), default="plugin")
    ap.add_argument("--scope", choices=("project", "user"), default="project",
                    help="plugin mode only: user = ~/.claude/settings.json")
    ap.add_argument("--agy", action="store_true",
                    help="sync plugin into Antigravity (~/.gemini/config/plugins/my-git, or --agy-dir)")
    ap.add_argument("--agy-dir", default=None, help="override Antigravity plugin target directory")
    ap.add_argument("--force", action="store_true", help="vendor/agy mode: overwrite existing contracts")
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--repo-setup", choices=("apply", "bootstrap", "all"), nargs="?", const="apply",
                    help="also run scripts/setup_repo.py on the project: apply (default) = PR template + .githooks; "
                         "bootstrap = also git init + develop/base; all = also configure GitHub "
                         "(push, default branch, ruleset)")
    args = ap.parse_args(argv)

    if args.agy:
        agy_target = Path(args.agy_dir).expanduser().resolve() if args.agy_dir else AGY_DEFAULT_DIR
        if args.uninstall:
            if agy_target.exists():
                print(f"{'[dry-run] would remove' if args.dry_run else 'removing'} {agy_target}")
                if not args.dry_run:
                    shutil.rmtree(agy_target)
        else:
            install_agy(agy_target, args.force, args.dry_run)
        return 0

    project = Path(args.project or ".").expanduser().resolve()
    if args.mode == "vendor" and args.scope == "user":
        ap.error("--scope user only applies to --mode plugin")
    if not project.is_dir():
        ap.error(f"not a directory: {project}")
    if project == PKG or PKG in project.parents:
        ap.error("pick a project outside the package folder")

    if args.mode == "plugin":
        settings_path = (Path.home() / ".claude" / "settings.json" if args.scope == "user"
                         else project / ".claude" / "settings.json")
        (uninstall_plugin if args.uninstall else install_plugin)(settings_path, args.dry_run)
    elif args.uninstall:
        uninstall_vendor(project, args.dry_run)
    else:
        install_vendor(project, args.force, args.dry_run)

    if args.repo_setup and not args.uninstall:
        if args.scope == "user":
            ap.error("--repo-setup needs a project, not --scope user")
        import subprocess
        cmd = [sys.executable, str(PKG / "scripts" / "setup_repo.py"), args.repo_setup, str(project)]
        if args.dry_run:
            cmd.append("--dry-run")
        print(f"\nrepo setup: {' '.join(cmd)}")
        subprocess.run(cmd, check=False)

    if not args.uninstall:
        setup = (f'python3 "{(PKG / "scripts" / "setup_profile.py").as_posix()}"' if args.mode == "plugin"
                 else "python3 .claude/hooks/git-guard/scripts/setup_profile.py")
        print("\nNext steps:")
        print("  1. Restart Claude Code in the project (accept the marketplace trust prompt in plugin mode).")
        print(f"  2. From the project root, set who you are:")
        print(f"       single GitHub account (HTTPS + gh):    {setup} init --from-current --transport gh")
        print(f"       SSH with a pinned key:                  {setup} init --from-current --ssh-key <key path>")
        print(f"  3. Check it:                                 {setup} show")
    return 0


if __name__ == "__main__":
    sys.exit(main())
