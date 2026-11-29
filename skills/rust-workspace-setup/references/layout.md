# Workspace layouts and templates

## Choosing a layout

| Situation | Layout | Why |
| --- | --- | --- |
| One library + one thin binary | Root package, `members = ["crates/*"]` optional | `cargo run` works from the root |
| Several libraries and binaries | Virtual workspace, everything in `crates/` | No crate is "special"; flat, greppable |
| Library you publish + examples/benches | Single crate with `examples/` and `benches/` | A workspace adds nothing yet |
| Code generation, release scripts, CI helpers | Add `xtask/` member | Rust instead of shell scripts, runs everywhere |
| Proc-macro for your own crate | `crates/<name>-macros` member | Proc-macros must be their own crate |

Flat `crates/<name>` beats deep nesting: `members = ["crates/*"]` picks up new crates
automatically, and paths in `[workspace.dependencies]` stay short. Name directories after
the crate (`crates/acme-core` for crate `acme-core`).

## Root manifest template

```toml
[workspace]
resolver = "3"                 # "2" if any member is below edition 2024
members = ["crates/*", "xtask"]
# exclude = ["crates/experimental"]

[workspace.package]
version = "0.1.0"
edition = "2024"
rust-version = "1.85"
license = "MIT OR Apache-2.0"
repository = "https://github.com/OWNER/REPO"
authors = ["Your Name"]

[workspace.dependencies]
# internal crates: path + version (version is needed for cargo publish)
acme-core = { path = "crates/acme-core", version = "0.1.0" }
# external crates: one version for the whole workspace
anyhow = "1"
serde = { version = "1", features = ["derive"] }
thiserror = "2"
tokio = { version = "1", default-features = false }

[workspace.lints.rust]
unsafe_code = "forbid"
missing_debug_implementations = "warn"

[workspace.lints.clippy]
all = { level = "warn", priority = -1 }
unwrap_used = "warn"
dbg_macro = "warn"

[profile.release]
lto = "thin"
codegen-units = 1
strip = "symbols"

[profile.dev.package."*"]
opt-level = 1                 # faster dev builds of heavy dependencies
```

## Member manifest template

```toml
[package]
name = "acme-api"
description = "HTTP API for Acme"
version.workspace = true
edition.workspace = true
rust-version.workspace = true
license.workspace = true
repository.workspace = true

[dependencies]
acme-core.workspace = true
serde.workspace = true
tokio = { workspace = true, features = ["rt-multi-thread", "macros"] }  # adds features

[dev-dependencies]
tokio = { workspace = true, features = ["test-util"] }

[lints]
workspace = true
```

Keys that can be inherited from `[workspace.package]`: version, authors, description,
documentation, readme, homepage, repository, license, license-file, keywords,
categories, edition, rust-version, exclude, include, publish. `name` cannot.

## Resolver

- Resolver 2 (default for edition 2021 packages) stops dev-dependency and build-dependency
  features from leaking into normal builds and resolves per-target features.
- Resolver 3 (default for edition 2024 packages, Rust 1.84+) adds MSRV-aware resolution:
  it prefers dependency versions compatible with your `rust-version`.
- A **virtual** workspace has no package edition to infer from, so set `resolver`
  explicitly; otherwise cargo warns and uses resolver 1.

## xtask

```
xtask/
  Cargo.toml   # [package] name = "xtask", publish = false
  src/main.rs  # match std::env::args().nth(1) { Some("codegen") => ..., _ => usage() }
.cargo/config.toml
  [alias]
  xtask = "run --package xtask --"
```

Then `cargo xtask codegen` works on every OS without make or bash. Keep xtask dependencies
small (clap, anyhow, xshell) so it compiles quickly.

## Migrating a single crate to a workspace

1. `mkdir -p crates && git mv src Cargo.toml crates/<name>/` (keep history).
2. Create the root `Cargo.toml` from the template; move `[profile]` and `[patch]` there.
3. Move `Cargo.lock` to the root (there is one lock file per workspace) and keep `target/`
   at the root (`.gitignore`: `/target`).
4. Update paths in CI (`--workspace`), `include_str!`/`include_bytes!` and build scripts.
5. `cargo check --workspace --all-targets`, then run the checker.
