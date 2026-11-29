import json

from conftest import FIXTURES, load_script, run_script, write_tree

SKILL = "rust-error-handling"
SCRIPT = "error_scan.py"
es = load_script(SKILL, SCRIPT)
BASE = FIXTURES / SKILL


def checks(findings):
    return sorted((f["check"], f["line"]) for f in findings)


def scan_lib(tmp_path, code, name="src/lib.rs"):
    root = write_tree(
        tmp_path, {"Cargo.toml": '[package]\nname = "x"\nversion = "0.1.0"\n', "src/lib.rs": "", name: code}
    )
    return es.scan_file(root / name, root)


def test_parser_fixture_findings():
    found = es.scan_file(BASE / "parser" / "src" / "lib.rs", BASE)
    assert checks(found) == [
        ("anyhow-in-lib-api", 4),
        ("box-dyn-error-in-lib-api", 20),
        ("expect-empty", 32),
        ("map-err-discard", 17),
        ("ok-discard", 22),
        ("string-error", 13),
        ("todo", 27),
        ("unwrap", 7),
    ]


def test_test_code_strings_comments_and_allow_are_ignored():
    found = es.scan_file(BASE / "parser" / "src" / "lib.rs", BASE)
    lines = {f["line"] for f in found}
    assert 31 not in lines  # unwrap inside a comment and a string
    assert 36 not in lines  # error-scan: allow
    assert all(f["line"] < 39 for f in found)  # #[cfg(test)] module


def test_integration_tests_skipped():
    assert es.scan_file(BASE / "parser" / "tests" / "it.rs", BASE) == []


def test_binary_crate_with_thiserror_and_anyhow_is_clean():
    r = run_script(SKILL, SCRIPT, str(BASE / "cli"))
    assert r.returncode == 0, r.stdout
    assert "0 finding(s)" in r.stdout


def test_unwrap_is_low_in_binaries(tmp_path):
    root = write_tree(
        tmp_path,
        {
            "Cargo.toml": '[package]\nname = "b"\nversion = "0.1.0"\n',
            "src/main.rs": 'fn main() {\n    let n: u8 = "1".parse().unwrap();\n}\n',
        },
    )
    found = es.scan_file(root / "src" / "main.rs", root)
    assert [(f["check"], f["severity"]) for f in found] == [("unwrap", "low")]


def test_result_error_type_parsing():
    assert es.result_error_type("pub fn f() -> Result<HashMap<String, String>, String>") == "String"
    assert es.result_error_type("pub fn f() -> Result<Vec<u8>>") is None
    assert es.result_error_type("pub fn f(x: Result<u8, String>) -> u8") is None
    assert es.result_error_type("pub fn f() -> Result<(), &'static str>") == "&'static str"


def test_anyhow_alias_detected(tmp_path):
    code = "use anyhow::Result;\n\npub fn load() -> Result<u8> {\n    Ok(1)\n}\n"
    found = scan_lib(tmp_path, code)
    assert [f["check"] for f in found] == ["anyhow-in-lib-api"]


def test_private_fns_not_checked_for_api(tmp_path):
    code = (
        "fn helper() -> anyhow::Result<()> {\n    Ok(())\n}\npub(crate) fn inner() -> Result<(), String> { Ok(()) }\n"
    )
    found = scan_lib(tmp_path, code)
    assert [f["check"] for f in found] == ["string-error"]  # pub(crate) still counts as pub


def test_raw_strings_and_char_literals(tmp_path):
    code = "pub fn f() -> char {\n    let _s = r#\"x.unwrap() todo!()\"#;\n    let _q = '\"';\n    'a'\n}\n"
    assert scan_lib(tmp_path, code) == []


def test_mask_rust_keeps_offsets():
    src = 'let a = "x // y"; // comment\n/* block /* nested */ */ let b = 1;\n'
    masked = es.mask_rust(src)
    assert len(masked) == len(src) and masked.count("\n") == src.count("\n")
    assert "comment" not in masked and "nested" not in masked and "let b = 1;" in masked


def test_cli_json_and_thresholds():
    r = run_script(SKILL, SCRIPT, str(BASE / "parser"), "--json")
    assert r.returncode == 1
    data = json.loads(r.stdout)
    assert data["counts"]["medium"] == 4 and data["files"] == 2
    r = run_script(SKILL, SCRIPT, str(BASE / "parser"), "--fail-on", "high")
    assert r.returncode == 0
    r = run_script(SKILL, SCRIPT, str(BASE / "parser"), "--min-severity", "medium", "--json")
    assert {f["severity"] for f in json.loads(r.stdout)["findings"]} == {"medium"}


def test_cli_missing_path():
    assert run_script(SKILL, SCRIPT, "/nonexistent/x").returncode == 2
