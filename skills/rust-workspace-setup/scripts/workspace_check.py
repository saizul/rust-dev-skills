#!/usr/bin/env python3
"""Check a Cargo workspace layout for common mistakes (read-only, needs Python 3.11+).

Reads the root Cargo.toml and every member's Cargo.toml and reports: members that do
not exist, a virtual workspace without `resolver`, members without `edition` (defaults
to 2015), `x.workspace = true` keys the root does not define, the same dependency pinned
differently in several members (move it to [workspace.dependencies]), [profile]/[patch]
in members (ignored by cargo), members that do not inherit [workspace.package] or
[workspace.lints], and crates under the root that are not in `members` or `exclude`.

Exit codes: 0 = no findings at or above --fail-on, 1 = findings, 2 = error.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    print("error: Python 3.11+ is required (tomllib)", file=sys.stderr)
    sys.exit(2)

SEVERITIES = ["info", "low", "medium", "high"]
SKIP_DIRS = {"target", ".git", "node_modules"}
DEP_TABLES = ("dependencies", "dev-dependencies", "build-dependencies")
INHERITABLE = (
    "version",
    "authors",
    "description",
    "documentation",
    "readme",
    "homepage",
    "repository",
    "license",
    "license-file",
    "keywords",
    "categories",
    "edition",
    "rust-version",
    "exclude",
    "include",
    "publish",
)


def load_toml(path: Path) -> dict:
    with path.open("rb") as fh:
        return tomllib.load(fh)


def expand_members(root: Path, patterns: list[str]) -> tuple[list[Path], list[str]]:
    found, missing = [], []
    for pat in patterns:
        if any(ch in pat for ch in "*?["):
            matches = sorted(p for p in root.glob(pat) if p.is_dir() and (p / "Cargo.toml").is_file())
            if not matches:
                missing.append(pat)
            found += matches
        else:
            p = root / pat
            if (p / "Cargo.toml").is_file():
                found.append(p)
            else:
                missing.append(pat)
    unique = []
    for p in found:
        if p.resolve() not in [u.resolve() for u in unique]:
            unique.append(p)
    return unique, missing


def dep_entries(manifest: dict):
    """Yield (table, name, spec) for every dependency, including target-specific ones."""
    for table in DEP_TABLES:
        for name, spec in (manifest.get(table) or {}).items():
            yield table, name, spec
    for tname, target in (manifest.get("target") or {}).items():
        for table in DEP_TABLES:
            for name, spec in (target.get(table) or {}).items():
                yield f"target.{tname}.{table}", name, spec


def check(root: Path) -> tuple[list[dict], dict]:
    findings: list[dict] = []

    def add(sev: str, check_id: str, where: str, message: str, fix: str) -> None:
        findings.append({"severity": sev, "check": check_id, "file": where, "message": message, "fix": fix})

    root_manifest = root / "Cargo.toml"
    data = load_toml(root_manifest)
    ws = data.get("workspace")
    info = {"virtual": "package" not in data, "members": []}
    if ws is None:
        add(
            "info",
            "not-a-workspace",
            "Cargo.toml",
            "no [workspace] table: single-crate project",
            "add [workspace] when a second crate appears",
        )
        return findings, info
    patterns = ws.get("members") or []
    members, missing = expand_members(root, patterns)
    for pat in missing:
        add(
            "high",
            "missing-member",
            "Cargo.toml",
            f"workspace member '{pat}' has no Cargo.toml",
            "fix the path or remove it from members",
        )
    if "package" in data and root not in members:
        members.insert(0, root)
    info["members"] = [str(m.relative_to(root)) or "." for m in members]

    resolver = ws.get("resolver")
    editions = set()
    ws_pkg = ws.get("package") or {}
    ws_deps = ws.get("dependencies") or {}
    has_ws_lints = "lints" in ws
    if info["virtual"] and resolver is None:
        add(
            "medium",
            "missing-resolver",
            "Cargo.toml",
            "virtual workspace without `resolver`: cargo falls back to resolver 1 (feature unification surprises)",
            'set resolver = "2" (edition 2021) or "3" (edition 2024) in [workspace]',
        )

    exclude = [str((root / e).resolve()) for e in ws.get("exclude") or []]
    member_set = {m.resolve() for m in members}
    versions: dict[str, dict[str, str]] = {}
    for m in members:
        rel = str((m / "Cargo.toml").relative_to(root))
        md = data if m == root else load_toml(m / "Cargo.toml")
        pkg = md.get("package") or {}
        if not pkg:
            add(
                "high",
                "member-without-package",
                rel,
                "member manifest has no [package]",
                "add [package] or remove it from members",
            )
            continue
        edition = pkg.get("edition")
        if isinstance(edition, dict) and edition.get("workspace"):
            edition = ws_pkg.get("edition")
            if edition is None:
                add(
                    "high",
                    "undefined-workspace-key",
                    rel,
                    "edition.workspace = true but [workspace.package] has no edition",
                    "add edition to [workspace.package]",
                )
        if edition is None and not isinstance(pkg.get("edition"), dict):
            add(
                "high",
                "missing-edition",
                rel,
                "no `edition`: cargo uses edition 2015",
                'set edition.workspace = true or edition = "2024"',
            )
        elif edition:
            editions.add(str(edition))
        for key, value in pkg.items():
            if isinstance(value, dict) and value.get("workspace") is True:
                if key not in INHERITABLE:
                    add("medium", "not-inheritable", rel, f"package.{key} cannot be inherited", "set it directly")
                elif key not in ws_pkg:
                    add(
                        "high",
                        "undefined-workspace-key",
                        rel,
                        f"package.{key}.workspace = true but [workspace.package] has no {key}",
                        f"add {key} to [workspace.package]",
                    )
            elif key in ws_pkg and key in ("edition", "rust-version", "license", "repository", "authors") and m != root:
                add(
                    "low",
                    "not-inherited",
                    rel,
                    f"package.{key} is set locally although [workspace.package] defines it",
                    f"use {key}.workspace = true",
                )
        for table, name, spec in dep_entries(md):
            if isinstance(spec, dict) and spec.get("workspace") is True:
                if name not in ws_deps:
                    add(
                        "high",
                        "undefined-workspace-dep",
                        rel,
                        f"{table}.{name}.workspace = true but [workspace.dependencies] has no {name}",
                        f"add {name} to [workspace.dependencies]",
                    )
                continue
            if isinstance(spec, dict) and "path" in spec:
                continue
            ver = spec if isinstance(spec, str) else (spec.get("version") if isinstance(spec, dict) else None)
            if ver:
                real = spec.get("package", name) if isinstance(spec, dict) else name
                versions.setdefault(real, {})[rel] = ver
        if m != root:
            for section in ("profile", "patch", "replace"):
                if section in md:
                    add(
                        "medium",
                        f"{section}-in-member",
                        rel,
                        f"[{section}] in a member is ignored by cargo",
                        "move it to the workspace root Cargo.toml",
                    )
            if has_ws_lints and not (isinstance(md.get("lints"), dict) and md["lints"].get("workspace") is True):
                add(
                    "low",
                    "lints-not-inherited",
                    rel,
                    "[workspace.lints] exists but this member does not opt in",
                    "add [lints] workspace = true",
                )
            if ws_pkg and not any(isinstance(v, dict) and v.get("workspace") for v in pkg.values()):
                add(
                    "low",
                    "package-not-inherited",
                    rel,
                    "member inherits nothing from [workspace.package]",
                    "use version.workspace = true, edition.workspace = true, ...",
                )

    for dep, by_member in sorted(versions.items()):
        if len(by_member) >= 2 and dep not in ws_deps:
            distinct = sorted(set(by_member.values()))
            sev = "medium" if len(distinct) > 1 else "low"
            msg = f"'{dep}' is declared in {len(by_member)} members" + (
                f" with different requirements {distinct}" if len(distinct) > 1 else ""
            )
            add(
                sev,
                "duplicate-dependency",
                "Cargo.toml",
                msg,
                f"declare it once in [workspace.dependencies] and use {dep}.workspace = true",
            )
    if len(editions) > 1:
        add(
            "low",
            "mixed-editions",
            "Cargo.toml",
            f"members use different editions: {sorted(editions)}",
            "move all members to one edition via [workspace.package]",
        )

    for manifest in sorted(root.rglob("Cargo.toml")):
        rel_parts = manifest.relative_to(root).parts
        if manifest == root_manifest or any(p in SKIP_DIRS for p in rel_parts):
            continue
        crate = manifest.parent.resolve()
        if crate in member_set or any(str(crate).startswith(e) for e in exclude):
            continue
        rel = str(manifest.parent.relative_to(root))
        if any(fnmatch.fnmatch(rel, pat) for pat in patterns):
            continue
        try:
            sub = load_toml(manifest)
        except tomllib.TOMLDecodeError:
            continue
        if "workspace" in sub:
            continue
        add(
            "low",
            "orphan-crate",
            rel + "/Cargo.toml",
            "crate inside the workspace directory but not in members or exclude",
            "add it to members or exclude (cargo errors when building it)",
        )
    info["editions"] = sorted(editions)
    info["resolver"] = resolver
    return findings, info


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Check a Cargo workspace (members, resolver, inheritance, duplicated deps)."
    )
    p.add_argument("path", nargs="?", type=Path, default=Path("."), help="workspace root (default .)")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--fail-on", choices=SEVERITIES, default="medium", help="exit 1 at this severity (default medium)")
    args = p.parse_args(argv)
    root = args.path
    if root.is_file():
        root = root.parent
    if not (root / "Cargo.toml").is_file():
        print(f"error: no Cargo.toml in {root}", file=sys.stderr)
        return 2
    try:
        findings, info = check(root)
    except tomllib.TOMLDecodeError as exc:
        print(f"error: invalid TOML: {exc}", file=sys.stderr)
        return 2
    findings.sort(key=lambda f: (-SEVERITIES.index(f["severity"]), f["file"], f["check"]))
    if args.json:
        print(json.dumps({**info, "findings": findings}, indent=2))
    else:
        kind = "virtual workspace" if info.get("virtual") else "workspace with root package"
        print(f"{kind}: {len(info['members'])} member(s) {info['members']}, resolver={info.get('resolver')}")
        for f in findings:
            print(f"[{f['severity'].upper()}] {f['file']} {f['check']}: {f['message']}\n    fix: {f['fix']}")
        print(f"\n{len(findings)} finding(s)")
    threshold = SEVERITIES.index(args.fail_on)
    return 1 if any(SEVERITIES.index(f["severity"]) >= threshold for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
