#!/usr/bin/env python3
"""Summarise cargo/rustc JSON diagnostics and attach fix hints for borrow-checker errors.

Input: the output of `cargo check --message-format=json` (or cargo build/test/clippy),
or rustc `--error-format=json`, from a file or stdin. Non-JSON lines are ignored.
Duplicates (same code, file, line, message; cargo repeats them per target) are merged.

Output: counts by level, by code/lint and by file, then each diagnostic with its primary
location, span labels, compiler help and a short hint for well-known error codes
(E0382 use after move, E0499/E0502 conflicting borrows, E0597 does not live long enough...).

Exit codes: 0 = no diagnostics at or above --fail-on, 1 = there are, 2 = input error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

LEVELS = ["note", "help", "warning", "error"]

HINTS = {
    "E0106": "missing lifetime: tie the output reference to one input (`fn f<'a>(x: &'a T) -> &'a U`) or return an owned value",
    "E0277": "trait bound not satisfied: add the bound (`T: Trait`), implement/derive the trait, or convert the value",
    "E0308": "mismatched types: read expected vs found; often a missing `&`, `.into()`, `?` or `Some(..)`",
    "E0373": "closure may outlive the borrowed value: use `move` (for threads/tasks), or clone/Arc the data first",
    "E0381": "used before initialised: give it a value on every path or use Option",
    "E0382": "use after move: borrow instead (`&x`), clone where cheap, restructure to move last, or derive Copy for small types",
    "E0384": "assigned twice to an immutable variable: declare it `let mut`, or shadow with a new `let`",
    "E0499": "two mutable borrows at once: end the first borrow earlier (scope it), split the struct/slice (`split_at_mut`), or use indices",
    "E0502": "mutable and shared borrow overlap: finish reading before writing (copy the value out, collect indices first), or limit the shared borrow's scope",
    "E0503": "value used while mutably borrowed: finish with the &mut first",
    "E0505": "moved while still borrowed: drop/stop using the reference before the move, or clone",
    "E0506": "assigned while borrowed: end the borrow before the assignment",
    "E0507": "cannot move out of a borrow: use `.clone()`, `std::mem::take`/`replace`, `Option::take`, or match on a reference (`&self.x`, `ref`)",
    "E0515": "returns a reference to a local: return the owned value (String, Vec), or take the buffer as an argument",
    "E0596": "cannot borrow as mutable: declare `let mut`, take `&mut self`/`&mut T`, or use interior mutability (Cell/RefCell/Mutex)",
    "E0597": "does not live long enough: create the value in an outer scope, return owned data, or store it in the owner (no self-referential structs)",
    "E0599": "no method found: import the trait (`use x::Trait;`), check the receiver type, or add the bound",
    "E0425": "unresolved name: typo, missing `use`, or the item is not in scope",
    "E0432": "unresolved import: check the path, crate name in Cargo.toml and feature flags",
    "E0433": "failed to resolve path: add the dependency/feature or fix the module path",
    "E0614": "cannot dereference: the value is not a reference/Box; remove the `*`",
    "E0716": "temporary dropped while borrowed: bind the temporary to a `let` first so it lives long enough",
    "E0759": "'static requirement: the value must not borrow (use owned data, Arc, or a scoped thread)",
}


def _location(msg: dict) -> tuple[str, int, int, list[str]]:
    spans = msg.get("spans") or []
    primary = next((s for s in spans if s.get("is_primary")), spans[0] if spans else None)
    labels = []
    for s in spans:
        if s.get("label"):
            labels.append(f"{s.get('file_name')}:{s.get('line_start')}: {s['label']}")
    if not primary:
        return "", 0, 0, labels
    # follow macro expansions back to the user's code
    while primary.get("expansion") and primary["expansion"].get("span"):
        primary = primary["expansion"]["span"]
    return primary.get("file_name", ""), primary.get("line_start", 0), primary.get("column_start", 0), labels


def parse_lines(lines) -> tuple[list[dict], dict]:
    diags, seen = [], set()
    meta = {"build_success": None, "json_lines": 0, "artifacts": 0}
    for raw in lines:
        raw = raw.strip()
        if not raw.startswith("{"):
            continue
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            continue
        meta["json_lines"] += 1
        reason = obj.get("reason")
        if reason == "build-finished":
            meta["build_success"] = obj.get("success")
            continue
        if reason == "compiler-artifact":
            meta["artifacts"] += 1
            continue
        if reason == "compiler-message":
            msg, target = obj.get("message") or {}, (obj.get("package_id") or "")
        elif obj.get("$message_type") == "diagnostic" or ("level" in obj and "spans" in obj):
            msg, target = obj, ""
        else:
            continue
        level = msg.get("level", "")
        text = msg.get("message", "")
        if level.startswith("error") and text.startswith(("aborting due to", "could not compile")):
            continue
        if level == "warning" and text.endswith(("warning emitted", "warnings emitted")) and not msg.get("spans"):
            continue
        code = (msg.get("code") or {}).get("code") or ""
        file, line, col, labels = _location(msg)
        key = (level, code, file, line, text)
        if key in seen:
            continue
        seen.add(key)
        helps = []
        for child in msg.get("children") or []:
            if child.get("level") in ("help", "note") and child.get("message"):
                suggestion = ""
                for s in child.get("spans") or []:
                    if s.get("suggested_replacement") is not None:
                        suggestion = f" -> `{s['suggested_replacement'].strip()}`"
                        break
                helps.append(f"{child['level']}: {child['message']}{suggestion}")
        diags.append(
            {
                "level": "error" if level.startswith("error") else level,
                "code": code,
                "message": text,
                "file": file,
                "line": line,
                "column": col,
                "labels": labels,
                "help": helps,
                "hint": HINTS.get(code, ""),
                "package": target.split(" ")[0].rsplit("#", 1)[-1] if target else "",
            }
        )
    return diags, meta


def summarise(diags: list[dict]) -> dict:
    by_level, by_code, by_file = {}, {}, {}
    for d in diags:
        by_level[d["level"]] = by_level.get(d["level"], 0) + 1
        key = d["code"] or "(no code)"
        by_code[key] = by_code.get(key, 0) + 1
        if d["file"]:
            by_file[d["file"]] = by_file.get(d["file"], 0) + 1
    order = lambda m: dict(sorted(m.items(), key=lambda kv: (-kv[1], kv[0])))  # noqa: E731
    return {"by_level": order(by_level), "by_code": order(by_code), "by_file": order(by_file)}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Summarise cargo --message-format=json diagnostics with borrow-checker hints."
    )
    p.add_argument("input", nargs="?", default="-", help="file with cargo JSON output, or - for stdin (default)")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--code", action="append", default=[], help="only show this code or lint (repeatable), e.g. E0502")
    p.add_argument("--level", choices=LEVELS, default="warning", help="lowest level to show (default warning)")
    p.add_argument("--fail-on", choices=LEVELS, default="error", help="exit 1 if any diagnostic is at this level")
    p.add_argument("--limit", type=int, default=50, help="max diagnostics in text output (default 50)")
    p.add_argument("--explain", metavar="CODE", help="print the built-in hint for an error code and exit")
    args = p.parse_args(argv)
    if args.explain:
        code = args.explain.upper()
        if code not in HINTS:
            print(f"no built-in hint for {code}; run `rustc --explain {code}`")
            return 1
        print(f"{code}: {HINTS[code]}\nFull text: rustc --explain {code}")
        return 0
    try:
        if args.input == "-":
            lines = sys.stdin.read().splitlines()
        else:
            lines = Path(args.input).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    diags, meta = parse_lines(lines)
    if meta["json_lines"] == 0:
        print("error: no JSON lines found; run cargo with --message-format=json", file=sys.stderr)
        return 2
    floor = LEVELS.index(args.level)
    shown = [d for d in diags if d["level"] in LEVELS and LEVELS.index(d["level"]) >= floor]
    if args.code:
        wanted = {c.upper() if c.upper().startswith("E") else c for c in args.code}
        shown = [d for d in shown if d["code"] in wanted or d["code"].upper() in wanted]
    shown.sort(key=lambda d: (-LEVELS.index(d["level"]), d["file"], d["line"]))
    summary = summarise(shown)
    if args.json:
        print(json.dumps({**summary, "build_success": meta["build_success"], "diagnostics": shown}, indent=2))
    else:
        lv = ", ".join(f"{v} {k}(s)" for k, v in summary["by_level"].items()) or "no diagnostics"
        print(
            f"Diagnostics: {lv}" + ("" if meta["build_success"] is None else f"; build success={meta['build_success']}")
        )
        if summary["by_code"]:
            print("By code: " + ", ".join(f"{k} x{v}" for k, v in list(summary["by_code"].items())[:15]))
        if summary["by_file"]:
            print("By file: " + ", ".join(f"{k} x{v}" for k, v in list(summary["by_file"].items())[:10]))
        for d in shown[: args.limit]:
            code = f"[{d['code']}]" if d["code"] else ""
            print(f"\n{d['level']}{code}: {d['message']}\n  --> {d['file']}:{d['line']}:{d['column']}")
            for label in d["labels"]:
                print(f"  | {label}")
            for h in d["help"][:3]:
                print(f"  = {h}")
            if d["hint"]:
                print(f"  hint: {d['hint']}")
        if len(shown) > args.limit:
            print(f"\n... {len(shown) - args.limit} more (use --limit or --json)")
    threshold = LEVELS.index(args.fail_on)
    return 1 if any(d["level"] in LEVELS and LEVELS.index(d["level"]) >= threshold for d in diags) else 0


if __name__ == "__main__":
    sys.exit(main())
