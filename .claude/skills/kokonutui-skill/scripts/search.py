#!/usr/bin/env python3
"""Offline search over the Kokonut UI catalog. Standard library only.

Usage:
    python search.py "hold to confirm delete"          # find components
    python search.py "chat input" --category ai -n 8
    python search.py --show ai-prompt hold-button      # props, deps, warnings
    python search.py "saas landing page" --plan        # page recipe + install command
    python search.py "dark mode" --rules               # integration guidelines
    python search.py --list [--category ai]
Add --json for machine-readable output and --pm npm|pnpm|bun|yarn for the install runner.
"""

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"

RUNNERS = {"npm": "npx", "pnpm": "pnpm dlx", "bun": "bunx --bun", "yarn": "yarn dlx"}

STOPWORDS = set(
    "a an and are as at be build by can component components create for from i in is it its "
    "kokonut kokonutui make me my need of on or page that the this to ui use want with".split()
)

# Query word -> extra words that the upstream docs use for the same idea.
SYNONYMS = {
    "chatbot": ["chat", "assistant"],
    "llm": ["ai", "model"],
    "delete": ["destructive", "confirm"],
    "remove": ["destructive", "delete"],
    "modal": ["popover", "drawer", "sheet"],
    "dialog": ["popover", "drawer", "sheet"],
    "otp": ["otp"],
    "notification": ["toast", "alert"],
    "snackbar": ["toast"],
    "spinner": ["loader", "loading"],
    "cmdk": ["command", "palette"],
    "searchbar": ["search", "command"],
    "navbar": ["navigation", "nav"],
    "menu": ["dropdown"],
    "theme": ["dark", "light"],
    "datepicker": ["date", "range", "picker"],
    "calendar": ["date", "schedule", "booking"],
    "stats": ["metric", "kpi"],
    "analytics": ["metric", "kpi"],
    "shimmer": ["loading", "text"],
    "thinking": ["loading", "reasoning"],
}

# A single weak word match is noise, so results below this score are dropped.
MIN_SCORE = 2.0


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def stem(word):
    for suffix in ("ings", "ing", "ies", "es", "ed", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)] + ("y" if suffix == "ies" else "")
            break
    return word[:-1] if len(word) > 3 and word.endswith("e") else word


def tokens(text):
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(text))
    return [stem(w) for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOPWORDS]


def query_terms(query):
    """Return {term: weight}; synonyms count for less than the user's own words."""
    terms = {}
    for word in re.findall(r"[a-z0-9]+", query.lower()):
        if word in STOPWORDS:
            continue
        terms[stem(word)] = 1.0
        for extra in SYNONYMS.get(word, []):
            terms.setdefault(stem(extra), 0.4)
    return terms


def rank(rows, fields, query):
    """BM25 over weighted fields. Returns [(score, matched terms, row)]."""
    docs = []
    for row in rows:
        counts = Counter()
        for field, weight in fields.items():
            value = row.get(field) or ""
            if isinstance(value, list):
                value = " ".join(map(str, value))
            for token in tokens(value):
                counts[token] += weight
        docs.append(counts)
    terms = query_terms(query)
    if not docs or not terms:
        return []
    average = sum(sum(d.values()) for d in docs) / len(docs) or 1
    results = []
    for row, doc in zip(rows, docs):
        length, score, matched = sum(doc.values()), 0.0, []
        for term, weight in terms.items():
            frequency = doc.get(term, 0)
            if not frequency:
                continue
            containing = sum(1 for d in docs if term in d)
            idf = math.log(1 + (len(docs) - containing + 0.5) / (containing + 0.5))
            score += weight * idf * frequency * 2.5 / (frequency + 1.5 * (0.25 + 0.75 * length / average))
            if weight == 1.0:
                matched.append(term)
        if score >= MIN_SCORE:
            results.append((score, matched, row))
    return sorted(results, key=lambda r: (-r[0], r[2].get("name", r[2].get("id", ""))))


COMPONENT_FIELDS = {"name": 4, "title": 4, "keywords": 3, "description": 1, "category": 1}
RECIPE_FIELDS = {"title": 3, "id": 3, "keywords": 3}
RULE_FIELDS = {"title": 3, "keywords": 3, "category": 2, "do": 1, "dont": 1}


def find_gaps(query):
    """Needs the free registry does not cover, matched on whole phrases."""
    asked = set(tokens(query))
    return [g for g in load("gaps.json") if any(set(tokens(p)) <= asked for p in g["phrases"])]


def flags(component):
    notes = []
    if component["next_imports"]:
        notes.append("imports " + ", ".join(component["next_imports"]))
    if component["uses_canvas"]:
        notes.append("canvas")
    if component["demo_simulation"]:
        notes.append("demo-simulation: wire real handlers")
    if not component["handles_reduced_motion"]:
        notes.append("no-reduced-motion-handling detected")
    if not component["has_dark_mode"]:
        notes.append("no dark: classes")
    return notes


def install_command(names, pm):
    return f"{RUNNERS[pm]} shadcn@latest add " + " ".join(f"@kokonutui/{n}" for n in names)


def brief(component):
    lines = [
        f"### {component['name']}  ({component['title']} | {component['category']})",
        component["description"],
    ]
    if flags(component):
        lines.append("Flags: " + "; ".join(flags(component)))
    return "\n".join(lines)


def detail(component, pm):
    lines = [brief(component), "", f"Install: {install_command([component['name']], pm)}"]
    lines.append(f"Import:  import {component['export']} from \"{component['import_path']}\";")
    lines.append(f"npm: {', '.join(component['dependencies']) or 'none listed'}")
    lines.append(f"Registry deps: {', '.join(component['registry_dependencies']) or 'none'}")
    lines.append(f"Files: {', '.join(component['files'])} ({component['source_lines']} lines)")
    lines.append(f"Docs: {component['docs_url']}")
    if component["props"]:
        lines.append("\nProps:")
        for prop in component["props"]:
            line = f"- {prop['name']}{'' if prop['required'] else '?'}: {prop['type']}"
            if "default" in prop:
                line += f" = {prop['default']}"
            if prop["description"]:
                line += f"  // {prop['description']}"
            lines.append(line)
    else:
        lines.append("\nProps: none found. Expect to edit the installed file to change its content.")
    if component["props_extend"]:
        lines.append("Also extends: " + ", ".join(component["props_extend"]))
    return "\n".join(lines)


def plan_text(recipe, by_name, pm):
    lines = [f"## Recipe: {recipe['title']} ({recipe['id']})", ""]
    core = []
    for section in recipe["sections"]:
        pick = ", ".join(section["pick"])
        lines.append(f"- **{section['slot']}**: {pick}. {section['why']}")
        if section["alternatives"]:
            lines.append(f"  Alternatives: {', '.join(section['alternatives'])}")
        core += [n for n in section["pick"] if n not in core]
    lines.append(f"\nOptional: {', '.join(recipe['optional'])}")
    lines.append("\nAvoid:")
    lines += [f"- {item}" for item in recipe["avoid"]]
    warnings = [f"- {n}: {'; '.join(flags(by_name[n]))}" for n in core if flags(by_name[n])]
    if warnings:
        lines.append("\nWarnings for the primary picks:")
        lines += warnings
    lines.append("\nThis is a menu, not a shopping list. Keep only the slots the product needs, then install those:")
    lines.append(install_command(core, pm))
    return "\n".join(lines)


def rule_text(rule):
    return (
        f"### [{rule['severity'].upper()}] {rule['title']}  ({rule['id']}, source: {rule['origin']})\n"
        f"Do: {rule['do']}\nDon't: {rule['dont']}"
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("query", nargs="?", default="")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--show", nargs="+", metavar="NAME")
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--rules", action="store_true")
    mode.add_argument("--list", action="store_true")
    parser.add_argument("--category")
    parser.add_argument("-n", "--max-results", type=int, default=5)
    parser.add_argument("--pm", choices=RUNNERS, default="npm")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    catalog = load("catalog.json")
    components = catalog["components"]
    by_name = {c["name"]: c for c in components}
    categories = sorted({c["category"] for c in components})
    if args.category:
        if args.category not in categories:
            parser.error(f"unknown category '{args.category}'. Choose from: {', '.join(categories)}")
        components = [c for c in components if c["category"] == args.category]

    def emit(data, text):
        print(json.dumps(data, indent=2, ensure_ascii=False) if args.json else text)

    if args.show:
        missing = [n for n in args.show if n not in by_name]
        for name in missing:
            if name in catalog["pro_only"]:
                print(f"'{name}' is a Kokonut UI Pro (paid) component; it is not in the free registry.", file=sys.stderr)
            else:
                close = [r[2]["name"] for r in rank(components, COMPONENT_FIELDS, name.replace("-", " "))[:3]]
                print(f"No component '{name}'." + (f" Closest: {', '.join(close)}" if close else ""), file=sys.stderr)
        found = [by_name[n] for n in args.show if n in by_name]
        if found:
            emit(found, "\n\n".join(detail(c, args.pm) for c in found))
        return 1 if missing else 0

    if args.list:
        emit(components, "\n".join(f"{c['category']:<12} {c['name']:<24} {c['title']}" for c in components))
        return 0

    if not args.query.strip():
        parser.error("a query is required (or use --show / --list)")

    if args.plan:
        hits = rank(load("recipes.json"), RECIPE_FIELDS, args.query)
        if not hits:
            ids = ", ".join(r["id"] for r in load("recipes.json"))
            print(f"No recipe matches '{args.query}'. Available: {ids}. Otherwise search components slot by slot.")
            return 2
        recipe = hits[0][2]
        text = plan_text(recipe, by_name, args.pm)
        if len(hits) > 1:
            text += f"\n\nOther possible recipes: {', '.join(h[2]['id'] for h in hits[1:4])}"
        emit(recipe, text)
        return 0

    if args.rules:
        hits = rank(load("guidelines.json"), RULE_FIELDS, args.query)[: args.max_results]
        if not hits:
            print(f"No guideline matches '{args.query}'.")
            return 2
        emit([h[2] for h in hits], "\n\n".join(rule_text(h[2]) for h in hits))
        return 0

    gaps = find_gaps(args.query)
    if gaps:
        stream = sys.stderr if args.json else sys.stdout
        for gap in gaps:
            print(f"NOT IN KOKONUT UI: {gap['need']}. Use instead: {gap['instead']}.", file=stream)
        print("Anything listed below is only a loose word match.\n", file=stream)

    hits = rank(components, COMPONENT_FIELDS, args.query)[: args.max_results]
    if not hits:
        print(f"No Kokonut UI component matches '{args.query}'. Try other words once; if still empty, say so and build it without Kokonut UI.")
        return 2
    asked = [t for t, w in query_terms(args.query).items() if w == 1.0]
    blocks = []
    for _, matched, row in hits:
        weak = not matched or (len(asked) > 1 and len(matched) * 2 <= len(asked))
        words = f": {', '.join(matched)}" if matched else " (synonym only)"
        blocks.append(
            f"{brief(row)}\nMatched {len(matched)}/{len(asked)} query words{words}"
            + (" (WEAK match)" if weak else "")
        )
    emit([h[2] for h in hits], "\n\n".join(blocks) + "\n\nNext: confirm fit with --show <name> before installing.")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
