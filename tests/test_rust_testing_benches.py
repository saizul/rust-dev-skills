import json

from conftest import FIXTURES, load_script, run_script, write_tree

SKILL = "rust-testing-benches"
SCRIPT = "test_inventory.py"
ti = load_script(SKILL, SCRIPT)
WS = FIXTURES / SKILL / "ws"


def run_json(root):
    r = run_script(SKILL, SCRIPT, str(root), "--json")
    return r.returncode, json.loads(r.stdout)


def test_workspace_inventory():
    code, data = run_json(WS)
    assert code == 1
    calc = next(c for c in data["crates"] if c["name"] == "calc")
    assert calc["unit_tests"] == 4 and calc["integration_test_files"] == 1
    assert calc["doc_tests"] == 2 and calc["proptest_blocks"] == 1 and calc["bench_files"] == 2
    assert calc["test_tools"] == ["criterion", "insta", "proptest"]
    assert [c["name"] for c in data["crates"]] == ["calc", "tool", "untested"]


def test_workspace_findings():
    _, data = run_json(WS)
    got = sorted((f["check"], f["crate"]) for f in data["findings"])
    assert got == [
        ("bench-harness", "calc"),
        ("doctests-in-bin", "tool"),
        ("ignore-without-reason", "calc"),
        ("no-tests", "untested"),
        ("should-panic-without-expected", "calc"),
        ("sleep-in-tests", "calc"),
        ("untested-module", "untested"),
    ]
    harness = next(f for f in data["findings"] if f["check"] == "bench-harness")
    assert "eval" in harness["message"] and "harness = false" in harness["fix"]


def test_count_doctests():
    text = "/// ```\n/// a();\n/// ```\n/// ```no_run\n/// b();\n/// ```\n/// ```text\n/// x\n/// ```\n//! ```ignore\n//! y\n//! ```\n/// ```rust,should_panic\n/// z();\n/// ```\n"
    assert ti.count_doctests(text) == 3


def test_clean_crate(tmp_path):
    write_tree(
        tmp_path,
        {
            "Cargo.toml": '[package]\nname = "ok"\nversion = "0.1.0"\n\n[dev-dependencies]\nrstest = "0.23"\n',
            "src/lib.rs": 'pub fn one() -> u8 { 1 }\n\n#[cfg(test)]\nmod tests {\n    #[test]\n    #[should_panic(expected = "boom")]\n    fn t() { panic!("boom") }\n\n    #[test]\n    #[ignore = "slow"]\n    fn slow() {}\n}\n',
        },
    )
    code, data = run_json(tmp_path)
    assert code == 0 and data["findings"] == [] and data["crates"][0]["test_tools"] == ["rstest"]


def test_async_and_rstest_attributes_counted(tmp_path):
    write_tree(
        tmp_path,
        {
            "Cargo.toml": '[package]\nname = "a"\nversion = "0.1.0"\n',
            "src/lib.rs": "#[cfg(test)]\nmod t {\n    #[tokio::test(start_paused = true)]\n    async fn a() {}\n    #[rstest]\n    #[case(1)]\n    fn b(#[case] x: u8) {}\n}\n",
        },
    )
    _, data = run_json(tmp_path)
    assert data["crates"][0]["unit_tests"] == 2


def test_declared_bench_without_file(tmp_path):
    write_tree(
        tmp_path,
        {
            "Cargo.toml": '[package]\nname = "b"\nversion = "0.1.0"\n\n[[bench]]\nname = "gone"\nharness = false\n',
            "src/lib.rs": "/// ```\n/// b::f();\n/// ```\npub fn f() {}\n",
        },
    )
    _, data = run_json(tmp_path)
    assert [f["check"] for f in data["findings"]] == ["bench-missing-file"]


def test_nightly_bench(tmp_path):
    write_tree(
        tmp_path,
        {
            "Cargo.toml": '[package]\nname = "n"\nversion = "0.1.0"\n',
            "benches/b.rs": "#![feature(test)]\n#[bench]\nfn b(_: &mut test::Bencher) {}\n",
            "src/main.rs": "fn main() {}\n",
        },
    )
    _, data = run_json(tmp_path)
    assert [f["check"] for f in data["findings"]] == ["nightly-bench"]


def test_text_and_errors(tmp_path):
    r = run_script(SKILL, SCRIPT, str(WS))
    assert r.stdout.splitlines()[0].startswith("crate") and "[HIGH]" in r.stdout
    assert run_script(SKILL, SCRIPT, str(tmp_path)).returncode == 2
    assert run_script(SKILL, SCRIPT, "/nonexistent").returncode == 2
