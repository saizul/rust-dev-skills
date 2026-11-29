#!/usr/bin/env python3
"""Inventory and pre-review every `unsafe` in a Rust crate or workspace (read-only).

Lists unsafe blocks, unsafe fns, unsafe impls, unsafe extern blocks and `static mut`,
and flags: unsafe blocks/impls without a `// SAFETY:` comment, `pub unsafe fn` without
a `# Safety` doc section, and risky operations (transmute, from_raw_parts, set_len,
assume_init, mem::zeroed/uninitialized, casting *const to *mut, unsafe impl Send/Sync).
Also reports which crates declare #![forbid(unsafe_code)] or #![deny(unsafe_op_in_unsafe_fn)].
Test code is included (it can be unsound too) but marked.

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


KIND_RES = [
    ("unsafe-block", re.compile(r"\bunsafe\s*\{")),
    ("unsafe-fn", re.compile(r"\bunsafe\s+(?:extern\s+(?:\"[^\"]*\"\s*)?)?fn\s+(\w+)")),
    ("unsafe-impl", re.compile(r"\bunsafe\s+impl\b[^{;]*")),
    ("unsafe-extern", re.compile(r"\bunsafe\s+extern\s+(?:\"[^\"]*\"\s*)?\{")),
    ("unsafe-trait", re.compile(r"\bunsafe\s+trait\s+(\w+)")),
    ("static-mut", re.compile(r"\bstatic\s+mut\s+(\w+)")),
]

RISKY = [
    (
        "transmute",
        re.compile(r"\btransmute(?:_copy)?\b"),
        "medium",
        "mem::transmute: sizes, alignment and validity must match exactly",
    ),
    (
        "from-raw-parts",
        re.compile(r"\bfrom_raw_parts(?:_mut)?\b"),
        "medium",
        "slice/str/Vec from raw parts: pointer, length, capacity and lifetime must be valid",
    ),
    (
        "set-len",
        re.compile(r"\.set_len\s*\("),
        "medium",
        "Vec::set_len: elements up to the new length must be initialised",
    ),
    (
        "assume-init",
        re.compile(r"\bassume_init(?:_ref|_mut|_read)?\s*\("),
        "medium",
        "MaybeUninit::assume_init: value must be fully initialised",
    ),
    (
        "mem-uninitialized",
        re.compile(r"\bmem::uninitialized\b|\buninitialized\s*::\s*<"),
        "high",
        "mem::uninitialized is deprecated and almost always undefined behaviour",
    ),
    (
        "mem-zeroed",
        re.compile(r"\bmem::zeroed\b|\bzeroed\s*::\s*<"),
        "low",
        "mem::zeroed: all-zero must be a valid value of the type (not for references, NonNull, enums without 0)",
    ),
    (
        "const-to-mut",
        re.compile(r"as\s+\*const\b[^;\n]*as\s+\*mut\b|\.cast_mut\(\)"),
        "high",
        "casting *const to *mut and writing through it is UB if the data is behind a shared reference",
    ),
    (
        "get-unchecked",
        re.compile(r"\bget_unchecked(?:_mut)?\s*\("),
        "low",
        "get_unchecked: index must be in bounds; prove it or use get()",
    ),
    (
        "ptr-read-write",
        re.compile(r"\bptr::(?:read|write)(?:_unaligned|_volatile)?\b|\.(?:read|write)_unaligned\s*\("),
        "low",
        "raw ptr read/write: pointer must be valid, aligned (unless _unaligned) and initialised",
    ),
    (
        "lifetime-extension",
        re.compile(r"&\*\s*\(?\s*\w+\s+as\s+\*(?:const|mut)\b"),
        "low",
        "re-borrowing a raw pointer creates a reference with an unbounded lifetime",
    ),
]

SAFETY_RE = re.compile(r"//\s*SAFETY\b|/\*\s*SAFETY\b", re.I)


def has_safety_comment(lines: list[str], line_no: int, lookback: int = 6) -> bool:
    """True if a SAFETY comment is on the line or in the comment/attribute run just above."""
    idx = line_no - 1
    if SAFETY_RE.search(lines[idx]):
        return True
    for k in range(idx - 1, max(-1, idx - 1 - lookback), -1):
        text = lines[k].strip()
        if SAFETY_RE.search(text):
            return True
        # keep looking through comments, attributes and `let x =` / `call(` continuations
        if not (text.startswith(("//", "/*", "*", "#[")) or text.endswith(("=", "(", ","))):
            return False
    return False


def has_safety_doc(lines: list[str], line_no: int) -> bool:
    for k in range(line_no - 2, -1, -1):
        text = lines[k].strip()
        if text.startswith(("///", "#[", "//!")):
            if re.match(r"///\s*#+\s*Safety\b", text):
                return True
            continue
        return False
    return False


def scan_file(path: Path, root: Path) -> tuple[list[dict], list[dict]]:
    """Return (inventory, findings) for one file."""
    try:
        src = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [], [{"severity": "info", "check": "read-error", "file": str(path), "line": 0, "message": str(exc)}]
    masked = mask_rust(src)
    tests = test_ranges(masked)
    starts = [0] + [m.end() for m in re.finditer("\n", src)]
    lines = src.splitlines() or [""]
    rel = str(path.relative_to(root)) if path.is_relative_to(root) else str(path)
    rel_parts = path.relative_to(root).parts if path.is_relative_to(root) else path.parts
    test_file = "tests" in rel_parts[:-1] or path.stem == "tests"
    inventory, findings = [], []

    def line_of(pos: int) -> int:
        return bisect.bisect_right(starts, pos)

    def add(sev: str, check: str, line: int, message: str, fix: str) -> None:
        findings.append(
            {
                "severity": sev,
                "check": check,
                "file": rel,
                "line": line,
                "message": message,
                "fix": fix,
                "code": lines[line - 1].strip() if line - 1 < len(lines) else "",
            }
        )

    unsafe_ranges = []
    for kind, rx in KIND_RES:
        for m in rx.finditer(masked):
            if kind == "unsafe-block":
                before = masked[max(0, m.start() - 40) : m.start()]
                if re.search(r"\bextern\s*(?:\"\s*\")?\s*$", before):
                    continue
            line = line_of(m.start())
            is_test = test_file or in_ranges(m.start(), tests)
            item = {"kind": kind, "file": rel, "line": line, "test": is_test}
            if m.groups():
                item["name"] = m.group(1) if m.group(1) else ""
            documented = has_safety_comment(lines, line)
            if kind in ("unsafe-block", "unsafe-impl", "unsafe-extern"):
                item["safety_comment"] = documented
                if not documented:
                    add(
                        "medium" if not is_test else "low",
                        "missing-safety-comment",
                        line,
                        f"{kind} without a // SAFETY: comment",
                        "write `// SAFETY: <why every precondition holds here>` directly above it",
                    )
            if kind in ("unsafe-block", "unsafe-fn"):
                brace = masked.find("{", m.start())
                semi = masked.find(";", m.start())
                if brace != -1 and (semi == -1 or brace < semi or kind == "unsafe-block"):
                    end = match_brace(masked, brace)
                    unsafe_ranges.append((m.start(), end))
                    item["lines"] = line_of(end) - line + 1
            if kind == "unsafe-fn":
                pub = re.search(
                    r"\bpub(?:\s*\([^)]*\))?\s+(?:const\s+)?(?:async\s+)?$", masked[max(0, m.start() - 30) : m.start()]
                )
                item["public"] = bool(pub)
                if pub and not has_safety_doc(lines, line):
                    add(
                        "medium",
                        "missing-safety-doc",
                        line,
                        f"pub unsafe fn {item.get('name', '')} has no `# Safety` doc section",
                        "add `/// # Safety` listing every precondition the caller must uphold",
                    )
            if kind == "unsafe-impl":
                sig = " ".join(m.group(0).split())
                if re.search(r"\b(?:Send|Sync)\b", sig):
                    add(
                        "high",
                        "unsafe-send-sync",
                        line,
                        f"manual `{sig}`: the compiler no longer checks thread safety",
                        "prove every field is safe to send/share (no Rc, Cell, raw pointers to unsynchronised data)",
                    )
            if kind == "static-mut" and not is_test:
                add(
                    "medium",
                    "static-mut",
                    line,
                    f"static mut {item.get('name', '')}: references to it are denied in edition 2024",
                    "use an atomic, Mutex/OnceLock, or `&raw mut` / addr_of_mut! with a SAFETY comment",
                )
            inventory.append(item)

    for check, rx, sev, message in RISKY:
        for m in rx.finditer(masked):
            if check != "const-to-mut" and not in_ranges(m.start(), unsafe_ranges):
                continue
            line = line_of(m.start())
            add(sev, check, line, message, "check the precondition and state it in the SAFETY comment")
    return inventory, findings


def crate_attrs(root: Path) -> list[dict]:
    out = []
    for manifest in sorted(root.rglob("Cargo.toml")):
        if any(p in SKIP_DIRS for p in manifest.relative_to(root).parts):
            continue
        crate = manifest.parent
        attrs = set()
        for entry in ("src/lib.rs", "src/main.rs"):
            f = crate / entry
            if f.is_file():
                text = f.read_text(encoding="utf-8", errors="replace")
                if re.search(r"#!\[\s*forbid\s*\([^)]*\bunsafe_code\b", text):
                    attrs.add("forbid(unsafe_code)")
                if re.search(r"#!\[\s*deny\s*\([^)]*\bunsafe_code\b", text):
                    attrs.add("deny(unsafe_code)")
                if re.search(r"#!\[\s*(?:deny|forbid)\s*\([^)]*\bunsafe_op_in_unsafe_fn\b", text):
                    attrs.add("deny(unsafe_op_in_unsafe_fn)")
                if re.search(r"#!\[\s*(?:deny|warn|forbid)\s*\([^)]*clippy::undocumented_unsafe_blocks", text):
                    attrs.add("clippy::undocumented_unsafe_blocks")
        manifest_text = manifest.read_text(encoding="utf-8", errors="replace")
        if re.search(r"^\s*unsafe_code\s*=\s*\"?(?:forbid|deny)", manifest_text, re.M):
            attrs.add("lints: unsafe_code")
        if (crate / "src").is_dir():
            out.append({"crate": str(crate.relative_to(root)) or ".", "attributes": sorted(attrs)})
    return out


def iter_rust_files(path: Path):
    if path.is_file():
        yield path
        return
    for f in sorted(path.rglob("*.rs")):
        if not any(part in SKIP_DIRS for part in f.relative_to(path).parts):
            yield f


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Inventory and pre-review unsafe Rust code (SAFETY comments, risky APIs).")
    p.add_argument("path", type=Path, help="crate or workspace directory, or one .rs file")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--inventory", action="store_true", help="also list every unsafe item in text output")
    p.add_argument("--fail-on", choices=SEVERITIES, default="medium", help="exit 1 at this severity (default medium)")
    args = p.parse_args(argv)
    if not args.path.exists():
        print(f"error: {args.path} not found", file=sys.stderr)
        return 2
    root = args.path if args.path.is_dir() else args.path.parent
    inventory, findings = [], []
    for f in iter_rust_files(args.path):
        inv, fnd = scan_file(f, root)
        inventory += inv
        findings += fnd
    crates = crate_attrs(root) if args.path.is_dir() else []
    findings.sort(key=lambda f: (-SEVERITIES.index(f["severity"]), f["file"], f["line"]))
    counts = {}
    for item in inventory:
        counts[item["kind"]] = counts.get(item["kind"], 0) + 1
    if args.json:
        print(json.dumps({"counts": counts, "crates": crates, "inventory": inventory, "findings": findings}, indent=2))
    else:
        print("Unsafe inventory: " + (", ".join(f"{v} {k}" for k, v in sorted(counts.items())) or "none"))
        for c in crates:
            print(f"  crate {c['crate']}: {', '.join(c['attributes']) or 'no unsafe lint attributes'}")
        if args.inventory:
            for item in inventory:
                extra = "" if item.get("safety_comment", True) else "  (no SAFETY comment)"
                print(f"  {item['file']}:{item['line']} {item['kind']} {item.get('name', '')}{extra}")
        for f in findings:
            print(f"[{f['severity'].upper()}] {f['file']}:{f['line']} {f['check']}: {f['message']}")
            print(f"    {f['code']}\n    fix: {f['fix']}")
        print(f"\n{sum(counts.values())} unsafe item(s), {len(findings)} finding(s)")
    threshold = SEVERITIES.index(args.fail_on)
    return 1 if any(SEVERITIES.index(f["severity"]) >= threshold for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
