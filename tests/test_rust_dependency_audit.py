import json

from conftest import FIXTURES, load_script, run_script, write_tree

SKILL = "rust-dependency-audit"
SCRIPT = "deps_check.py"
dc = load_script(SKILL, SCRIPT)
BASE = FIXTURES / SKILL


def checks(findings):
    return sorted({f["check"] for f in findings})


def test_app_fixture():
    findings, info = dc.check(BASE / "app")
    assert info["lock_packages"] == 6 and info["duplicate_crates"] == 1
    assert checks(findings) == [
        "dev-crate-in-deps",
        "duplicate-versions",
        "git-blocks-publish",
        "git-unpinned",
        "lock-git-source",
        "lock-other-registry",
        "path-without-version",
        "tokio-full-in-lib",
        "unmaintained-crate",
        "unmaintained-transitive",
        "wildcard-version",
    ]
    unmaintained = sorted(f["message"].split(":")[0] for f in findings if f["check"] == "unmaintained-crate")
    assert unmaintained == ["atty", "failure", "lazy_static"]


def test_dev_dependency_path_is_fine():
    findings, _ = dc.check(BASE / "app")
    assert not any("helpers" in f["message"] for f in findings)


def test_clean_crate():
    findings, info = dc.check(BASE / "clean")
    assert findings == [] and info["lock_packages"] == 0


def test_missing_lockfile_for_binary(tmp_path):
    write_tree(tmp_path, {"Cargo.toml": '[package]\nname = "b"\nversion = "0.1.0"\n', "src/main.rs": "fn main() {}\n"})
    findings, _ = dc.check(tmp_path)
    assert checks(findings) == ["missing-lockfile"]


def test_workspace_dependencies_reported_once(tmp_path):
    write_tree(
        tmp_path,
        {
            "Cargo.toml": '[workspace]\nmembers = ["a", "b"]\n\n[workspace.dependencies]\nregex = "*"\ndotenv = "0.15"\n',
            "a/Cargo.toml": '[package]\nname = "a"\nversion = "0.1.0"\n\n[dependencies]\nregex.workspace = true\ndotenv = { workspace = true }\n',
            "b/Cargo.toml": '[package]\nname = "b"\nversion = "0.1.0"\n\n[dependencies]\nregex.workspace = true\n',
            "a/src/lib.rs": "",
            "b/src/lib.rs": "",
        },
    )
    findings, _ = dc.check(tmp_path)
    wild = [f for f in findings if f["check"] == "wildcard-version"]
    assert len(wild) == 1 and "[workspace.dependencies]" in wild[0]["file"]
    assert sum(f["check"] == "unmaintained-crate" for f in findings) == 1


def test_git_with_rev_and_publish_false(tmp_path):
    write_tree(
        tmp_path,
        {
            "Cargo.toml": '[package]\nname = "x"\nversion = "0.1.0"\npublish = false\n\n[dependencies]\nfoo = { git = "https://example.com/foo", rev = "abc123" }\nbar = { path = "../bar" }\n',
        },
    )
    findings, _ = dc.check(tmp_path)
    assert findings == []


def test_renamed_and_target_specific(tmp_path):
    write_tree(
        tmp_path,
        {
            "Cargo.toml": '[package]\nname = "x"\nversion = "0.1.0"\n\n[target.\'cfg(unix)\'.dependencies]\nold = { package = "failure", version = "0.1" }\n',
        },
    )
    findings, _ = dc.check(tmp_path)
    assert [f["check"] for f in findings] == ["unmaintained-crate"]
    assert findings[0]["message"].startswith("failure:")


def test_cli():
    r = run_script(SKILL, SCRIPT, str(BASE / "app"), "--json")
    assert r.returncode == 1 and json.loads(r.stdout)["crates"] == 1
    r = run_script(SKILL, SCRIPT, str(BASE / "app"), "--min-severity", "high", "--json")
    assert {f["severity"] for f in json.loads(r.stdout)["findings"]} == {"high"}
    r = run_script(SKILL, SCRIPT, str(BASE / "clean"))
    assert r.returncode == 0 and "cargo audit" in r.stdout
    assert run_script(SKILL, SCRIPT, "/nonexistent").returncode == 2
