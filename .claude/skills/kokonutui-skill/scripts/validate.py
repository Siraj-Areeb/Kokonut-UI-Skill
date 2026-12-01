#!/usr/bin/env python3
"""Check that the skill's data files are consistent. Exit code 1 on any problem."""

import json
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
SEVERITIES = {"critical", "high", "medium"}
ORIGINS = {"upstream", "skill"}


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def duplicates(values):
    return sorted({v for v in values if values.count(v) > 1})


def problems():
    found = []
    catalog = load("catalog.json")
    names = [c["name"] for c in catalog["components"]]
    if catalog["count"] != len(names):
        found.append(f"catalog count {catalog['count']} != {len(names)}")
    found += [f"duplicate component {n}" for n in duplicates(names)]
    found += [f"Pro component in free catalog: {n}" for n in set(names) & set(catalog["pro_only"])]
    for component in catalog["components"]:
        for field in ("name", "title", "category", "description", "export", "import_path", "files"):
            if not component.get(field):
                found.append(f"{component.get('name')}: empty {field}")

    recipes = load("recipes.json")
    found += [f"duplicate recipe {n}" for n in duplicates([r["id"] for r in recipes])]
    for recipe in recipes:
        used = list(recipe["optional"])
        for section in recipe["sections"]:
            if not section["pick"]:
                found.append(f"recipe {recipe['id']}: slot {section['slot']} has no pick")
            used += section["pick"] + section["alternatives"]
        found += [f"recipe {recipe['id']}: unknown component {n}" for n in sorted(set(used) - set(names))]

    rules = load("guidelines.json")
    found += [f"duplicate guideline {n}" for n in duplicates([r["id"] for r in rules])]
    for rule in rules:
        if rule["severity"] not in SEVERITIES or rule["origin"] not in ORIGINS:
            found.append(f"guideline {rule['id']}: bad severity or origin")

    for gap in load("gaps.json"):
        if not (gap.get("phrases") and gap.get("need") and gap.get("instead")):
            found.append(f"incomplete gap entry: {gap}")
    return found


if __name__ == "__main__":
    issues = problems()
    for issue in issues:
        print(f"- {issue}")
    print(f"{len(issues)} problem(s) found." if issues else "Data is consistent.")
    sys.exit(1 if issues else 0)
