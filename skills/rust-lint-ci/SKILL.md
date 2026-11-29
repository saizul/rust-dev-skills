---
name: rust-lint-ci
description: Set up rustfmt, clippy and test CI for a Rust project - a ready GitHub Actions workflow (fmt --check, clippy -D warnings on all targets and features, tests on three OSes, rustdoc warnings, MSRV job, rust-cache), shared lint levels in [workspace.lints], stable-only rustfmt.toml and clippy.toml. Includes an auditor that finds CI that never checks formatting, clippy that cannot fail the build, missing --all-targets or --workspace, archived actions-rs actions, no cache, no MSRV job and nightly-only rustfmt options. Use when the user asks to add Rust CI, enforce cargo fmt or clippy, fix "clippy passes locally but CI fails", choose lint levels, or migrate off actions-rs.
license: MIT
compatibility: Python 3.11+ standard library only. Reads .github/workflows as text; works for other CI systems by reading the commands.
metadata:
  author: Saizul Amin
  version: "0.1.0"
---

# Rust lint and CI

Goal: formatting and lints are enforced the same way locally and in CI, warnings fail
the build, and lint levels live in one place (`[workspace.lints]`), not in scattered
`#![deny]` attributes or CI flags.

Paths below are relative to this skill's folder (in Claude Code: `${CLAUDE_SKILL_DIR}`).

## When to use

- "Add CI to my Rust repo", "make clippy fail the PR", "enforce rustfmt"
- Picking clippy lints (pedantic? restriction?) and where to configure them
- CI is slow (no cache) or uses archived `actions-rs/*`
- Clippy results differ between local and CI runs

## When not to use

- Explaining one specific compiler or clippy error: `rust-borrow-checker` (its
  `diag_summary.py` also summarises clippy JSON)
- Release automation and crates.io publishing: `rust-crates-publish`
- Dependency advisories and license policy in CI: `rust-dependency-audit`

## Workflow

1. **Audit what exists** (read-only):
   ```bash
   python3 scripts/ci_audit.py .
   python3 scripts/ci_audit.py . --json --fail-on high
   ```
2. **Adopt the workflow.** If there is no CI or it is weak, propose
   [assets/ci.yml](assets/ci.yml) as `.github/workflows/ci.yml`. Adjust before writing:
   - MSRV job toolchain = `rust-version` from Cargo.toml (or delete the job if none)
   - remove `--locked` if `Cargo.lock` is not committed (libraries may choose not to)
   - drop macOS/Windows from the matrix if the project is Linux-only
   Show the file and wait for confirmation; it replaces an existing workflow only if the user agrees.
3. **Centralise lint levels** in `Cargo.toml` (`[lints]` for one crate, `[workspace.lints]`
   plus `[lints] workspace = true` in members). Start from
   [references/lints.md](references/lints.md#starter-lint-table); groups need
   `priority = -1` so single lints can override them.
4. **Formatting config.** Use [assets/rustfmt.toml](assets/rustfmt.toml) (stable options
   only). Nightly-only options (`imports_granularity`, `group_imports`, ...) need
   `cargo +nightly fmt` everywhere; otherwise remove them. Thresholds such as `msrv` go
   into [assets/clippy.toml](assets/clippy.toml).
5. **Fix the existing warnings before turning on `-D warnings`**:
   ```bash
   cargo fmt --all
   cargo clippy --workspace --all-targets --all-features --fix --allow-dirty   # review the diff
   cargo clippy --workspace --all-targets --all-features -- -D warnings
   ```
   For large backlogs, allow noisy lints at first (`level = "allow"` with a TODO) and
   tighten one lint per PR, see [references/lints.md](references/lints.md#adopting-gradually).
6. **Verify** with `python3 scripts/ci_audit.py . --fail-on low` and the same cargo commands
   CI runs. If cargo is not installed here, give the user the commands.

## Decision points

- `-D warnings` in CI only (`cargo clippy -- -D warnings`), never `#![deny(warnings)]` in
  code: a new compiler version would break downstream builds of your crate.
- `RUSTFLAGS=-Dwarnings` for the whole job also denies rustc warnings, but changes the
  cache key; prefer the clippy argument.
- `clippy::pedantic`: worth it for libraries if added at `warn` with a few allows;
  `clippy::restriction` must never be enabled as a group, pick single lints.
- Pin the toolchain (`rust-toolchain.toml`) only for applications that need exact
  reproducibility; libraries test stable plus MSRV.

## Output

```
CI audit: 9 findings -> 0 after changes
Added: .github/workflows/ci.yml (fmt, clippy -D warnings, test x3 OS, docs, MSRV 1.85)
Cargo.toml: [workspace.lints] with rust + clippy levels; members opt in
rustfmt.toml: removed 2 nightly-only options
Run locally: cargo fmt --all --check && cargo clippy --workspace --all-targets --all-features -- -D warnings
```
