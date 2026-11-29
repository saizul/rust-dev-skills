# Release reference

## Metadata

```toml
[package]
name = "tiny-slug"
version = "1.2.0"
edition = "2024"
rust-version = "1.85"                       # MSRV, tested in CI
description = "Turn titles into URL slugs." # required by crates.io
license = "MIT OR Apache-2.0"               # required: SPDX expression (or license-file)
repository = "https://github.com/OWNER/tiny-slug"
readme = "README.md"                        # README.md is picked up automatically
documentation = "https://docs.rs/tiny-slug" # optional; docs.rs is linked by default
keywords = ["slug", "url", "text"]          # max 5, ASCII, max 20 chars each
categories = ["text-processing"]            # max 5, slugs from crates.io/category_slugs
exclude = ["tests/fixtures/big/", ".github/"]
# include = ["src/**", "Cargo.toml", "README.md", "LICENSE-*"]   # allow-list instead

[package.metadata.docs.rs]
all-features = true
rustdoc-args = ["--cfg", "docsrs"]
```

- Dependencies need a version requirement: `foo = { path = "../foo", version = "0.4" }`.
  Path-only dev-dependencies are allowed (cargo strips them when packaging).
- crates.io does not accept git dependencies.
- The packaged `.crate` must be under 10 MB (`cargo package --list`, then exclude data).
- `publish = false` for internal crates; `publish = ["my-registry"]` for private registries.

## SemVer in Rust

Versions `0.x.y`: a change in `x` is breaking, `y` is compatible. From `1.0.0`: major is
breaking, minor adds features, patch fixes bugs.

| Change | Breaking? |
| --- | --- |
| remove or rename a pub item, change a signature | yes |
| add a variant to a pub enum without `#[non_exhaustive]` | yes |
| add a pub field to a struct without `#[non_exhaustive]` and with all-pub fields | yes |
| add a required method to a pub trait (no default) | yes |
| add a trait bound to a pub generic | yes |
| raise MSRV | not by Cargo's rules, but announce it (many crates bump minor) |
| remove a cargo feature or a default feature | yes |
| upgrade a public dependency whose types appear in your API (major) | yes |
| add a pub function, a defaulted trait method, a new optional feature | no (minor) |
| bug fix without API change | no (patch) |

`cargo semver-checks` detects most of these automatically by comparing with the last
published version.

## Changelog format

```markdown
## [1.2.0] - 2026-11-01

### Added
- `slug_with(sep)` to choose the separator.

### Fixed
- Non-ASCII titles no longer produce empty slugs (#41).
```

Keep an `## [Unreleased]` section on top and move entries down when releasing.

## Tags

- Single crate: `v1.2.0`.
- Workspace with independent versions: `<crate>-v1.2.0` (release-plz default).
- Tag the exact commit that was published.

## Publishing from CI

Trusted publishing (crates.io supports OpenID Connect from GitHub Actions): configure
the repository and workflow on the crate's crates.io settings page, then exchange the
workflow's identity for a short-lived token, for example with
`rust-lang/crates-io-auth-action`. Check the crates.io documentation for the current setup;
the first version of a new crate must still be published manually.

```yaml
name: Publish
on:
  push:
    tags: ["v*"]
permissions:
  contents: read
  id-token: write            # for trusted publishing
jobs:
  publish:
    runs-on: ubuntu-latest
    environment: release     # require a manual approval in repository settings
    steps:
      - uses: actions/checkout@v7
      - uses: dtolnay/rust-toolchain@stable
      - run: cargo test --all-features --locked
      - uses: rust-lang/crates-io-auth-action@v1
        id: auth
      - run: cargo publish --locked
        env:
          CARGO_REGISTRY_TOKEN: ${{ steps.auth.outputs.token }}
```

Without trusted publishing: create a token on crates.io scoped to `publish-update` for
the specific crates, store it as an environment secret, and never echo it.

## release-plz

```yaml
name: Release-plz
on:
  push:
    branches: [main]
permissions:
  contents: write
  pull-requests: write
jobs:
  release-plz:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0
      - uses: dtolnay/rust-toolchain@stable
      - uses: release-plz/action@v0.5
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
          CARGO_REGISTRY_TOKEN: ${{ secrets.CARGO_REGISTRY_TOKEN }}
```

Check the release-plz docs for the current action version and trusted-publishing support.

## Yanking

```bash
cargo yank --version 1.2.0 tiny-slug          # existing Cargo.lock files keep working
cargo yank --version 1.2.0 --undo tiny-slug
```

Yank for broken builds or security problems, after publishing a fixed version. If a
secret was published inside a crate, yanking does not remove it: rotate the secret
immediately and contact the crates.io team.
