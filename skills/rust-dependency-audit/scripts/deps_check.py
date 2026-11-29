#!/usr/bin/env python3
"""Offline audit of Cargo.toml dependencies and Cargo.lock (read-only, Python 3.11+).

Cargo.toml checks (root and every workspace member): wildcard `*` requirements, git
dependencies without `rev`/`tag`, path dependencies without `version` in publishable
crates, test/bench crates in [dependencies], tokio "full" in a library, and crates known
to be deprecated or unmaintained (with the usual replacement).
Cargo.lock checks: crates resolved to several versions, git and non-crates.io sources,
and a missing lockfile for binaries. This is a quick pre-check; it does not replace
`cargo audit` / `cargo deny`, which use the RustSec advisory database.

Exit codes: 0 = no findings at or above --fail-on, 1 = findings, 2 = error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    print("error: Python 3.11+ is required (tomllib)", file=sys.stderr)
    sys.exit(2)

SEVERITIES = ["info", "low", "medium", "high"]
DEP_TABLES = ("dependencies", "dev-dependencies", "build-dependencies")
CRATES_IO = "registry+https://github.com/rust-lang/crates.io-index"
CRATES_IO_SPARSE = "sparse+https://index.crates.io/"

# crate -> (severity, reason and replacement). Status as reported by RustSec advisories
# and the crates' own READMEs; confirm with `cargo audit` / `cargo deny check advisories`.
KNOWN = {
    "failure": ("medium", "unmaintained and deprecated", "thiserror (libraries) or anyhow (applications)"),
    "error-chain": ("medium", "unmaintained", "thiserror or anyhow"),
    "atty": ("medium", "unmaintained, unsound on Windows (RUSTSEC-2021-0145)", "std::io::IsTerminal (Rust 1.70+)"),
    "ansi_term": ("low", "unmaintained", "nu-ansi-term, anstyle or owo-colors"),
    "dotenv": ("low", "unmaintained", "dotenvy"),
    "tempdir": ("low", "deprecated", "tempfile"),
    "structopt": ("low", "in maintenance mode, merged into clap", "clap with the derive feature"),
    "rustc-serialize": ("medium", "deprecated", "serde"),
    "serde_yaml": (
        "low",
        "archived by its author (no longer maintained)",
        "a maintained fork such as serde_yaml_ng or serde_norway, or another format",
    ),
    "yaml-rust": ("low", "unmaintained", "yaml-rust2"),
    "proc-macro-error": ("low", "unmaintained (RUSTSEC-2024-0370)", "proc-macro-error2 or syn::Error"),
    "instant": ("low", "unmaintained (RUSTSEC-2024-0384)", "web-time or std::time::Instant"),
    "derivative": ("low", "unmaintained (RUSTSEC-2024-0388)", "derive-where or educe"),
    "paste": ("info", "unmaintained (RUSTSEC-2024-0436), still works", "pastey or macro_rules! without it"),
    "lazy_static": ("info", "superseded by std", "std::sync::LazyLock (Rust 1.80+)"),
    "once_cell": ("info", "mostly superseded by std", "std::sync::OnceLock / LazyLock (Rust 1.80+)"),
    "term": ("low", "unmaintained", "anstream/anstyle, crossterm"),
}
DEV_ONLY = {
    "criterion",
    "proptest",
    "quickcheck",
    "insta",
    "mockall",
    "pretty_assertions",
    "rstest",
    "assert_cmd",
    "assert_fs",
    "wiremock",
    "divan",
}


def load_toml(path: Path) -> dict:
    with path.open("rb") as fh:
        return tomllib.load(fh)


def members_of(root: Path, data: dict) -> list[Path]:
    ws = data.get("workspace") or {}
    out = [root] if "package" in data else []
    for pat in ws.get("members") or []:
        for p in sorted(root.glob(pat)):
            if (p / "Cargo.toml").is_file() and p.resolve() != root.resolve():
                out.append(p)
    return out


def dep_entries(manifest: dict):
    for table in DEP_TABLES:
        for name, spec in (manifest.get(table) or {}).items():
            yield table, name, spec
    for tname, target in (manifest.get("target") or {}).items():
        for table in DEP_TABLES:
            for name, spec in (target.get(table) or {}).items():
                yield f"target.'{tname}'.{table}", name, spec


def check_manifest(rel: str, md: dict, ws_deps: dict, add) -> None:
    pkg = md.get("package") or {}
    publishable = pkg.get("publish", True) is not False
    for table, name, spec in dep_entries(md):
        real = name
        inherited = isinstance(spec, dict) and spec.get("workspace") is True
        if isinstance(spec, dict):
            if inherited:
                base = ws_deps.get(name)
                spec = {**(base if isinstance(base, dict) else {"version": base} if base else {}), **spec}
            real = spec.get("package", name)
        version = spec if isinstance(spec, str) else spec.get("version") if isinstance(spec, dict) else None
        where = f"{table}.{name}"
        if real in DEV_ONLY and table == "dependencies":
            add(
                "low",
                "dev-crate-in-deps",
                rel,
                f"{real} is a test/bench crate in [dependencies]",
                "move it to [dev-dependencies]",
            )
        if isinstance(spec, dict):
            feats = spec.get("features") or []
            if real == "tokio" and "full" in feats and table == "dependencies" and md.get("_is_lib"):
                add(
                    "low",
                    "tokio-full-in-lib",
                    rel,
                    'library enables tokio\'s "full" feature for every user',
                    "enable only what the library uses (rt, sync, time, macros, ...)",
                )
        if inherited:
            continue  # version/source checks are reported once for [workspace.dependencies]
        if version is not None and str(version).strip() == "*":
            add(
                "high",
                "wildcard-version",
                rel,
                f'{where} = "*" accepts any version (crates.io rejects it on publish)',
                'pin a caret requirement such as "1.4"',
            )
        if isinstance(spec, dict):
            if "git" in spec and not ("rev" in spec or "tag" in spec):
                add(
                    "medium",
                    "git-unpinned",
                    rel,
                    f"{where} follows a git branch, not a fixed rev/tag",
                    'set rev = "<commit>" or tag, or use a crates.io release',
                )
            if "git" in spec and publishable and table != "dev-dependencies" and "version" not in spec:
                add(
                    "medium",
                    "git-blocks-publish",
                    rel,
                    f"{where} is a git dependency without version: `cargo publish` will fail",
                    "publish the dependency or add a version requirement",
                )
            if "path" in spec and "version" not in spec and publishable and table != "dev-dependencies":
                add(
                    "medium",
                    "path-without-version",
                    rel,
                    f"{where} is a path dependency without version: `cargo publish` will fail",
                    'add version = "x.y" next to path',
                )
        if real in KNOWN:
            sev, reason, repl = KNOWN[real]
            add(sev, "unmaintained-crate", rel, f"{real}: {reason}", f"replace with {repl}")


def parse_lock(path: Path) -> list[dict]:
    data = load_toml(path)
    return data.get("package") or []


def check(root: Path) -> tuple[list[dict], dict]:
    findings: list[dict] = []

    def add(sev: str, check_id: str, where: str, message: str, fix: str) -> None:
        findings.append({"severity": sev, "check": check_id, "file": where, "message": message, "fix": fix})

    data = load_toml(root / "Cargo.toml")
    ws_deps = (data.get("workspace") or {}).get("dependencies") or {}
    if ws_deps:
        check_manifest(
            "Cargo.toml [workspace.dependencies]", {"dependencies": ws_deps, "package": {"publish": False}}, {}, add
        )
    has_bin = False
    crates = members_of(root, data)
    for m in crates:
        md = data if m == root else load_toml(m / "Cargo.toml")
        md = dict(md)
        md["_is_lib"] = (m / "src" / "lib.rs").is_file()
        has_bin = has_bin or (m / "src" / "main.rs").is_file() or bool(md.get("bin"))
        rel = str((m / "Cargo.toml").relative_to(root))
        check_manifest(rel, md, ws_deps, add)

    info = {"crates": len(crates), "lock_packages": 0}
    lock = root / "Cargo.lock"
    if not lock.is_file():
        if has_bin:
            add(
                "low",
                "missing-lockfile",
                "Cargo.lock",
                "binary crate without a committed Cargo.lock",
                "commit Cargo.lock so builds are reproducible",
            )
        return findings, info
    packages = parse_lock(lock)
    info["lock_packages"] = len(packages)
    versions: dict[str, set[str]] = {}
    for pkg in packages:
        name, ver, src = pkg.get("name"), pkg.get("version"), pkg.get("source")
        versions.setdefault(name, set()).add(ver)
        if src and src.startswith("git+"):
            add(
                "low",
                "lock-git-source",
                "Cargo.lock",
                f"{name} {ver} comes from git ({src.split('#')[0]})",
                "prefer a crates.io release; git sources are not covered by all advisory tooling",
            )
        elif src and src not in (CRATES_IO, CRATES_IO_SPARSE) and src.startswith(("registry+", "sparse+")):
            add(
                "info",
                "lock-other-registry",
                "Cargo.lock",
                f"{name} {ver} comes from {src}",
                "make sure this registry is intended and trusted",
            )
        if name in KNOWN and not any(
            f["check"] == "unmaintained-crate" and f["message"].startswith(name + ":") for f in findings
        ):
            sev, reason, repl = KNOWN[name]
            add(
                "info",
                "unmaintained-transitive",
                "Cargo.lock",
                f"{name} {ver} (transitive): {reason}",
                f"find who pulls it in with `cargo tree -i {name}`; upstream may offer {repl}",
            )
    dups = {n: sorted(v) for n, v in versions.items() if len(v) > 1}
    info["duplicate_crates"] = len(dups)
    for name, vers in sorted(dups.items()):
        add(
            "low" if len(vers) == 2 else "medium",
            "duplicate-versions",
            "Cargo.lock",
            f"{name} is compiled in {len(vers)} versions: {', '.join(vers)}",
            f"run `cargo tree -d -i {name}` and align the dependents (or accept it)",
        )
    return findings, info


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Offline audit of Cargo.toml dependencies and Cargo.lock.")
    p.add_argument("path", nargs="?", type=Path, default=Path("."), help="crate or workspace root (default .)")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--fail-on", choices=SEVERITIES, default="medium", help="exit 1 at this severity (default medium)")
    p.add_argument("--min-severity", choices=SEVERITIES, default="info", help="hide findings below this")
    args = p.parse_args(argv)
    root = args.path.parent if args.path.is_file() else args.path
    if not (root / "Cargo.toml").is_file():
        print(f"error: no Cargo.toml in {root}", file=sys.stderr)
        return 2
    try:
        findings, info = check(root)
    except tomllib.TOMLDecodeError as exc:
        print(f"error: invalid TOML: {exc}", file=sys.stderr)
        return 2
    floor = SEVERITIES.index(args.min_severity)
    findings = [f for f in findings if SEVERITIES.index(f["severity"]) >= floor]
    findings.sort(key=lambda f: (-SEVERITIES.index(f["severity"]), f["file"], f["check"], f["message"]))
    if args.json:
        print(json.dumps({**info, "findings": findings}, indent=2))
    else:
        print(f"{info['crates']} crate(s), {info['lock_packages']} locked package(s)")
        for f in findings:
            print(f"[{f['severity'].upper()}] {f['file']} {f['check']}: {f['message']}\n    fix: {f['fix']}")
        print(f"\n{len(findings)} finding(s). Next: cargo audit / cargo deny check (RustSec advisories, licenses).")
    threshold = SEVERITIES.index(args.fail_on)
    return 1 if any(SEVERITIES.index(f["severity"]) >= threshold for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
