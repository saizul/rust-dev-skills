# Contributing to rust-dev-skills

Thank you for helping! New checks, new skills, fixes, fixture crates that show a false
positive or a missed finding, and clearer docs are all welcome.

- [Ways to contribute](#ways-to-contribute)
- [Good first issues](#good-first-issues)
- [Development setup](#development-setup)
- [Repository layout](#repository-layout)
- [Write a new skill](#write-a-new-skill)
- [Quality bar](#quality-bar)
- [Pull request process](#pull-request-process)

## Ways to contribute

| Size | Idea |
| --- | --- |
| 10 minutes | Fix a typo, clarify a workflow step, add an example to a reference file |
| 30 minutes | Add a fixture that triggers a false positive or a missed finding |
| 1-2 hours | Add a check to an existing script (see below) |
| Half a day | Write a new skill from the template |

Comment on an issue before you start so nobody else picks the same one.

## Good first issues

Each of these is self-contained and touches one script and its test file.

1. **rust-error-handling: `unwrap_or_default` hints.** Report `info` for
   `.unwrap_or(String::new())` / `.unwrap_or(Vec::new())` and suggest `unwrap_or_default()`.
2. **rust-error-handling: `# Panics` docs.** Flag `pub fn` in libraries whose body contains
   `panic!`/`expect(` but whose doc comment has no `# Panics` section.
3. **rust-unsafe-review: `multiple_unsafe_ops_per_block`.** Count risky operations per
   unsafe block and report `low` when a single block contains three or more.
4. **rust-unsafe-review: FFI signatures.** Inside `extern "C"` blocks, flag `String`, `&str`,
   `Vec` or `bool`-returning functions without `#[repr(C)]` types.
5. **rust-async-review: `std::process::Command` in async.** Flag `.output()`/`.status()` on
   `std::process::Command` inside async code (suggest `tokio::process`).
6. **rust-async-review: `select!` without `biased` on shutdown.** Report `info` for
   `tokio::select!` loops whose first branch is a cancellation token without `biased;`.
7. **rust-testing-benches: `--min-tests`.** Option to fail when a library crate has fewer
   than N unit + integration tests.
8. **rust-dependency-audit: `--known-file`.** Accept a JSON file to extend or override the
   built-in list of unmaintained crates, so teams can add their own bans.
9. **rust-workspace-setup: `default-features` conflicts.** Report members that set
   `default-features = false` on a `workspace = true` dependency whose workspace entry
   leaves default features on (cargo ignores the member setting).
10. **rust-lint-ci: GitLab CI.** Read `.gitlab-ci.yml` as well as GitHub workflows.
11. **rust-crates-publish: `--workspace` order.** Print the order in which workspace crates
    must be published (topological sort of internal path dependencies).
12. **rust-borrow-checker: `--markdown`.** Output the summary as a Markdown table for PR comments.
13. **New skill: `rust-cli-apps`** (see the roadmap in the README).

## Development setup

```bash
git clone https://github.com/saizul/rust-dev-skills.git
cd rust-dev-skills
python3 -m venv .venv && . .venv/bin/activate      # Python 3.11+
pip install -r requirements-dev.txt

python tools/validate_skills.py   # SKILL.md frontmatter, sections, links, marketplace listing
ruff check . && ruff format --check .
pytest
```

A Rust toolchain is not needed for the tests. If you want to confirm that a fixture
crate really compiles (or fails) the way a test claims, run cargo inside the fixture
folder; `target/` folders are git-ignored.

To try your changes in Claude Code, either copy a skill to `~/.claude/skills/` or add your
checkout as a local marketplace:

```bash
claude plugin marketplace add ./rust-dev-skills
claude plugin install rust-dev-skills@rust-dev-skills
```

For Codex, copy the skill folder to `~/.agents/skills/`.

## Repository layout

```
.claude-plugin/
  marketplace.json      marketplace + plugin entry listing every skill
  plugin.json           plugin manifest (name, version, author)
skills/<name>/
  SKILL.md              frontmatter + workflow (the part agents read)
  scripts/*.py          standalone helpers, Python 3.11+ stdlib only
  references/*.md       detail loaded on demand
  assets/               files users copy (ci.yml, deny.toml, rustfmt.toml)
templates/skill/        copy this to start a new skill
tests/
  test_<skill>.py       one test module per skill
  fixtures/<skill>/     small Rust crates, Cargo files, cargo JSON output
tools/validate_skills.py
```

## Write a new skill

1. Open a "New skill proposal" issue first so we can agree on scope.
2. Copy the template:
   ```bash
   cp -r templates/skill skills/rust-my-skill
   mv skills/rust-my-skill/scripts/your_script.py skills/rust-my-skill/scripts/my_check.py
   ```
3. Edit `SKILL.md`:
   - `name` equals the folder name: lowercase letters, digits, single hyphens, max 64 chars.
   - `description` (max 1024 chars) says **what** it does with concrete keywords and **when**
     to use it, starting the second part with "Use when ...". List the phrases and error
     messages users actually type. It must not contain `": "` or `" #"`; write
     "E0502 conflicting borrows", not "E0502: conflicting borrows".
   - Required sections: `## When to use`, `## When not to use`, `## Workflow`, `## Output`.
   - Workflow steps are imperative and numbered, with exact commands, decision points and
     the point where the agent must ask before changing anything (publishing, pushing,
     installing tools, changing public APIs).
   - Keep it under 400 lines; move tables, snippets and long configs to `references/`.
4. Write the script: `argparse` with a useful `--help`, `--json` output, exit codes
   0 (ok) / 1 (findings) / 2 (error), read-only, no network, never run cargo or project code.
   For Rust sources, copy `mask_rust` and `match_brace` from an existing script so comments
   and string literals are ignored.
5. Add `tests/test_rust_my_skill.py` with fixtures in `tests/fixtures/rust-my-skill/`.
   Cover a bad input, a clean input with no findings, edge cases (comments, strings, test
   modules) and the CLI exit codes.
6. Add the skill to `.claude-plugin/marketplace.json` (`plugins[0].skills`), the README
   skills table, the table in `AGENTS.md`, the bug report dropdown and `CHANGELOG.md`
   under "Unreleased".
7. Run the validator, ruff and pytest.

## Quality bar

- **Grounded in real Rust.** Error codes, lint names, Cargo keys and tool flags must match
  current stable Rust and cargo. Link the official docs in references when in doubt.
- **Safety first.** A skill must never tell the agent to publish, yank, push or install
  without confirmation, handle registry tokens, or silence the borrow checker with `unsafe`.
- **Deterministic where it matters.** If a step is "parse this file and find X", write a
  script and test it instead of relying on the model reading thousands of lines.
- **Low false positives.** If a check is often wrong, make it `info` or drop it, and
  document known false positives in the skill's references.
- **Small fixtures.** A fixture crate should be a few dozen lines that show exactly one or
  two behaviours.

## Pull request process

1. Fork, create a branch, make focused commits.
2. Make sure CI passes locally (validator, ruff, pytest).
3. Fill in the pull request template.
4. A maintainer reviews within a few days. Small, focused pull requests are merged fastest.

By contributing you agree that your contributions are licensed under the MIT License.
