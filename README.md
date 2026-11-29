# rust-dev-skills

[![CI](https://github.com/saizul/rust-dev-skills/actions/workflows/ci.yml/badge.svg)](https://github.com/saizul/rust-dev-skills/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/saizul/rust-dev-skills?sort=semver)](https://github.com/saizul/rust-dev-skills/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Stars](https://img.shields.io/github/stars/saizul/rust-dev-skills?style=social)](https://github.com/saizul/rust-dev-skills/stargazers)

**Agent Skills that help Claude Code and Codex with everyday Rust work - workspaces, CI, error handling, borrow-checker errors, unsafe and async reviews, tests, dependencies and crates.io releases - backed by tested scripts instead of guesses.**

Nine skills for the Rust tasks that come up in every project. Each one is a step-by-step
workflow with decision points and exact commands, and each ships an offline,
standard-library-only Python script that reads your `Cargo.toml`, `Cargo.lock`, `.rs`
files or cargo's JSON output and reports findings with file and line.

- **Deterministic checks.** Scanners report the same findings every run, as text or JSON,
  with CI-friendly exit codes (`--fail-on`).
- **Safe by default.** Scripts never run cargo, build scripts or proc-macros, never touch
  the network, and never print tokens. Publishing, yanking and tool installs are always
  confirmed by you.
- **No Rust toolchain needed to test them.** 110+ tests on small fixture crates, run on
  Python 3.11-3.13 in CI.
- **Current Rust.** Edition 2024, resolver 3, `[workspace.lints]`, `LazyLock`, `#[expect]`,
  `&raw mut`, thiserror 2, cargo-deny, trusted publishing.

## Skills

| Skill | What it does | Try asking |
| --- | --- | --- |
| [rust-workspace-setup](skills/rust-workspace-setup/SKILL.md) | Layouts, resolver, `[workspace.package]`/`dependencies`/`lints` inheritance, xtask; checker for missing members, edition 2015 by accident, undefined `workspace = true` keys, duplicated versions, ignored `[profile]` | "Split this crate into core, api and cli crates" |
| [rust-lint-ci](skills/rust-lint-ci/SKILL.md) | Ready GitHub Actions workflow (fmt, clippy -D warnings, tests on 3 OSes, docs, MSRV), lint tables, rustfmt/clippy config; auditor for weak CI and archived actions-rs | "Add CI that fails on clippy warnings" |
| [rust-error-handling](skills/rust-error-handling/SKILL.md) | thiserror enums for libraries, anyhow + context for binaries; scanner for unwrap, todo!, anyhow/`Box<dyn Error>` in library APIs, String errors, discarded sources | "Replace the unwraps in this library with a proper error type" |
| [rust-borrow-checker](skills/rust-borrow-checker/SKILL.md) | Explains E0382, E0499, E0502, E0505, E0507, E0515, E0597, E0716, E0373, E0106 with fixes in order of preference; summariser for `cargo --message-format=json` | "Why does this say cannot borrow `v` as mutable?" |
| [rust-unsafe-review](skills/rust-unsafe-review/SKILL.md) | Unsafe inventory, SAFETY comments, `# Safety` docs, transmute/from_raw_parts/set_len/assume_init, manual Send/Sync, Miri and sanitizers | "Review the unsafe code in this crate" |
| [rust-async-review](skills/rust-async-review/SKILL.md) | Blocking calls in async code, std lock guards across `.await`, block_on in a runtime, unawaited futures, unbounded channels, JoinSet, shutdown, cancellation safety | "My tokio service stalls under load - review it" |
| [rust-testing-benches](skills/rust-testing-benches/SKILL.md) | Unit/integration/doc tests, proptest, insta, rstest, tokio tests, nextest, llvm-cov, criterion/divan; inventory with bench `harness = false` check | "Add property tests for this parser and a criterion benchmark" |
| [rust-dependency-audit](skills/rust-dependency-audit/SKILL.md) | Offline Cargo.toml/Cargo.lock audit (wildcards, git, path, unmaintained crates, duplicates), then cargo audit / deny / machete; ready `deny.toml` | "Audit our dependencies and set up cargo-deny" |
| [rust-crates-publish](skills/rust-crates-publish/SKILL.md) | crates.io metadata and limits, SemVer with cargo-semver-checks, changelog, tags, dry runs, workspace order, trusted publishing, release-plz | "Is this crate ready to publish as 1.2.0?" |

## Install

### Claude Code: plugin marketplace (recommended)

```text
/plugin marketplace add saizul/rust-dev-skills
/plugin install rust-dev-skills@rust-dev-skills
```

Or from your shell:

```bash
claude plugin marketplace add saizul/rust-dev-skills
claude plugin install rust-dev-skills@rust-dev-skills
```

Plugin skills are namespaced, e.g. `/rust-dev-skills:rust-borrow-checker`. Claude also
picks them up automatically when your request matches a skill's description. Update later
with `/plugin marketplace update rust-dev-skills`.

### Claude Code: copy the skills

```bash
git clone https://github.com/saizul/rust-dev-skills.git
# all projects (personal skills)
mkdir -p ~/.claude/skills && cp -r rust-dev-skills/skills/* ~/.claude/skills/
# or just one project
mkdir -p .claude/skills && cp -r rust-dev-skills/skills/rust-async-review .claude/skills/
```

Each release also has one zip per skill and an all-skills zip under
[Releases](https://github.com/saizul/rust-dev-skills/releases).

### Codex CLI

Codex reads skills from `~/.agents/skills` (all repositories) and `.agents/skills` in a
repository (from the current directory up to the repository root):

```bash
git clone https://github.com/saizul/rust-dev-skills.git
mkdir -p ~/.agents/skills && cp -r rust-dev-skills/skills/* ~/.agents/skills/
# or per repository
mkdir -p .agents/skills && cp -r rust-dev-skills/skills/rust-lint-ci .agents/skills/
```

Codex also ships a `$skill-installer` skill that can install skills from a GitHub
repository; ask it to install from `saizul/rust-dev-skills`. Skill locations and the
installer are described in the [Codex skills documentation](https://developers.openai.com/codex/skills);
check it if your Codex version behaves differently. [AGENTS.md](AGENTS.md) explains how
Codex and other agents should use these skills.

### Any other agent

The skills follow the open [Agent Skills format](https://agentskills.io/specification):
a folder with `SKILL.md` (YAML frontmatter + instructions), `scripts/`, `references/` and
`assets/`. Point your agent at the folder, or run the scripts yourself; every script has `--help`.

## Usage examples

```text
> cargo check fails with 40 errors after my refactor. Help.
  (Runs cargo check --message-format=json | diag_summary.py: 31 of them are E0502 in
   two files caused by one long-lived borrow; explains the three spans, fixes the root
   cause first, then re-checks.)

> Review src/server.rs, latency spikes under load.
  (async_audit.py finds std::fs::read_to_string and a std Mutex guard held across an
   .await; moves the read to tokio::fs, scopes the guard, adds a JoinSet and timeouts.)

> We want to publish 0.4.0 today.
  (publish_check.py flags a path dependency without version and a CHANGELOG without
   0.4.0; cargo semver-checks finds a removed pub fn, so the version becomes 0.5.0;
   cargo publish --dry-run passes; the final cargo publish is left to you.)
```

Run the scripts directly too:

```bash
python3 skills/rust-workspace-setup/scripts/workspace_check.py .
python3 skills/rust-lint-ci/scripts/ci_audit.py . --fail-on medium
python3 skills/rust-error-handling/scripts/error_scan.py crates/ --json
cargo check --message-format=json | python3 skills/rust-borrow-checker/scripts/diag_summary.py
python3 skills/rust-unsafe-review/scripts/unsafe_audit.py . --inventory
python3 skills/rust-async-review/scripts/async_audit.py src/
python3 skills/rust-testing-benches/scripts/test_inventory.py .
python3 skills/rust-dependency-audit/scripts/deps_check.py .
python3 skills/rust-crates-publish/scripts/publish_check.py crates/mycrate --tag v0.4.0
```

## How skills work

At startup the agent loads only each skill's `name` and `description` (about 100 tokens
each). When your request matches a description, it reads that skill's `SKILL.md`: the
workflow, decision points and safety rules. Longer material lives in `references/` and is
read only when a step needs it; `assets/` holds files to copy (a CI workflow, `deny.toml`,
`rustfmt.toml`). Scripts run as normal commands, so their output is exact and repeatable.

```
skills/<skill-name>/
  SKILL.md          frontmatter (name, description) + workflow
  scripts/          standalone Python 3.11+ helpers (stdlib only, --help, --json)
  references/       patterns, checklists, error explanations
  assets/           files to copy into your project
```

## FAQ

**Do the scripts compile or run my code?**
No. They read files as text (and `Cargo.toml`/`Cargo.lock` with Python's `tomllib`). No
cargo, no build scripts, no proc-macros, no network.

**Do I need Rust installed?**
Not for the scripts or this repository's tests. The workflows recommend cargo commands
(`cargo check`, `cargo clippy`, `cargo audit`, `cargo semver-checks`) to confirm results.

**How accurate are the source scanners?**
`error_scan.py`, `unsafe_audit.py` and `async_audit.py` work on a lexed copy of the code
(comments and strings removed) with pattern rules; they do not resolve types. They are
tuned for few false positives, and every finding is meant to be confirmed by reading the
code. Silence reviewed lines with `// error-scan: allow` or `// async-audit: allow`.

**Can I use them in CI?**
Yes: every script supports `--json` and exits 1 when findings reach `--fail-on`.

**Why Python and not Rust?**
So a single skill folder works anywhere an agent runs, without compiling anything first.

## Roadmap

Ideas for new skills (great first contributions; see [CONTRIBUTING.md](CONTRIBUTING.md)):

- `rust-ffi-bindings` - bindgen/cbindgen setup, ownership across the boundary, `-sys` crate layout
- `rust-performance-profiling` - flamegraphs, `cargo build --timings`, allocation profiling, PGO
- `rust-wasm-target` - wasm-bindgen/wasm-pack, size optimisation, `getrandom` and time on wasm
- `rust-embedded-no-std` - `no_std` crates, panic handlers, probe-rs, embassy
- `rust-cli-apps` - clap derive, exit codes, config files, shell completions, assert_cmd tests
- `rust-web-axum` - axum routers, extractors, state, error responses, tower middleware
- `rust-serde-patterns` - rename/flatten/untagged enums, custom (de)serializers, zero-copy
- `rust-feature-flags` - designing cargo features, additive rules, cargo-hack powerset in CI

## Contributing

Contributions are welcome: new checks, new skills, fixture crates that show a false
positive or a missed finding, fixes and better docs. Read [CONTRIBUTING.md](CONTRIBUTING.md)
for the skill template, the quality bar and how to run the validator and tests:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python tools/validate_skills.py && ruff check . && ruff format --check . && pytest
```

Please follow the [Code of Conduct](CODE_OF_CONDUCT.md) and report security issues
privately as described in [SECURITY.md](SECURITY.md).

Rust and Cargo are trademarks of the Rust Foundation. This project is independent and not
affiliated with the Rust Foundation or the Rust Project.

## License

[MIT](LICENSE) (c) Saizul Amin
