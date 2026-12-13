import json

from flaky_doctor import llm
from flaky_doctor.cli import main


def runs(examples):
    return [str(examples / f"run{i}") for i in (1, 2, 3)]


def test_exit_codes(examples):
    assert main(runs(examples)) == 1                                   # real bugs present
    assert main(runs(examples) + ["--fail-on", "none"]) == 0
    assert main(["--fail-on", "nonsense", str(examples)]) == 2
    assert main(["does/not/exist"]) == 2


def test_json_output(examples, capsys):
    main(runs(examples) + ["-f", "json", "--fail-on", "none"])
    data = json.loads(capsys.readouterr().out)
    assert data["summary"]["runs"] == 3
    assert data["summary"]["by_verdict"]["real-bug"] == 2


def test_markdown_to_file(examples, tmp_path):
    out = tmp_path / "r.md"
    main(runs(examples) + ["-f", "markdown", "-o", str(out), "--fail-on", "none"])
    text = out.read_text()
    assert "| Verdict |" in text and "<details>" in text


def test_github_annotations_and_summary(examples, tmp_path, monkeypatch, capsys):
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    main(runs(examples) + ["-f", "github", "--fail-on", "none"])
    out = capsys.readouterr().out
    assert out.count("::error ") == 2 and out.count("::warning ") == 3
    assert "flaky-test-doctor" in summary.read_text()


def test_min_confidence_filters(examples, capsys):
    main(runs(examples) + ["-f", "json", "--min-confidence", "0.8", "--fail-on", "none"])
    data = json.loads(capsys.readouterr().out)
    assert all(d["confidence"] >= 0.8 for d in data["diagnoses"])


def test_llm_without_key_warns(examples, monkeypatch, capsys):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    main(runs(examples) + ["--llm", "--fail-on", "none"])
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err


def test_llm_enrichment_with_mocked_api(examples, monkeypatch, capsys):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    reply = '{"verdict": "real-bug", "explanation": "Tax not applied.", "suggested_fix": "Apply tax in Cart.total()."}'
    monkeypatch.setattr(llm, "_call", lambda prompt, model, key, timeout: reply)
    main(runs(examples) + ["--llm", "--llm-max", "1", "--fail-on", "none", "--no-color"])
    out = capsys.readouterr().out
    assert out.count("fix: Apply tax in Cart.total().") == 1
