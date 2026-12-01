#!/usr/bin/env python3
"""Copy the skill into a project or your home folder.

Usage:
    python install.py --ai claude --project "path/to/app"
    python install.py --ai claude --global
Add --force to replace an existing copy.
"""

import argparse
import shutil
import sys
from pathlib import Path

NAME = "kokonut-ui-pro-max"
SOURCE = Path(__file__).resolve().parent / ".claude" / "skills" / NAME
# (project folder, home folder)
TARGETS = {
    "claude": (".claude/skills", ".claude/skills"),
    "cursor": (".cursor/skills", ".cursor/skills"),
    "codex": (".agents/skills", ".agents/skills"),
    "gemini": (".gemini/skills", ".gemini/skills"),
    "copilot": (".github/skills", ".copilot/skills"),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ai", choices=TARGETS, default="claude")
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument("--project", help="project folder to install into")
    where.add_argument("--global", dest="home", action="store_true", help="install for all your projects")
    parser.add_argument("--force", action="store_true", help="replace an existing copy")
    args = parser.parse_args()

    project_dir, home_dir = TARGETS[args.ai]
    if args.home:
        base = Path.home() / home_dir
    else:
        root = Path(args.project).resolve()
        if not root.is_dir():
            sys.exit(f"Not a folder: {root}")
        base = root / project_dir
    target = base / NAME
    if target.resolve() == SOURCE.resolve():
        sys.exit("The skill is already at that location.")
    if target.exists():
        if not args.force:
            sys.exit(f"{target} already exists. Use --force to replace it.")
        if not (target / "SKILL.md").is_file():
            sys.exit(f"{target} does not look like a skill folder, so it was not removed.")
        shutil.rmtree(target)
    shutil.copytree(SOURCE, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    print(f"Installed to {target}\nRestart your AI assistant, then ask it for UI work using Kokonut UI.")


if __name__ == "__main__":
    main()
