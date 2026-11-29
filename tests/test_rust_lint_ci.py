import json

from conftest import FIXTURES, ROOT, load_script, run_script, write_tree

SKILL = "rust-lint-ci"
SCRIPT = "ci_audit.py"
ca = load_script(SKILL, SCRIPT)
BASE = FIXTURES / SKILL


def checks(root):
    return sorted(f["check"] for f in ca.check(root)[0])


def test_good_fixture_uses_the_shipped_asset():
    asset = (ROOT / "skills" / SKILL / "assets" / "ci.yml").read_text()
    assert (BASE / "good" / ".github" / "workflows" / "ci.yml").read_text() == asset
    assert checks(BASE / "good") == []


def test_bad_fixture():
    assert checks(BASE / "bad") == [
        "actions-rs-archived",
        "clippy-default-features",
        "clippy-not-all-targets",
        "clippy-not-denying",
        "clippy-not-workspace",
        "fmt-not-checking",
        "no-cache",
        "no-doc-check",
        "no-lints-table",
        "no-msrv-job",
        "no-tests-in-ci",
        "rustfmt-edition-mismatch",
        "rustfmt-nightly-options",
    ]


def test_commented_out_commands_do_not_count():
    # the bad workflow has `# cargo clippy -- -D warnings` in a comment
    assert "clippy-not-denying" in checks(BASE / "bad")


def test_no_ci(tmp_path):
    write_tree(
        tmp_path, {"Cargo.toml": '[package]\nname = "x"\nversion = "0.1.0"\n\n[lints.rust]\nunsafe_code = "forbid"\n'}
    )
    assert checks(tmp_path) == ["no-ci"]


def test_rustflags_deny_and_nightly_fmt(tmp_path):
    wf = (
        "jobs:\n  ci:\n    env:\n      RUSTFLAGS: -Dwarnings\n    steps:\n"
        "      - uses: Swatinem/rust-cache@v2\n"
        "      - run: cargo +nightly fmt --all --check\n"
        "      - run: cargo clippy --all-targets --all-features\n"
        "      - run: cargo nextest run\n"
    )
    write_tree(
        tmp_path,
        {
            "Cargo.toml": '[package]\nname = "x"\nversion = "0.1.0"\nedition = "2021"\n',
            "src/main.rs": "#![deny(clippy::all)]\nfn main() {}\n",
            ".github/workflows/ci.yaml": wf,
            "rustfmt.toml": 'group_imports = "StdExternalCrate"\n',
        },
    )
    assert checks(tmp_path) == []


def test_no_fmt_no_clippy(tmp_path):
    write_tree(
        tmp_path,
        {
            ".github/workflows/ci.yml": "jobs:\n  t:\n    steps:\n      - uses: some/action@master\n      - run: cargo test\n"
        },
    )
    got = checks(tmp_path)
    assert {"no-fmt-check", "no-clippy", "action-on-branch", "no-lints-table"} <= set(got)


def test_workspace_rust_version_inherited(tmp_path):
    write_tree(
        tmp_path,
        {
            "Cargo.toml": '[workspace]\nmembers = ["a"]\n\n[workspace.package]\nrust-version = "1.80"\n\n[workspace.lints.rust]\nunsafe_code = "forbid"\n',
            ".github/workflows/ci.yml": "steps:\n  - run: cargo fmt --check\n  - run: cargo clippy --workspace --all-targets --all-features -- -D warnings\n  - run: cargo test --workspace\n  - uses: Swatinem/rust-cache@v2\n",
        },
    )
    _, info = ca.check(tmp_path)
    assert info["rust_version"] == "1.80"
    assert checks(tmp_path) == ["no-msrv-job"]


def test_invalid_rustfmt(tmp_path):
    write_tree(tmp_path, {"rustfmt.toml": "max_width = \n"})
    assert "rustfmt-invalid" in checks(tmp_path)


def test_cli():
    r = run_script(SKILL, SCRIPT, str(BASE / "bad"), "--json")
    assert r.returncode == 1 and json.loads(r.stdout)["workspace"] is True
    assert run_script(SKILL, SCRIPT, str(BASE / "bad"), "--fail-on", "high").returncode == 1
    assert run_script(SKILL, SCRIPT, str(BASE / "good")).returncode == 0
    assert run_script(SKILL, SCRIPT, "/nonexistent").returncode == 2
