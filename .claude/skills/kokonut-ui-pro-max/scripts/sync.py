#!/usr/bin/env python3
"""Rebuild the component catalog from a Kokonut UI source checkout.

Usage:
    python sync.py                  # shallow-clones the upstream repo to a temp dir
    python sync.py --repo <path>    # uses an existing checkout

Only reads files from the checkout; nothing in it is executed.
Writes data/catalog.json.
"""

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

UPSTREAM = "https://github.com/kokonut-labs/kokonutui"
SITE = "https://kokonutui.com"
OUT = Path(__file__).resolve().parent.parent / "data" / "catalog.json"

FRONTMATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---", re.S)


def read(path):
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def frontmatter(text):
    match = FRONTMATTER.match(text)
    data = {}
    if not match:
        return data
    for line in match.group(1).split("\n"):
        key, sep, value = line.partition(":")
        if not sep or key != key.strip():
            continue
        value = value.strip()
        if value.startswith("["):
            try:
                data[key] = json.loads(value)
            except json.JSONDecodeError:
                data[key] = [v.strip(" \"'") for v in value.strip("[]").split(",") if v.strip()]
        elif len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            data[key] = value[1:-1]
        else:
            data[key] = value
    return data


def skip_literal(text, i):
    """Return the index after a string or comment starting at i, or i itself."""
    if text.startswith("//", i):
        end = text.find("\n", i)
        return len(text) if end < 0 else end
    if text.startswith("/*", i):
        end = text.find("*/", i + 2)
        return len(text) if end < 0 else end + 2
    if text[i] in "\"'`":
        j = i + 1
        while j < len(text):
            if text[j] == "\\":
                j += 2
                continue
            if text[j] == text[i]:
                return j + 1
            j += 1
        return len(text)
    return i


def balanced(text, start):
    """text[start] is an opening bracket; return the index of its partner."""
    depth, i = 0, start
    while i < len(text):
        j = skip_literal(text, i)
        if j != i:
            i = j
            continue
        if text[i] in "{([":
            depth += 1
        elif text[i] in "})]":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def split_top(body, separators):
    """Split on separators that sit outside every bracket, string and comment."""
    parts, depth, last, i = [], 0, 0, 0
    while i < len(body):
        j = skip_literal(body, i)
        if j != i:
            i = j
            continue
        ch = body[i]
        if ch in "{([<":
            depth += 1
        elif ch in "})]" or (ch == ">" and (i == 0 or body[i - 1] != "=")):
            depth -= 1
        elif ch in separators and depth == 0:
            parts.append(body[last:i])
            last = i + 1
        i += 1
    parts.append(body[last:])
    return [p.strip() for p in parts if p.strip()]


MEMBER = re.compile(
    r"\A(?P<docs>(?:\s*(?:/\*.*?\*/|//[^\n]*))*)\s*(?:readonly\s+)?"
    r"(?P<name>[A-Za-z_]\w*|\"[\w-]+\")(?P<optional>\?)?\s*(?P<rest>[:(].*)\Z",
    re.S,
)


def squash(text):
    return re.sub(r"\s+", " ", text).strip()


def clean_comment(text):
    text = re.sub(r"/\*+|\*+/", " ", text)
    text = re.sub(r"^\s*(\*|//)\s?", "", text, flags=re.M)
    return squash(text)


def members(body):
    found = []
    for chunk in split_top(body, ";"):
        match = MEMBER.match(chunk)
        if not match:
            continue
        rest = match["rest"]
        kind = rest[1:] if rest.startswith(":") else rest
        found.append({
            "name": match["name"].strip('"'),
            "type": squash(kind.lstrip().lstrip("|").strip()),
            "required": not match["optional"],
            "description": clean_comment(match["docs"]),
        })
    return found


def type_body(source, name):
    """Return (members, extends) for an interface or object type alias."""
    match = re.search(rf"\b(interface|type)\s+{re.escape(name)}\b", source)
    if not match:
        return [], []
    brace = source.find("{", match.end())
    if brace < 0:
        return [], []
    head = source[match.end():brace]
    if match[1] == "type" and ";" in head:
        return [], [squash(head.lstrip(" =").split(";")[0])]
    end = balanced(source, brace)
    if end < 0:
        return [], []
    extends = []
    if "extends" in head:
        extends = [squash(h) for h in split_top(head.split("extends", 1)[1], ",")]
    elif match[1] == "type":
        prefix = head.strip().lstrip("=").strip().rstrip("&").strip()
        if prefix:
            extends = [squash(prefix)]
    return members(source[brace + 1:end]), extends


def default_export(source):
    """Return (component name, destructured parameter text, parameter type)."""
    match = re.search(r"export default function\s+(\w+)\s*(?:<[^()]*>)?\(", source)
    if not match:
        named = re.search(r"export default\s+(\w+)\s*;", source)
        if not named:
            return None, "", ""
        name = named[1]
        match = re.search(rf"function\s+({name})\s*(?:<[^()]*>)?\(", source)
        if not match:
            return name, "", ""
    paren = match.end() - 1
    end = balanced(source, paren)
    params = source[paren + 1:end].strip()
    if not params:
        return match[1], "", ""
    if params.startswith("{"):
        close = balanced(params, 0)
        annotation = params[close + 1:].strip().lstrip(":").strip()
        return match[1], params[1:close], annotation
    _, _, annotation = params.partition(":")
    return match[1], "", annotation.strip()


def shown_default(value):
    value = squash(value)
    if re.match(r"(DEMO_|demo[A-Z])", value):
        return "demo data"
    if re.fullmatch(r"[A-Z][A-Z0-9_]+", value):
        return "built-in"
    return value if len(value) <= 48 else value[:47] + "..."


def props_of(source):
    name, destructured, annotation = default_export(source)
    defaults = {}
    for item in split_top(destructured, ","):
        item = clean_leading_comments(item)
        key, sep, value = item.partition("=")
        if sep and not value.startswith(">"):
            defaults[key.split(":")[0].strip()] = shown_default(value)

    props, extends = [], []
    annotation = re.sub(r"\s*=\s*\{\s*\}\s*\Z", "", annotation.rstrip(", \n"))
    if not annotation and name:
        annotation = f"{name}Props"
    for part in split_top(annotation, "&"):
        if part.startswith("{"):
            props += members(part[1:balanced(part, 0)])
        elif re.fullmatch(r"\w+", part):
            own, parents = type_body(source, part)
            if own or parents:
                props += own
                extends += parents
            elif part != f"{name}Props":
                extends.append(part)
        else:
            extends.append(squash(part))
    for prop in props:
        if prop["name"] in defaults:
            prop["default"] = defaults[prop["name"]]
    return name, props, extends


def clean_leading_comments(text):
    return re.sub(r"\A(\s*(/\*.*?\*/|//[^\n]*\n))*\s*", "", text, flags=re.S)


def build(repo):
    registry = json.loads(read(repo / "registry.json"))["items"]
    docs = {
        p.stem: p for p in (repo / "content" / "docs").rglob("*.mdx") if p.stem != "index"
    }
    pro = []
    pro_file = repo / "lib" / "pro-peeks.ts"
    if pro_file.exists():
        pro = re.findall(r'^\s{4}name:\s*"([^"]+)"', read(pro_file), re.M)

    components = []
    for item in registry:
        name = item["name"]
        if item["type"] != "registry:component" or name not in docs or name in pro:
            continue
        meta = frontmatter(read(docs[name]))
        paths = [f["path"] for f in item.get("files", [])]
        sources = {}
        for rel in paths:
            target = (repo / rel).resolve()
            if not target.is_relative_to(repo.resolve()):
                raise SystemExit(f"{name}: file path escapes the checkout: {rel}")
            sources[rel] = read(target)
        main = next(
            (p for p in paths if p.endswith(f"components/kokonutui/{name}.tsx")), paths[0]
        )
        combined = "\n".join(sources.values())
        export, props, extends = props_of(sources[main])
        components.append({
            "name": name,
            "title": meta.get("title", name),
            "category": docs[name].parent.name,
            "description": meta.get("description") or item.get("description", ""),
            "keywords": meta.get("keywords", []),
            "export": export,
            "import_path": "@/" + main.removesuffix(".tsx"),
            "dependencies": item.get("dependencies") or [],
            "registry_dependencies": item.get("registryDependencies") or [],
            "files": paths,
            "next_imports": sorted(set(re.findall(r'from "(next(?:/[\w-]+)?)"', combined))),
            "uses_canvas": "<canvas" in combined,
            # Narrow on purpose: physics "simulation" comments must not match.
            "demo_simulation": bool(re.search(
                r"Demo only|fakes the|fake upload|createVoiceSimulator|Playback is simulated"
                r"|Simulated upload|uploads are simulated", combined
            )),
            "handles_reduced_motion": bool(
                re.search(r"useReducedMotion|reducedMotion=|motion-reduce:|motion-safe:|prefers-reduced-motion", combined)
            ),
            "has_dark_mode": "dark:" in combined,
            "source_lines": combined.count("\n"),
            "props": props,
            "props_extend": extends,
            "docs_url": f"{SITE}/docs/{docs[name].parent.name}/{name}",
        })

    try:
        commit = subprocess.run(
            ["git", "-C", str(repo), "log", "-1", "--format=%H %cs"],
            capture_output=True, text=True, check=True,
        ).stdout.split()
    except (OSError, subprocess.CalledProcessError):
        commit = []
    return {
        "source": UPSTREAM,
        "commit": commit[0] if commit else None,
        "commit_date": commit[1] if len(commit) > 1 else None,
        "license": "MIT (c) kokonutUI",
        "count": len(components),
        "pro_only": sorted(pro),
        "components": sorted(components, key=lambda c: (c["category"], c["name"])),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", help="existing Kokonut UI checkout")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        if args.repo:
            repo = Path(args.repo)
        else:
            repo = Path(tmp) / "kokonutui"
            subprocess.run(["git", "clone", "--depth", "1", "-q", UPSTREAM, str(repo)], check=True)
        catalog = build(repo)

    if not catalog["components"]:
        sys.exit("No components found; the upstream layout may have changed. catalog.json left as is.")
    old = set()
    if OUT.exists():
        old = {c["name"] for c in json.loads(OUT.read_text(encoding="utf-8"))["components"]}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(catalog, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    new = {c["name"] for c in catalog["components"]}
    print(f"Wrote {OUT} with {catalog['count']} components (commit {catalog['commit']}).")
    if old:
        print(f"Added: {sorted(new - old) or 'none'}")
        print(f"Removed: {sorted(old - new) or 'none'}")
        print("Run validate.py to check recipes still point at real components.")


if __name__ == "__main__":
    main()
