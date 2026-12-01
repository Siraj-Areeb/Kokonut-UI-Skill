"""Run from the repository root: python -m unittest discover -s tests -v"""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent / ".claude" / "skills" / "kokonut-ui-pro-max"
sys.path.insert(0, str(SKILL / "scripts"))

import doctor  # noqa: E402
import search  # noqa: E402
import sync  # noqa: E402
import validate  # noqa: E402


def run(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = search.main(list(args))
    return code, out.getvalue()


class DataTests(unittest.TestCase):
    def test_data_is_consistent(self):
        self.assertEqual(validate.problems(), [])


class SearchTests(unittest.TestCase):
    def top(self, query, count=3):
        rows = search.load("catalog.json")["components"]
        return [r[2]["name"] for r in search.rank(rows, search.COMPONENT_FIELDS, query)[:count]]

    def test_relevance(self):
        cases = {
            "hold to confirm delete": "hold-button",
            "pick seats cinema": "seat-map",
            "command palette": "action-search-bar",
            "dark mode toggle": "switch-button",
            "date range picker": "stay-picker",
            "agent asks permission before running tool": "ai-tool-approval",
            "kpi revenue card": "metric-card",
        }
        for query, expected in cases.items():
            with self.subTest(query=query):
                self.assertEqual(self.top(query, 1), [expected])

    def test_recipes(self):
        for query, expected in {
            "AI chatbot": "ai-chat",
            "coding agent dashboard": "coding-agent",
            "SaaS landing page": "saas-landing",
            "movie ticket booking": "booking",
            "food delivery checkout": "checkout",
        }.items():
            with self.subTest(query=query):
                self.assertIn(f"({expected})", run(query, "--plan")[1])

    def test_unmatched_recipe_is_not_invented(self):
        for query in ("hospital management", "portfolio website"):
            code, text = run(query, "--plan")
            self.assertEqual(code, 2)
            self.assertIn("No recipe matches", text)

    def test_gaps_are_announced(self):
        for query in ("data table", "pricing table", "otp input", "modal dialog"):
            with self.subTest(query=query):
                self.assertIn("NOT IN KOKONUT UI", run(query)[1])
        self.assertNotIn("NOT IN KOKONUT UI", run("hold to confirm delete")[1])

    def test_nonsense_returns_nothing(self):
        self.assertEqual(run("zzqx blorp")[0], 2)

    def test_pro_and_unknown_names_are_rejected(self):
        code, text = run("--show", "pay-button")
        self.assertEqual(code, 1)
        self.assertIn("Pro (paid)", text)
        self.assertEqual(run("--show", "not-a-thing")[0], 1)

    def test_show_uses_package_manager(self):
        _, text = run("--show", "hold-button", "--pm", "pnpm")
        self.assertIn("pnpm dlx shadcn@latest add @kokonutui/hold-button", text)
        self.assertIn("onHoldComplete", text)

    def test_json_stays_parseable_with_gap_notice(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            search.main(["modal dialog", "--json"])
        self.assertIsInstance(json.loads(out.getvalue()), list)
        self.assertIn("NOT IN KOKONUT UI", err.getvalue())


class ParserTests(unittest.TestCase):
    def test_props_with_defaults_comments_and_empty_object_default(self):
        source = '''
interface DemoProps extends Base {
  /** Label, with a ; semicolon. */
  label?: string;
  onDone: (value: { a: string; b: number }) => void;
}
export default function Demo({
  label = "Hi, there",
  onDone,
}: DemoProps = {}) {}
'''
        name, props, extends = sync.props_of(source)
        self.assertEqual(name, "Demo")
        self.assertEqual([p["name"] for p in props], ["label", "onDone"])
        self.assertEqual(props[0]["default"], '"Hi, there"')
        self.assertEqual(props[0]["description"], "Label, with a ; semicolon.")
        self.assertTrue(props[1]["required"])
        self.assertEqual(extends, ["Base"])


class DoctorTests(unittest.TestCase):
    def project(self, files):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for name, content in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(content, encoding="utf-8")
        return root

    def test_ready_project(self):
        root = self.project({
            "package.json": json.dumps({"dependencies": {"react": "^19.0.0", "next": "16.0.0"},
                                        "devDependencies": {"tailwindcss": "^4"}}),
            "components.json": json.dumps({"registries": {"@kokonutui": doctor.REGISTRY_URL}}),
            "src/lib/utils.ts": "export function cn() {}",
            "pnpm-lock.yaml": "",
        })
        report = doctor.check(root)
        self.assertTrue(report["ready"])
        self.assertEqual(report["package_manager"], "pnpm")
        self.assertEqual({r["status"] for r in report["checks"]}, {"ok"})

    def test_old_versions_block(self):
        root = self.project({
            "package.json": json.dumps({"dependencies": {"react": "^18.2.0", "tailwindcss": "~3.4.1"}}),
        })
        report = doctor.check(root)
        self.assertFalse(report["ready"])
        failed = {r["check"] for r in report["checks"] if r["status"] == "fail"}
        self.assertEqual(failed, {"react", "tailwindcss", "components.json"})

    def test_unreadable_version_warns(self):
        root = self.project({"package.json": json.dumps({"dependencies": {"react": "catalog:"}})})
        statuses = {r["check"]: r["status"] for r in doctor.check(root)["checks"]}
        self.assertEqual(statuses["react"], "warn")

    def test_missing_package_json(self):
        self.assertIsNone(doctor.check(self.project({})))


if __name__ == "__main__":
    unittest.main()
