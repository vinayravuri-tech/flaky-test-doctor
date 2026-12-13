from flaky_doctor.models import Outcome
from flaky_doctor.parsers import load_runs, parse_file


def test_junit_surefire_flaky_failure_becomes_extra_run(examples):
    fmt, rows = parse_file(examples / "run3" / "TEST-shop-tests.xml", run_id="r3")
    assert fmt == "junit"
    search = [r for r in rows if r.name == "searchShowsResults"]
    assert sorted(r.outcome for r in search) == [Outcome.FAILED, Outcome.PASSED]
    assert any(r.run_id == "r3#rerun1" for r in search)
    assert "TimeoutException" in next(r for r in search if r.outcome.is_failure).message


def test_testng_config_retry_params_and_skip(fixtures):
    fmt, rows = parse_file(fixtures / "testng-results.xml", run_id="r")
    assert fmt == "testng"
    names = [r.name for r in rows]
    assert "setUp" not in names                        # config methods ignored
    assert "lockout[admin]" in names                   # data-provider params kept
    retried = [r for r in rows if r.name == "retriedLogin"]
    assert sorted(r.outcome for r in retried) == [Outcome.FAILED, Outcome.PASSED]
    assert next(r for r in rows if r.name == "ssoLogin").outcome is Outcome.SKIPPED


def test_pytest_junit_error_and_skip(fixtures):
    _, rows = parse_file(fixtures / "junit-pytest.xml", run_id="r")
    by = {r.name: r for r in rows}
    assert by["test_db"].outcome is Outcome.ERROR
    assert "Connection refused" in by["test_db"].details
    assert by["test_skip"].outcome is Outcome.SKIPPED


def test_non_report_xml_is_ignored_in_directories(tmp_path, fixtures):
    (tmp_path / "pom.xml").write_text("<project/>")
    (tmp_path / "r.xml").write_text((fixtures / "junit-pytest.xml").read_text())
    results, warnings, runs = load_runs([str(tmp_path)])
    assert runs == 1 and len(results) == 3 and not warnings


def test_testng_preferred_over_junit_copies(tmp_path, fixtures):
    (tmp_path / "testng-results.xml").write_text((fixtures / "testng-results.xml").read_text())
    (tmp_path / "TEST-copy.xml").write_text((fixtures / "junit-pytest.xml").read_text())
    results, warnings, _ = load_runs([str(tmp_path)])
    assert all(r.suite == "com.example.LoginTest" for r in results)
    assert any("testng-results.xml only" in w for w in warnings)


def test_missing_and_broken_inputs_warn(tmp_path):
    bad = tmp_path / "bad.xml"
    bad.write_text("<testsuite><testcase")
    results, warnings, runs = load_runs([str(tmp_path / "nope.xml"), str(bad)])
    assert results == [] and runs == 0 and len(warnings) == 2


def test_glob_is_one_run(examples):
    results, _, runs = load_runs([str(examples / "**" / "*.xml")])
    assert runs == 1 and len(results) > 9
