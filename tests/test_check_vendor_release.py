"""CLI and import tests for the vendor release gate."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))

import check_vendor_release as release  # noqa: E402


class TestVendorRelease(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.doc = self.root / "r004-request.md"
        self.doc.write_text("Please quote 10 hardened guide pins.\n", encoding="utf-8")

    def run_cli(self, *args, expected=0):
        result = subprocess.run([sys.executable, str(TOOLS / "check_vendor_release.py"), *args],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result.stdout

    def test_clean_vendor_doc(self) -> None:
        self.assertIn("PASS", self.run_cli(self.doc))
        self.assertEqual(json.loads(self.run_cli("--json", self.doc)), {"verdict": "PASS", "findings": []})

    def test_default_categories_with_file_and_line(self) -> None:
        manifest = self.root / "parts.yaml"
        manifest.write_text("count: 10\nprice: $12.50\ncontact: sales+rfq@example.org\n"
                            "source: /home/operator/parts\nlabel: INTERNAL_ONLY\n", encoding="utf-8")
        output = self.run_cli(self.doc, manifest, expected=1)
        for line, category in enumerate(("currency_amount", "email_address", "private_local_path",
                                         "internal_marker"), 2):
            self.assertIn(f"{manifest}:{line}: {category}", output)
        self.assertNotIn("sales+rfq", output)
        self.assertNotIn("$12.50", output)
        report = json.loads(self.run_cli("--json", self.doc, manifest, expected=1))
        self.assertEqual(report["verdict"], "HOLD")
        self.assertEqual(len(report["findings"]), 4)
        self.assertEqual(report["findings"][1], {"category": "email_address", "file": str(manifest), "line": 3})

    def test_currency_codes_paths_and_markers(self) -> None:
        for category, examples in {
            "currency_amount": ["USD1", "EUR 5", "GBP 3", "CNY 12"],
            "private_local_path": ["/Users/operator/parts", r"C:\Users\operator\parts",
                                   json.dumps({"path": r"C:\Users\operator\parts"})],
            "internal_marker": ["internal only", "internal-only", "commercial-references", "docs/commercial",
                                "negotiation anchor", "cost benchmark"],
        }.items():
            for example in examples:
                with self.subTest(example=example):
                    self.doc.write_text(example, encoding="utf-8")
                    self.assertEqual([f["category"] for f in release.scan_file(self.doc)], [category])

    def test_custom_rules_and_scoped_exceptions(self) -> None:
        self.doc.write_text("fixture.a fixtureXa\nprivate-32\n", encoding="utf-8")
        args = [self.doc, "--forbid-term", "Fixture.A", "--forbid-regex", r"private-\d+"]
        output = self.run_cli(*args, expected=1)
        self.assertIn(f"{self.doc}:1: forbidden_term", output)
        self.assertIn(f"{self.doc}:2: forbidden_regex", output)
        self.run_cli(*args, "--allow-pattern", r"fixture\.a", "--allow-pattern", "private-32")
        self.doc.write_text("public@example.org other@example.org", encoding="utf-8")
        self.run_cli(self.doc, "--allow-pattern", r"public@example\.org", expected=1)
        self.doc.write_text("$12.50", encoding="utf-8")
        self.run_cli(self.doc, "--allow-pattern", r"\$12", expected=1)

    def test_json_policy_extends_and_overrides_defaults(self) -> None:
        policy = self.root / "policy.json"
        policy.write_text(json.dumps({
            "patterns": {"currency_amount": None, "project_tag": "limited-[0-9]+"},
            "forbid_terms": ["test lot"], "forbid_regex": [r"budget\s+\d+"],
            "allow_patterns": [r"public@example\.org"],
        }), encoding="utf-8")
        self.doc.write_text("USD 10\nlimited-1\ntest lot\nbudget 4\npublic@example.org\ninternal-only\n",
                            encoding="utf-8")
        report = json.loads(self.run_cli("--json", "--policy", policy, self.doc, expected=1))
        self.assertEqual([(f["line"], f["category"]) for f in report["findings"]],
                         [(2, "project_tag"), (3, "forbidden_term"), (4, "forbidden_regex"),
                          (6, "internal_marker")])

    def test_colocation_and_opt_out(self) -> None:
        (self.root / "r0040-internal.md").touch()
        (self.root / "r004-parts.json").touch()
        (self.root / "r004-pricing").mkdir()
        self.run_cli(self.doc)
        sibling = self.root / "r004-PRICING.md"
        sibling.touch()
        report = json.loads(self.run_cli("--json", self.doc, expected=1))
        self.assertEqual(report["findings"], [{"category": "colocation_hazard", "file": str(self.doc),
                                               "line": None, "sibling": str(sibling)}])
        self.run_cli("--no-colocation-check", self.doc)
        self.doc.write_text("cost benchmark", encoding="utf-8")
        self.assertIn("internal_marker", self.run_cli("--no-colocation-check", self.doc, expected=1))

    def test_multi_token_prefix_and_sibling_markers(self) -> None:
        doc = self.root / "die-a-spec.json"
        doc.write_text("{}", encoding="utf-8")
        for marker in ("internal", "strategy", "confidential", "restricted", "quotes"):
            (self.root / f"die-a-{marker}.md").touch()
        self.assertEqual(len(release.scan_file(doc)), 5)

    def test_bad_arguments_and_missing_files(self) -> None:
        self.run_cli(expected=2)
        self.run_cli(self.root / "missing.json", expected=2)
        self.run_cli(self.doc, "--forbid-regex", "[", expected=2)
        policy = self.root / "policy.json"
        for invalid in ("{", "null", '{"forbid_terms":"text"}', '{"unknown":[]}'):
            policy.write_text(invalid, encoding="utf-8")
            self.run_cli(self.doc, "--policy", policy, expected=2)


if __name__ == "__main__":
    unittest.main()
