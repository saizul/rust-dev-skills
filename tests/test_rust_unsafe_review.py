import json

from conftest import FIXTURES, load_script, run_script, write_tree

SKILL = "rust-unsafe-review"
SCRIPT = "unsafe_audit.py"
ua = load_script(SKILL, SCRIPT)
BASE = FIXTURES / SKILL


def run_json(path):
    r = run_script(SKILL, SCRIPT, str(path), "--json")
    return r.returncode, json.loads(r.stdout)


def test_fixture_inventory_counts():
    code, data = run_json(BASE)
    assert code == 1
    assert data["counts"] == {"static-mut": 1, "unsafe-block": 7, "unsafe-fn": 2, "unsafe-impl": 1}
    assert data["crates"] == [{"crate": "ring", "attributes": ["deny(unsafe_op_in_unsafe_fn)"]}]


def test_fixture_findings():
    _, data = run_json(BASE)
    got = {(f["check"], f["line"]) for f in data["findings"]}
    assert ("unsafe-send-sync", 14) in got
    assert ("const-to-mut", 52) in got
    assert ("set-len", 19) in got and ("assume-init", 29) in got
    assert ("from-raw-parts", 48) in got and ("transmute", 64) in got
    assert ("missing-safety-doc", 33) in got
    assert ("missing-safety-doc", 42) not in got  # has /// # Safety
    assert ("static-mut", 12) in got
    missing = sorted(line for c, line in got if c == "missing-safety-comment")
    assert missing == [14, 19, 48, 54, 64]


def test_strings_and_comments_not_counted():
    _, data = run_json(BASE)
    assert not any(i["line"] in (61, 62) for i in data["inventory"])


def test_safety_comment_lookback():
    lines = ["// SAFETY: checked above", "let x =", "    unsafe { f() };"]
    assert ua.has_safety_comment(lines, 3)
    lines = ["// SAFETY: for something else", "let y = 1;", "unsafe { f() };"]
    assert not ua.has_safety_comment(lines, 3)
    assert ua.has_safety_comment(["unsafe { f() } // SAFETY: trivially fine"], 1)
    assert ua.has_safety_comment(["// SAFETY: ok", "#[allow(unused)]", "unsafe { f() };"], 3)


def test_clean_crate(tmp_path):
    root = write_tree(
        tmp_path,
        {
            "Cargo.toml": '[package]\nname = "safe"\nversion = "0.1.0"\n',
            "src/lib.rs": "#![forbid(unsafe_code)]\npub fn add(a: u8, b: u8) -> u8 { a.wrapping_add(b) }\n",
        },
    )
    code, data = run_json(root)
    assert code == 0 and data["findings"] == [] and data["crates"][0]["attributes"] == ["forbid(unsafe_code)"]


def test_extern_block_and_uninitialized(tmp_path):
    root = write_tree(
        tmp_path,
        {
            "src/lib.rs": 'unsafe extern "C" {\n    fn abs(x: i32) -> i32;\n}\n\npub fn f() -> u64 {\n    // SAFETY: none really\n    unsafe { std::mem::uninitialized() }\n}\n',
        },
    )
    _, data = run_json(root)
    kinds = sorted(i["kind"] for i in data["inventory"])
    assert kinds == ["unsafe-block", "unsafe-extern"]
    assert any(f["check"] == "mem-uninitialized" and f["severity"] == "high" for f in data["findings"])


def test_unsafe_in_tests_dir_is_low(tmp_path):
    root = write_tree(
        tmp_path, {"tests/t.rs": "#[test]\nfn t() {\n    unsafe { core::hint::unreachable_unchecked() }\n}\n"}
    )
    _, data = run_json(root)
    assert [(f["check"], f["severity"]) for f in data["findings"]] == [("missing-safety-comment", "low")]


def test_text_output_and_fail_on():
    r = run_script(SKILL, SCRIPT, str(BASE), "--inventory")
    assert "Unsafe inventory:" in r.stdout and "(no SAFETY comment)" in r.stdout
    assert run_script(SKILL, SCRIPT, str(BASE / "ring" / "src" / "lib.rs"), "--fail-on", "high").returncode == 1


def test_missing_path():
    assert run_script(SKILL, SCRIPT, "/nonexistent").returncode == 2
