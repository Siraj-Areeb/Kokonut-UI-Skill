#!/usr/bin/env python3
"""Check whether a project is ready for Kokonut UI. Read-only.

Usage: python doctor.py [project-dir]     (add --json for machine-readable output)
Exit code: 0 ready, 1 something blocks installing, 2 no package.json.
"""

import argparse
import json
import re
import sys
from pathlib import Path

REGISTRY_URL = "https://kokonutui.com/r/{name}.json"
LOCKFILES = [("bun.lock", "bun"), ("bun.lockb", "bun"), ("pnpm-lock.yaml", "pnpm"),
             ("yarn.lock", "yarn"), ("package-lock.json", "npm")]


def read_json(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def major(spec):
    """First version number in a range; None for tags, workspace or catalog specs."""
    match = re.match(r"\s*(?:npm:[^@]+@)?[\^~>=<v\s]*(\d+)", spec or "")
    return int(match[1]) if match else None


def package_manager(root):
    for folder in [root, *root.parents]:
        for filename, manager in LOCKFILES:
            if (folder / filename).exists():
                return manager
        if (folder / ".git").exists():
            break
    return "npm"


def check(root):
    package = read_json(root / "package.json")
    if package is None:
        return None
    deps = {**(package.get("dependencies") or {}), **(package.get("devDependencies") or {})}
    results = []

    def add(status, label, detail):
        results.append({"status": status, "check": label, "detail": detail})

    for name, needed in (("react", 19), ("tailwindcss", 4)):
        spec = deps.get(name)
        version = major(spec)
        if spec is None:
            add("fail", name, f"not in package.json; v{needed} is required")
        elif version is None:
            add("warn", name, f"version '{spec}' cannot be read; confirm it is v{needed} or newer")
        elif version < needed:
            add("fail", name, f"{spec} found; v{needed} is required. Ask before upgrading.")
        else:
            add("ok", name, spec)

    framework = "next" if "next" in deps else "vite" if "vite" in deps else "other"
    if framework == "next":
        add("ok", "framework", f"Next.js {deps['next']}")
    else:
        add("warn", "framework", f"{framework}: adapt components that import from next/*")

    config = read_json(root / "components.json")
    if config is None:
        add("fail", "components.json", "missing or invalid; run: shadcn@latest init")
    else:
        add("ok", "components.json", "present")
        url = (config.get("registries") or {}).get("@kokonutui")
        if isinstance(url, dict):
            url = url.get("url")
        if url == REGISTRY_URL:
            add("ok", "registry", "@kokonutui configured")
        elif url:
            add("warn", "registry", f"@kokonutui points to {url}, expected {REGISTRY_URL}. Check with the user.")
        else:
            add("warn", "registry", f'add "@kokonutui": "{REGISTRY_URL}" or install from full URLs')

    utils = [p for p in (root / "lib/utils.ts", root / "src/lib/utils.ts") if p.is_file()]
    if any(re.search(r"\bcn\b", p.read_text(encoding="utf-8", errors="replace")) for p in utils):
        add("ok", "cn helper", utils[0].relative_to(root).as_posix())
    else:
        add("warn", "cn helper", "not found at (src/)lib/utils.ts; check the utils alias in components.json, "
            "else add https://kokonutui.com/r/utils.json")

    installed = sorted({p.stem for base in ("components/kokonutui", "src/components/kokonutui")
                        for p in (root / base).glob("*.tsx")})
    return {
        "project": str(root),
        "framework": framework,
        "package_manager": package_manager(root),
        "ready": not any(r["status"] == "fail" for r in results),
        "checks": results,
        "installed_components": installed,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project", nargs="?", default=".")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = Path(args.project).resolve()
    report = check(root)
    if report is None:
        print(f"No readable package.json in {root}. Point at the app folder (in a monorepo, the workspace).")
        return 2
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for row in report["checks"]:
            print(f"[{row['status'].upper():<4}] {row['check']}: {row['detail']}")
        print(f"\nPackage manager: {report['package_manager']} (pass --pm {report['package_manager']} to search.py)")
        print(f"Already installed: {', '.join(report['installed_components']) or 'none'}")
        print("Result: ready" if report["ready"] else "Result: blocked, fix the FAIL rows first")
    return 0 if report["ready"] else 1


if __name__ == "__main__":
    sys.exit(main())
