# Test patterns

## What goes where

| Kind | Location | Sees | Run with |
| --- | --- | --- | --- |
| Unit | `#[cfg(test)] mod tests` in the same file | private items | `cargo test` |
| Integration | `tests/<name>.rs` (shared helpers in `tests/common/mod.rs`) | public API only | `cargo test --test <name>` |
| Doc | ```` ``` ```` blocks in `///` / `//!` | public API | `cargo test --doc` (libraries only) |
| Property | `proptest!` inside unit or integration tests | either | `cargo test` |
| Snapshot | `insta::assert_snapshot!` / `assert_json_snapshot!` | either | `cargo insta test --review` |
| Bench | `benches/<name>.rs` + `[[bench]] harness = false` | public API | `cargo bench` |

Binary crates: move logic into `src/lib.rs` and keep `main.rs` thin, otherwise there is
nothing for integration or doc tests to call. CLI end-to-end tests use `assert_cmd`.

## Unit test template

```rust
#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_key_value() {
        let cfg = parse("port = 8080").unwrap();
        assert_eq!(cfg.port, 8080);
    }

    #[test]
    fn rejects_missing_equals() {
        let err = parse("port 8080").unwrap_err();
        assert!(matches!(err, ParseError::Syntax { line: 1 }), "got {err:?}");
    }

    #[test]
    fn result_style() -> Result<(), ParseError> {
        assert_eq!(parse("a = 1")?.get("a"), Some("1"));
        Ok(())
    }
}
```

## Property tests (proptest)

```rust
use proptest::prelude::*;

proptest! {
    #[test]
    fn roundtrip(cfg in any::<Config>()) {          // needs Arbitrary (derive via proptest-derive)
        let text = format_config(&cfg);
        prop_assert_eq!(parse(&text).unwrap(), cfg);
    }

    #[test]
    fn never_panics(s in "\\PC*") {                  // any printable string
        let _ = parse(&s);
    }

    #[test]
    fn sorted_output(mut v in prop::collection::vec(any::<i32>(), 0..100)) {
        my_sort(&mut v);
        prop_assert!(v.windows(2).all(|w| w[0] <= w[1]));
    }
}
```

Good properties: round trip (decode(encode(x)) == x), invariants (sorted, length
preserved), equivalence with a simple reference implementation, "never panics".
Commit `proptest-regressions/` files: they replay past failures.

## Snapshot tests (insta)

```rust
#[test]
fn renders_report() {
    insta::assert_snapshot!(render(&sample_report()));
}
```

`cargo insta test` then `cargo insta review` to accept. Snapshots live in `snapshots/`
next to the test and must be committed. Use redactions for timestamps and ids.

## Parameterised tests (rstest)

```rust
use rstest::rstest;

#[rstest]
#[case("", false)]
#[case("a@b.example", true)]
#[case("no-at-sign", false)]
fn validates_email(#[case] input: &str, #[case] ok: bool) {
    assert_eq!(is_valid_email(input), ok);
}
```

## Async tests

```rust
#[tokio::test]
async fn fetches() { /* ... */ }

#[tokio::test(start_paused = true)]
async fn retries_after_backoff() {
    let handle = tokio::spawn(retrying_call());
    tokio::time::advance(Duration::from_secs(30)).await;   // no real waiting
    assert!(handle.await.unwrap().is_ok());
}
```

`start_paused` needs tokio's `test-util` feature in dev-dependencies.

## Fixtures and isolation

- Files: `let dir = tempfile::tempdir()?;` (deleted on drop).
- Network: bind `127.0.0.1:0` and read the port back; mock HTTP with `wiremock`.
- Env vars: avoid `std::env::set_var` in tests (process-global, unsafe in edition 2024);
  pass configuration explicitly.
- Shared expensive setup: `std::sync::LazyLock` in a `tests/common` module.

## Doc tests

````rust
/// Splits a `key = value` line.
///
/// ```
/// assert_eq!(mylib::split("a = 1"), Some(("a", "1")));
/// ```
///
/// Errors are shown with `?` by returning a Result from the example:
///
/// ```
/// # fn main() -> Result<(), mylib::ParseError> {
/// let cfg = mylib::parse("port = 80")?;
/// # Ok(())
/// # }
/// ```
pub fn split(line: &str) -> Option<(&str, &str)> { /* ... */ }
````

Lines starting with `# ` are hidden in the docs but compiled. Use `no_run` for examples
that need network, `compile_fail` to document what must not compile, `ignore` rarely.

## Coverage

```bash
cargo install cargo-llvm-cov            # ask before installing
cargo llvm-cov --workspace --all-features --html
cargo llvm-cov --workspace --lcov --output-path lcov.info   # for Codecov and similar
```

Use coverage to find untested branches, not as a target number.
