#!/usr/bin/env python3
"""Scan Rust sources for error-handling smells (read-only, no cargo needed).

Finds .unwrap()/.expect("") in non-test code, todo!/unimplemented!/panic!,
anyhow or Box<dyn Error> in a library's public signatures, Result<_, String>,
map_err(|_| ...) that drops the source error, and `.ok();` that discards errors.
Test code (#[cfg(test)] modules, #[test] functions, tests/, benches/, examples/)
is skipped. Silence one line with a trailing `// error-scan: allow` comment.

Exit codes: 0 = no findings at or above --fail-on, 1 = findings, 2 = error.
"""

from __future__ import annotations

import argparse
import bisect
import json
import re
import sys
from pathlib import Path

SEVERITIES = ["info", "low", "medium", "high"]
SKIP_DIRS = {"target", ".git", "node_modules", "vendor"}
TEST_DIRS = {"tests", "benches", "examples"}
ALLOW_MARK = "error-scan: allow"

RAW_RE = re.compile(r'(?:b|c)?r(#*)"')


def mask_rust(src: str) -> str:
    """Blank out comments and the contents of string/char literals, keeping offsets."""
    out = list(src)
    n = len(src)

    def blank(a: int, b: int) -> None:
        for k in range(a, min(b, n)):
            if out[k] != "\n":
                out[k] = " "

    i = 0
    while i < n:
        c = src[i]
        prev_ident = i > 0 and (src[i - 1].isalnum() or src[i - 1] == "_")
        if src.startswith("//", i):
            j = src.find("\n", i)
            j = n if j == -1 else j
            blank(i, j)
            i = j
            continue
        if src.startswith("/*", i):
            depth, j = 1, i + 2
            while j < n and depth:
                if src.startswith("/*", j):
                    depth += 1
                    j += 2
                elif src.startswith("*/", j):
                    depth -= 1
                    j += 2
                else:
                    j += 1
            blank(i, j)
            i = j
            continue
        m = RAW_RE.match(src, i)
        if m and not prev_ident:
            close = '"' + m.group(1)
            end = src.find(close, m.end())
            end = n if end == -1 else end
            blank(m.end(), end)
            i = end + len(close)
            continue
        if c == '"' or (c in "bc" and not prev_ident and src.startswith('"', i + 1)):
            start = i + (1 if c == '"' else 2)
            j = start
            while j < n and src[j] != '"':
                j += 2 if src[j] == "\\" else 1
            blank(start, j)
            i = j + 1
            continue
        if c == "'":
            if src.startswith("\\", i + 1):
                j = src.find("'", i + 3)
                j = n if j == -1 else j
                blank(i + 1, j)
                i = j + 1
                continue
            if i + 2 < n and src[i + 2] == "'":
                blank(i + 1, i + 2)
                i += 3
                continue
        i += 1
    return "".join(out)


def match_brace(masked: str, open_idx: int) -> int:
    depth = 0
    for k in range(open_idx, len(masked)):
        ch = masked[k]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return k
    return len(masked) - 1


TEST_ATTR_RE = re.compile(r"#\[\s*(?:cfg\s*\(\s*test\s*\)|(?:tokio::|async_std::)?test\b[^\]]*|rstest\b[^\]]*)\]")


def test_ranges(masked: str) -> list[tuple[int, int]]:
    ranges = []
    for m in TEST_ATTR_RE.finditer(masked):
        brace = masked.find("{", m.end())
        semi = masked.find(";", m.end())
        if brace == -1 or (semi != -1 and semi < brace):
            continue
        ranges.append((m.start(), match_brace(masked, brace)))
    return ranges


def in_ranges(pos: int, ranges: list[tuple[int, int]]) -> bool:
    return any(a <= pos <= b for a, b in ranges)


def crate_kind(path: Path) -> str:
    """'bin' for binary targets and build scripts, 'lib' for library code."""
    if path.name in ("main.rs", "build.rs") or "bin" in path.parts:
        return "bin"
    for parent in path.parents:
        if (parent / "Cargo.toml").is_file():
            return "lib" if (parent / "src" / "lib.rs").is_file() else "bin"
    return "lib"


def is_test_file(path: Path, root: Path) -> bool:
    try:
        parts = path.relative_to(root).parts
    except ValueError:
        parts = path.parts
    return path.stem == "tests" or any(p in TEST_DIRS for p in parts[:-1])


PUB_FN_RE = re.compile(r"\bpub(?:\s*\([^)]*\))?\s+(?:const\s+)?(?:async\s+)?(?:unsafe\s+)?fn\s+(\w+)[^{;]*")

CHECKS = [
    # (check id, regex, severity for lib, severity for bin, message, fix)
    (
        "unwrap",
        re.compile(r"\.unwrap\(\)"),
        "medium",
        "low",
        ".unwrap() panics on Err/None",
        'propagate with ? (add context), or use expect("why this cannot fail") for true invariants',
    ),
    (
        "expect-empty",
        re.compile(r'\.expect\(""\)'),
        "low",
        "low",
        'expect("") gives no reason when it panics',
        'say why the value must be present, e.g. expect("config loaded in main")',
    ),
    (
        "todo",
        re.compile(r"\b(?:todo|unimplemented)!\s*\("),
        "medium",
        "medium",
        "todo!/unimplemented! panics at runtime",
        "implement it or return an error variant",
    ),
    (
        "panic",
        re.compile(r"\bpanic!\s*\("),
        "low",
        "info",
        "panic! in non-test code",
        "return an error unless this is a broken invariant; document it under # Panics",
    ),
    (
        "map-err-discard",
        re.compile(r"\.map_err\(\s*\|\s*_\w*\s*\|"),
        "low",
        "low",
        "map_err(|_| ...) throws away the original error",
        "keep it as a source: #[from]/#[source] with thiserror, or .context(...) with anyhow",
    ),
    (
        "ok-discard",
        re.compile(r"\.ok\(\)\s*;"),
        "low",
        "low",
        "`.ok();` silently discards an error",
        "handle or log the error; if ignoring is intended write `let _ = ...;` with a comment",
    ),
]

SIG_CHECKS = [
    (
        "anyhow-in-lib-api",
        re.compile(r"\banyhow::(?:Result|Error)\b"),
        "public library function returns anyhow types",
        "libraries should expose a typed error (thiserror enum) so callers can match on it",
    ),
    (
        "box-dyn-error-in-lib-api",
        re.compile(r"Box<\s*dyn\s+(?:std::error::|core::error::)?Error\b"),
        "public library function returns Box<dyn Error>",
        "define an error enum with thiserror; callers cannot match on Box<dyn Error>",
    ),
    (
        "string-error",
        None,  # handled by result_error_type()
        "public function uses a string as its error type",
        "use an error enum (thiserror) that implements std::error::Error",
    ),
]


def result_error_type(sig: str) -> str | None:
    """Return the error type of the first `Result<T, E>` in a signature's return type."""
    arrow = sig.find("->")
    if arrow == -1:
        return None
    m = re.search(r"\bResult\s*<", sig[arrow:])
    if not m:
        return None
    depth, args, cur = 1, [], ""
    for ch in sig[arrow + m.end() :]:
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
            if depth == 0:
                args.append(cur.strip())
                break
        elif ch == "," and depth == 1:
            args.append(cur.strip())
            cur = ""
            continue
        cur += ch
    return args[1] if len(args) > 1 else None


def scan_file(path: Path, root: Path) -> list[dict]:
    try:
        src = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [{"severity": "info", "check": "read-error", "file": str(path), "line": 0, "message": str(exc)}]
    if is_test_file(path, root):
        return []
    masked = mask_rust(src)
    ranges = test_ranges(masked)
    starts = [0] + [m.end() for m in re.finditer("\n", src)]
    lines = src.splitlines()
    kind = crate_kind(path)
    rel = str(path.relative_to(root)) if path.is_relative_to(root) else str(path)
    findings = []

    def add(pos: int, check: str, sev: str, msg: str, fix: str) -> None:
        line = bisect.bisect_right(starts, pos)
        text = lines[line - 1] if line - 1 < len(lines) else ""
        if ALLOW_MARK in text:
            return
        findings.append(
            {
                "severity": sev,
                "check": check,
                "file": rel,
                "line": line,
                "message": msg,
                "fix": fix,
                "code": text.strip(),
            }
        )

    for check, rx, sev_lib, sev_bin, msg, fix in CHECKS:
        for m in rx.finditer(masked):
            if not in_ranges(m.start(), ranges):
                add(m.start(), check, sev_lib if kind == "lib" else sev_bin, msg, fix)

    if kind == "lib":
        alias = bool(re.search(r"\buse\s+anyhow::(?:\{[^}]*\bResult\b|Result\b)", masked))
        for m in PUB_FN_RE.finditer(masked):
            if in_ranges(m.start(), ranges):
                continue
            sig = " ".join(m.group(0).split())
            for check, rx, msg, fix in SIG_CHECKS:
                if rx is None:
                    err = result_error_type(sig)
                    hit = err is not None and re.fullmatch(r"String|&(?:'\w+\s+)?str", err)
                else:
                    hit = rx.search(sig)
                if check == "anyhow-in-lib-api" and not hit and alias:
                    hit = re.search(r"->\s*Result<[^,]*>\s*(?:where\b.*)?$", sig)
                if hit:
                    add(m.start(), check, "medium" if check != "string-error" else "low", f"{msg} ({m.group(1)})", fix)
    return findings


def iter_rust_files(paths: list[Path]):
    for p in paths:
        if p.is_file():
            yield p
        elif p.is_dir():
            for f in sorted(p.rglob("*.rs")):
                if not any(part in SKIP_DIRS for part in f.relative_to(p).parts):
                    yield f


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Scan Rust sources for error-handling smells (unwrap, todo!, anyhow in libs)."
    )
    p.add_argument("paths", nargs="+", type=Path, help="crate/workspace directories or .rs files")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--fail-on", choices=SEVERITIES, default="medium", help="exit 1 at this severity (default medium)")
    p.add_argument("--min-severity", choices=SEVERITIES, default="low", help="hide findings below this (default low)")
    args = p.parse_args(argv)
    missing = [str(x) for x in args.paths if not x.exists()]
    if missing:
        print(f"error: not found: {', '.join(missing)}", file=sys.stderr)
        return 2
    findings = []
    files = 0
    for path in args.paths:
        root = path if path.is_dir() else path.parent
        for f in iter_rust_files([path]):
            files += 1
            findings += scan_file(f, root)
    floor = SEVERITIES.index(args.min_severity)
    findings = [f for f in findings if SEVERITIES.index(f["severity"]) >= floor]
    findings.sort(key=lambda f: (-SEVERITIES.index(f["severity"]), f["file"], f["line"]))
    counts = {s: sum(f["severity"] == s for f in findings) for s in SEVERITIES}
    if args.json:
        print(json.dumps({"files": files, "counts": counts, "findings": findings}, indent=2))
    else:
        for f in findings:
            print(f"[{f['severity'].upper()}] {f['file']}:{f['line']} {f['check']}: {f['message']}")
            print(f"    {f['code']}\n    fix: {f['fix']}")
        summary = ", ".join(f"{counts[s]} {s}" for s in reversed(SEVERITIES) if counts[s])
        print(f"\n{files} file(s) scanned, {len(findings)} finding(s){': ' + summary if summary else ''}")
    threshold = SEVERITIES.index(args.fail_on)
    return 1 if any(SEVERITIES.index(f["severity"]) >= threshold for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
