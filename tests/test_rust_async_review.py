import json

from conftest import FIXTURES, load_script, run_script, write_tree

SKILL = "rust-async-review"
SCRIPT = "async_audit.py"
aa = load_script(SKILL, SCRIPT)
BASE = FIXTURES / SKILL / "svc"


def findings(root):
    r = run_script(SKILL, SCRIPT, str(root), "--json")
    return r.returncode, json.loads(r.stdout)["findings"]


def test_fixture_findings_exact():
    code, found = findings(BASE)
    assert code == 1
    assert sorted((f["check"], f["line"]) for f in found) == [
        ("block-on", 44),
        ("detached-spawn-in-loop", 38),
        ("future-not-awaited", 15),
        ("guard-across-await", 10),
        ("std-fs", 14),
        ("thread-sleep", 13),
        ("unbounded-channel", 36),
    ]


def test_tokio_fs_awaited_and_scoped_guard_not_flagged():
    _, found = findings(BASE)
    lines = {f["line"] for f in found}
    assert 12 not in lines  # fs::read_to_string(..).await with `use tokio::fs`
    assert 21 not in lines  # guard in a scoped block
    assert 25 not in lines  # std::fs inside spawn_blocking
    assert 32 not in lines  # thread::sleep in sync fn


def scan(tmp_path, code, name="src/lib.rs"):
    root = write_tree(tmp_path, {name: code})
    return [f["check"] for f in aa.scan_file(root / name, root)]


def test_tokio_mutex_is_fine(tmp_path):
    code = (
        "async fn f(m: &tokio::sync::Mutex<u8>) {\n    let g = m.lock().await;\n    other().await;\n    drop(g);\n}\n"
    )
    assert scan(tmp_path, code) == []


def test_guard_dropped_before_await(tmp_path):
    code = "async fn f(m: &std::sync::Mutex<u8>) {\n    let g = m.lock().unwrap();\n    let v = *g;\n    drop(g);\n    other(v).await;\n}\n"
    assert scan(tmp_path, code) == []


def test_rwlock_guard_with_question_mark(tmp_path):
    code = "async fn f(m: &std::sync::RwLock<u8>) -> Result<(), E> {\n    let g = m.read()?;\n    other(*g).await;\n    Ok(())\n}\n"
    assert scan(tmp_path, code) == ["guard-across-await"]


def test_async_block_and_reqwest_blocking(tmp_path):
    code = "fn main() {\n    let fut = async move {\n        let body = reqwest::blocking::get(URL);\n    };\n}\n"
    assert scan(tmp_path, code) == ["reqwest-blocking"]


def test_runtime_in_lib(tmp_path):
    code = "#[tokio::main]\nasync fn main() {}\n"
    assert scan(tmp_path, code) == ["runtime-in-lib"]
    assert scan(tmp_path / "b", code, name="src/main.rs") == []


def test_allow_comment(tmp_path):
    code = "async fn f() {\n    std::thread::sleep(D); // async-audit: allow\n}\n"
    assert scan(tmp_path, code) == []


def test_text_output_and_errors():
    r = run_script(SKILL, SCRIPT, str(BASE))
    assert "[HIGH]" in r.stdout and "finding(s)" in r.stdout
    assert run_script(SKILL, SCRIPT, str(BASE), "--fail-on", "high").returncode == 1
    assert run_script(SKILL, SCRIPT, "/nonexistent").returncode == 2
