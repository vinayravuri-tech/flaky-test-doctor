"""Turn raw results into per-test verdicts.

Two kinds of evidence, strongest first:
1. History: a test that both passed and failed on the same code is flaky (or
   intermittently broken by infrastructure). Comes from multiple runs or from
   Surefire/TestNG rerun data inside a single run.
2. Signatures: what the failure looks like (see rules.py).
"""
from __future__ import annotations

import re
from collections import defaultdict

from . import rules
from .models import Diagnosis, Outcome, Summary, TestResult, Verdict

_ORDER = {Verdict.REAL_BUG: 0, Verdict.ENVIRONMENT: 1, Verdict.FLAKY: 2, Verdict.UNKNOWN: 3}


def normalize(message: str) -> str:
    """Collapse volatile tokens so the 'same' failure compares equal across runs."""
    s = re.sub(r"0x[0-9a-f]+", "<hex>", message, flags=re.IGNORECASE)
    s = re.sub(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", "<uuid>", s, flags=re.IGNORECASE)
    s = re.sub(r"\d+(\.\d+)?", "<n>", s)
    return re.sub(r"\s+", " ", s).strip()[:300]


def _first_line(result: TestResult) -> str:
    text = result.message or result.details
    return text.splitlines()[0].strip() if text else ""


def diagnose_test(test_id: str, results: list[TestResult]) -> Diagnosis | None:
    executed = [r for r in results if r.outcome is not Outcome.SKIPPED]
    failed = [r for r in executed if r.outcome.is_failure]
    if not failed:
        return None
    n_runs, n_fail = len(executed), len(failed)
    n_pass = n_runs - n_fail

    matched = rules.match([rules.matching_text(r) for r in failed])
    score = {v: 0.0 for v in Verdict}
    for rule in matched:
        score[rule.verdict] += rule.weight
    signals = [rule.name for rule in matched]
    reasons: list[str] = []

    distinct = {normalize(_first_line(r)) for r in failed}
    if n_fail >= 2 and len(distinct) > 1:
        score[Verdict.FLAKY] += 1.0
        signals.append("varying-failure-message")
        reasons.append(f"failure message differs across {n_fail} failures")

    env, bug, flaky = score[Verdict.ENVIRONMENT], score[Verdict.REAL_BUG], score[Verdict.FLAKY]

    if n_pass > 0:
        # Passed and failed on the same code: nondeterministic by definition.
        if env > flaky and env >= bug:
            verdict = Verdict.ENVIRONMENT
            reasons.insert(0, f"intermittent ({n_fail}/{n_runs} runs failed) with an infrastructure signature")
        else:
            verdict = Verdict.FLAKY
            reasons.insert(0, f"failed {n_fail} of {n_runs} runs and passed the rest")
        confidence = 0.6 + 0.1 * min(n_runs - 2, 3) + (0.05 if flaky else 0.0)
    elif env == bug == flaky == 0:
        if n_fail >= 2 and len(distinct) == 1:
            verdict, confidence = Verdict.REAL_BUG, 0.55
            reasons.insert(0, f"fails the same way in all {n_fail} runs")
        else:
            verdict, confidence = Verdict.UNKNOWN, 0.3
            reasons.insert(0, "no known failure signature" + ("; rerun to gather history" if n_runs == 1 else ""))
    elif env >= bug and env >= flaky:
        verdict = Verdict.ENVIRONMENT
        confidence = 0.5 + 0.1 * min(n_fail, 3)
        reasons.insert(0, f"failed in all {n_runs} run(s) with an infrastructure signature")
    elif bug >= flaky:
        verdict = Verdict.REAL_BUG
        confidence = 0.55 + 0.1 * min(n_fail - 1, 3)
        reasons.insert(0, f"failed in all {n_runs} run(s) with a deterministic error signature")
    elif n_fail >= 2 and len(distinct) == 1:
        verdict, confidence = Verdict.REAL_BUG, 0.5
        reasons.insert(0, f"timing-style error, but identical in all {n_fail} runs: likely a real regression or broken locator")
    else:
        verdict, confidence = Verdict.FLAKY, 0.4
        reasons.insert(0, "timing-style failure" + (" in a single run; rerun to confirm" if n_runs == 1 else ""))

    sample = failed[-1]
    return Diagnosis(
        test_id=test_id,
        verdict=verdict,
        confidence=round(min(confidence, 0.95), 2),
        runs=n_runs,
        failures=n_fail,
        reasons=reasons,
        signals=signals,
        hints=[rule.hint for rule in matched[:2]],
        sample_message=_first_line(sample)[:300],
        sample_details="\n".join(sample.details.splitlines()[:40]),
    )


def diagnose(results: list[TestResult]) -> list[Diagnosis]:
    by_test: dict[str, list[TestResult]] = defaultdict(list)
    for r in results:
        by_test[r.test_id].append(r)
    diagnoses = [d for tid, rs in by_test.items() if (d := diagnose_test(tid, rs))]
    diagnoses.sort(key=lambda d: (_ORDER[d.verdict], -d.confidence, d.test_id))
    return diagnoses


def summarize(results: list[TestResult], diagnoses: list[Diagnosis], runs: int) -> Summary:
    counts = {v.value: 0 for v in Verdict}
    for d in diagnoses:
        counts[d.verdict.value] += 1
    return Summary(
        runs=runs,
        tests=len({r.test_id for r in results}),
        failing_tests=len(diagnoses),
        by_verdict=counts,
    )
