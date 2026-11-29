#!/usr/bin/env python3
"""Pre-flight check before `cargo publish` (read-only, offline, Python 3.11+).

Checks one crate's Cargo.toml (resolving `x.workspace = true` from the workspace root):
required crates.io metadata (description, license or license-file), recommended metadata
(repository, readme, rust-version, keywords, categories), crates.io limits (max 5 keywords
of up to 20 ASCII characters, max 5 categories, known category slugs), a valid SemVer
version, dependencies crates.io rejects (path or git without version, `*`), an estimated
package size against the 10 MB crates.io limit, a CHANGELOG entry for the version and,
with --tag, that the git tag matches the version.

Exit codes: 0 = ready (no findings at or above --fail-on), 1 = findings, 2 = error.
"""

from __future__ import annotations

import argparse
import fnmatch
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
SEMVER_RE = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
KEYWORD_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_+-]{0,19}$")
SPDX_TOKEN_RE = re.compile(r"^[A-Za-z0-9.+-]+$")
MAX_BYTES = 10 * 1024 * 1024
# Top-level category slugs on crates.io (subcategories use `parent::child`).
CATEGORIES = {
    "accessibility", "aerospace", "algorithms", "api-bindings", "asynchronous", "authentication",
    "caching", "command-line-interface", "command-line-utilities", "compilers", "compression",
    "computer-vision", "concurrency", "config", "cryptography", "data-structures", "database",
    "database-implementations", "date-and-time", "development-tools", "email", "embedded",
    "emulators", "encoding", "external-ffi-bindings", "filesystem", "finance", "game-development",
    "game-engines", "games", "graphics", "gui", "hardware-support", "internationalization",
    "localization", "mathematics", "memory-management", "multimedia", "network-programming",
    "no-std", "os", "parser-implementations", "parsing", "rendering", "rust-patterns", "science",
    "simulation", "template-engine", "text-editors", "text-processing", "value-formatting",
    "virtualization", "visualization", "wasm", "web-programming",
}  # fmt: skip
DEFAULT_EXCLUDES = {"target", ".git", ".github", "node_modules"}
DEP_TABLES = ("dependencies", "build-dependencies", "dev-dependencies")


def load_toml(path: Path) -> dict:
    with path.open("rb") as fh:
        return tomllib.load(fh)


def find_workspace(crate: Path) -> dict:
    for parent in [crate, *crate.parents]:
        manifest = parent / "Cargo.toml"
        if manifest.is_file():
            data = load_toml(manifest)
            if "workspace" in data:
                return data["workspace"]
    return {}


def resolve_package(pkg: dict, ws_pkg: dict) -> dict:
    out = {}
    for k, v in pkg.items():
        if isinstance(v, dict) and v.get("workspace") is True:
            if k in ws_pkg:
                out[k] = ws_pkg[k]
        else:
            out[k] = v
    return out


def estimate_size(crate: Path, include: list[str] | None, exclude: list[str]) -> tuple[int, list[tuple[int, str]]]:
    total, files = 0, []
    for f in crate.rglob("*"):
        if not f.is_file():
            continue
        rel = f.relative_to(crate).as_posix()
        if rel.split("/")[0] in DEFAULT_EXCLUDES:
            continue
        if any((p / "Cargo.toml").is_file() for p in f.relative_to(crate).parents if str(p) != "."):
            continue  # nested crate, not packaged
        if include is not None:
            if not any(
                fnmatch.fnmatch(rel, pat.lstrip("/")) or rel.startswith(pat.strip("/") + "/") for pat in include
            ):
                if rel != "Cargo.toml":
                    continue
        elif any(fnmatch.fnmatch(rel, pat.lstrip("/")) or rel.startswith(pat.strip("/") + "/") for pat in exclude):
            continue
        size = f.stat().st_size
        total += size
        files.append((size, rel))
    files.sort(reverse=True)
    return total, files[:5]


def check(crate: Path, tag: str | None = None) -> tuple[list[dict], dict]:
    findings: list[dict] = []

    def add(sev: str, check_id: str, message: str, fix: str) -> None:
        findings.append({"severity": sev, "check": check_id, "message": message, "fix": fix})

    data = load_toml(crate / "Cargo.toml")
    if "package" not in data:
        raise ValueError("Cargo.toml has no [package] (point at a crate, not a virtual workspace root)")
    ws = find_workspace(crate)
    pkg = resolve_package(data["package"], ws.get("package") or {})
    name = pkg.get("name", "")
    info = {"name": name, "version": pkg.get("version"), "publish": pkg.get("publish", True)}
    if pkg.get("publish") is False or pkg.get("publish") == []:
        add(
            "info",
            "publish-disabled",
            "publish = false: cargo publish refuses this crate",
            "remove it when the crate should be released",
        )

    version = pkg.get("version")
    if not version:
        add("high", "missing-version", "no version (since Cargo 1.75 it defaults to 0.0.0)", 'set version = "0.1.0"')
    elif not SEMVER_RE.match(str(version)):
        add("high", "invalid-version", f"version '{version}' is not SemVer", "use MAJOR.MINOR.PATCH")
    elif str(version).startswith("0.0."):
        add(
            "info",
            "zero-zero-version",
            f"0.0.x ({version}): every release is a breaking change for users",
            "start at 0.1.0 unless that is intended",
        )

    if not str(pkg.get("description", "")).strip():
        add("high", "missing-description", "crates.io requires `description`", "add a one-sentence description")
    lic, lic_file = pkg.get("license"), pkg.get("license-file")
    if not lic and not lic_file:
        add(
            "high",
            "missing-license",
            "crates.io requires `license` (SPDX) or `license-file`",
            'add license = "MIT OR Apache-2.0" (or your license)',
        )
    if lic:
        tokens = re.split(r"\s+(?:OR|AND|WITH)\s+|[()]", str(lic))
        bad = [t for t in (t.strip() for t in tokens) if t and not SPDX_TOKEN_RE.match(t)]
        if "/" in str(lic):
            add("medium", "license-slash", f"license '{lic}' uses '/', deprecated", "write 'MIT OR Apache-2.0'")
        elif bad:
            add(
                "medium",
                "license-not-spdx",
                f"license '{lic}' is not an SPDX expression",
                "use SPDX ids joined by OR/AND",
            )
    if lic_file and not (crate / lic_file).is_file():
        add("high", "license-file-missing", f"license-file '{lic_file}' does not exist", "add the file or fix the path")
    if lic and not any(
        (crate / n).is_file()
        for n in ("LICENSE", "LICENSE.md", "LICENSE.txt", "LICENSE-MIT", "LICENSE-APACHE", "COPYING")
    ):
        add(
            "low",
            "no-license-text",
            "no LICENSE file in the crate directory (it is not packaged)",
            "copy the license text into the crate or use `include`",
        )

    if not pkg.get("repository"):
        add(
            "low",
            "missing-repository",
            "no `repository` link on crates.io",
            'add repository = "https://github.com/<owner>/<repo>"',
        )
    readme = pkg.get("readme")
    if readme and readme is not True and not (crate / str(readme)).is_file():
        add("medium", "readme-missing", f"readme '{readme}' does not exist", "fix the path")
    elif readme is None and not any((crate / n).is_file() for n in ("README.md", "README.txt", "README")):
        add(
            "low", "no-readme", "no README: the crates.io page will be empty", "add README.md (picked up automatically)"
        )
    if not pkg.get("rust-version"):
        add(
            "low",
            "missing-rust-version",
            "no `rust-version` (MSRV): users get confusing errors on old compilers",
            "set rust-version and test it in CI",
        )
    if not (pkg.get("documentation") or pkg.get("homepage")):
        add(
            "info",
            "no-docs-link",
            "no documentation/homepage (docs.rs is linked automatically for libraries)",
            "optional",
        )

    keywords = pkg.get("keywords") or []
    if not keywords:
        add("low", "no-keywords", "no keywords: harder to find in crates.io search", "add up to 5 keywords")
    if len(keywords) > 5:
        add("high", "too-many-keywords", f"{len(keywords)} keywords (crates.io allows 5)", "keep the 5 most relevant")
    for kw in keywords:
        if not KEYWORD_RE.match(str(kw)):
            add(
                "high",
                "invalid-keyword",
                f"keyword '{kw}': must be ASCII, start with a letter, max 20 chars (letters, digits, _ - +)",
                "shorten or rename it",
            )
    categories = pkg.get("categories") or []
    if len(categories) > 5:
        add("high", "too-many-categories", f"{len(categories)} categories (crates.io allows 5)", "keep 5")
    for cat in categories:
        if str(cat).split("::")[0] not in CATEGORIES:
            add(
                "medium",
                "unknown-category",
                f"category '{cat}' is not a crates.io slug (it would be ignored or rejected)",
                "pick slugs from https://crates.io/category_slugs",
            )

    for table in DEP_TABLES:
        for dep, spec in (data.get(table) or {}).items():
            if isinstance(spec, dict) and spec.get("workspace") is True:
                base = (ws.get("dependencies") or {}).get(dep)
                spec = {**(base if isinstance(base, dict) else {"version": base} if base else {}), **spec}
            ver = spec if isinstance(spec, str) else spec.get("version") if isinstance(spec, dict) else None
            if ver == "*":
                add(
                    "high",
                    "wildcard-dependency",
                    f'{table}.{dep} = "*" is rejected by crates.io',
                    "use a caret requirement",
                )
            if isinstance(spec, dict) and table != "dev-dependencies" and ver is None:
                if "path" in spec:
                    add(
                        "high",
                        "path-dependency",
                        f"{table}.{dep} is a path dependency without version",
                        'publish it first and add version = "x.y"',
                    )
                if "git" in spec:
                    add(
                        "high",
                        "git-dependency",
                        f"{table}.{dep} is a git dependency without version (crates.io does not allow git)",
                        "depend on a crates.io release",
                    )

    total, biggest = estimate_size(crate, pkg.get("include"), pkg.get("exclude") or [])
    info["estimated_bytes"] = total
    if total > MAX_BYTES:
        top = ", ".join(f"{rel} ({size // 1024} KiB)" for size, rel in biggest)
        add(
            "high",
            "package-too-large",
            f"estimated package size {total / 1048576:.1f} MiB exceeds 10 MiB; largest: {top}",
            "add `exclude`/`include` and confirm with `cargo package --list`",
        )
    elif total > MAX_BYTES // 2:
        add(
            "low",
            "package-large",
            f"estimated package size {total / 1048576:.1f} MiB",
            "check `cargo package --list` for test data and assets",
        )

    changelog = next((crate / n for n in ("CHANGELOG.md", "CHANGES.md") if (crate / n).is_file()), None)
    if changelog is None and ws:
        changelog = next((p / "CHANGELOG.md" for p in crate.parents if (p / "CHANGELOG.md").is_file()), None)
    if changelog is None:
        add("low", "no-changelog", "no CHANGELOG.md", "keep a changelog so users know what changed")
    elif version and str(version) not in changelog.read_text(encoding="utf-8", errors="replace"):
        add(
            "medium",
            "changelog-missing-version",
            f"{changelog.name} has no entry for {version}",
            f"add a '## [{version}]' section",
        )

    if tag is not None and version:
        expected = {str(version), f"v{version}", f"{name}-v{version}", f"{name}-{version}", f"{name}@{version}"}
        if tag not in expected:
            add(
                "high",
                "tag-mismatch",
                f"tag '{tag}' does not match version {version}",
                f"tag as v{version} (or {name}-v{version} in a workspace)",
            )
    return findings, info


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Pre-flight checks for publishing a crate to crates.io (offline).")
    p.add_argument("path", nargs="?", type=Path, default=Path("."), help="crate directory (default .)")
    p.add_argument("--tag", help="git tag that will be released, e.g. v1.2.0")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--fail-on", choices=SEVERITIES, default="medium", help="exit 1 at this severity (default medium)")
    args = p.parse_args(argv)
    crate = args.path.parent if args.path.is_file() else args.path
    if not (crate / "Cargo.toml").is_file():
        print(f"error: no Cargo.toml in {crate}", file=sys.stderr)
        return 2
    try:
        findings, info = check(crate, args.tag)
    except (tomllib.TOMLDecodeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    findings.sort(key=lambda f: (-SEVERITIES.index(f["severity"]), f["check"]))
    threshold = SEVERITIES.index(args.fail_on)
    blocked = any(SEVERITIES.index(f["severity"]) >= threshold for f in findings)
    if args.json:
        print(json.dumps({**info, "ready": not blocked, "findings": findings}, indent=2))
    else:
        print(f"{info['name']} {info['version']}: estimated {info.get('estimated_bytes', 0) // 1024} KiB")
        for f in findings:
            print(f"[{f['severity'].upper()}] {f['check']}: {f['message']}\n    fix: {f['fix']}")
        print("\nNOT READY" if blocked else "\nREADY for `cargo publish --dry-run`")
    return 1 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())
