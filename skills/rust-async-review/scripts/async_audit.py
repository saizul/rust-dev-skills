#!/usr/bin/env python3
"""Find common tokio/async mistakes in Rust sources (read-only, heuristic).

Inside `async fn` bodies and `async { }` blocks it flags: std::sync Mutex/RwLock guards
held across `.await`, blocking calls (std::thread::sleep, std::fs, std::net, reqwest::blocking,
std::io::stdin) not wrapped in spawn_blocking/block_in_place, block_on() inside async code,
and futures that are created but never awaited (`tokio::time::sleep(..);`). Anywhere it
reports unbounded channels and `#[tokio::main]` in a library file.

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
ALLOW_MARK = "async-audit: allow"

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


ASYNC_FN_RE = re.compile(r"\basync\s+(?:unsafe\s+)?(?:extern\s+\"[^\"]*\"\s+)?fn\b")
ASYNC_BLOCK_RE = re.compile(r"\basync\s+(?:move\s+)?\{")
OFFLOAD_RE = re.compile(r"\b(?:spawn_blocking|block_in_place)\s*\(")
GUARD_RE = re.compile(
    r"\blet\s+(?:mut\s+)?(\w+)\s*(?::[^=]+)?=\s*[^;]*?\.(?:lock|read|write)\(\)\s*"
    r"(?:\.unwrap\(\)|\.expect\([^)]*\)|\?)\s*;"
)

BLOCKING = [
    (
        "thread-sleep",
        re.compile(r"\b(?:std::)?thread::sleep\s*\("),
        "high",
        "std::thread::sleep blocks the runtime worker thread",
        "use tokio::time::sleep(..).await",
    ),
    (
        "std-fs",
        re.compile(
            r"\bstd::fs::\w+|(?<![:\w])fs::(?:read|read_to_string|write|copy|create_dir_all|remove_file|remove_dir_all|metadata|read_dir|File::open|File::create)\b"
        ),
        "medium",
        "blocking file I/O in async code",
        "use tokio::fs (and .await) or spawn_blocking for heavy work",
    ),
    (
        "std-net",
        re.compile(r"\bstd::net::(?:TcpStream|TcpListener|UdpSocket)\b"),
        "high",
        "blocking std::net socket in async code",
        "use tokio::net types",
    ),
    (
        "reqwest-blocking",
        re.compile(r"\breqwest::blocking\b"),
        "high",
        "reqwest::blocking inside a runtime panics or blocks",
        "use the async reqwest::Client",
    ),
    (
        "stdin-blocking",
        re.compile(r"\bstd::io::stdin\(\)"),
        "low",
        "blocking stdin read in async code",
        "use tokio::io::stdin() or read in spawn_blocking",
    ),
    (
        "block-on",
        re.compile(r"\b(?:block_on|futures::executor::block_on)\s*\("),
        "high",
        "block_on inside async code can deadlock or panic (cannot start a runtime from within a runtime)",
        "just .await the future",
    ),
]


def awaited_after(masked: str, end: int) -> bool:
    return bool(re.match(r"\s*\.await\b|\s*\?\s*\.await\b", masked[end:]))


def call_end(masked: str, open_paren: int) -> int:
    depth = 0
    for k in range(open_paren, len(masked)):
        if masked[k] == "(":
            depth += 1
        elif masked[k] == ")":
            depth -= 1
            if depth == 0:
                return k + 1
    return len(masked)


def async_ranges(masked: str) -> list[tuple[int, int]]:
    ranges = []
    for m in ASYNC_FN_RE.finditer(masked):
        brace, semi = masked.find("{", m.end()), masked.find(";", m.end())
        if brace != -1 and (semi == -1 or brace < semi):
            ranges.append((brace, match_brace(masked, brace)))
    for m in ASYNC_BLOCK_RE.finditer(masked):
        brace = m.end() - 1
        ranges.append((brace, match_brace(masked, brace)))
    return ranges


def offload_ranges(masked: str) -> list[tuple[int, int]]:
    return [(m.start(), call_end(masked, m.end() - 1)) for m in OFFLOAD_RE.finditer(masked)]


def enclosing_block_end(masked: str, pos: int) -> int:
    depth = 0
    for k in range(pos, len(masked)):
        if masked[k] == "{":
            depth += 1
        elif masked[k] == "}":
            if depth == 0:
                return k
            depth -= 1
    return len(masked)


def scan_file(path: Path, root: Path) -> list[dict]:
    try:
        src = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [{"severity": "info", "check": "read-error", "file": str(path), "line": 0, "message": str(exc)}]
    masked = mask_rust(src)
    starts = [0] + [m.end() for m in re.finditer("\n", src)]
    lines = src.splitlines() or [""]
    rel = str(path.relative_to(root)) if path.is_relative_to(root) else str(path)
    asyncs = async_ranges(masked)
    offload = offload_ranges(masked)
    findings = []

    def add(pos: int, sev: str, check: str, message: str, fix: str) -> None:
        line = bisect.bisect_right(starts, pos)
        code = lines[line - 1] if line - 1 < len(lines) else ""
        if ALLOW_MARK in code:
            return
        findings.append(
            {
                "severity": sev,
                "check": check,
                "file": rel,
                "line": line,
                "message": message,
                "fix": fix,
                "code": code.strip(),
            }
        )

    def in_async(pos: int) -> bool:
        return in_ranges(pos, asyncs) and not in_ranges(pos, offload)

    for check, rx, sev, message, fix in BLOCKING:
        for m in rx.finditer(masked):
            if not in_async(m.start()):
                continue
            paren = masked.find("(", m.start())
            if paren != -1 and re.fullmatch(r"[\w:]*", masked[m.end() : paren]):
                if awaited_after(masked, call_end(masked, paren)):
                    continue
            add(m.start(), sev, check, message, fix)

    for m in GUARD_RE.finditer(masked):
        if not in_async(m.start()):
            continue
        name = m.group(1)
        if re.search(r"\.(?:lock|read|write)\(\)\s*\.await", m.group(0)):
            continue
        end = enclosing_block_end(masked, m.end())
        region = masked[m.end() : end]
        drop = re.search(rf"\bdrop\(\s*{re.escape(name)}\s*\)", region)
        aw = re.search(r"\.await\b", region)
        if aw and (not drop or aw.start() < drop.start()):
            add(
                m.start(),
                "high",
                "guard-across-await",
                f"std lock guard `{name}` is still alive at a later .await (future is !Send / can deadlock)",
                "scope the guard in a block or drop() it before .await; use tokio::sync::Mutex only if you must hold it",
            )

    for m in re.finditer(r"^\s*(?:tokio::time::)?sleep\s*\([^;]*\)\s*;", masked, re.M):
        if in_async(m.start()) and ".await" not in m.group(0):
            add(
                m.start(),
                "medium",
                "future-not-awaited",
                "future is created but never awaited (does nothing)",
                "add .await",
            )

    for m in re.finditer(r"\bunbounded_channel\s*(?:::<[^>]*>)?\s*\(", masked):
        add(
            m.start(),
            "low",
            "unbounded-channel",
            "unbounded channel: no backpressure, memory grows if the consumer is slow",
            "use mpsc::channel(capacity) unless producers are naturally bounded",
        )

    if path.name == "lib.rs":
        for m in re.finditer(r"#\[\s*tokio::main\b", masked):
            add(
                m.start(),
                "medium",
                "runtime-in-lib",
                "#[tokio::main] in a library: libraries should not create runtimes",
                "expose async fns and let the binary choose the runtime",
            )

    for m in re.finditer(r"\btokio::spawn\s*\(", masked):
        line_start = masked.rfind("\n", 0, m.start()) + 1
        prefix = masked[line_start : m.start()].strip()
        if prefix == "" and in_ranges(m.start(), asyncs):
            loop = re.search(r"\b(?:loop|for|while)\b[^{;]*\{[^}]*$", masked[max(0, m.start() - 300) : m.start()])
            if loop:
                add(
                    m.start(),
                    "low",
                    "detached-spawn-in-loop",
                    "tokio::spawn in a loop with the JoinHandle dropped: errors and panics are lost",
                    "collect tasks in a tokio::task::JoinSet and join them, or bound concurrency",
                )
    return findings


def iter_rust_files(path: Path):
    if path.is_file():
        yield path
        return
    for f in sorted(path.rglob("*.rs")):
        if not any(part in SKIP_DIRS for part in f.relative_to(path).parts):
            yield f


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Find blocking calls, lock guards across .await and other tokio mistakes.")
    p.add_argument("path", type=Path, help="crate or workspace directory, or one .rs file")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--fail-on", choices=SEVERITIES, default="medium", help="exit 1 at this severity (default medium)")
    args = p.parse_args(argv)
    if not args.path.exists():
        print(f"error: {args.path} not found", file=sys.stderr)
        return 2
    root = args.path if args.path.is_dir() else args.path.parent
    findings, files = [], 0
    for f in iter_rust_files(args.path):
        files += 1
        findings += scan_file(f, root)
    findings.sort(key=lambda f: (-SEVERITIES.index(f["severity"]), f["file"], f["line"]))
    if args.json:
        print(json.dumps({"files": files, "findings": findings}, indent=2))
    else:
        for f in findings:
            print(f"[{f['severity'].upper()}] {f['file']}:{f['line']} {f['check']}: {f['message']}")
            print(f"    {f['code']}\n    fix: {f['fix']}")
        print(f"\n{files} file(s) scanned, {len(findings)} finding(s)")
    threshold = SEVERITIES.index(args.fail_on)
    return 1 if any(SEVERITIES.index(f["severity"]) >= threshold for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
