---
name: rust-testing-benches
description: Plan and improve Rust tests and benchmarks - unit tests in cfg(test) modules, integration tests in tests/, doc tests, property tests with proptest, snapshot tests with insta, parameterised tests with rstest, async tests with tokio test and paused time, cargo-nextest, coverage with cargo-llvm-cov, and benchmarks with criterion or divan (harness = false). Includes an inventory script that counts unit, integration, doc and property tests and benches per crate and flags benches missing harness = false, should_panic without expected, ignore without a reason, sleeps in tests, doc tests in binary-only crates and library crates without tests. Use when the user asks how to test a Rust crate, to add property or snapshot tests, set up criterion, measure coverage, speed up cargo test, or sees "cargo bench" fail with a duplicate main.
license: MIT
compatibility: Python 3.11+ standard library only. cargo-nextest, cargo-llvm-cov and criterion are optional tools the workflow can recommend.
metadata:
  author: Saizul Amin
  version: "0.1.0"
---

# Rust testing and benchmarks

Goal: fast unit tests next to the code, integration tests for the public API, doc
examples that compile, property tests for parsers and invariants, and benchmarks that
are statistically meaningful before anyone claims a speed-up.

Paths below are relative to this skill's folder (in Claude Code: `${CLAUDE_SKILL_DIR}`).

## When to use

- "Write tests for this crate", "what should I test?", "add property tests"
- Setting up criterion/divan benchmarks or comparing performance before and after
- Coverage reports, flaky tests, slow `cargo test`
- `cargo bench` fails (criterion bench without `harness = false`)

## When not to use

- CI wiring for tests (matrix, caching): `rust-lint-ci`
- Testing unsafe code for UB with Miri: `rust-unsafe-review`
- Async design problems found while testing: `rust-async-review`

## Workflow

1. **Inventory** (read-only):
   ```bash
   python3 scripts/test_inventory.py .
   python3 scripts/test_inventory.py . --json
   ```
   Fix `high` findings first (benches that cannot run).
2. **Decide what to test** per public item, using
   [references/patterns.md](references/patterns.md#what-goes-where):
   - pure logic -> unit tests in `#[cfg(test)] mod tests` next to the code
   - public API and cross-module flows -> `tests/*.rs` (compiled as separate crates)
   - usage examples -> doc tests (they run with `cargo test --doc` for libraries only)
   - parsers, encoders, data structures -> proptest round-trip / invariant properties
   - large outputs (rendered text, JSON, CLI output) -> insta snapshots
3. **Write tests** with the templates in [references/patterns.md](references/patterns.md).
   Name tests after the behaviour (`rejects_empty_input`), assert on specific values or
   error variants (`assert!(matches!(err, Error::Empty))`), and keep each test
   independent (no shared files without `tempfile`).
4. **Run them**:
   ```bash
   cargo test --workspace --all-features
   cargo nextest run --workspace          # faster, per-test processes (doc tests: cargo test --doc)
   cargo llvm-cov --workspace --html      # coverage report in target/llvm-cov/html
   ```
5. **Benchmarks** (only when performance matters): criterion or divan in `benches/`, a
   `[[bench]]` entry with `harness = false`, `std::hint::black_box` around inputs, and a
   saved baseline:
   ```bash
   cargo bench --bench parse -- --save-baseline before
   # change the code
   cargo bench --bench parse -- --baseline before
   ```
   Report the change only if criterion marks it as significant; run on a quiet machine,
   not in shared CI runners, for absolute numbers. Setup in
   [references/benches.md](references/benches.md).
6. **Re-run the inventory** and report counts before and after.

## Decision points

- Test private functions from the same module's `tests` submodule (`use super::*`);
  do not make things `pub` for tests.
- Flaky because of time: `#[tokio::test(start_paused = true)]` and `tokio::time::advance`;
  because of ports: bind to port 0; because of files: `tempfile::tempdir()`.
- Slow test suite: `cargo nextest`, split out `#[ignore = "slow"]` tests and run them in a
  separate CI job with `cargo test -- --ignored`.
- `#[should_panic]` always with `expected = "..."`; prefer returning `Result` and asserting
  the error.

## Output

```
crate   unit integ doc prop bench
calc       4     1   2    1     2   -> after: 11 / 3 / 5 / 3 / 2
Fixed: [[bench]] eval harness = false (cargo bench failed before)
Added: proptest round-trip for parse/format, insta snapshot for render()
Coverage (cargo llvm-cov): 61% -> 84% lines
```
