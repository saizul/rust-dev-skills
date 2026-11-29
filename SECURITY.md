# Security Policy

## Supported versions

| Version | Supported |
| --- | --- |
| 0.1.x | yes |

## What counts as a vulnerability

These skills are run by AI agents on real Rust projects, so unsafe guidance is treated
like a code vulnerability:

- A script that executes code from the project it scans (build scripts, proc-macros,
  cargo commands), writes files, or makes network calls
- A script that prints secrets it comes across (registry tokens in `.cargo/credentials`,
  tokens in CI files) instead of only their location
- A `SKILL.md` workflow that tells the agent to run `cargo publish`, `cargo yank`, push tags,
  delete code or install tools without asking the user first, or to handle a crates.io token
- Advice that is wrong in a way that introduces undefined behaviour or a vulnerability,
  e.g. an unsafe-review checklist that approves an unsound pattern

A check that misses a problem (false negative) or reports a false positive is a normal
bug: please open an issue.

## Reporting

Please **do not** open a public issue. Use
[GitHub private vulnerability reporting](https://github.com/saizul/rust-dev-skills/security/advisories/new)
with the affected skill, version, impact and steps to reproduce. Remove proprietary code
and secrets from examples.

You will get an answer within 5 working days. Fixes are released as soon as possible and
credited in the changelog unless you prefer otherwise.

Vulnerabilities in Rust, Cargo or third-party crates should go to their maintainers
(for crates: the RustSec advisory database), not here.
