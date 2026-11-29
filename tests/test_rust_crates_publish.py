import json

from conftest import FIXTURES, load_script, run_script, write_tree

SKILL = "rust-crates-publish"
SCRIPT = "publish_check.py"
pc = load_script(SKILL, SCRIPT)
BASE = FIXTURES / SKILL


def checks(findings, floor="low"):
    order = pc.SEVERITIES
    return sorted(f["check"] for f in findings if order.index(f["severity"]) >= order.index(floor))


def test_ready_crate():
    findings, info = pc.check(BASE / "ready", tag="v1.2.0")
    assert checks(findings) == []
    assert info["name"] == "tiny-slug" and info["estimated_bytes"] > 0


def test_not_ready_crate():
    findings, _ = pc.check(BASE / "notready", tag="v1.0.0")
    assert checks(findings, "medium") == [
        "git-dependency",
        "invalid-keyword",
        "invalid-version",
        "license-slash",
        "missing-description",
        "path-dependency",
        "tag-mismatch",
        "too-many-keywords",
        "unknown-category",
        "wildcard-dependency",
    ]


def test_tag_variants():
    for tag in ("v1.2.0", "1.2.0", "tiny-slug-v1.2.0", "tiny-slug@1.2.0"):
        findings, _ = pc.check(BASE / "ready", tag=tag)
        assert "tag-mismatch" not in checks(findings), tag


def crate(tmp_path, extra="", files=None):
    manifest = (
        '[package]\nname = "c"\nversion = "0.1.0"\nedition = "2021"\ndescription = "d"\nlicense = "MIT"\nrepository = "https://example.com/c"\nrust-version = "1.80"\nkeywords = ["c"]\n'
        + extra
    )
    write_tree(
        tmp_path,
        {
            "Cargo.toml": manifest,
            "src/lib.rs": "",
            "README.md": "# c\n",
            "LICENSE": "MIT\n",
            "CHANGELOG.md": "## 0.1.0\n",
            **(files or {}),
        },
    )
    return tmp_path


def test_workspace_inheritance(tmp_path):
    write_tree(
        tmp_path,
        {
            "Cargo.toml": '[workspace]\nmembers = ["c"]\n\n[workspace.package]\nversion = "2.0.0"\nlicense = "Apache-2.0"\ndescription = "shared"\n\n[workspace.dependencies]\nlocal = { path = "local" }\n',
            "c/Cargo.toml": '[package]\nname = "c"\nversion.workspace = true\nlicense.workspace = true\ndescription.workspace = true\n\n[dependencies]\nlocal.workspace = true\n',
            "c/src/lib.rs": "",
            "CHANGELOG.md": "## [2.0.0]\n",
        },
    )
    findings, info = pc.check(tmp_path / "c")
    assert info["version"] == "2.0.0"
    got = checks(findings)
    assert "missing-description" not in got and "missing-license" not in got
    assert "path-dependency" in got and "changelog-missing-version" not in got


def test_publish_false_and_missing_license(tmp_path):
    write_tree(
        tmp_path, {"Cargo.toml": '[package]\nname = "p"\nversion = "0.0.3"\npublish = false\ndescription = "x"\n'}
    )
    findings, _ = pc.check(tmp_path)
    got = {f["check"]: f["severity"] for f in findings}
    assert got["publish-disabled"] == "info" and got["missing-license"] == "high"
    assert got["zero-zero-version"] == "info"


def test_license_file_and_readme_paths(tmp_path):
    crate(tmp_path, 'license-file = "LICENSE.txt"\nreadme = "docs/README.md"\n')
    got = checks(pc.check(tmp_path)[0])
    assert "license-file-missing" in got and "readme-missing" in got


def test_invalid_spdx(tmp_path):
    root = crate(tmp_path / "a")
    (root / "Cargo.toml").write_text(
        (root / "Cargo.toml").read_text().replace('license = "MIT"', 'license = "MIT, Apache 2"')
    )
    assert "license-not-spdx" in checks(pc.check(root)[0])


def test_changelog_without_version(tmp_path):
    crate(tmp_path, files={"CHANGELOG.md": "## 0.0.9\n"})
    assert "changelog-missing-version" in checks(pc.check(tmp_path)[0])


def test_package_size_limit_and_exclude(tmp_path):
    big = "x" * (11 * 1024 * 1024)
    crate(tmp_path, files={"tests/data/huge.bin": big})
    assert "package-too-large" in checks(pc.check(tmp_path)[0])
    other = crate(tmp_path / "b", 'exclude = ["tests/data/"]\n', files={"tests/data/huge.bin": big})
    assert "package-too-large" not in checks(pc.check(other)[0])
    inc = crate(tmp_path / "c", 'include = ["src/**", "README.md"]\n', files={"tests/data/huge.bin": big})
    assert "package-too-large" not in checks(pc.check(inc)[0])


def test_cli(tmp_path):
    r = run_script(SKILL, SCRIPT, str(BASE / "ready"), "--json")
    assert r.returncode == 0 and json.loads(r.stdout)["ready"] is True
    r = run_script(SKILL, SCRIPT, str(BASE / "notready"))
    assert r.returncode == 1 and "NOT READY" in r.stdout
    assert run_script(SKILL, SCRIPT, "/nonexistent").returncode == 2
    (tmp_path / "Cargo.toml").write_text("[workspace]\nmembers = []\n")
    assert run_script(SKILL, SCRIPT, str(tmp_path)).returncode == 2
