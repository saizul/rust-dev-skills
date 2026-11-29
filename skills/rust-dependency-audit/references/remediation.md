# Dependency remediation

## Common replacements

| Crate | Status | Replace with |
| --- | --- | --- |
| `failure`, `error-chain` | unmaintained | `thiserror` (libraries), `anyhow` (applications) |
| `atty` | unmaintained, unsound on Windows | `std::io::IsTerminal` (Rust 1.70+) |
| `lazy_static`, `once_cell` | superseded | `std::sync::LazyLock`, `OnceLock` (1.80+) |
| `structopt` | merged into clap | `clap` with `features = ["derive"]` |
| `dotenv` | unmaintained | `dotenvy` |
| `tempdir` | deprecated | `tempfile` |
| `ansi_term`, `term` | unmaintained | `anstyle`, `owo-colors`, `nu-ansi-term`, `crossterm` |
| `serde_yaml` | archived | maintained forks (`serde_yaml_ng`, `serde_norway`) or TOML/JSON |
| `yaml-rust` | unmaintained | `yaml-rust2` |
| `proc-macro-error` | unmaintained | `proc-macro-error2`, or return `syn::Error::to_compile_error()` |
| `instant` | unmaintained | `web-time` (wasm) or `std::time::Instant` |
| `derivative` | unmaintained | `derive-where`, `educe` |
| `rustc-serialize` | deprecated | `serde` |
| `openssl` (when only TLS is needed) | maintained, but C dependency | `rustls` (with reqwest `rustls-tls`) |

Statuses come from RustSec advisories and project READMEs at the time of writing.
`cargo audit` and `cargo deny check advisories` are the source of truth.

## Upgrading

```bash
cargo update -p <crate>                      # newest semver-compatible version
cargo update -p <crate> --precise 1.4.2      # specific version
cargo upgrade --incompatible                 # cargo-edit: bump requirements in Cargo.toml (review!)
cargo tree -i <crate>                        # who depends on it
cargo tree -d                                # all duplicate versions
```

A transitive vulnerable crate that `cargo update` cannot fix needs its parent upgraded.
If upstream is stuck, `[patch.crates-io]` with a fixed fork is a temporary last resort
(document it and remove it later).

## Duplicates

- Typical harmless duplicates: `syn` 1/2, `windows-sys` versions, `bitflags` 1/2,
  `hashbrown`. They cost compile time, rarely correctness.
- Problematic duplicates: two versions of a crate whose **types** cross your API
  (`http` 0.2 and 1.x, `tokio` major versions). Values from one cannot be passed to the
  other: errors like "expected `http::Request`, found `http::Request`".
- `cargo deny` `[bans] skip` / `skip-tree` can accept known duplicates explicitly.

## Unused dependencies

- `cargo machete`: fast, works on stable, false positives for crates used only via
  macros or re-exports; silence with
  `[package.metadata.cargo-machete] ignored = ["crate"]`.
- `cargo udeps`: compiles with nightly and is precise for the configuration you build.

## Features

```bash
cargo tree -e features -i tokio           # which crate enables which tokio feature
cargo build --timings                     # HTML report of the slowest crates to compile
```

Libraries should use `default-features = false` and list what they need, and expose
optional integrations behind their own features (`serde = ["dep:serde"]`).

## Supply chain

- Commit `Cargo.lock` for applications (and for libraries if you want reproducible CI).
- `cargo build --locked` / `--frozen` in CI so the lock file is not silently updated.
- Prefer crates.io over git dependencies; pin git dependencies with `rev`.
- `cargo vet` or `cargo crev` for formal review of third-party code in high-assurance projects.
- Check new dependencies: download counts and reverse dependencies, recent releases,
  number of maintainers, `unsafe` usage (`cargo geiger`), and the license.

## CI

```yaml
  deny:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: EmbarkStudios/cargo-deny-action@v2
        with:
          command: check advisories licenses bans sources
```

Run the advisories check on a schedule too (new advisories appear without code changes):

```yaml
on:
  schedule:
    - cron: "0 6 * * 1"
```

Dependabot for Cargo:

```yaml
# .github/dependabot.yml
version: 2
updates:
  - package-ecosystem: cargo
    directory: /
    schedule:
      interval: weekly
    groups:
      minor-and-patch:
        update-types: [minor, patch]
```
