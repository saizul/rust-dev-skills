import json

from conftest import FIXTURES, load_script, run_script

SKILL = "rust-borrow-checker"
SCRIPT = "diag_summary.py"
ds = load_script(SKILL, SCRIPT)
JSONL = FIXTURES / SKILL / "check.jsonl"


def test_parse_dedupes_and_skips_summary_lines():
    diags, meta = ds.parse_lines(JSONL.read_text().splitlines())
    assert meta["build_success"] is False and meta["artifacts"] == 1
    codes = sorted(d["code"] for d in diags)
    assert codes == ["E0382", "E0502", "E0597", "clippy::needless_range_loop", "unused_variables"]


def test_labels_help_and_hints():
    diags, _ = ds.parse_lines(JSONL.read_text().splitlines())
    e0502 = next(d for d in diags if d["code"] == "E0502")
    assert (e0502["file"], e0502["line"], e0502["column"]) == ("src/lib.rs", 5, 5)
    assert len(e0502["labels"]) == 3 and "immutable borrow later used here" in e0502["labels"][2]
    assert "finish reading before writing" in e0502["hint"]
    e0382 = next(d for d in diags if d["code"] == "E0382")
    assert any("`.clone()`" in h for h in e0382["help"])
    assert e0382["package"] == "0.1.0"


def test_summary_counts():
    diags, _ = ds.parse_lines(JSONL.read_text().splitlines())
    s = ds.summarise(diags)
    assert s["by_level"] == {"error": 3, "warning": 2}
    assert s["by_file"] == {"src/parse.rs": 3, "src/lib.rs": 2}


def test_cli_text_exit_code():
    r = run_script(SKILL, SCRIPT, str(JSONL))
    assert r.returncode == 1
    assert "Diagnostics: 3 error(s), 2 warning(s)" in r.stdout
    assert "error[E0502]" in r.stdout and "hint:" in r.stdout


def test_cli_filters_and_json():
    r = run_script(SKILL, SCRIPT, str(JSONL), "--code", "e0502", "--json")
    data = json.loads(r.stdout)
    assert [d["code"] for d in data["diagnostics"]] == ["E0502"]
    r = run_script(SKILL, SCRIPT, str(JSONL), "--level", "error", "--json")
    assert {d["level"] for d in json.loads(r.stdout)["diagnostics"]} == {"error"}
    r = run_script(SKILL, SCRIPT, str(JSONL), "--code", "clippy::needless_range_loop", "--json")
    assert len(json.loads(r.stdout)["diagnostics"]) == 1


def test_stdin_and_warning_threshold():
    warn_only = "\n".join(line for line in JSONL.read_text().splitlines() if '"level": "error"' not in line)
    r = run_script(SKILL, SCRIPT, stdin=warn_only)
    assert r.returncode == 0
    r = run_script(SKILL, SCRIPT, "--fail-on", "warning", stdin=warn_only)
    assert r.returncode == 1


def test_rustc_error_format_json():
    line = json.dumps(
        {
            "$message_type": "diagnostic",
            "message": "use of moved value: `v`",
            "code": {"code": "E0382"},
            "level": "error",
            "spans": [
                {
                    "file_name": "main.rs",
                    "line_start": 3,
                    "column_start": 5,
                    "is_primary": True,
                    "label": "value used here after move",
                }
            ],
            "children": [],
        }
    )
    diags, _ = ds.parse_lines([line])
    assert diags[0]["code"] == "E0382" and diags[0]["file"] == "main.rs"


def test_macro_expansion_points_to_user_code():
    span = {
        "file_name": "/rustc/library/core/src/macros.rs",
        "line_start": 1,
        "column_start": 1,
        "is_primary": True,
        "label": None,
        "expansion": {"span": {"file_name": "src/lib.rs", "line_start": 9, "column_start": 5}},
    }
    file, line, _, _ = ds._location({"spans": [span]})
    assert (file, line) == ("src/lib.rs", 9)


def test_explain_and_bad_input(tmp_path):
    r = run_script(SKILL, SCRIPT, "--explain", "e0499")
    assert r.returncode == 0 and "split_at_mut" in r.stdout
    assert run_script(SKILL, SCRIPT, "--explain", "E9999").returncode == 1
    plain = tmp_path / "plain.txt"
    plain.write_text("error[E0382]: borrow of moved value\n")
    assert run_script(SKILL, SCRIPT, str(plain)).returncode == 2
    assert run_script(SKILL, SCRIPT, str(tmp_path / "missing.jsonl")).returncode == 2


def test_limit():
    r = run_script(SKILL, SCRIPT, str(JSONL), "--limit", "1")
    assert "... 4 more" in r.stdout
