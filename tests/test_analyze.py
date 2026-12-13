from flaky_doctor.analyze import diagnose, normalize
from flaky_doctor.models import Outcome, TestResult, Verdict
from flaky_doctor.parsers import load_runs


def r(outcome, run, msg="", details=""):
    return TestResult("Suite", "t", outcome, run, message=msg, details=details)


P, F = Outcome.PASSED, Outcome.FAILED


def one(results):
    (d,) = diagnose(results)
    return d


def test_all_passing_has_no_diagnosis():
    assert diagnose([r(P, "1"), r(P, "2")]) == []


def test_pass_and_fail_is_flaky():
    d = one([r(P, "1"), r(F, "2", "AssertionError: expected [1] but found [2]"), r(P, "3")])
    assert d.verdict is Verdict.FLAKY and d.failures == 1 and d.runs == 3


def test_intermittent_infra_is_environment():
    d = one([r(P, "1"), r(F, "2", "java.net.ConnectException: Connection refused")])
    assert d.verdict is Verdict.ENVIRONMENT


def test_consistent_assertion_is_real_bug_and_confidence_grows():
    d1 = one([r(F, "1", "AssertionError: expected [1] but found [2]")])
    d3 = one([r(F, str(i), "AssertionError: expected [1] but found [2]") for i in range(3)])
    assert d1.verdict is d3.verdict is Verdict.REAL_BUG
    assert d3.confidence > d1.confidence


def test_consistent_infra_is_environment():
    d = one([r(F, "1", "SessionNotCreatedException: session not created: This version of ChromeDriver")])
    assert d.verdict is Verdict.ENVIRONMENT


def test_single_timeout_is_low_confidence_flaky():
    d = one([r(F, "1", "TimeoutException: waited 10s")])
    assert d.verdict is Verdict.FLAKY and d.confidence < 0.5


def test_identical_timeouts_every_run_lean_real_bug():
    d = one([r(F, str(i), "TimeoutException: waited 10s for #results") for i in range(3)])
    assert d.verdict is Verdict.REAL_BUG


def test_varying_messages_add_flaky_signal():
    d = one([r(F, "1", "TimeoutException: waited for #a"), r(F, "2", "StaleElementReferenceException")])
    assert "varying-failure-message" in d.signals and d.verdict is Verdict.FLAKY


def test_unknown_without_signature():
    d = one([r(F, "1", "something odd happened")])
    assert d.verdict is Verdict.UNKNOWN


def test_caused_by_lines_are_matched_but_stack_frames_are_not():
    caused = r(F, "1", "RuntimeException: wrapper",
               "RuntimeException: wrapper\n\tat Foo.bar(Foo.java:503)\nCaused by: java.net.UnknownHostException: db")
    assert one([caused]).verdict is Verdict.ENVIRONMENT
    frames_only = r(F, "1", "RuntimeException: wrapper", "RuntimeException: wrapper\n\tat Foo.bar(Foo.java:503)")
    assert "http-5xx" not in one([frames_only]).signals


def test_normalize_ignores_volatile_tokens():
    assert normalize("took 1032ms at 0x7ffe id 3f2b1c4e-1111-2222-3333-444455556666") == \
           normalize("took 98ms at 0xdead id 00000000-aaaa-bbbb-cccc-ddddeeeeffff")


def test_example_runs_end_to_end(examples):
    results, _, runs = load_runs([str(examples / f"run{i}") for i in (1, 2, 3)])
    verdicts = {d.test_id.split("::")[1]: d.verdict for d in diagnose(results)}
    assert runs == 3
    assert verdicts == {
        "totalIncludesTax": Verdict.REAL_BUG,
        "expiredCouponIsIgnored": Verdict.REAL_BUG,
        "authorizesCard": Verdict.ENVIRONMENT,
        "filterByPrice": Verdict.FLAKY,
        "searchShowsResults": Verdict.FLAKY,
    }
