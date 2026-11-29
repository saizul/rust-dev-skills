# AGENTS.md

Guidance for Codex CLI and other coding agents that use or work on this repository.

## Using the skills

The skills live in `skills/<name>/SKILL.md` and follow the Agent Skills format. Codex
discovers them when they are copied to `~/.agents/skills/` or `.agents/skills/` (see
README "Install"). If you are reading this file inside the repository instead:

1. Pick the skill whose `description` matches the user's request:

   | Request is about | Skill |
   | --- | --- |
   | Cargo workspaces, members, resolver, `[workspace.dependencies]`, xtask | `rust-workspace-setup` |
   | rustfmt, clippy, lint levels, GitHub Actions CI for Rust | `rust-lint-ci` |
   | thiserror vs anyhow, error types, removing unwraps | `rust-error-handling` |
   | borrow/lifetime errors (E0382, E0502, E0597, ...), triaging cargo output | `rust-borrow-checker` |
   | reviewing `unsafe`, FFI, Miri, `Send`/`Sync` impls | `rust-unsafe-review` |
   | tokio/async review, blocking calls, locks across `.await`, shutdown | `rust-async-review` |
   | unit/integration/doc/property tests, coverage, criterion benches | `rust-testing-benches` |
   | dependency audit, advisories, licenses, duplicates, cargo-deny | `rust-dependency-audit` |
   | releasing to crates.io, SemVer, changelog, tags | `rust-crates-publish` |

2. Read that `SKILL.md` completely and follow its Workflow section in order.
3. Paths such as `scripts/x.py`, `references/y.md` and `assets/z.toml` are relative to the
   skill folder. `${CLAUDE_SKILL_DIR}` in the text means that folder; Codex does not expand it.
4. Read files in `references/` only when a workflow step points to them.

## Safety rules (apply to every skill)

- The scripts are read-only, offline and never run cargo or code from the project.
- Ask before running anything that changes state outside the working tree:
  `cargo publish`, `cargo yank`, `git push`/tags, `cargo install`, `rustup` toolchain installs.
- Never ask for, print or store tokens (crates.io, private registries, CI secrets). For
  publishing, let the user or CI (trusted publishing) do it.
- Show diffs before changing `Cargo.toml`, CI workflows or public APIs, and call out
  breaking changes (they need a major, or for 0.x a minor, version bump).
- Do not "fix" borrow-checker errors with `unsafe`.

## Working on this repository

```bash
python3 -m venv .venv && . .venv/bin/activate     # Python 3.11+
pip install -r requirements-dev.txt
python tools/validate_skills.py   # frontmatter, sections, links, YAML-safe descriptions, marketplace listing
ruff check . && ruff format --check .
pytest
```

- Scripts: Python 3.11+ standard library only (`tomllib` for Cargo files),
  `#!/usr/bin/env python3`, `argparse` with `--help`, `--json` where output is structured,
  exit 0/1/2 (ok / findings / error).
- Scripts must stay standalone (one file each, no shared module) so a single skill folder
  can be copied on its own. The small Rust lexer (`mask_rust`) is duplicated on purpose.
- Every script needs tests in `tests/test_<skill_with_underscores>.py` with fixtures in
  `tests/fixtures/<skill>/` (small Rust crates, Cargo files, cargo JSON output). Cargo is
  not needed to run the tests.
- Keep each `SKILL.md` under 400 lines; move detail to `references/`.
- Descriptions must not contain `": "` or `" #"` (the validator rejects them).
- A new skill must be added to `.claude-plugin/marketplace.json` (`plugins[0].skills`), the
  README table, the table above, the bug report dropdown and `CHANGELOG.md`. The validator
  enforces the manifest.
