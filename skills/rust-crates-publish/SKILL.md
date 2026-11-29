---
name: rust-crates-publish
description: Release and publish Rust crates to crates.io safely - required and recommended Cargo.toml metadata, SemVer and breaking-change checks with cargo-semver-checks, CHANGELOG and git tags, cargo package --list and publish --dry-run, publishing workspace crates in dependency order, crates.io trusted publishing or scoped tokens from CI, yanking, and release-plz or cargo-release automation. Includes an offline pre-flight script that checks description and license, keywords and categories against crates.io limits, SemVer version, path, git and wildcard dependencies that crates.io rejects, estimated package size against the 10 MB limit, the CHANGELOG entry and the release tag. Use when the user wants to publish a crate, cut a release, bump a version, check for breaking changes, fix "cargo publish" errors, or automate releases.
license: MIT
compatibility: Python 3.11+ standard library only for the pre-flight check. Publishing needs cargo and a crates.io account; the agent never handles the token.
metadata:
  author: Saizul Amin
  version: "0.1.0"
---

# Publishing to crates.io

Goal: a release that builds for users exactly as tested, with correct metadata, a
SemVer-correct version, a changelog entry and a matching tag. Publishing is permanent
(versions can be yanked, never deleted or overwritten), so every step before
`cargo publish` is a dry run.

Paths below are relative to this skill's folder (in Claude Code: `${CLAUDE_SKILL_DIR}`).

## When to use

- "Publish this crate", "release 0.3.0", "what version should this be?"
- `cargo publish` errors: missing description/license, path or git dependencies,
  "all dependencies must have a version requirement specified", package too large
- Releasing several workspace crates, automating releases from CI

## When not to use

- Dependency hygiene before a release: `rust-dependency-audit` (run it first)
- CI for tests and lints: `rust-lint-ci`
- Workspace layout and inheritance: `rust-workspace-setup`

## Workflow

1. **Pre-flight** (read-only, offline), per crate to publish:
   ```bash
   python3 scripts/publish_check.py crates/mycrate
   python3 scripts/publish_check.py crates/mycrate --tag v0.3.0 --json
   ```
   Fix every `high` and `medium` finding; field reference in
   [references/release.md](references/release.md#metadata).
2. **Pick the version** with SemVer rules for Rust (0.x: minor = breaking), then check:
   ```bash
   cargo install --locked cargo-semver-checks   # ask before installing
   cargo semver-checks check-release -p mycrate
   ```
   If it reports breaking changes, the version must be a major bump (or minor for 0.x).
   Breaking-change table in [references/release.md](references/release.md#semver-in-rust).
3. **Update** `version`, the CHANGELOG section (date, Added/Changed/Fixed/Removed) and
   README examples. Show the diff to the user.
4. **Build exactly what will be uploaded**:
   ```bash
   cargo package --list -p mycrate        # files in the .crate; look for test data, secrets, .env
   cargo publish --dry-run -p mycrate     # builds the packaged crate from a clean copy
   cargo test --workspace --all-features && cargo doc --no-deps -p mycrate
   ```
   Stop if `--list` shows anything private.
5. **Publish only with explicit confirmation** from the user, naming crate and version.
   Prefer that the user runs it, or that CI does via trusted publishing. Never ask for,
   print or store a crates.io token.
   ```bash
   cargo publish -p mycrate               # user runs this, or CI on tag push
   git tag v0.3.0 && git push origin v0.3.0
   ```
   Workspaces: publish in dependency order (leaf crates first); recent cargo can
   publish several packages at once (`cargo publish --workspace`), check your version.
6. **After publishing**: check the crates.io page and the docs.rs build, create the GitHub
   release from the changelog section. If the release is broken, publish a fix and
   `cargo yank --version 0.3.0 mycrate` (yank stops new lockfiles from picking it; it does
   not delete anything).

## Automation options

| Tool | What it does |
| --- | --- |
| release-plz | opens a release PR with version bumps + changelog from conventional commits, publishes on merge |
| cargo-release | local `cargo release minor --execute`: bump, commit, tag, publish, push |
| plain CI | tag push -> workflow runs tests, `cargo publish` with trusted publishing |

Workflow sketches and the trusted-publishing setup are in
[references/release.md](references/release.md#publishing-from-ci).

## Output

```
publish_check tiny-slug 1.2.0: READY (1 info)
semver-checks: no breaking changes since 1.1.0 -> minor bump is correct
cargo package --list: 9 files, 14 KiB; cargo publish --dry-run: ok
Next (needs your confirmation): cargo publish -p tiny-slug && git tag v1.2.0 && git push origin v1.2.0
```
