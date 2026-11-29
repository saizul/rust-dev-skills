# Lint levels

## Starter lint table

```toml
# Cargo.toml of a single crate: [lints.rust] / [lints.clippy]
# Workspace root: [workspace.lints.rust] / [workspace.lints.clippy], then in every member:
#   [lints]
#   workspace = true

[workspace.lints.rust]
unsafe_code = "forbid"                 # or "deny" and #[allow] at the few reviewed spots
unsafe_op_in_unsafe_fn = "deny"        # default warn in edition 2024
missing_debug_implementations = "warn"
unreachable_pub = "warn"
rust_2018_idioms = { level = "warn", priority = -1 }

[workspace.lints.clippy]
all = { level = "warn", priority = -1 }
pedantic = { level = "warn", priority = -1 }
# common pedantic allows
module_name_repetitions = "allow"
must_use_candidate = "allow"
missing_errors_doc = "allow"           # turn on for published libraries
# hand-picked restriction lints
unwrap_used = "warn"
expect_used = "warn"
dbg_macro = "warn"
todo = "warn"
print_stdout = "warn"                  # libraries only
undocumented_unsafe_blocks = "warn"
```

`priority = -1` on groups lets the single-lint entries win. Without it the single
lints may be overridden, and clippy's `lint_groups_priority` lint complains.

`unwrap_used`/`expect_used` also fire in tests unless `clippy.toml` has
`allow-unwrap-in-tests = true` and `allow-expect-in-tests = true`.

## What each level means

| Level | Effect | Use for |
| --- | --- | --- |
| `allow` | silent | false-positive-heavy lints |
| `warn` | warning, CI fails because of `-D warnings` | almost everything |
| `deny` | error even locally | invariants (`unsafe_op_in_unsafe_fn`) |
| `forbid` | error, cannot be `#[allow]`ed below | `unsafe_code` in crates that must stay safe |

## Local suppressions

```rust
#[expect(clippy::cast_possible_truncation, reason = "len is checked < u32::MAX above")]
let n = len as u32;
```

Prefer `#[expect]` (Rust 1.81+) over `#[allow]`: it warns when the lint no longer fires,
so stale suppressions get cleaned up.

## Adopting gradually

1. Turn on the table with noisy lints at `allow` and a comment `# TODO tighten`.
2. Get the build green with `-D warnings`.
3. One PR per lint: switch it to `warn`, `cargo clippy --fix`, fix the rest by hand.
4. Count remaining warnings per lint to pick the next one:
   ```bash
   cargo clippy --workspace --all-targets --message-format=json 2>/dev/null \
     | python3 ../rust-borrow-checker/scripts/diag_summary.py --level warning
   ```

## clippy.toml thresholds

| Key | Typical | Note |
| --- | --- | --- |
| `msrv` | same as `rust-version` | clippy reads `rust-version` too; set one, keep in sync |
| `too-many-arguments-threshold` | 7-8 | default 7 |
| `cognitive-complexity-threshold` | 25 | only if the lint is enabled |
| `allow-unwrap-in-tests` | true | with `unwrap_used` |
| `disallowed-methods` | list | ban APIs, e.g. `std::env::set_var` |

## rustfmt

Stable options worth setting: `max_width`, `use_field_init_shorthand`,
`use_try_shorthand`, `newline_style`, `hard_tabs`, `tab_spaces`. Everything else in
the rustfmt docs marked "unstable" is ignored by stable rustfmt with a warning. If
the team wants `imports_granularity = "Crate"` and `group_imports = "StdExternalCrate"`,
run `cargo +nightly fmt` in CI and document it in CONTRIBUTING.
