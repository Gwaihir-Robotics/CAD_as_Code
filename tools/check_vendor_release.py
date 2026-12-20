#!/usr/bin/env python3
"""Check vendor-facing UTF-8 files and neighboring filenames before release.

    python3 tools/check_vendor_release.py --json request.md parts.json
    python3 tools/check_vendor_release.py --policy release-policy.json request.md

Optional JSON policy (all keys optional, regular expressions ignore case):
    {
      "patterns": {"private_tag": "staff-only", "currency_amount": null},
      "forbid_terms": ["prototype budget"],
      "forbid_regex": ["private-[0-9]+"],
      "allow_patterns": ["public@example[.]org"]
    }

Each patterns entry adds or replaces a category. Null disables that category.
CLI exceptions and additions extend the policy lists. An allowed match must
cover the entire forbidden match and never exempts a neighboring file.
Reports identify locations without reproducing sensitive lines.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
from typing import Any, NamedTuple

DEFAULT_PATTERNS = {
    "currency_amount": r"(?:[$€£¥]|\b(?:USD|EUR|GBP|CNY))\s?[0-9]+(?:[.,][0-9]+)*",
    "email_address": r"(?<![\w.+%-])[\w.+%-]+@[\w.-]+\.[a-z]{2,}\b",
    # Match both plain Windows paths and the doubled backslashes in JSON.
    "private_local_path": r"/Users/|[A-Z]:\\+Users\\+|/home/[a-z]",
    "internal_marker": (r"\b(?:internal[-_ ]only|commercial-references|docs/commercial|"
                        r"negotiation anchor|cost benchmark)\b"),
}
INTERNAL_FILENAME = re.compile(r"internal|pricing|strategy|confidential|restricted|quotes", re.I)


class Rules(NamedTuple):
    forbidden: list[tuple[str, re.Pattern[str]]]
    allowed: list[re.Pattern[str]]


def compile_rules(policy: dict[str, Any], *, forbid_terms=(), forbid_regex=(),
                  allow_patterns=()) -> Rules:
    """Merge JSON policy and CLI additions, rejecting typos instead of silently skipping rules."""
    if not isinstance(policy, dict):
        raise ValueError("Policy must be a JSON object")
    unknown = policy.keys() - {"patterns", "forbid_terms", "forbid_regex", "allow_patterns"}
    if unknown:
        raise ValueError(f"Unknown policy keys: {sorted(unknown)}")
    overrides = policy.get("patterns", {})
    if not isinstance(overrides, dict):
        raise ValueError("patterns must map categories to regex strings or null")

    def combined(key, extra):
        entries = policy.get(key, [])
        if not isinstance(entries, list):
            raise ValueError(f"{key} must be a list")
        for entry in [*entries, *extra]:
            if not isinstance(entry, str) or not entry:
                raise ValueError(f"{key} requires nonempty strings")
            yield entry

    forbidden = []
    for category, pattern in {**DEFAULT_PATTERNS, **overrides}.items():
        if pattern is not None:
            if not isinstance(pattern, str) or not pattern or not category:
                raise ValueError("Expected a nonempty category and regex string")
            forbidden.append((category, re.compile(pattern, re.I)))
    for term in combined("forbid_terms", forbid_terms):
        forbidden.append(("forbidden_term", re.compile(re.escape(term), re.I)))
    for pattern in combined("forbid_regex", forbid_regex):
        forbidden.append(("forbidden_regex", re.compile(pattern, re.I)))
    allowed = [re.compile(pattern, re.I) for pattern in combined("allow_patterns", allow_patterns)]
    return Rules(forbidden, allowed)


def scan_file(path: Path, rules: Rules | None = None, *, check_colocation: bool = True) -> list[dict]:
    """Report one finding per category and line, plus one per hazardous sibling."""
    if rules is None:
        rules = compile_rules({})
    findings = []
    with path.open(encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            allowed = [m.span() for regex in rules.allowed for m in regex.finditer(line)]
            reported = set()
            for category, regex in rules.forbidden:
                if category in reported:
                    continue
                for match in regex.finditer(line):
                    if any(start <= match.start() and match.end() <= end for start, end in allowed):
                        continue
                    findings.append({"file": str(path), "line": number, "category": category})
                    reported.add(category)
                    break

    # Use a whole leading token so e.g. r004-* cannot also match r0040-*.
    prefix = re.match(r"[^-_]{2,}[-_]", path.name)
    if check_colocation and prefix:
        for sibling in sorted(path.parent.iterdir()):
            if (sibling != path and sibling.name.casefold().startswith(prefix[0].casefold())
                    and INTERNAL_FILENAME.search(sibling.name) and sibling.is_file()):
                findings.append({"file": str(path), "line": None, "category": "colocation_hazard",
                                 "sibling": str(sibling)})
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan vendor-facing files for confidential content and risky siblings.")
    parser.add_argument("files", type=Path, nargs="+", help="UTF-8 files to scan.")
    parser.add_argument("--policy", type=Path, help="JSON policy (see module docstring for format).")
    parser.add_argument("--forbid-term", action="append", default=[], help="Flag a literal term (repeatable).")
    parser.add_argument("--forbid-regex", action="append", default=[], help="Flag a regular expression (repeatable).")
    parser.add_argument("--allow-pattern", action="append", default=[], help="Allow text covered by a regex (repeatable).")
    parser.add_argument("--no-colocation-check", action="store_true", help="Skip sibling filename checks.")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit a JSON report.")
    args = parser.parse_args(argv)

    try:
        policy = json.loads(args.policy.read_text(encoding="utf-8")) if args.policy else {}
        rules = compile_rules(policy, forbid_terms=args.forbid_term, forbid_regex=args.forbid_regex,
                              allow_patterns=args.allow_pattern)
        findings = []
        for path in args.files:
            findings.extend(scan_file(path, rules, check_colocation=not args.no_colocation_check))
    except (OSError, ValueError, re.error) as exc:
        parser.error(str(exc))

    verdict = "HOLD" if findings else "PASS"
    if args.as_json:
        print(json.dumps({"verdict": verdict, "findings": findings}, indent=2))
    else:
        print(f"{verdict} ({len(findings)} findings)")
        for finding in findings:
            if finding["line"] is None:
                print(f"{finding['file']}: colocation_hazard with {finding['sibling']}")
            else:
                print(f"{finding['file']}:{finding['line']}: {finding['category']}")
    return int(bool(findings))


if __name__ == "__main__":
    raise SystemExit(main())
