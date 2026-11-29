# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-11-29

### Added

- `rust-workspace-setup`: `workspace_check.py` (missing members, missing resolver, members
  without edition, undefined `workspace = true` keys, duplicated dependency requirements,
  `[profile]`/`[patch]` in members, missing inheritance, orphan crates) and layout templates.
- `rust-lint-ci`: `ci_audit.py` (fmt --check, clippy -D warnings / --all-targets /
  --workspace, tests, archived actions-rs, cache, MSRV job, rustdoc, `[lints]`, nightly-only
  rustfmt options), a ready GitHub Actions workflow, `rustfmt.toml`, `clippy.toml` and lint tables.
- `rust-error-handling`: `error_scan.py` (unwrap, empty expect, todo!/panic!, anyhow and
  `Box<dyn Error>` in library APIs, String errors, discarded sources) and thiserror/anyhow patterns.
- `rust-borrow-checker`: `diag_summary.py` for `cargo --message-format=json` output with
  per-code fix hints, and an explainer for E0382, E0499, E0502, E0505, E0507, E0515, E0597,
  E0716, E0373, E0106 and more.
- `rust-unsafe-review`: `unsafe_audit.py` (unsafe inventory, SAFETY comments, `# Safety`
  docs, risky operations, manual Send/Sync, `static mut`) and a per-site review checklist.
- `rust-async-review`: `async_audit.py` (blocking calls in async code, std lock guards
  across `.await`, `block_on` in async, unawaited futures, unbounded channels, detached
  spawns) and tokio patterns for shutdown, cancellation safety and timeouts.
- `rust-testing-benches`: `test_inventory.py` (unit/integration/doc/property tests and
  benches per crate, criterion `harness = false`, should_panic, ignore, sleeps) and
  templates for proptest, insta, rstest, tokio tests, criterion and divan.
- `rust-dependency-audit`: `deps_check.py` (wildcards, unpinned git, path deps, dev crates
  in dependencies, unmaintained crates, duplicate versions, git and private-registry
  sources), a `deny.toml` and remediation guide.
- `rust-crates-publish`: `publish_check.py` (crates.io metadata and limits, SemVer,
  rejected dependencies, package size, changelog entry, tag) and a release guide.
- Claude Code plugin marketplace manifest, `tools/validate_skills.py`, CI and release workflows.

[Unreleased]: https://github.com/saizul/rust-dev-skills/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/saizul/rust-dev-skills/releases/tag/v0.1.0
