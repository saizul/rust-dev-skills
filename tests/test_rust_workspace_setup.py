import json

from conftest import FIXTURES, load_script, run_script, write_tree

SKILL = "rust-workspace-setup"
SCRIPT = "workspace_check.py"
wc = load_script(SKILL, SCRIPT)
BASE = FIXTURES / SKILL


def by_check(findings):
    out = {}
    for f in findings:
        out.setdefault(f["check"], []).append(f)
    return out


def test_bad_workspace():
    findings, info = wc.check(BASE / "bad")
    got = by_check(findings)
    assert info["virtual"] is True and info["members"] == ["crates/api", "crates/core"]
    assert got["missing-member"][0]["message"].startswith("workspace member 'crates/missing'")
    assert got["missing-edition"][0]["file"] == "crates/core/Cargo.toml"
    assert "tokio" in got["undefined-workspace-dep"][0]["message"]
    assert got["duplicate-dependency"][0]["severity"] == "medium"
    assert "missing-resolver" in got and "profile-in-member" in got
    assert got["orphan-crate"][0]["file"] == "tools/gen/Cargo.toml"
    assert len(got["lints-not-inherited"]) == 2


def test_good_workspace_clean():
    findings, info = wc.check(BASE / "good")
    assert findings == [] and info["resolver"] == "3" and info["editions"] == ["2024"]


def test_single_crate_is_info(tmp_path):
    write_tree(tmp_path, {"Cargo.toml": '[package]\nname = "one"\nversion = "0.1.0"\nedition = "2021"\n'})
    findings, _ = wc.check(tmp_path)
    assert [f["check"] for f in findings] == ["not-a-workspace"]


def test_root_package_workspace_and_undefined_inherited_key(tmp_path):
    write_tree(
        tmp_path,
        {
            "Cargo.toml": '[workspace]\nmembers = ["sub"]\n\n[package]\nname = "root"\nversion = "0.1.0"\nedition = "2021"\n',
            "sub/Cargo.toml": '[package]\nname = "sub"\nversion = "0.1.0"\nedition = "2021"\nlicense.workspace = true\n',
        },
    )
    findings, info = wc.check(tmp_path)
    assert info["virtual"] is False and info["members"] == [".", "sub"]
    checks = [f["check"] for f in findings]
    assert "missing-resolver" not in checks
    assert "undefined-workspace-key" in checks


def test_same_version_duplicate_is_low(tmp_path):
    files = {"Cargo.toml": '[workspace]\nresolver = "2"\nmembers = ["a", "b"]\n'}
    for c in "ab":
        files[f"{c}/Cargo.toml"] = (
            f'[package]\nname = "{c}"\nversion = "0.1.0"\nedition = "2021"\n\n[dependencies]\nserde = "1"\n'
        )
    write_tree(tmp_path, files)
    findings, _ = wc.check(tmp_path)
    assert [(f["check"], f["severity"]) for f in findings] == [("duplicate-dependency", "low")]


def test_excluded_crate_not_orphan(tmp_path):
    write_tree(
        tmp_path,
        {
            "Cargo.toml": '[workspace]\nresolver = "2"\nmembers = ["a"]\nexclude = ["scratch"]\n',
            "a/Cargo.toml": '[package]\nname = "a"\nversion = "0.1.0"\nedition = "2021"\n',
            "scratch/Cargo.toml": '[package]\nname = "s"\nversion = "0.1.0"\nedition = "2021"\n',
            "target/debug/x/Cargo.toml": '[package]\nname = "t"\n',
        },
    )
    findings, _ = wc.check(tmp_path)
    assert findings == []


def test_cli():
    r = run_script(SKILL, SCRIPT, str(BASE / "bad"), "--json")
    assert r.returncode == 1 and json.loads(r.stdout)["virtual"] is True
    r = run_script(SKILL, SCRIPT, str(BASE / "good"))
    assert r.returncode == 0 and "0 finding(s)" in r.stdout
    assert run_script(SKILL, SCRIPT, "/nonexistent").returncode == 2


def test_invalid_toml(tmp_path):
    (tmp_path / "Cargo.toml").write_text("[workspace\n")
    assert run_script(SKILL, SCRIPT, str(tmp_path)).returncode == 2
