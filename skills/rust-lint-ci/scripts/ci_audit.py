#!/usr/bin/env python3
"""Audit a Rust project's lint and CI setup (read-only, Python 3.11+).

Reads .github/workflows/*.yml (as text, no YAML library needed), Cargo.toml,
rustfmt.toml / .rustfmt.toml, clippy.toml and rust-toolchain(.toml), and reports:
no `cargo fmt --check`, no clippy or clippy without `-D warnings` / `--all-targets`,
no `cargo test`, missing `--workspace` in a workspace, archived actions-rs actions,
no dependency cache, rust-version without an MSRV job, no [lints] table, and
nightly-only rustfmt options on a stable toolchain.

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
# rustfmt options that are unstable (nightly rustfmt only); stable rustfmt warns and ignores them.
NIGHTLY_RUSTFMT = {
    "imports_granularity", "group_imports", "wrap_comments", "format_code_in_doc_comments",
    "normalize_comments", "comment_width", "format_strings", "format_macro_matchers",
    "imports_layout", "reorder_impl_items", "condense_wildcard_suffixes", "normalize_doc_attributes",
    "blank_lines_upper_bound", "brace_style", "control_brace_style", "overflow_delimited_expr",
    "struct_field_align_threshold", "trailing_comma", "where_single_line", "unstable_features",
    "doc_comment_code_block_width", "spaces_around_ranges", "error_on_line_overflow",
}  # fmt: skip


def read_workflows(root: Path) -> dict[str, str]:
    wf_dir = root / ".github" / "workflows"
    out = {}
    if wf_dir.is_dir():
        for f in sorted([*wf_dir.glob("*.yml"), *wf_dir.glob("*.yaml")]):
            out[f".github/workflows/{f.name}"] = f.read_text(encoding="utf-8", errors="replace")
    return out


def strip_yaml_comments(text: str) -> str:
    return "\n".join(re.sub(r"(^|\s)#.*$", "", line) for line in text.splitlines())


def check(root: Path) -> tuple[list[dict], dict]:
    findings: list[dict] = []

    def add(sev: str, check_id: str, where: str, message: str, fix: str) -> None:
        findings.append({"severity": sev, "check": check_id, "file": where, "message": message, "fix": fix})

    cargo = {}
    if (root / "Cargo.toml").is_file():
        with (root / "Cargo.toml").open("rb") as fh:
            cargo = tomllib.load(fh)
    is_workspace = "workspace" in cargo and bool((cargo.get("workspace") or {}).get("members"))
    pkg = cargo.get("package") or {}
    ws_pkg = (cargo.get("workspace") or {}).get("package") or {}
    msrv = pkg.get("rust-version") if not isinstance(pkg.get("rust-version"), dict) else ws_pkg.get("rust-version")
    msrv = msrv or ws_pkg.get("rust-version")

    workflows = read_workflows(root)
    text = "\n".join(strip_yaml_comments(t) for t in workflows.values())
    info = {"workflows": list(workflows), "workspace": is_workspace, "rust_version": msrv}
    if not workflows:
        add(
            "high",
            "no-ci",
            ".github/workflows",
            "no GitHub Actions workflows found",
            "copy assets/ci.yml to .github/workflows/ci.yml",
        )
    else:
        fmt_lines = [ln for ln in text.splitlines() if re.search(r"\bcargo\s+(?:\+\S+\s+)?fmt\b", ln)]
        if not fmt_lines:
            add("high", "no-fmt-check", "workflows", "CI never runs `cargo fmt`", "add a step: cargo fmt --all --check")
        elif not any("--check" in ln for ln in fmt_lines):
            add(
                "high",
                "fmt-not-checking",
                "workflows",
                "`cargo fmt` runs without --check (it rewrites files and always passes)",
                "use cargo fmt --all --check",
            )
        clippy_lines = [ln for ln in text.splitlines() if re.search(r"\bcargo\s+(?:\+\S+\s+)?clippy\b", ln)]
        rustflags_deny = re.search(r"RUSTFLAGS\s*:\s*[\"']?[^\n]*-D\s*warnings", text) or re.search(
            r"RUSTFLAGS\s*:\s*[\"']?[^\n]*-Dwarnings", text
        )
        if not clippy_lines:
            add(
                "high",
                "no-clippy",
                "workflows",
                "CI never runs clippy",
                "add: cargo clippy --all-targets --all-features -- -D warnings",
            )
        else:
            if (
                not any(re.search(r"-D\s*warnings|--deny[= ]warnings", ln) for ln in clippy_lines)
                and not rustflags_deny
            ):
                add(
                    "medium",
                    "clippy-not-denying",
                    "workflows",
                    "clippy warnings do not fail the build",
                    "append `-- -D warnings` (or set RUSTFLAGS: -Dwarnings)",
                )
            if not any("--all-targets" in ln or "--tests" in ln for ln in clippy_lines):
                add(
                    "low",
                    "clippy-not-all-targets",
                    "workflows",
                    "clippy does not lint tests, benches and examples",
                    "add --all-targets",
                )
            if is_workspace and not any("--workspace" in ln or "--all " in ln + " " for ln in clippy_lines):
                add(
                    "low",
                    "clippy-not-workspace",
                    "workflows",
                    "clippy runs only on the root package of the workspace",
                    "add --workspace",
                )
            if not any("--all-features" in ln or "--features" in ln or "cargo hack" in ln for ln in clippy_lines):
                add(
                    "info",
                    "clippy-default-features",
                    "workflows",
                    "clippy only sees default features",
                    "add --all-features or a cargo-hack feature-powerset job",
                )
        test_lines = [ln for ln in text.splitlines() if re.search(r"\bcargo\s+(?:\+\S+\s+)?(?:test|nextest)\b", ln)]
        if not test_lines:
            add(
                "medium",
                "no-tests-in-ci",
                "workflows",
                "CI never runs cargo test / nextest",
                "add: cargo test --workspace --all-features",
            )
        elif is_workspace and not any("--workspace" in ln or "--all " in ln + " " for ln in test_lines):
            add("low", "tests-not-workspace", "workflows", "tests run only for the root package", "add --workspace")
        for name, wf in workflows.items():
            for m in re.finditer(r"uses:\s*actions-rs/([\w-]+)", wf):
                add(
                    "medium",
                    "actions-rs-archived",
                    name,
                    f"actions-rs/{m.group(1)} is archived and unmaintained",
                    "use dtolnay/rust-toolchain (and plain `run: cargo ...` steps)",
                )
            if re.search(r"(?i)uses:\s*[\w./-]+@(?:master|main)\b", wf) and "dtolnay/rust-toolchain@" not in wf:
                add(
                    "low",
                    "action-on-branch",
                    name,
                    "an action is pinned to a moving branch (@master/@main)",
                    "pin to a release tag or commit SHA",
                )
        if not re.search(r"Swatinem/rust-cache|actions/cache|sccache", text):
            add(
                "info",
                "no-cache",
                "workflows",
                "no cargo cache: every run rebuilds all dependencies",
                "add `uses: Swatinem/rust-cache@v2` after the toolchain step",
            )
        if msrv and not re.search(
            rf"(?:toolchain:\s*[\"']?{re.escape(str(msrv))}|rust-toolchain@{re.escape(str(msrv))}|msrv|cargo\s+msrv|cargo\s+hack[^\n]*--rust-version)",
            text,
            re.I,
        ):
            add(
                "low",
                "no-msrv-job",
                "workflows",
                f"rust-version = {msrv} but no CI job builds with that toolchain",
                f"add a job with dtolnay/rust-toolchain@{msrv} running cargo check",
            )
        if not re.search(r"\bcargo\s+doc\b|RUSTDOCFLAGS", text) and (root / "src" / "lib.rs").is_file():
            add(
                "info",
                "no-doc-check",
                "workflows",
                "docs are not built in CI (broken intra-doc links go unnoticed)",
                "add: RUSTDOCFLAGS=-Dwarnings cargo doc --no-deps",
            )

    lints = cargo.get("lints") or (cargo.get("workspace") or {}).get("lints")
    lib_attrs = ""
    for entry in ("src/lib.rs", "src/main.rs"):
        if (root / entry).is_file():
            lib_attrs += (root / entry).read_text(encoding="utf-8", errors="replace")
    if not lints and not re.search(r"#!\[\s*(?:warn|deny|forbid)\s*\(", lib_attrs):
        add(
            "low",
            "no-lints-table",
            "Cargo.toml",
            "no [lints] / [workspace.lints] table: lint levels are not shared",
            "add a [workspace.lints] (or [lints]) table, see references/lints.md",
        )

    toolchain = ""
    for name in ("rust-toolchain.toml", "rust-toolchain"):
        if (root / name).is_file():
            toolchain = (root / name).read_text(encoding="utf-8", errors="replace")
            info["toolchain_file"] = name
    nightly = "nightly" in toolchain or bool(re.search(r"\bcargo\s+\+nightly\s+fmt\b", text))
    for name in ("rustfmt.toml", ".rustfmt.toml"):
        f = root / name
        if not f.is_file():
            continue
        try:
            with f.open("rb") as fh:
                cfg = tomllib.load(fh)
        except tomllib.TOMLDecodeError as exc:
            add("high", "rustfmt-invalid", name, f"invalid TOML: {exc}", "fix the syntax")
            continue
        unstable = sorted(k for k in cfg if k in NIGHTLY_RUSTFMT)
        if unstable and not nightly:
            add(
                "low",
                "rustfmt-nightly-options",
                name,
                f"nightly-only options on stable rustfmt (ignored with a warning): {', '.join(unstable)}",
                "remove them, or run `cargo +nightly fmt` in CI and locally",
            )
        if cfg.get("edition") and pkg.get("edition") and str(cfg["edition"]) != str(pkg.get("edition")):
            add(
                "low",
                "rustfmt-edition-mismatch",
                name,
                f"rustfmt edition {cfg['edition']} differs from the crate edition {pkg.get('edition')}",
                "drop `edition` from rustfmt.toml (cargo fmt passes the crate edition)",
            )
    return findings, info


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Audit rustfmt/clippy/test CI and lint configuration of a Rust project.")
    p.add_argument("path", nargs="?", type=Path, default=Path("."), help="repository root (default .)")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--fail-on", choices=SEVERITIES, default="medium", help="exit 1 at this severity (default medium)")
    args = p.parse_args(argv)
    if not args.path.is_dir():
        print(f"error: {args.path} is not a directory", file=sys.stderr)
        return 2
    try:
        findings, info = check(args.path)
    except tomllib.TOMLDecodeError as exc:
        print(f"error: invalid Cargo.toml: {exc}", file=sys.stderr)
        return 2
    findings.sort(key=lambda f: (-SEVERITIES.index(f["severity"]), f["check"]))
    if args.json:
        print(json.dumps({**info, "findings": findings}, indent=2))
    else:
        print(
            f"{len(info['workflows'])} workflow file(s); workspace={info['workspace']}; rust-version={info['rust_version']}"
        )
        for f in findings:
            print(f"[{f['severity'].upper()}] {f['file']} {f['check']}: {f['message']}\n    fix: {f['fix']}")
        print(f"\n{len(findings)} finding(s)")
    threshold = SEVERITIES.index(args.fail_on)
    return 1 if any(SEVERITIES.index(f["severity"]) >= threshold for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
