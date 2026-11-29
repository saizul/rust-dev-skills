#!/usr/bin/env python3
"""Inventory tests and benchmarks of every crate in a Rust project (read-only, Python 3.11+).

Per crate: unit tests (#[test], #[tokio::test], #[rstest], proptest! blocks), integration
test files in tests/, doc-test code blocks in /// and //! comments, benchmarks, and the
test-related dev-dependencies. Flags: criterion/divan benches without `harness = false`
(cargo bench fails), #[should_panic] without `expected`, #[ignore] without a reason,
sleeps in tests (flaky), nightly-only #[bench], doc tests in binary-only crates (never run),
and library source files with public functions but no tests anywhere in the crate.

Exit codes: 0 = no findings at or above --fail-on, 1 = findings, 2 = error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    print("error: Python 3.11+ is required (tomllib)", file=sys.stderr)
    sys.exit(2)

SEVERITIES = ["info", "low", "medium", "high"]
SKIP_DIRS = {"target", ".git", "node_modules"}
TEST_ATTR = re.compile(
    r"#\[\s*(?:(?:tokio|async_std|actix_rt|sqlx)::)?test\b[^\]]*\]|#\[\s*rstest\b[^\]]*\]|#\[\s*test_case\b[^\]]*\]"
)
PROPTEST = re.compile(r"\bproptest!\s*\{")
DOC_FENCE = re.compile(r"^\s*//[/!]\s*```(.*)$", re.M)
TEST_TOOLS = [
    "proptest",
    "quickcheck",
    "insta",
    "rstest",
    "mockall",
    "criterion",
    "divan",
    "pretty_assertions",
    "assert_cmd",
    "test-case",
    "wiremock",
    "tempfile",
]


def load_toml(path: Path) -> dict:
    with path.open("rb") as fh:
        return tomllib.load(fh)


def find_crates(root: Path) -> list[Path]:
    crates = []
    for manifest in sorted(root.rglob("Cargo.toml")):
        if any(p in SKIP_DIRS for p in manifest.relative_to(root).parts):
            continue
        try:
            if "package" in load_toml(manifest):
                crates.append(manifest.parent)
        except tomllib.TOMLDecodeError:
            continue
    return crates


RUST_FENCE_TAGS = {
    "rust",
    "should_panic",
    "no_run",
    "compile_fail",
    "edition2015",
    "edition2018",
    "edition2021",
    "edition2024",
}


def count_doctests(text: str) -> int:
    """Count ``` blocks in doc comments that rustdoc compiles (not `ignore`, `text`, ...)."""
    n, inside = 0, False
    for m in DOC_FENCE.finditer(text):
        if inside:
            inside = False
            continue
        inside = True
        tags = {t.strip() for t in m.group(1).strip().lower().split(",") if t.strip()}
        if tags <= RUST_FENCE_TAGS:
            n += 1
    return n


def crate_files(crate: Path, sub: str) -> list[Path]:
    d = crate / sub
    if not d.is_dir():
        return []
    return [
        f
        for f in sorted(d.rglob("*.rs"))
        if not any((p / "Cargo.toml").is_file() for p in f.relative_to(crate).parents if str(p) != ".")
    ]


def inventory(crate: Path, root: Path) -> tuple[dict, list[dict]]:
    manifest = load_toml(crate / "Cargo.toml")
    rel_crate = str(crate.relative_to(root)) or "."
    findings: list[dict] = []

    def add(sev: str, check_id: str, where: str, message: str, fix: str) -> None:
        findings.append(
            {"severity": sev, "check": check_id, "crate": rel_crate, "file": where, "message": message, "fix": fix}
        )

    src_files = crate_files(crate, "src")
    test_files = crate_files(crate, "tests")
    bench_files = crate_files(crate, "benches")
    has_lib = (crate / "src" / "lib.rs").is_file() or "lib" in manifest
    unit = doc = props = 0
    untested_pub = []
    for f in src_files + test_files + bench_files:
        text = f.read_text(encoding="utf-8", errors="replace")
        rel = str(f.relative_to(root))
        n_tests = len(TEST_ATTR.findall(text))
        if f in src_files:
            unit += n_tests
            d = count_doctests(text)
            doc += d
            if n_tests == 0 and d == 0 and re.search(r"^\s*pub\s+(?:async\s+)?fn\s", text, re.M) and has_lib:
                untested_pub.append(rel)
        props += len(PROPTEST.findall(text))
        for _ in re.finditer(r"#\[\s*should_panic\s*\]", text):
            add(
                "low",
                "should-panic-without-expected",
                rel,
                '#[should_panic] without expected = "..." passes on any panic',
                'add expected = "part of the panic message"',
            )
        for _ in re.finditer(r"#\[\s*ignore\s*\]", text):
            add(
                "info",
                "ignore-without-reason",
                rel,
                "#[ignore] without a reason",
                'write #[ignore = "needs network"] and run them with cargo test -- --ignored',
            )
        if n_tests and re.search(r"\b(?:std::)?thread::sleep\s*\(|tokio::time::sleep\s*\(", text):
            add(
                "low",
                "sleep-in-tests",
                rel,
                "tests sleep: slow and flaky under load",
                "wait on a condition/channel, or use tokio::time::pause() with auto-advance",
            )
        if re.search(r"#\[\s*bench\s*\]", text):
            add(
                "info",
                "nightly-bench",
                rel,
                "#[bench] needs nightly (test::Bencher)",
                "use criterion or divan on stable",
            )
    if not has_lib and doc:
        add(
            "low",
            "doctests-in-bin",
            rel_crate,
            f"{doc} doc test(s) in a binary-only crate: cargo never runs them",
            "move the logic into src/lib.rs so doc tests run",
        )

    deps = {**(manifest.get("dev-dependencies") or {}), **(manifest.get("dependencies") or {})}
    tools = sorted(t for t in TEST_TOOLS if t in deps or t.replace("-", "_") in deps)
    benches = manifest.get("bench") or []
    declared = {b.get("name"): b for b in benches}
    for f in bench_files:
        if f.parent != crate / "benches":
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        uses_custom = re.search(r"\bcriterion_main!\s*\(|\bdivan::main\s*\(|\bfn\s+main\s*\(", text)
        if uses_custom:
            b = declared.get(f.stem)
            if not b or b.get("harness", True) is not False:
                add(
                    "high",
                    "bench-harness",
                    str(f.relative_to(root)),
                    f"bench '{f.stem}' defines its own main but has no [[bench]] name = \"{f.stem}\" harness = false",
                    f'add to Cargo.toml:\n      [[bench]]\n      name = "{f.stem}"\n      harness = false',
                )
    for name, b in declared.items():
        if b.get("harness", True) is False and not (crate / "benches" / f"{name}.rs").is_file() and not b.get("path"):
            add(
                "medium",
                "bench-missing-file",
                "Cargo.toml",
                f"[[bench]] {name} has no benches/{name}.rs",
                "create the file or set path",
            )

    total = unit + len(test_files) + doc + props
    if has_lib and total == 0:
        add(
            "medium",
            "no-tests",
            rel_crate,
            "library crate without any tests",
            "start with unit tests for the public API (see references/patterns.md)",
        )
    for rel in untested_pub:
        if test_files:
            break  # integration tests may cover them
        add(
            "info",
            "untested-module",
            rel,
            "module with pub fns but no tests or doc tests",
            "add a #[cfg(test)] mod tests or a doc example",
        )
    summary = {
        "crate": rel_crate,
        "name": (manifest.get("package") or {}).get("name"),
        "lib": has_lib,
        "unit_tests": unit,
        "integration_test_files": len(test_files),
        "doc_tests": doc,
        "proptest_blocks": props,
        "bench_files": len([f for f in bench_files if f.parent == crate / "benches"]),
        "test_tools": tools,
    }
    return summary, findings


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Inventory Rust tests/benchmarks and flag common test setup mistakes.")
    p.add_argument("path", nargs="?", type=Path, default=Path("."), help="crate or workspace root (default .)")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--fail-on", choices=SEVERITIES, default="medium", help="exit 1 at this severity (default medium)")
    args = p.parse_args(argv)
    root = args.path
    if not root.is_dir():
        print(f"error: {root} is not a directory", file=sys.stderr)
        return 2
    crates = find_crates(root)
    if not crates:
        print(f"error: no crates (Cargo.toml with [package]) under {root}", file=sys.stderr)
        return 2
    summaries, findings = [], []
    for c in crates:
        s, f = inventory(c, root)
        summaries.append(s)
        findings += f
    findings.sort(key=lambda f: (-SEVERITIES.index(f["severity"]), f["crate"], f["file"]))
    if args.json:
        print(json.dumps({"crates": summaries, "findings": findings}, indent=2))
    else:
        print(f"{'crate':<24} {'unit':>5} {'integ':>5} {'doc':>5} {'prop':>5} {'bench':>5}  tools")
        for s in summaries:
            print(
                f"{(s['name'] or s['crate'])[:24]:<24} {s['unit_tests']:>5} {s['integration_test_files']:>5} "
                f"{s['doc_tests']:>5} {s['proptest_blocks']:>5} {s['bench_files']:>5}  {', '.join(s['test_tools']) or '-'}"
            )
        for f in findings:
            print(f"[{f['severity'].upper()}] {f['file']} {f['check']}: {f['message']}\n    fix: {f['fix']}")
        print(f"\n{len(findings)} finding(s)")
    threshold = SEVERITIES.index(args.fail_on)
    return 1 if any(SEVERITIES.index(f["severity"]) >= threshold for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
